"""Local release assembly. No GitHub API, CLI, remote Git or printer operations."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from functools import partial
import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

from . import runtime
from .catalog import expand
from .integrity import (ReleaseError, archive, canonical, digest, identity, validate_destination,
                        verify_bundle, write_json)
from .site import check_links, render as render_site


def git(root, *arguments):
    result = subprocess.run(["git", "-c", f"safe.directory={root.parent.as_posix()}", "-C", str(root),
                             *arguments], capture_output=True, check=False)
    if result.returncode:
        raise ReleaseError(result.stderr.decode(errors="replace").strip())
    return result.stdout


def capture_inputs(root, source_ref):
    files = runtime.project_files(root)
    if source_ref == "working":
        return {name: path.read_bytes() for name, path in files.items()}, {"mode": "working-rehearsal"}
    if source_ref == "captured":
        saved = json.loads((root / "_capture.json").read_text())
        actual = {name: digest(path) for name, path in files.items()}
        if saved["files"] != actual:
            raise ReleaseError("Portable source was changed; use an explicit working rehearsal or commit it")
        return {name: path.read_bytes() for name, path in files.items()}, saved["source"]
    commit = git(root, "rev-parse", "--verify", source_ref + "^{commit}").decode().strip()
    prefix = git(root, "rev-parse", "--show-prefix").decode().strip()
    names = git(root, "ls-tree", "--full-name", "-r", "--name-only", commit, "--", ".").decode().splitlines()
    tree_files = {}
    # The local selection is a whitelist; do not export a whole personal-design collection.
    for name in files:
        committed = prefix + name
        if committed not in names:
            raise ReleaseError(f"Release input is not in {commit}: {name}; commit it or use --source-ref working")
        contents = git(root, "show", commit + ":" + committed)
        if contents != files[name].read_bytes():
            raise ReleaseError(f"Release input differs from selected commit: {name}; use an isolated matching checkout")
        tree_files[name] = contents
    return tree_files, {"mode": "committed", "commit": commit}


def prepare(args, create=True):
    root = runtime.ROOT
    validate_destination(args.version, args.repository)
    definition = json.loads((root / "release/definition.json").read_text())
    if definition.get("schema") != "filament-rack-definition-v1" or args.preset not in definition["presets"]:
        raise ReleaseError("Unknown release definition or preset")
    files, source = capture_inputs(root, args.source_ref)
    lock, tools, deps = runtime.locked_inputs(root, args.bindings)
    checksums = {name: __import__("hashlib").sha256(contents).hexdigest() for name, contents in files.items()}
    content_id = identity({"sources": checksums, "definition": definition, "lock": lock})
    work = runtime.configure_environment(args.work_root)
    snapshot = work / "s" / content_id[:16]
    if create:
        for name, contents in files.items():
            path = snapshot / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.is_file() or path.read_bytes() != contents:
                path.write_bytes(contents)
        for name, path in deps.items():
            target = snapshot / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.is_file() or digest(target) != digest(path):
                shutil.copyfile(path, target)
    # Immutable snapshot, including dependency providers, becomes the runtime root.
    captured_deps = {name: snapshot / name for name in deps}
    for mount, members in lock['dependencies'].items():
        for name, checksum in members.items():
            if digest(snapshot / 'dependencies' / mount / name) != checksum:
                raise ReleaseError('Dependency changed during capture: ' + name)
    modules = runtime.activate(snapshot, work, tools, captured_deps)
    catalog = expand(definition, args.preset, *modules)
    public = {"schema": "filament-rack-release-v1", "version": args.version, "repository": args.repository,
              "preset": args.preset, "source": {**source, "input_digest": content_id, "files": checksums},
              "toolchain": lock, "definition": definition, "publication": "disabled-local-only"}
    public["counts"] = {"kits": len(catalog["kits"]), "distributed_meshes": len(catalog["distributed"]),
                        "meshes": len(catalog["meshes"]), "images": len(catalog["images"]),
                        "estimates": len(catalog["estimates"]) * len(definition["profiles"])}
    return SimpleNamespace(root=snapshot, original_root=root, files=files, source=source, source_id=content_id,
                           work=work, tools=tools, deps=captured_deps, modules=modules,
                           definition=definition, catalog=catalog, manifest=public)


def reserved_placement(bounds, reservation):
    """Conservative full-envelope reservation, including a positive clearance."""
    width, depth = bounds[1] - bounds[0], bounds[3] - bounds[2]
    gap, front = reservation["clearance_mm"], reservation["front_reservation_mm"]
    for rotate in (False, True):
        dx, dy = (depth, width) if rotate else (width, depth)
        for x, y in ((128, 128), (128, front + gap + dy / 2)):
            if (x - dx / 2 >= gap and x + dx / 2 <= 256 - gap and
                    y - dy / 2 >= front + gap and y + dy / 2 <= 256 - gap):
                return rotate, x, y
    raise ReleaseError("No X1C envelope placement clears the locked front reservation and positive clearance")


def build(args):
    with runtime.workspace_lock(runtime.configure_environment(args.work_root)):
        return build_locked(args)


def build_locked(args):
    state = prepare(args)
    maker, estimator, guide = state.modules
    # Stage identity covers generator implementations, geometry, locked libraries and tools, not version/URLs.
    geometry = {name: digest(path) for name, path in runtime.project_files(state.root).items()
                if name.startswith(("models/", "build/", "release/")) and
                name not in ('build/rack_release/site.py', 'build/rack_release/integrity.py',
                             'build/rack_release/cli.py')}
    geometry_id = identity(geometry)
    cache = state.work / "cache" / geometry_id[:16]
    estimator.WORK = cache / "m"
    estimator.WORK.mkdir(parents=True, exist_ok=True)
    guide.OUT = cache / "p"
    guide.WORK = cache / "p_receipts"
    guide.OUT.mkdir(exist_ok=True)
    guide.WORK.mkdir(exist_ok=True)
    original_overrides = estimator.overrides_for
    estimator.overrides_for = lambda item, profile: {**original_overrides(item, profile),
                                                    **state.definition["profile_overrides"]}
    estimator.plate_placement = partial(reserved_placement, reservation=state.definition["estimate_placement"])
    estimator.write_json = write_json
    original_run = estimator.run
    def isolated_run(command, **kwargs):
        if Path(command[0]).resolve() == state.tools['bambu']:
            directory = Path(command[command.index('--outputdir') + 1]) / 'data'
            directory.mkdir(exist_ok=True)
            command = [command[0], '--datadir', str(directory), *command[1:]]
        return original_run(command, **kwargs)
    estimator.run = isolated_run
    image_fingerprint = guide.geometry_fingerprint()
    geometry_inputs = {"sources": estimator.sources(), "toolchain": state.manifest["toolchain"],
                       "generators": geometry_id}
    from .local_profiles import generate
    local_inputs = generate(state.tools["bambu"], cache / "profiles")
    inputs = {"bambu_sha256": digest(state.tools["bambu"]),
              "profiles": {p.name: digest(p) for p in local_inputs.iterdir() if p.is_file()},
              "definition": state.definition, "generator": geometry_id}
    slice_args = SimpleNamespace(bambu=state.tools["bambu"], xmlstarlet=state.tools["xmlstarlet"],
                                 baseline_directory=local_inputs,
                                 effective_baseline=local_inputs / "effective_baseline.json")
    manifest = state.manifest
    manifest.update(meshes={}, images={}, estimates={},
                    profiles={name: estimator.PROFILES[name] for name in state.definition['profiles']}, kits=[])
    manifest['expected_estimate_ids'] = sorted(item.specification.name + '_' + profile
        for item in state.catalog['estimates'] for profile in state.definition['profiles'])
    manifest['expected_image_ids'] = sorted(spec.name for spec in state.catalog['images'])
    from build_scad import BuildDeclaration, ExecutionContext, inventory_catalog, validate_build_declaration
    context = ExecutionContext(dict(os.environ), state.root)
    for scene, specs in ((estimator.SCENE, tuple(state.catalog['meshes'].values())),
                         (guide.SCENE, tuple(state.catalog['images']))):
        validate_build_declaration(BuildDeclaration(str(scene), specs),
            inventory_catalog(state.tools['openscad'], scene, context=context), cache)
    meshes = {}

    def mesh_task(pair):
        name, spec = pair
        item = SimpleNamespace(specification=spec)
        path, receipt = estimator.render(item, state.tools["openscad"], geometry_inputs)
        return name, path, receipt

    def parallel(function, values, title):
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(function, value) for value in values]
            for index, future in enumerate(as_completed(futures), 1):
                result = future.result()
                print(f"{title} {index}/{len(futures)} {result[0]}", flush=True)
                yield result

    for name, path, receipt in parallel(mesh_task, list(state.catalog["meshes"].items()), "mesh"):
        meshes[name] = path
        spec = state.catalog["meshes"][name]
        manifest["meshes"][name] = {"sha256": digest(path), "bounds": receipt["bounds"],
                                     "cavities": receipt["cavities"], "parameters": dict(spec.parameters),
                                     "output": spec.output}

    def image_task(spec):
        target = guide.OUT / (spec.name + ".png")
        receipt = guide.WORK / (spec.name + "_stage.json")
        runtime.cached_stage(receipt, {"geometry": image_fingerprint, "spec": asdict(spec),
                                      "toolchain": manifest["toolchain"]}, {spec.name: target},
                             lambda: (guide.render(spec, state.tools["openscad"], image_fingerprint, False,
                                                   render_settings=state.definition['render']), {})[1])
        return spec.name, target, spec

    images = {}
    for name, path, spec in parallel(image_task, state.catalog["images"], "image"):
        images[name] = path
        manifest["images"][name] = {"sha256": digest(path), "parameters": dict(spec.parameters)}

    def slices_task(item):
        model = item.specification.name
        rows = {}
        try:
            reserved_placement(tuple(v for axis in zip(*[manifest["meshes"][model]["bounds"][i] for i in (0, 1)]) for v in axis),
                               state.definition["estimate_placement"])
            reason = None
        except ReleaseError as error:
            reason = str(error)
            if not state.definition.get('allow_unavailable_estimates', False):
                raise
        for profile in state.definition["profiles"]:
            ident = model + "_" + profile
            row = {"id": ident, "model_id": model, "profile": profile, **item.metadata(),
                   "stl_sha256": digest(meshes[model]), "validated": True}
            if reason:
                row.update(status="placement_unavailable", reason=reason)
            else:
                receipt = estimator.slice_one(item, profile, meshes[model], inputs, slice_args)
                row.update(status="sliced", grams=receipt["grams"], seconds=receipt["seconds"],
                           warning=receipt["warning"], placement=receipt["placement"],
                           settings_digest=identity(receipt["overrides"]))
            rows[ident] = row
        return model, rows

    for name, rows in parallel(slices_task, state.catalog["estimates"], "slices"):
        manifest["estimates"].update(rows)

    stage_id = identity({"version": args.version, "repository": args.repository, "preset": args.preset,
                         "source": state.source_id})[:16]
    stage = state.work / "bundles" / stage_id
    stage.mkdir(parents=True, exist_ok=True)
    assets = {}
    for name in state.catalog["distributed"]:
        assets[name + ".stl"] = meshes[name]
    for kit in state.catalog["kits"]:
        members = list(kit.build_set.members)
        parameters = {name: manifest["meshes"][name] for name in members}
        path = stage / (kit.artifact_id + ".zip")
        archive(path, {**{name + ".stl": meshes[name] for name in members},
                       "README.md": kit.instructions().encode(), "parameters.json": canonical(parameters)})
        assets[path.name] = path
        manifest["kits"].append({"id": kit.artifact_id, "orientation": kit.orientation, "style": kit.style,
                                 "bays": kit.bays, "assembly": kit.assembly,
                                 "layouts": list(maker.ASSEMBLIES[kit.assembly]), "members": members})
    portable = {**state.files, **state.deps}
    # Paths become bytes below; no dependency on the original registry in the portable archive.
    portable["_capture.json"] = canonical({"source": state.source,
                                           "files": state.manifest["source"]["files"]})
    source_zip = stage / "filament_rack_source.zip"
    archive(source_zip, portable)
    assets[source_zip.name] = source_zip
    verifier = state.root / 'build/rack_release/integrity.py'
    notice = (state.root / 'LICENSE').read_text(encoding='utf-8')
    comments = ''.join('# ' + line + '\n' for line in notice.splitlines())
    assets['filament_rack_verify.py'] = comments.encode() + verifier.read_bytes() + b'\nif __name__ == "__main__":\n    import sys\n    result = verify_bundle(sys.argv[1])\n    print("Verified", result["version"], result["counts"])\n'
    manifest["kits"].sort(key=lambda k: k["id"])
    manifest['meshes'] = dict(sorted(manifest['meshes'].items()))
    manifest['images'] = dict(sorted(manifest['images'].items()))
    manifest["estimates"] = dict(sorted(manifest["estimates"].items()))
    files = {"assets/" + name: path for name, path in assets.items()}
    offline = render_site(manifest, notice=notice, online=False).encode("utf-8")
    online = render_site(manifest, notice=notice, online=True).encode("utf-8")
    files.update({"offline/index.html": offline, "pages/versions/" + args.version + "/index.html": online})
    for name, path in images.items():
        files["offline/images/" + name + ".png"] = path
        files["pages/versions/" + args.version + "/images/" + name + ".png"] = path
    index = f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=versions/{args.version}/"><a href="versions/{args.version}/">Open {args.version}</a>'
    files["pages/index.html"] = index.encode()
    base = f"https://github.com/{args.repository}/releases/download/{args.version}/"
    check_links(offline.decode(), files, "offline")
    check_links(online.decode(), files, "pages/versions/" + args.version, base)
    page_zip = stage / "filament_rack_pages.zip"
    archive(page_zip, {name.removeprefix("pages/"): data for name, data in files.items() if name.startswith("pages/")})
    files["assets/" + page_zip.name] = page_zip
    guide_zip = stage / "filament_rack_guide.zip"
    archive(guide_zip, {name: data for name, data in files.items() if name.startswith(("offline/", "assets/"))})
    files["assets/" + guide_zip.name] = guide_zip
    # Inputs must remain pinned throughout acquisition, rendering, slicing and packaging.
    runtime.locked_inputs(state.root, args.bindings)
    for name, checksum in manifest['source']['files'].items():
        if digest(state.root / name) != checksum:
            raise ReleaseError('Source snapshot changed during build: ' + name)
    manifest["files"] = [{"path": name, "bytes": path.stat().st_size if isinstance(path, Path) else len(path),
                           "sha256": digest(path) if isinstance(path, Path) else __import__("hashlib").sha256(path).hexdigest()}
                          for name, path in sorted(files.items())]
    encoded = canonical(manifest)
    files["release_manifest.json"] = encoded
    sums = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
    sums["release_manifest.json"] = __import__("hashlib").sha256(encoded).hexdigest()
    files["SHA256SUMS"] = ''.join(checksum + "  " + name + "\n" for name, checksum in sorted(sums.items())).encode()
    bundle = stage / "filament_rack_release.zip"
    archive(bundle, files)
    verify_bundle(bundle)
    output = Path(args.output_directory).resolve()
    if os.name == "nt" and output.drive.upper() not in ("D:", "E:"):
        raise ReleaseError("Completed bundles must be retained on E: or kept locally on D:")
    output.mkdir(parents=True, exist_ok=True)
    target = output / bundle.name
    if target.exists() and digest(target) != digest(bundle) and not args.replace_local:
        raise ReleaseError("A different local bundle exists; select another output directory or --replace-local")
    pending = target.with_suffix('.zip.pending')
    shutil.copyfile(bundle, pending)
    if digest(pending) != digest(bundle):
        raise ReleaseError('Completed bundle copy was incomplete')
    pending.replace(target)
    print(json.dumps({"bundle": str(target), "sha256": digest(target), "counts": manifest["counts"]}, indent=2))
    return target
