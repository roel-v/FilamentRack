"""GitHub transport and release publication, separate from local build commands."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from .integrity import ReleaseError, digest, verify_bundle, write_json, validate_destination

BUNDLE_NAME = 'filament_rack_release.zip'
WORKFLOW = 'pages.yml'
MARKER = 'filament-rack-bundle-sha256: '


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != 'https':
            raise ReleaseError('GitHub redirected a download outside HTTPS')
        redirected = super().redirect_request(request, fp, code, message, headers, newurl)
        if redirected:
            redirected.remove_header('Authorization')
        return redirected


class GitHub:
    def __init__(self, repository, token=None):
        validate_destination('v0.0.0', repository)
        self.repository = repository
        self.token = token or os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
        if not self.token:
            raise ReleaseError('Set GH_TOKEN or GITHUB_TOKEN for the requested GitHub operation')
        self.opener = urllib.request.build_opener(PublicRedirect())

    def request(self, url, method='GET', data=None, accept='application/vnd.github+json', authenticated=True):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != 'https' or parsed.username or parsed.password:
            raise ReleaseError('Only HTTPS URLs without embedded credentials are supported')
        if authenticated and parsed.hostname not in ('api.github.com', 'uploads.github.com'):
            raise ReleaseError('Credentials may only be sent to the GitHub API')
        headers = {'Accept': accept, 'User-Agent': 'filament-rack-release',
                   'X-GitHub-Api-Version': '2022-11-28'}
        if authenticated:
            headers['Authorization'] = 'Bearer ' + self.token
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            headers['Content-Type'] = 'application/json'
        elif data is not None:
            headers['Content-Type'] = 'application/octet-stream'
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        return self.opener.open(request, timeout=2400 if parsed.hostname == "uploads.github.com" else 120)

    def json(self, method, path, data=None, missing=False):
        try:
            with self.request('https://api.github.com/repos/' + self.repository + path, method, data) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            if missing and error.code == 404:
                return None
            raise ReleaseError(f'GitHub {method} {path}: HTTP {error.code}') from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise ReleaseError(f'GitHub {method} {path} failed; rerun to resume verified assets') from error

    def listing(self, path):
        result = []
        for page in range(1, 1001):
            rows = self.json('GET', path + ('&' if '?' in path else '?') + f'per_page=100&page={page}')
            result.extend(rows)
            if len(rows) < 100:
                return result
        raise ReleaseError('GitHub listing exceeded the supported page limit')

    def upload(self, release_id, name, path):
        url = f'https://uploads.github.com/repos/{self.repository}/releases/{release_id}/assets?name=' + urllib.parse.quote(name, safe='')
        try:
            with self.request(url, 'POST', Path(path).read_bytes()) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError) as error:
            raise ReleaseError('Asset upload failed: ' + name + '; rerun to inspect and resume') from error

    def download(self, url, target, authenticated=False, missing=False):
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        pending = target.with_suffix(target.suffix + '.pending')
        try:
            with self.request(url, accept='application/octet-stream', authenticated=authenticated) as response:
                with pending.open('wb') as stream:
                    while chunk := response.read(1024 * 1024):
                        stream.write(chunk)
            pending.replace(target)
            return True
        except urllib.error.HTTPError as error:
            if missing and error.code == 404:
                return False
            raise ReleaseError(f'Download failed: HTTP {error.code}') from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise ReleaseError('Download failed; rerun to resume') from error

    def download_asset(self, asset_id, target):
        return self.download(f'https://api.github.com/repos/{self.repository}/releases/assets/{asset_id}', target, True)


def pages_url(repository):
    validate_destination('v0.0.0', repository)
    owner, name = repository.split('/')
    return f'https://{owner.lower()}.github.io/' + ('' if name.lower() == owner.lower() + '.github.io' else name + '/')


def set_readme_link(root, repository):
    path = Path(root) / 'README.md'
    text = path.read_text(encoding='utf-8')
    pattern = r'(?s)(<!-- pages-link:start -->).*?(<!-- pages-link:end -->)'
    replacement = r'\1\n[Choose parts and download print files](' + pages_url(repository) + r').\n\2'
    updated, count = re.subn(pattern, replacement, text)
    if count != 1:
        raise ReleaseError('README needs exactly one pages-link block')
    path.write_text(updated, encoding='utf-8', newline='\n')
    return path


def bundle_assets(bundle, work):
    """Extract only verified assets, plus the two seals and the original bundle."""
    manifest = verify_bundle(bundle)
    folder = Path(work) / 'assets'
    folder.mkdir(parents=True, exist_ok=True)
    result = {}
    with zipfile.ZipFile(bundle) as source:
        names = [f['path'] for f in manifest['files'] if f['path'].startswith('assets/')]
        for member in [*names, 'release_manifest.json', 'SHA256SUMS']:
            name = Path(member).name
            if name in result or name == BUNDLE_NAME:
                raise ReleaseError('Duplicate publication asset basename')
            path = folder / name
            path.write_bytes(source.read(member))
            result[name] = path
    result[BUNDLE_NAME] = Path(bundle)
    if len(result) > 1000 or any(p.stat().st_size >= 2 * 1024**3 for p in result.values()):
        raise ReleaseError('GitHub release asset limits exceeded')
    return manifest, result


def committed(manifest):
    commit = manifest['source'].get('commit', '')
    if manifest['source'].get('mode') != 'committed' or not re.fullmatch('[0-9a-f]{40}', commit):
        raise ReleaseError('Publication requires a bundle built from a committed source, not a working rehearsal')
    return commit


def tag_commit(api, version):
    value = api.json('GET', '/git/ref/tags/' + version, missing=True)
    if value is None:
        return None
    obj = value['object']
    for _ in range(8):
        if obj['type'] == 'commit':
            return obj['sha']
        if obj['type'] != 'tag':
            break
        obj = api.json('GET', '/git/tags/' + obj['sha'])['object']
    raise ReleaseError('Tag does not resolve to a commit')


def verify_source(api, bundle, manifest):
    commit = committed(manifest)
    details = api.json('GET', '/git/commits/' + commit)
    tree = api.json('GET', '/git/trees/' + details['tree']['sha'] + '?recursive=1')
    if details['sha'] != commit or tree.get('truncated'):
        raise ReleaseError('Cannot verify the complete remote source tree')
    entries = {row['path']: row for row in tree['tree']}
    with zipfile.ZipFile(bundle) as outer:
        with zipfile.ZipFile(io.BytesIO(outer.read('assets/filament_rack_source.zip'))) as source:
            for name in manifest['source']['files']:
                data = source.read(name)
                sha = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
                row = entries.get(name, {})
                if row.get('sha') != sha or row.get('type') != 'blob' or row.get('mode') not in ('100644', '100755'):
                    raise ReleaseError('Remote source differs from the captured project root: ' + name)
            if pages_url(manifest['repository']).encode() not in source.read('README.md'):
                raise ReleaseError('Set the README Pages link before committing and building the release')
            if '.github/workflows/' + WORKFLOW not in source.namelist():
                raise ReleaseError('The captured source has no Pages workflow')
    return commit


def release_digest(release):
    matches = re.findall(r'^' + re.escape(MARKER) + r'([0-9a-f]{64})$', release.get('body') or '', re.M)
    if len(matches) != 1:
        raise ReleaseError('Release has no unique Filament Rack bundle checksum')
    return matches[0]


def verify_remote_assets(api, release, assets, work, require_all=True, download_bytes=True):
    rows = api.listing(f'/releases/{release["id"]}/assets')
    existing = {row['name']: row for row in rows}
    if len(existing) != len(rows) or set(existing) - set(assets):
        raise ReleaseError('Existing release has duplicate or unexpected assets')
    if require_all and set(existing) != set(assets):
        raise ReleaseError('Published release asset inventory is incomplete')
    for name, row in existing.items():
        checksum = digest(assets[name])
        if (row.get('state') != 'uploaded' or row['size'] != assets[name].stat().st_size or
                row.get('digest') not in (None, 'sha256:' + checksum)):
            raise ReleaseError('Existing remote asset differs: ' + name)
        if download_bytes:
            target = Path(work) / 'remote' / name
            api.download_asset(row['id'], target)
            if digest(target) != checksum:
                raise ReleaseError('Remote asset bytes differ: ' + name)
    return existing


def verify_public_assets(api, repository, version, assets, work):
    for name, path in sorted(assets.items()):
        target = Path(work) / 'public' / name
        url = f'https://github.com/{repository}/releases/download/{version}/' + urllib.parse.quote(name, safe='')
        api.download(url, target)
        if digest(target) != digest(path):
            raise ReleaseError('Public release download differs: ' + name)


def publish(bundle, repository, checksum, work, *, api=None, deploy_pages=False, promote=False, retry_pages=False):
    """Caller must obtain explicit execution authorization before constructing a real transport."""
    if not re.fullmatch('[0-9a-f]{64}', checksum) or digest(bundle) != checksum:
        raise ReleaseError('Bundle differs from the explicitly approved SHA-256')
    manifest, assets = bundle_assets(bundle, work)
    if manifest['repository'] != repository:
        raise ReleaseError('Publication destination differs from the sealed bundle')
    commit = committed(manifest)
    api = api or GitHub(repository)
    repo = api.json('GET', '')
    if repo['full_name'].lower() != repository.lower() or repo['private']:
        raise ReleaseError('Publication requires the matching existing public repository')
    verify_source(api, bundle, manifest)
    version = manifest['version']
    tagged = tag_commit(api, version)
    if tagged is not None and tagged != commit:
        raise ReleaseError('Existing tag points to another commit; it will not be moved')
    release = api.json('GET', '/releases/tags/' + version, missing=True)
    if release:
        if tagged is None or release['tag_name'] != version or release_digest(release) != checksum:
            raise ReleaseError('Existing release conflicts with the selected bundle/tag')
        verify_remote_assets(api, release, assets, work, require_all=not release['draft'])
    receipt = Path(work) / 'publication.json'
    old = json.loads(receipt.read_text()) if receipt.exists() else {}
    if old and any(old.get(k) != v for k, v in {'repository': repository, 'version': version, 'bundle_sha256': checksum}.items()):
        raise ReleaseError('Publication receipt belongs to another bundle or destination')
    state = {**old, 'repository': repository, 'version': version, 'source_commit': commit, 'bundle_sha256': checksum}
    def checkpoint(phase):
        state['phase'] = phase
        write_json(receipt, state)
    checkpoint('verified')
    if tagged is None:
        api.json('POST', '/git/refs', {'ref': 'refs/tags/' + version, 'sha': commit})
    checkpoint('tagged')
    if release is None:
        release = api.json('POST', '/releases', {'tag_name': version, 'target_commitish': commit,
            'name': version, 'body': f'Filament Rack {version}\n\nDesign and STLs adapted by Roel Vanhout from [Perfect Filament Storage by GraysonTidbury](https://makerworld.com/en/models/2503010-perfect-filament-storage#profileId-2751698) under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Python tools and website code under MIT.\n\n{MARKER}{checksum}\nsource-commit: {commit}',
            'draft': True, 'prerelease': '-' in version, 'make_latest': 'false'})
    state['release_url'] = release['html_url']
    if release['draft']:
        existing = verify_remote_assets(api, release, assets, work, require_all=False)
        for name, path in sorted(assets.items()):
            if name not in existing:
                api.upload(release['id'], name, path)
        verify_remote_assets(api, release, assets, work)
        if tag_commit(api, version) != commit:
            raise ReleaseError('Tag changed during upload')
        checkpoint('uploaded')
        release = api.json('PATCH', f'/releases/{release["id"]}', {'draft': False, 'make_latest': 'false'})
    checkpoint('released')
    # Verify anonymous public access before any Pages workflow can advance.
    verify_public_assets(api, repository, version, assets, work)
    checkpoint('public-downloads-verified')
    if deploy_pages:
        if tag_commit(api, version) != commit:
            raise ReleaseError('Tag changed before Pages dispatch')
        if not state.get('pages_dispatched') or retry_pages:
            api.json('POST', f'/actions/workflows/{WORKFLOW}/dispatches', {'ref': version,
                'inputs': {'tag': version, 'bundle_sha256': checksum, 'promote': str(promote).lower()}})
            state['pages_dispatched'] = True
            state['pages_promote'] = promote
        elif state.get('pages_promote') != promote:
            raise ReleaseError('Promotion differs from the previous dispatch; use --retry-pages explicitly')
        state['workflow_url'] = f'https://github.com/{repository}/actions/workflows/{WORKFLOW}'
        checkpoint('pages-dispatched')
    return state
