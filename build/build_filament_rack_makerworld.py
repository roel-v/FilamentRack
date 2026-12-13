"""List, export and package complete Filament Rack MakerWorld assembly kits."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path
import shutil
import tempfile
import zipfile

from artifact_paths import artifact_filename, output_directory, output_path
from build_scad import BuildDeclaration, BuildSet, BuildSpecification, build_declaration


ROOT = Path(__file__).resolve().parents[1]
SCAD_FILE = str(ROOT / "models/filament_rack.scad")
OUTPUT_DIRECTORY = output_directory("filament-rack")
STYLES = ("round", "chamfer")
BAY_COUNTS = (1, 2, 3)
ROLES = ("bottom", "middle", "top", "single")
LAYOUTS = ("standalone", "starter", "linked", "extension")
ORIENTATIONS = ("vertical", "horizontal")
REINFORCEMENTS = ("plain", "m1", "m2")
MICRO_FEATURES = {"plain": "none", "m1": "junctions", "m2": "faces"}
ASSEMBLIES = {
    "clips": ("standalone",),
    "shared_wall": ("starter", "extension"),
    "full_frames": ("starter", "linked"),
}

# Pin production geometry instead of inheriting interactive scene defaults.
# Dimensions and fit provenance: docs/dimensions/filament_rack.md.
COMMON_PARAMETERS = (
    ("rack_width", 84.2), ("rack_height", 220), ("rack_depth", 219),
    ("side_thickness", 6.5), ("shelf_thickness", 5), ("back_thickness", 10),
    ("side_rail", 15), ("back_rail", 20), ("spine_width", 24),
    ("arm_width", 24), ("arm_angle", 38), ("finish_edges", True),
    ("edge_size", 2), ("junction_radius", 1.5),
    ("stack_foot_lead_in", True), ("level_bottom", True),
    ("side_projection", 6), ("side_clearance", 0.1),
    ("fast_preview", False), ("$fa", 4), ("$fs", 0.4),
)


@dataclass(frozen=True)
class Prebuild:
    orientation: str
    style: str
    bays: int
    role: str
    layout: str
    reinforcement: str

    @property
    def specification(self) -> BuildSpecification:
        return BuildSpecification(
            name=(f"filament_rack_mw_{self.orientation}_{self.style}_{self.bays}_bay_"
                  f"{self.role}_{self.layout}_{self.reinforcement}"),
            output=f"filament_rack_{self.role}",
            artifact="stl",
            parameters=COMMON_PARAMETERS + (
                ("variant", self.role), ("bay_count", self.bays),
                ("stack_lean", 5 if self.orientation == "vertical" else 0),
                ("edge_style", self.style),
                ("inside_round", 2 if self.style == "round" else 0),
                ("inside_bevel", 2 if self.style == "chamfer" else 0),
                ("side_layout", self.layout),
                ("micro_features", MICRO_FEATURES[self.reinforcement]),
                # Plain means no deliberate perimeter-inducing channels anywhere.
                ("side_reinforcement", self.reinforcement != "plain"),
                ("virtual_top_grooves", self.role in ("top", "single") and self.bays > 1),
            ),
        )

    def metadata(self) -> dict:
        return {
            "orientation": self.orientation, "edge_style": self.style,
            "bays": self.bays, "variant": self.role, "side_layout": self.layout,
            "reinforcement": self.reinforcement,
            "location": self.role if self.orientation == "vertical" else
                {"bottom": "right", "middle": "interior", "top": "left", "single": "only_column"}[self.role],
            "end_frames": 1 if self.layout == "extension" else 2,
            "integral_lips": self.layout in ("linked", "extension"),
            "receiving_pockets": self.layout != "standalone",
            "separate_clip_pockets": self.layout == "standalone",
            "feet_on_original_lower_face": self.role in ("middle", "top"),
            "slots_on_original_upper_face": self.role in ("bottom", "middle"),
        }


PREBUILDS = tuple(Prebuild(*values) for values in itertools.product(
    ORIENTATIONS, STYLES, BAY_COUNTS, ROLES, LAYOUTS, REINFORCEMENTS,
))
CLIP = BuildSpecification(
    name="filament_rack_mw_clip", output="filament_rack_clip", artifact="stl",
    parameters=(("spine_width", 24), ("fast_preview", False), ("$fa", 4), ("$fs", 0.4)),
)
MAKERWORLD_DECLARATION = BuildDeclaration(
    scad_file=SCAD_FILE,
    specifications=tuple(item.specification for item in PREBUILDS) + (CLIP,),
    build_sets=tuple(
        BuildSet(name, tuple(item.specification.name for item in PREBUILDS
                             if profile is None or item.reinforcement == profile) + (CLIP.name,))
        for name, profile in (("recommended", "m1"), ("plain", "plain"),
                              ("m2", "m2"), ("all", None))
    ),
)


@dataclass(frozen=True)
class AssemblyKit:
    orientation: str
    style: str
    bays: int
    assembly: str
    reinforcement: str

    @property
    def artifact_id(self) -> str:
        return (f"filament_rack_kit_{self.orientation}_{self.style}_{self.bays}_bay_"
                f"{self.assembly}_{self.reinforcement}")

    @property
    def build_set(self) -> BuildSet:
        return BuildSet(self.artifact_id, tuple(
            Prebuild(self.orientation, self.style, self.bays, role, layout,
                     self.reinforcement).specification.name
            for role in ROLES for layout in ASSEMBLIES[self.assembly]
        ) + ((CLIP.name,) if self.assembly == "clips" else ()))

    def instructions(self) -> str:
        upright = self.orientation == "vertical"
        clips = self.assembly == "clips"
        shared = self.assembly == "shared_wall"
        group = "row" if upright else "column"
        first, last = ("bottom", "top") if upright else ("right", "left")
        direction = "left to right" if upright else "bottom to top"
        method = {"clips": "Removable clips", "shared_wall": "Glue with shared walls",
                  "full_frames": "Glue with full frames"}[self.assembly]
        layouts = ASSEMBLIES[self.assembly]
        join = ("Use Standalone for every block. Print one clip for each join between blocks "
                f"in the same {group}. A single block needs no clip." if clips else
                f"Start each {group} with one Starter. Add one {layouts[1].title()} for every "
                "additional block. " + ("Each Extension shares the previous block's end wall. "
                if shared else "Each Linked block keeps both end walls. ") +
                "Dry-fit the lips in the matching recesses before gluing. No clips are needed.")
        rows = []
        for role, where in [("single", f"Only {group}"), ("bottom", f"{first.title()} {group}"),
                            ("middle", f"Each inner {group}"), ("top", f"{last.title()} {group}")]:
            for layout in layouts:
                name = Prebuild(self.orientation, self.style, self.bays, role, layout,
                                self.reinforcement).specification.name
                count = {"standalone": "B", "starter": "1", "linked": "B − 1", "extension": "B − 1"}[layout]
                rows.append(f"| {where} | {count} | `{name}.stl` |")
        if clips:
            rows.append(f"| Each {group} | B − 1 | `{CLIP.name}.stl` |")
        example = ("2 Bottom Standalone, 2 Middle Standalone, 2 Top Standalone and 3 clips" if clips else
                   ", ".join(f"1 {part} Starter and 1 {part} {layouts[1].title()}"
                             for part in ("Bottom", "Middle", "Top")))
        edge = "Rounded" if self.style == "round" else "Chamfered"
        return f"""# {self.bays}-bay block · {self.orientation.title()} · {edge} edges

{method} · {self.reinforcement.upper()}

Each block holds {self.bays} {"spool" if self.bays == 1 else "spools"}. Keep the STL in its supplied
print orientation, with the back on the bed. Slice it for your printer and check clearance first.

## Choose the files to print

Use the same number of blocks in every {group}. Call that number **B**.
Build each {group} from {direction}, looking at the front of the rack.

{join}

- One {group} only — use Single.
- Two {group}s — use Bottom at the {first} and Top at the {last}.
- Three or more — add one Middle {group} for every {group} between them.

Print only the rows that apply. Skip any file with a count of zero.

| Position | Copies per {group} | File |
| --- | ---: | --- |
{chr(10).join(rows)}

## Example for {6 * self.bays} spools

For three {group}s of two blocks each, print {example}.

Line up the dividers and slide the stacking feet into the matching slots between {group}s.
Keep the same bay count and joining method throughout. Test the fit before printing multiples.
Load capacity has not been tested.

## Credits

Adapted by Roel Vanhout from [Perfect Filament Storage by GraysonTidbury](https://makerworld.com/en/models/2503010-perfect-filament-storage#profileId-2751698).
The parametric design adds configurable bays, edges and joints.
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) · Noncommercial use only.
"""


KITS = tuple(AssemblyKit(*values) for values in itertools.product(
    ORIENTATIONS, STYLES, BAY_COUNTS, ASSEMBLIES, REINFORCEMENTS,
))


def complete_kits(declaration: BuildDeclaration) -> tuple[AssemblyKit, ...]:
    """Only offer kits containing all four positions, the matching layouts and any required clip."""
    selected = {spec.name for spec in declaration.specifications}
    return tuple(kit for kit in KITS if set(kit.build_set.members) <= selected)


def package_kits(kits: tuple[AssemblyKit, ...], record: dict, directory: Path,
                 current_sources: dict[str, str]) -> tuple[Path, ...]:
    """Package only recorded, current exports; refuse missing or altered inputs."""
    if not kits:
        raise ValueError("No complete kits selected: include all positions, the matching side layouts and any required clip")
    if record.get("status") != "exported" or record.get("schema") != "filament-rack-prebuilds-v1":
        raise ValueError("ZIP packaging requires a successful export manifest")
    if record.get("repository_source_sha256") != current_sources:
        raise ValueError("Sources changed since export; re-export before packaging")
    recorded = {item["id"]: item for item in record["artifacts"]}
    specifications = {spec.name: spec for spec in MAKERWORLD_DECLARATION.specifications}
    required = tuple(dict.fromkeys(name for kit in kits for name in kit.build_set.members))
    # Validate the entire requested batch before replacing any ZIP.
    for name in required:
        spec = specifications[name]
        item = recorded.get(spec.artifact_id)
        path = output_path(directory, spec.artifact_id, "stl")
        if (not item or item.get("parameters") != dict(spec.parameters)
                or item.get("output") != spec.output or item.get("filename") != path.name):
            raise ValueError(f"Missing or mismatched export record: {name}")
        if not path.is_file() or item.get("stl_sha256") != sha256(path):
            raise ValueError(f"Missing or changed STL: {path}")

    archives = []
    for kit in kits:
        target = output_path(directory, kit.artifact_id, "zip")
        members = [recorded[name] for name in kit.build_set.members]
        metadata = {
            "schema": "filament-rack-kit-v1", "id": kit.artifact_id,
            "orientation": kit.orientation, "edge_style": kit.style,
            "bays": kit.bays, "assembly": kit.assembly, "reinforcement": kit.reinforcement,
            "source_export_created_utc": record["created_utc"],
            "repository_source_sha256": current_sources,
            "artifacts": members,
        }
        with tempfile.TemporaryDirectory(prefix="filament-rack-kit-") as temporary:
            staged = output_path(Path(temporary), kit.artifact_id, "zip")
            with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for member in members:
                    archive.write(output_path(directory, member["id"], "stl"), member["filename"])
                archive.writestr(artifact_filename(kit.artifact_id, "md"), kit.instructions())
                archive.writestr(artifact_filename(kit.artifact_id, "json"), json.dumps(metadata, indent=2)+"\n")
            with zipfile.ZipFile(staged) as archive:
                if archive.testzip() is not None:
                    raise RuntimeError(f"ZIP integrity check failed: {kit.artifact_id}")
                for member in members:
                    with archive.open(member["filename"]) as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    if digest != member["stl_sha256"]:
                        raise RuntimeError(f"STL changed while packaging: {member['id']}")
            shutil.copyfile(staged, target)
        archives.append(target)
        print(f"ZIP: {target}")
    return tuple(archives)


def select_prebuilds(*, orientations=ORIENTATIONS, styles=STYLES, bays=BAY_COUNTS,
                    roles=ROLES, layouts=LAYOUTS, reinforcements=("m1",)) -> tuple[Prebuild, ...]:
    """Filter the canonical order, rejecting empty, duplicate and unknown values."""
    selections = (orientations, styles, bays, roles, layouts, reinforcements)
    allowed = (ORIENTATIONS, STYLES, BAY_COUNTS, ROLES, LAYOUTS, REINFORCEMENTS)
    for selection, choices in zip(selections, allowed, strict=True):
        if not selection or len(set(selection)) != len(selection) or set(selection) - set(choices):
            raise ValueError(f"Select unique values from {choices}; got {selection}")
    return tuple(item for item in PREBUILDS if all(
        value in selection for value, selection in zip(
            (item.orientation, item.style, item.bays, item.role, item.layout, item.reinforcement),
            selections, strict=True,
        )
    ))


def selected_declaration(items: tuple[Prebuild, ...], include_clip: bool) -> BuildDeclaration:
    specifications = tuple(item.specification for item in items) + ((CLIP,) if include_clip else ())
    return BuildDeclaration(
        scad_file=SCAD_FILE, specifications=specifications,
        build_sets=(BuildSet("selected", tuple(spec.name for spec in specifications)),),
    )


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def manifest(items: tuple[Prebuild, ...], declaration: BuildDeclaration, directory: Path) -> dict:
    metadata = {item.specification.name: item.metadata() for item in items}
    sources = {ROOT / SCAD_FILE, Path(__file__).resolve(),
               ROOT / "docs/provenance/filament_rack.md"}
    sources.update((ROOT / "models/lib/filament-rack").glob("*.scad"))
    from personal_runtime import DEPENDENCY_FILES, PLATFORM_ROOT
    shared = dict(DEPENDENCY_FILES)
    shared.update({"platform/build/" + name: PLATFORM_ROOT / "build" / name
                   for name in ("build_scad.py", "artifact_paths.py")})
    return {
        "schema": "filament-rack-prebuilds-v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "status": "planned", "scad_file": SCAD_FILE,
        "output_directory": str(directory.resolve()),
        "repository_source_sha256": {
            **{path.relative_to(ROOT).as_posix(): sha256(path) for path in sorted(sources)},
            **{name: sha256(path) for name, path in sorted(shared.items())}
        },
        "scope": "STL geometry only; no slicer profile, print job or upload",
        "validation": "Export success means shared exporter Manifold/NoError checks; not physical validation",
        "artifacts": [{
            "id": spec.artifact_id, "output": spec.output,
            "filename": output_path(directory, spec.artifact_id, spec.artifact).name,
            "parameters": dict(spec.parameters),
            **metadata.get(spec.name, {"accessory": "separate_clip"}),
        } for spec in declaration.specifications],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--list", action="store_true", help="List selection without OpenSCAD (default)")
    action.add_argument("--export", action="store_true", help="Render the selected STL files with Manifold")
    action.add_argument("--zip", action="store_true", help="Package existing, manifest-verified STL exports without rendering")
    parser.add_argument("--assembly", nargs="+", choices=tuple(ASSEMBLIES),
                        help="Select complete kits: clips, shared_wall or full_frames")
    parser.add_argument("--orientation", nargs="+", choices=ORIENTATIONS, default=ORIENTATIONS)
    parser.add_argument("--style", nargs="+", choices=STYLES, default=STYLES)
    parser.add_argument("--bays", nargs="+", type=int, choices=BAY_COUNTS, default=BAY_COUNTS)
    parser.add_argument("--role", nargs="+", choices=ROLES, default=ROLES)
    parser.add_argument("--layout", nargs="+", choices=LAYOUTS, default=LAYOUTS)
    parser.add_argument("--reinforcement", nargs="+", choices=REINFORCEMENTS, default=("m1",))
    parser.add_argument("--no-clip", action="store_true", help="Omit the one shared clip STL")
    parser.add_argument("--manifest", action="store_true", help="Also save the planned JSON manifest when listing")
    parser.add_argument("--output-directory", type=Path, default=OUTPUT_DIRECTORY)
    parser.add_argument("--openscad", type=Path)
    args = parser.parse_args()
    if args.assembly:
        if (tuple(args.role) != ROLES or tuple(args.layout) != LAYOUTS or args.no_clip):
            parser.error("--assembly supplies all positions, mating layouts and any required clip; omit --role/--layout/--no-clip")
        if len(set(args.assembly)) != len(args.assembly):
            parser.error("Select each assembly once")
        args.layout = tuple(layout for layout in LAYOUTS
                            if any(layout in ASSEMBLIES[assembly] for assembly in args.assembly))
    try:
        items = select_prebuilds(orientations=args.orientation, styles=args.style, bays=args.bays,
                                roles=args.role, layouts=args.layout, reinforcements=args.reinforcement)
    except ValueError as error:
        parser.error(str(error))
    include_clip = not args.no_clip and "standalone" in args.layout
    declaration = selected_declaration(items, include_clip)
    kits = complete_kits(declaration)
    print(f"{len(items)} racks + {int(include_clip)} clip; reinforcement: {', '.join(args.reinforcement)}")
    for spec in declaration.specifications:
        print(output_path(args.output_directory, spec.artifact_id, spec.artifact).name)
    print(f"{len(kits)} complete ZIP kits")
    for kit in kits:
        print(artifact_filename(kit.artifact_id, "zip"))
    if not (args.manifest or args.export or args.zip):
        return

    record = manifest(items, declaration, args.output_directory)
    record_id = "filament_rack_makerworld_manifest" if args.export or args.zip else "filament_rack_makerworld_plan"
    record_path = output_path(args.output_directory, record_id, "json")
    record_path.parent.mkdir(parents=True, exist_ok=True)
    if args.zip:
        previous = json.loads(record_path.read_text(encoding="utf-8"))
        package_kits(kits, previous, args.output_directory, record["repository_source_sha256"])
        return
    record["kits"] = [{"id": kit.artifact_id, "members": kit.build_set.members} for kit in kits]

    def save_record() -> None:
        record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    if args.export:
        record["status"] = "exporting"
        save_record()
        try:
            build_declaration(declaration, output_directory=args.output_directory, openscad_exe=args.openscad)
            for artifact in record["artifacts"]:
                artifact["stl_sha256"] = sha256(output_path(args.output_directory, artifact["id"], "stl"))
        except Exception as error:
            record["status"] = "failed"
            record["error"] = str(error)
            save_record()
            raise
        record["status"] = "exported"
    save_record()
    print(f"Manifest: {record_path}")
    if args.export:
        if kits:
            package_kits(kits, record, args.output_directory, record["repository_source_sha256"])
        else:
            print("STL-only selection: no complete kits; no ZIP written")


if __name__ == "__main__":
    main()
