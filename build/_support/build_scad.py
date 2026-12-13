"""Typed, validated OpenSCAD build specifications and build sets."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import TypeAlias

from artifact_paths import output_directory
from artifact_paths import output_path
from artifact_paths import validate_artifact_id
from bambu_3mf import build_bambu_project


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIRECTORY = output_directory("gridfinity-makpac")
SUPPORTED_ARTIFACTS = frozenset({"stl", "png"})
GRIDFINITY_SUBMODULE_PATH = Path("vendor/gridfinity-rebuilt-openscad")
GRIDFINITY_SUBMODULE_URL = "https://github.com/roel-v/gridfinity-rebuilt-openscad.git"
GRIDFINITY_SUBMODULE_COMMIT = "910e22d8607fd7f5f51ad5e5cbc5287a76810bfd"
GRIDFINITY_SUBMODULE_TREE = "faef62f31e2d9ddafff2342f58de976331b4bdda"
GRIDFINITY_SUBMODULE_REMEDY = (
    "Run: git submodule update --init --recursive vendor/gridfinity-rebuilt-openscad"
)

ParameterValue: TypeAlias = bool | int | float | str | tuple["ParameterValue", ...]
Parameters: TypeAlias = tuple[tuple[str, ParameterValue], ...]


@dataclass(frozen=True)
class CatalogRecord:
    name: str
    kind: str
    stl: bool
    png: bool
    camera: str
    purpose: str = "unspecified"


@dataclass(frozen=True)
class ExecutionContext:
    environment: dict[str, str]
    directory: Path
    dependency_report: Path | None = None


@dataclass(frozen=True)
class BuildSpecification:
    name: str
    output: str
    artifact: str
    parameters: Parameters = ()

    def __post_init__(self) -> None:
        if not isinstance(self.parameters, tuple):
            raise TypeError("Build specification parameters must be an immutable tuple")

    @property
    def artifact_id(self) -> str:
        """Use the catalog identity unless parameters make this a named preset."""
        return self.name if self.parameters else self.output


@dataclass(frozen=True)
class BuildSet:
    name: str
    members: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.members, tuple):
            raise TypeError("Build-set members must be an immutable tuple")


@dataclass(frozen=True)
class BambuPackage:
    name: str
    build_set: str


@dataclass(frozen=True)
class BuildDeclaration:
    scad_file: str
    specifications: tuple[BuildSpecification, ...]
    build_sets: tuple[BuildSet, ...] = ()
    bambu_packages: tuple[BambuPackage, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.specifications, tuple):
            raise TypeError("Build specifications must be an immutable tuple")
        if not isinstance(self.build_sets, tuple):
            raise TypeError("Build sets must be an immutable tuple")
        if not isinstance(self.bambu_packages, tuple):
            raise TypeError("Bambu packages must be an immutable tuple")


@dataclass(frozen=True)
class ValidatedBuild:
    scene_path: Path
    specifications: tuple[BuildSpecification, ...]
    specification_paths: tuple[Path, ...]
    build_sets: tuple[BuildSet, ...]
    bambu_packages: tuple[BambuPackage, ...]
    package_paths: tuple[Path, ...]
    inventory: tuple[CatalogRecord, ...]


@dataclass(frozen=True)
class GridfinityDependencyState:
    path_exists: bool
    initialized: bool
    commit: str = ""
    tree: str = ""
    dirty: bool = False
    configured_url: str = ""


def validate_gridfinity_dependency_state(state: GridfinityDependencyState) -> None:
    """Validate the exact dependency identity before OpenSCAD is launched."""
    if not state.path_exists:
        raise RuntimeError(f"Gridfinity submodule checkout is missing. {GRIDFINITY_SUBMODULE_REMEDY}")
    if not state.initialized:
        raise RuntimeError(f"Gridfinity submodule is not initialized. {GRIDFINITY_SUBMODULE_REMEDY}")
    if state.configured_url != GRIDFINITY_SUBMODULE_URL:
        raise RuntimeError(
            "Gridfinity submodule URL differs from the untouched fork: "
            f"expected {GRIDFINITY_SUBMODULE_URL}, found {state.configured_url!r}. "
            f"{GRIDFINITY_SUBMODULE_REMEDY}"
        )
    if state.commit != GRIDFINITY_SUBMODULE_COMMIT:
        raise RuntimeError(
            "Gridfinity submodule is at the wrong commit: "
            f"expected {GRIDFINITY_SUBMODULE_COMMIT}, found {state.commit!r}. "
            f"{GRIDFINITY_SUBMODULE_REMEDY}"
        )
    if state.tree != GRIDFINITY_SUBMODULE_TREE:
        raise RuntimeError(
            "Gridfinity submodule tree differs from untouched upstream 2.0.0: "
            f"expected {GRIDFINITY_SUBMODULE_TREE}, found {state.tree!r}."
        )
    if state.dirty:
        raise RuntimeError("Gridfinity submodule has local changes; restore the untouched 2.0.0 checkout.")


def verify_gridfinity_dependency(repository_root: Path = REPOSITORY_ROOT) -> None:
    """Inspect and validate the pinned Gridfinity submodule checkout."""
    dependency_path = repository_root / GRIDFINITY_SUBMODULE_PATH
    git_marker = dependency_path / ".git"
    gitmodules_path = repository_root / ".gitmodules"
    configured_url = ""
    if gitmodules_path.is_file():
        match = re.search(
            r"(?m)^\s*url\s*=\s*(\S+)\s*$",
            gitmodules_path.read_text(encoding="utf-8"),
        )
        if match is not None:
            configured_url = match[1]

    path_exists = dependency_path.is_dir()
    initialized = path_exists and git_marker.exists()
    commit = ""
    tree = ""
    dirty = False
    if initialized:
        commit_result = _run_process(["git", "-C", str(dependency_path), "rev-parse", "HEAD"])
        tree_result = _run_process(
            ["git", "-C", str(dependency_path), "rev-parse", "HEAD^{tree}"]
        )
        status_result = _run_process(
            ["git", "-C", str(dependency_path), "status", "--porcelain", "--untracked-files=all"]
        )
        if commit_result.returncode != 0 or tree_result.returncode != 0 or status_result.returncode != 0:
            initialized = False
        else:
            commit = commit_result.stdout.strip()
            tree = tree_result.stdout.strip()
            dirty = bool(status_result.stdout.strip())

    validate_gridfinity_dependency_state(
        GridfinityDependencyState(
            path_exists=path_exists,
            initialized=initialized,
            commit=commit,
            tree=tree,
            dirty=dirty,
            configured_url=configured_url,
        )
    )


def openscad_literal(value: ParameterValue) -> str:
    """Format a build parameter as an OpenSCAD literal."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, tuple):
        return "[" + ",".join(openscad_literal(item) for item in value) + "]"
    if isinstance(value, (int, float)):
        return str(value)
    raise TypeError(f"Unsupported OpenSCAD parameter value: {value!r}")


def _run_process(arguments: list[str], context: ExecutionContext | None = None) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["OPENSCADPATH"] = ""
    return subprocess.run(arguments, capture_output=True, text=True, check=False,
                          env=context.environment if context else environment,
                          cwd=context.directory if context else None)


def _diagnostics(result: subprocess.CompletedProcess[str]) -> str:
    return "\n".join(part for part in (result.stdout, result.stderr) if part)


def resolve_openscad(explicit_path: str | Path | None = None) -> tuple[Path, str]:
    """Resolve an explicit or newest local Manifold-capable console launcher."""
    if explicit_path is not None:
        candidates = [Path(explicit_path).expanduser().resolve()]
    else:
        install_root = Path(r"D:\openscad")
        candidates = sorted(
            (
                directory / "openscad.com"
                for directory in install_root.glob("OpenSCAD-????.??.??-x86-64")
            ),
            reverse=True,
        )

    for candidate in candidates:
        if not candidate.is_file():
            continue
        version_result = _run_process([str(candidate), "--version"])
        help_result = _run_process([str(candidate), "--help"])
        help_text = _diagnostics(help_result)
        if (
            version_result.returncode == 0
            and help_result.returncode == 0
            and "--backend" in help_text
            and "Manifold" in help_text
        ):
            return candidate, _diagnostics(version_result).strip()

    if explicit_path is not None:
        raise FileNotFoundError(
            f"The requested OpenSCAD executable is missing or lacks Manifold: {explicit_path}"
        )
    raise FileNotFoundError(
        "No Manifold-capable OpenSCAD development console launcher was found under D:\\openscad"
    )


_INVENTORY_PATTERN = re.compile(
    r'^ECHO:\s*"CATALOG_V1",\s*"([^"]+)",\s*"(component|view)",\s*'
    r'(true|false),\s*(true|false),\s*"([^"]*)"\s*$'
)


def inventory_catalog(openscad_exe: Path, scene_path: Path, *,
                      context: ExecutionContext | None = None, version: int = 1) -> tuple[CatalogRecord, ...]:
    """Read and strictly validate one entry point's CATALOG_V1 inventory."""
    with tempfile.TemporaryDirectory(prefix="build-scad-inventory-") as temporary_directory:
        inventory_path = Path(temporary_directory) / "catalog.echo"
        result = _run_process(
            [
                str(openscad_exe),
                "--backend",
                "Manifold",
                "-D",
                f'$content_inventory="catalog-v{version}"',
                "-o",
                str(inventory_path),
                str(scene_path),
            ], context
        )
        diagnostics = _diagnostics(result)
        if result.returncode != 0:
            raise RuntimeError(
                f"Catalog inventory failed with exit code {result.returncode}:\n{diagnostics}"
            )
        if re.search(r"(?im)^\s*(WARNING|ERROR):", diagnostics):
            raise RuntimeError(f"Catalog inventory produced a warning or error:\n{diagnostics}")
        if not inventory_path.is_file():
            raise RuntimeError("Catalog inventory did not create its echo file")
        inventory_text = inventory_path.read_text(encoding="utf-8")

    if re.search(r"(?im)^\s*(WARNING|ERROR):", inventory_text):
        raise RuntimeError(f"Catalog inventory echo contains a warning or error:\n{inventory_text}")
    catalog_lines = [line for line in inventory_text.splitlines() if f"CATALOG_V{version}" in line]
    records: list[CatalogRecord] = []
    for line in catalog_lines:
        purpose = "unspecified"
        if version == 2:
            purpose_match = re.fullmatch(r'(.*),\s*"(production|coupon|reference|presentation|unspecified)"\s*', line)
            if purpose_match is None:
                raise ValueError(f"Malformed CATALOG_V2 purpose: {line}")
            purpose = purpose_match[2]
            line = purpose_match[1].replace('"CATALOG_V2"', '"CATALOG_V1"', 1)
        match = _INVENTORY_PATTERN.fullmatch(line)
        if match is None:
            raise ValueError(f"Malformed CATALOG_V1 inventory record: {line}")
        camera = match[5]
        if camera and camera != "--viewall" and not camera.startswith("--camera "):
            raise ValueError(f"Invalid camera metadata for {match[1]}: {camera}")
        record = CatalogRecord(
            name=match[1],
            kind=match[2],
            stl=match[3] == "true",
            png=match[4] == "true",
            camera=camera,
            purpose=purpose,
        )
        if record.kind == "view" and record.stl:
            raise ValueError(f"Invalid inventory: view {record.name!r} supports STL")
        records.append(record)
    if not records:
        raise ValueError("Catalog inventory did not contain any CATALOG_V1 records")
    names = [record.name for record in records]
    if len(set(names)) != len(names):
        raise ValueError("Catalog inventory contains duplicate output names")
    return tuple(records)


def _validate_name(value: str, category: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{category} must be a non-empty string")


def validate_build_declaration(
    declaration: BuildDeclaration,
    inventory: tuple[CatalogRecord, ...],
    output_directory: Path,
) -> ValidatedBuild:
    """Validate the complete declaration graph without creating artifacts."""
    _validate_name(declaration.scad_file, "SCAD entry point")
    scene_path = (REPOSITORY_ROOT / declaration.scad_file).resolve()
    if not scene_path.is_file():
        raise FileNotFoundError(f"OpenSCAD scene not found: {scene_path}")
    if not declaration.specifications:
        raise ValueError("A build declaration requires at least one build specification")

    inventory_by_name = {record.name: record for record in inventory}
    specification_by_name: dict[str, BuildSpecification] = {}
    specification_paths: list[Path] = []
    occupied_paths: dict[str, str] = {}

    for specification in declaration.specifications:
        validate_artifact_id(specification.name)
        validate_artifact_id(specification.output)
        if specification.name in specification_by_name:
            raise ValueError(f"Duplicate build specification name: {specification.name}")
        if specification.artifact not in SUPPORTED_ARTIFACTS:
            raise ValueError(
                f"Build specification {specification.name} uses unsupported artifact: "
                f"{specification.artifact}"
            )
        record = inventory_by_name.get(specification.output)
        if record is None:
            raise ValueError(
                f"Build specification {specification.name} references unknown output: "
                f"{specification.output}"
            )
        if specification.artifact == "stl" and (record.kind != "component" or not record.stl):
            raise ValueError(
                f"Build specification {specification.name} cannot export STL from {record.name}"
            )
        if specification.artifact == "png" and not record.png:
            raise ValueError(
                f"Build specification {specification.name} cannot export PNG from {record.name}"
            )
        parameter_names: set[str] = set()
        for parameter_name, parameter_value in specification.parameters:
            _validate_name(parameter_name, f"Parameter name in {specification.name}")
            if parameter_name in {"$content_selected", "$content_inventory"}:
                raise ValueError(
                    f"Build specification {specification.name} cannot override {parameter_name}"
                )
            if parameter_name in parameter_names:
                raise ValueError(
                    f"Build specification {specification.name} repeats parameter {parameter_name}"
                )
            parameter_names.add(parameter_name)
            openscad_literal(parameter_value)

        path = output_path(output_directory, specification.artifact_id, specification.artifact)
        path_key = str(path).casefold()
        if path_key in occupied_paths:
            raise ValueError(
                f"Artifact filename collision between {occupied_paths[path_key]} and "
                f"{specification.name}: {path.name}"
            )
        occupied_paths[path_key] = specification.name
        specification_by_name[specification.name] = specification
        specification_paths.append(path)

    set_by_name: dict[str, BuildSet] = {}
    for build_set in declaration.build_sets:
        validate_artifact_id(build_set.name)
        if build_set.name in set_by_name:
            raise ValueError(f"Duplicate build set name: {build_set.name}")
        if not build_set.members:
            raise ValueError(f"Build set {build_set.name} must not be empty")
        if len(set(build_set.members)) != len(build_set.members):
            raise ValueError(f"Build set {build_set.name} contains duplicate specification references")
        unknown_members = [
            member for member in build_set.members if member not in specification_by_name
        ]
        if unknown_members:
            raise ValueError(
                f"Build set {build_set.name} references unknown specifications: {unknown_members}"
            )
        set_by_name[build_set.name] = build_set

    package_names: set[str] = set()
    package_paths: list[Path] = []
    for package in declaration.bambu_packages:
        validate_artifact_id(package.name)
        if package.name in package_names:
            raise ValueError(f"Duplicate Bambu package name: {package.name}")
        package_names.add(package.name)
        build_set = set_by_name.get(package.build_set)
        if build_set is None:
            raise ValueError(
                f"Bambu package {package.name} references unknown build set: {package.build_set}"
            )
        for member_name in build_set.members:
            member = specification_by_name[member_name]
            record = inventory_by_name[member.output]
            if member.artifact != "stl" or record.kind != "component" or not record.stl:
                raise ValueError(
                    f"Bambu package {package.name} requires STL component specifications; "
                    f"invalid member: {member.name}"
                )
        package_path = output_path(output_directory, package.name, "3mf")
        path_key = str(package_path).casefold()
        if path_key in occupied_paths:
            raise ValueError(
                f"Artifact filename collision between {occupied_paths[path_key]} and "
                f"{package.name}: {package_path.name}"
            )
        occupied_paths[path_key] = package.name
        package_paths.append(package_path)

    return ValidatedBuild(
        scene_path=scene_path,
        specifications=declaration.specifications,
        specification_paths=tuple(specification_paths),
        build_sets=declaration.build_sets,
        bambu_packages=declaration.bambu_packages,
        package_paths=tuple(package_paths),
        inventory=inventory,
    )


def _camera_arguments(camera: str) -> list[str]:
    if not camera or camera == "--viewall":
        return ["--viewall"]
    return ["--camera", camera.removeprefix("--camera ")]


def _render_specification(
    openscad_exe: Path,
    validated: ValidatedBuild,
    specification: BuildSpecification,
    output_path: Path,
    context: ExecutionContext | None = None,
) -> str:
    record = next(record for record in validated.inventory if record.name == specification.output)
    arguments = [
        str(openscad_exe),
        "--backend",
        "Manifold",
        "--enable",
        "textmetrics",
    ]
    if specification.artifact == "stl":
        arguments.extend(["--summary", "all"])
    else:
        arguments.extend(["--render", "--summary", "all"])
        arguments.extend(_camera_arguments(record.camera))
    arguments.extend(
        [
            "-D",
            f'$content_selected={openscad_literal(specification.output)}',
            "-o",
            str(output_path),
        ]
    )
    for parameter_name, value in specification.parameters:
        arguments.extend(["-D", f"{parameter_name}={openscad_literal(value)}"])
    if context and context.dependency_report:
        arguments.extend(["-d", str(context.dependency_report)])
    arguments.append(str(validated.scene_path))

    result = _run_process(arguments, context)
    diagnostics = _diagnostics(result)
    if result.returncode != 0:
        raise RuntimeError(
            f"OpenSCAD export failed for {specification.name} with exit code "
            f"{result.returncode}:\n{diagnostics}"
        )
    if re.search(r"(?im)^\s*(WARNING|ERROR):", diagnostics):
        raise RuntimeError(
            f"OpenSCAD export produced diagnostics for {specification.name}:\n{diagnostics}"
        )
    if not re.search(r"Status:\s+NoError", diagnostics):
        raise RuntimeError(f"OpenSCAD did not report Status: NoError for {specification.name}")
    if specification.artifact == "stl" and (
        "Top level object is a 3D object (manifold)" not in diagnostics
    ):
        raise RuntimeError(f"OpenSCAD did not report a Manifold object for {specification.name}")
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"OpenSCAD did not create a nonempty artifact: {output_path}")
    print(f"{specification.artifact.upper()}: {output_path}")
    return diagnostics


def build_declaration(
    declaration: BuildDeclaration,
    *,
    output_directory: str | Path = OUTPUT_DIRECTORY,
    openscad_exe: str | Path | None = None,
) -> None:
    """Resolve the owning library and use the verified shared export implementation."""
    from design_libraries.api import build_existing
    build_existing(declaration, output_directory, openscad_exe)
