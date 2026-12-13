"""Portable manifests, deterministic archives and independent bundle verification."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import zipfile


ORIGINAL = 'https://makerworld.com/en/models/2503010-perfect-filament-storage#profileId-2751698'
DESIGN_LICENSE = 'https://creativecommons.org/licenses/by-nc/4.0/'


class ReleaseError(ValueError):
    pass


def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".pending")
    temporary.write_bytes(canonical(value))
    temporary.replace(path)


def safe_name(name):
    path = PurePosixPath(name)
    if not name or "\\" in name or path.is_absolute() or any(p in ("..", ".") for p in path.parts):
        raise ReleaseError(f"Unsafe artifact path: {name}")
    if ":" in name or str(path) != name:
        raise ReleaseError(f"Noncanonical artifact path: {name}")
    return name


def archive(path, files):
    """Map portable member names to bytes or local Paths; normalize ZIP metadata."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".pending")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as target:
        folded = set()
        for name, contents in sorted(files.items()):
            safe_name(name)
            if name.casefold() in folded:
                raise ReleaseError(f"Duplicate archive member: {name}")
            folded.add(name.casefold())
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            target.writestr(info, contents.read_bytes() if isinstance(contents, Path) else contents)
    temporary.replace(path)


def inspect_zip(path):
    with zipfile.ZipFile(path) as source:
        names = source.namelist()
        if len(names) > 100000 or sum(m.file_size for m in source.infolist()) > 2 * 1024**3:
            raise ReleaseError("Archive exceeds the verifier's resource limits")
        if len(names) != len(set(n.casefold() for n in names)):
            raise ReleaseError("Duplicate ZIP members")
        for member in source.infolist():
            safe_name(member.filename)
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ReleaseError("Symlinks are not release artifacts")
        if source.testzip():
            raise ReleaseError("Corrupt ZIP")


def validate_destination(version, repository):
    if not re.fullmatch(r"v\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?", version):
        raise ReleaseError("Version must be vMAJOR.MINOR.PATCH, optionally with a prerelease suffix")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ReleaseError("Repository must be OWNER/REPO")


def verify_bundle(path):
    """No original checkout, tool installations, registry or credentials required."""
    inspect_zip(path)
    with zipfile.ZipFile(path) as bundle:
        manifest_bytes = bundle.read("release_manifest.json")
        manifest = json.loads(manifest_bytes)
        if canonical(manifest) != manifest_bytes:
            raise ReleaseError('Manifest must be canonical JSON with finite numbers')
        if manifest.get("schema") != "filament-rack-release-v1":
            raise ReleaseError("Unsupported release manifest")
        validate_destination(manifest["version"], manifest["repository"])
        expected = {entry["path"] for entry in manifest["files"]}
        if len(expected) != len(manifest["files"]):
            raise ReleaseError("Duplicate manifest paths")
        if set(bundle.namelist()) != expected | {"release_manifest.json", "SHA256SUMS"}:
            raise ReleaseError("Bundle member list differs from sealed manifest")
        lines = {}
        for line in bundle.read("SHA256SUMS").decode().splitlines():
            checksum, name = line.split("  ", 1)
            if name in lines:
                raise ReleaseError("Duplicate checksum")
            lines[name] = checksum
        if set(lines) != expected | {"release_manifest.json"}:
            raise ReleaseError("Checksum coverage differs")
        if lines["release_manifest.json"] != hashlib.sha256(manifest_bytes).hexdigest():
            raise ReleaseError("Manifest checksum mismatch")
        for entry in manifest["files"]:
            contents = bundle.read(safe_name(entry["path"]))
            checksum = hashlib.sha256(contents).hexdigest()
            if len(contents) != entry["bytes"] or checksum != entry["sha256"] or lines[entry["path"]] != checksum:
                raise ReleaseError(f"Artifact changed: {entry['path']}")
        if (len(manifest["estimates"]) != manifest["counts"]["estimates"] or
                set(manifest['estimates']) != set(manifest['expected_estimate_ids'])):
            raise ReleaseError("Incomplete estimate coverage")
        if (set(manifest['images']) != set(manifest['expected_image_ids']) or
                len(manifest['images']) != manifest['counts']['images'] or
                len(manifest['meshes']) != manifest['counts']['meshes']):
            raise ReleaseError('Incomplete image/mesh coverage')
        for name, image in manifest['images'].items():
            for path in ('offline/images/' + name + '.png',
                         'pages/versions/' + manifest['version'] + '/images/' + name + '.png'):
                if hashlib.sha256(bundle.read(path)).hexdigest() != image['sha256']:
                    raise ReleaseError('Image association mismatch')
        for row in manifest["estimates"].values():
            mesh = manifest["meshes"][row["model_id"]]
            if row["stl_sha256"] != mesh["sha256"] or not row["validated"]:
                raise ReleaseError("Estimate/mesh association mismatch")
            if row['status'] == 'sliced':
                if row['grams'] <= 0 or row['seconds'] <= 0 or not row.get('settings_digest'):
                    raise ReleaseError('Invalid numeric slice result')
            elif (row['status'] != 'placement_unavailable' or not row.get('reason') or
                  not manifest['definition'].get('allow_unavailable_estimates') or
                  'grams' in row or 'seconds' in row):
                raise ReleaseError('Invalid unavailable-estimate record')
        for kit in manifest["kits"]:
            with zipfile.ZipFile(io.BytesIO(bundle.read("assets/" + kit["id"] + ".zip"))) as nested:
                if set(nested.namelist()) != {m + ".stl" for m in kit["members"]} | {"README.md", "parameters.json"}:
                    raise ReleaseError("Kit membership mismatch")
                for member in kit["members"]:
                    if hashlib.sha256(nested.read(member + ".stl")).hexdigest() != manifest["meshes"][member]["sha256"]:
                        raise ReleaseError("Kit geometry differs from estimate geometry")
                    if hashlib.sha256(bundle.read('assets/' + member + '.stl')).hexdigest() != manifest['meshes'][member]['sha256']:
                        raise ReleaseError('Individual geometry differs from kit')
                if json.loads(nested.read('parameters.json')) != {m: manifest['meshes'][m] for m in kit['members']}:
                    raise ReleaseError('Kit parameters mismatch')
        if manifest["counts"]["kits"] != len(manifest["kits"]):
            raise ReleaseError("Kit count mismatch")
        distributed = {m for k in manifest['kits'] for m in k['members']}
        if len(distributed) != manifest['counts']['distributed_meshes']:
            raise ReleaseError('Distributed mesh count mismatch')
        with zipfile.ZipFile(io.BytesIO(bundle.read('assets/filament_rack_source.zip'))) as source:
            if any(name.casefold().startswith('profiles/') for name in source.namelist()):
                raise ReleaseError('Local Bambu inputs in source archive')
            dep_files = {'dependencies/' + mount + '/' + name: checksum
                         for mount, values in manifest['toolchain']['dependencies'].items()
                         for name, checksum in values.items()}
            hashes = {**manifest['source']['files'], **dep_files}
            if set(source.namelist()) != set(hashes) | {'_capture.json'}:
                raise ReleaseError('Source capture coverage mismatch')
            for name, checksum in hashes.items():
                if hashlib.sha256(source.read(safe_name(name))).hexdigest() != checksum:
                    raise ReleaseError('Source capture differs: ' + name)
        # Every link is verified against the sealed inventory, including all versioned downloads.
        # Standalone verifier has no local site module; duplicate no page-generation logic here.
        from html.parser import HTMLParser
        from urllib.parse import urlsplit, unquote
        class References(HTMLParser):
            def __init__(self):
                super().__init__(); self.values=[]; self.ids=set()
            def handle_starttag(self, tag, attrs):
                attrs=dict(attrs)
                self.ids.update([attrs['id']] if attrs.get('id') else [])
                self.values.extend(attrs[k] for k in ('href','src') if attrs.get(k))
        for page in ('offline/index.html', 'pages/index.html', 'pages/versions/' + manifest['version'] + '/index.html'):
            refs=References(); refs.feed(bundle.read(page).decode('utf-8'))
            for value in refs.values:
                if value in (ORIGINAL, DESIGN_LICENSE):
                    continue
                parsed=urlsplit(value)
                if not parsed.path:
                    if parsed.fragment and parsed.fragment not in refs.ids:
                        raise ReleaseError('Page anchor missing')
                    continue
                if parsed.scheme or parsed.netloc:
                    prefix=f"https://github.com/{manifest['repository']}/releases/download/{manifest['version']}/"
                    if not value.startswith(prefix) or 'assets/' + unquote(value[len(prefix):]) not in expected:
                        raise ReleaseError('Page download version/target mismatch')
                else:
                    parts=list(PurePosixPath(page).parent.parts)
                    for part in PurePosixPath(unquote(parsed.path)).parts:
                        if part == '..':
                            if not parts: raise ReleaseError('Page escapes bundle')
                            parts.pop()
                        else: parts.append(part)
                    if parsed.path.endswith('/'):
                        parts.append('index.html')
                    if '/'.join(parts) not in expected:
                        raise ReleaseError('Page local target missing')
    return manifest
