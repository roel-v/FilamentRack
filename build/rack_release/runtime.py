"""Pin tool inputs and bind existing design commands without a machine registry."""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import ModuleType
import importlib.metadata
import platform
from contextlib import contextmanager

from .integrity import ReleaseError, digest, identity, safe_name

ROOT = Path(__file__).resolve().parents[2]


def project_files(root=ROOT):
    """Only this design's reproducible public inputs, never the parent collection."""
    selected = {}
    patterns = ("models/**/*.scad", "models/**/*.scadmaxx", "build/**/*.py", "tools/release.py", "LICENSE", ".gitignore", "release/*.json",
                "tests/test_release*.py", "pyproject.toml", "uv.lock", "docs/workflows/filament-rack-release.md",
                "tests/test_filament_rack_customizer.py",
                "docs/workflows/filament-rack-customizer.md",
                "docs/provenance/filament_rack.md", "release/ATTRIBUTION.md", "README.md", ".gitattributes",
                ".github/workflows/*.yml")
    for pattern in patterns:
        for path in sorted(root.glob(pattern)):
            if path.is_file() and "__pycache__" not in path.parts:
                selected[path.relative_to(root).as_posix()] = path
    return selected


@contextmanager
def workspace_lock(work):
    """OS releases the advisory lock after an interrupted process; no stale PID gate."""
    path = Path(work) / '.release.lock'
    with path.open('a+b') as stream:
        stream.seek(0, 2)
        if stream.tell() == 0:
            stream.write(b'0'); stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ReleaseError('Another release command owns this workspace') from error
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def make_lock(root, bindings_path, replace=False):
    """Explicit maintenance action: pin selected installations, never download or install."""
    from .integrity import write_json
    target = root / 'release/toolchain.lock.json'
    if target.exists() and not replace:
        raise ReleaseError('Lock already exists; use --replace-lock only for an intentional reviewed update')
    bindings=json.loads(Path(bindings_path).read_text())
    lock={'schema':'filament-rack-toolchain-v1','reference_python':platform.python_version(),
          'tools':{},'dependencies':{},'project_inputs':{}}
    for name, value in sorted(bindings['tools'].items()):
        path=Path(value).resolve()
        members={path, *path.parent.glob('*.dll')}
        if name=='openscad': members.update(path.parent.glob('openscad.exe'))
        if name=='bambu': members.update((path.parent/'resources/profiles').rglob('*.json'))
        lock['tools'][name]={'entrypoint':path.name,'files':{p.relative_to(path.parent).as_posix():digest(p)
                                                         for p in sorted(members)}}
    for mount, value in sorted(bindings['dependencies'].items()):
        path=Path(value).resolve()
        members=set(path.glob('*.scad')) | set(path.glob('LICENSE*'))
        if mount=='common': members={path/'components.scad',path/'mitered_masks.scad'}
        lock['dependencies'][mount]={p.relative_to(path).as_posix():digest(p) for p in sorted(members)}
    for folder in ('build/_support',):
        for path in sorted((root/folder).glob('*')):
            if path.is_file(): lock['project_inputs'][path.relative_to(root).as_posix()]=digest(path)
    if set(lock['tools']) != {'openscad','bambu','xmlstarlet'} or set(lock['dependencies']) != {'BOSL2-master','common'}:
        raise ReleaseError('Lock requires openscad, bambu, xmlstarlet, BOSL2-master and common bindings')
    write_json(target,lock)
    return target


def configure_environment(work):
    work = Path(work).resolve()
    if os.name == "nt" and work.drive.upper() != "D:":
        raise ReleaseError("Active build, cache and temporary output must be on D:")
    work.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(work).free < 8 * 1024**3:
        raise ReleaseError("At least 8 GiB free space is required on the active build drive")
    scratch = work / "tmp"
    scratch.mkdir(exist_ok=True)
    os.environ.update(TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch),
                      UV_CACHE_DIR=str(work / "uv-cache"), PYTHONPYCACHEPREFIX=str(work / "pycache"))
    tempfile.tempdir = str(scratch)
    return work


def locked_inputs(root, bindings_path):
    lock = json.loads((root / "release/toolchain.lock.json").read_text())
    if platform.python_version() != lock['reference_python']:
        raise ReleaseError('Use the pinned reference Python ' + lock['reference_python'])
    requirements = __import__('tomllib').loads((root / 'pyproject.toml').read_text())['project']['dependencies']
    for requirement in requirements:
        package, version = requirement.split('==')
        if importlib.metadata.version(package) != version:
            raise ReleaseError('Python dependency differs; run uv sync --locked: ' + requirement)
    bindings = json.loads(Path(bindings_path).read_text())
    tools = {}
    for name, expected in lock["tools"].items():
        path = Path(bindings["tools"][name]).resolve()
        for relative, checksum in expected["files"].items():
            candidate = path.parent / safe_name(relative)
            if not candidate.is_file() or digest(candidate) != checksum:
                raise ReleaseError(f"Pinned {name} installation differs: {relative}")
        tools[name] = path
    deps = {}
    for mount, members in lock["dependencies"].items():
        provider = root / "dependencies" / mount
        if not provider.is_dir():
            provider = Path(bindings["dependencies"][mount]).resolve()
        for relative, checksum in members.items():
            path = provider / safe_name(relative)
            if not path.is_file() or digest(path) != checksum:
                raise ReleaseError(f"Pinned dependency differs: {mount}/{relative}")
            deps[f"dependencies/{mount}/{relative}"] = path
    for relative, checksum in lock["project_inputs"].items():
        if digest(root / safe_name(relative)) != checksum:
            raise ReleaseError(f"Pinned profile/helper differs: {relative}")
    return lock, tools, deps


def activate(root, work, tools, deps):
    """The same adapter runs inside a source ZIP extracted without ParametricDesigns."""
    sys.path[:0] = [str(root / "build/_support"), str(root / "build")]
    import artifact_paths
    artifact_paths.REPOSITORY_ROOT = root
    artifact_paths.ARTIFACT_ROOT = work
    artifact_paths.OUTPUT_ROOT = work / "output"
    artifact_paths.TEMPORARY_ROOT = work / "tmp"
    runtime = ModuleType("personal_runtime")
    runtime.DEPENDENCY_FILES = deps
    runtime.BOSL2_ROOT = next(p.parent for k, p in deps.items() if k == "dependencies/BOSL2-master/std.scad")
    runtime.PLATFORM_ROOT = root
    sys.modules["personal_runtime"] = runtime
    # Snapshot dependencies are resolved from the snapshot parent, not a user's libraries.
    os.environ["OPENSCADPATH"] = str(root / "dependencies")
    modules = [importlib.import_module(name) for name in
               ("build_filament_rack_makerworld", "estimate_filament_rack_prebuilds", "render_filament_rack_overview")]
    maker, estimator, guide = modules
    estimator.WORK = work / "m"
    estimator.WORK.mkdir(exist_ok=True)
    guide.WORK.mkdir(parents=True, exist_ok=True)
    guide.OUT.mkdir(parents=True, exist_ok=True)
    return maker, estimator, guide


def cached_stage(receipt, inputs, outputs, action):
    """Successful output bytes, not an existing filename, make a cache hit."""
    from .integrity import write_json
    try:
        saved = json.loads(receipt.read_text())
        if (saved["input_digest"] == identity(inputs) and
                saved["outputs"] == {name: digest(path) for name, path in outputs.items()}):
            return saved["result"], True
    except (OSError, ValueError, KeyError):
        pass
    result = action()
    write_json(receipt, {"input_digest": identity(inputs), "outputs":
                        {name: digest(path) for name, path in outputs.items()}, "result": result})
    return result, False
