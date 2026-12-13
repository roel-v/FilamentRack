"""Prepare and check a Pages deployment from already published, sealed releases."""
from __future__ import annotations

import json
from pathlib import Path
import re
import time
import urllib.parse
import zipfile

from .github import (BUNDLE_NAME, GitHub, bundle_assets, committed, release_digest, tag_commit,
                     verify_remote_assets, verify_public_assets)
from .integrity import ReleaseError, digest, verify_bundle, write_json, validate_destination


def site_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or
            parsed.query or parsed.fragment or '..' in parsed.path.split('/')):
        raise ReleaseError('Pages URL must be an HTTPS site root without credentials, query or fragment')
    return value.rstrip('/') + '/'


def prepare_pages(repository, version, checksum, base_url, work, *, promote=False, api=None):
    validate_destination(version, repository)
    if not re.fullmatch('[0-9a-f]{64}', checksum):
        raise ReleaseError('Expected a lowercase SHA-256 bundle checksum')
    base_url = site_url(base_url)
    api = api or GitHub(repository)
    work = Path(work)
    output = work / 'site'
    if output.exists():
        raise ReleaseError('Pages output exists; use a fresh work root for each deployment attempt')
    # Every prior version comes from its sealed release, never from newly rendered sources.
    releases = api.listing('/releases')
    versions = {}
    bundles = {}
    for release in releases:
        if release['draft']:
            continue
        if 'filament-rack-bundle-sha256:' not in (release.get('body') or ''):
            continue
        tag = release['tag_name']
        validate_destination(tag, repository)
        expected = release_digest(release)
        if tag in versions:
            raise ReleaseError('Duplicate release version')
        path = work / 'bundles' / tag / BUNDLE_NAME
        url = f'https://github.com/{repository}/releases/download/{tag}/{BUNDLE_NAME}'
        api.download(url, path)
        if digest(path) != expected:
            raise ReleaseError('Published bundle checksum differs: ' + tag)
        manifest = verify_bundle(path)
        if manifest['repository'] != repository or manifest['version'] != tag:
            raise ReleaseError('Published bundle destination/version differs: ' + tag)
        if tag_commit(api, tag) != committed(manifest):
            raise ReleaseError('Published source tag changed: ' + tag)
        versions[tag] = {'bundle_sha256': expected}
        bundles[tag] = path
    if version not in versions or versions[version]['bundle_sha256'] != checksum:
        raise ReleaseError('Selected published release is absent or differs from the approved checksum')
    # Manual Actions dispatch must enforce the same public-download gate as the publisher.
    selected_release = next(r for r in releases if r['tag_name'] == version and not r['draft'])
    _, assets = bundle_assets(bundles[version], work / 'selected-release')
    verify_remote_assets(api, selected_release, assets, work, download_bytes=False)
    verify_public_assets(api, repository, version, assets, work)
    previous_path = work / 'previous-releases.json'
    previous = None
    if api.download(base_url + 'releases.json', previous_path, missing=True):
        previous = json.loads(previous_path.read_text())
        if previous.get('schema') != 'filament-rack-pages-v1' or previous.get('repository') != repository:
            raise ReleaseError('Existing Pages index belongs to another project or schema')
        for tag, info in previous['versions'].items():
            if versions.get(tag) != info:
                raise ReleaseError('A previously deployed version is missing or changed: ' + tag)
    if not promote and previous is None:
        raise ReleaseError('First Pages deployment requires explicit promotion')
    current = version if promote else previous['current']
    if current not in versions:
        raise ReleaseError('Existing landing version is not available')
    output.mkdir(parents=True)
    for tag, path in sorted(bundles.items()):
        with zipfile.ZipFile(path) as bundle:
            prefix = 'pages/versions/' + tag + '/'
            for name in bundle.namelist():
                if name.startswith(prefix):
                    target = output / name.removeprefix('pages/')
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(bundle.read(name))
            if tag == current:
                (output / 'index.html').write_bytes(bundle.read('pages/index.html'))
    write_json(output / 'releases.json', {'schema': 'filament-rack-pages-v1', 'repository': repository,
               'current': current, 'versions': dict(sorted(versions.items()))})
    # Used after deployment to wait for the exact new site, including the selected landing page.
    expected = {name: digest(output / name) for name in ('index.html', 'releases.json',
                f'versions/{version}/index.html')}
    write_json(work / 'pages_expected.json', {'site_url': base_url, 'files': expected,
               'repository': repository, 'version': version, 'bundle_sha256': checksum})
    return output


def check_pages(work, *, api=None, wait_seconds=600, interval=5):
    work = Path(work)
    expected = json.loads((work / 'pages_expected.json').read_text())
    api = api or GitHub(expected['repository'])
    base_url = site_url(expected['site_url'])
    deadline = time.monotonic() + wait_seconds
    while True:
        mismatches = []
        for name, checksum in expected['files'].items():
            target = work / 'deployed' / name
            # Separate URLs bypass intermediaries that cached the previous release.
            url = base_url + name + '?release=' + expected['bundle_sha256']
            try:
                if not api.download(url, target, missing=True) or digest(target) != checksum:
                    mismatches.append(name)
            except ReleaseError:
                mismatches.append(name)
        if not mismatches:
            receipt = {**expected, 'phase': 'pages-verified'}
            write_json(work / 'pages_deployment.json', receipt)
            return receipt
        if time.monotonic() >= deadline:
            raise ReleaseError('Deployed Pages bytes do not match: ' + ', '.join(mismatches))
        time.sleep(min(interval, max(0, deadline - time.monotonic())))
