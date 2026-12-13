"""Publisher and Pages integration against an in-memory GitHub service; no network or credentials."""
from pathlib import Path
import copy
import hashlib
import io
import json
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.parse
import urllib.request
import urllib.error
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'build'))
from rack_release.github import (GitHub, PublicRedirect, MARKER, BUNDLE_NAME, publish, pages_url,
                                 set_readme_link, tag_commit)
from rack_release.integrity import ReleaseError, archive, canonical, digest
from rack_release.pages import prepare_pages, check_pages
from rack_release.cli import main
from test_release import fixture

COMMIT = 'a' * 40
SOURCE = {'README.md': b'[Guide](https://example.github.io/rack/)\n',
          '.github/workflows/pages.yml': b'name: Pages\n', 'models/rack.scad': b'cube(1);'}


def publication_fixture(root, version='v1.0.0', mode='committed'):
    root.mkdir(parents=True, exist_ok=True)
    def change(manifest, files):
        manifest['version'] = version
        manifest['source'] = {'mode': mode, 'commit': COMMIT,
                             'files': {k: hashlib.sha256(v).hexdigest() for k, v in SOURCE.items()}}
        source = root / 'captured.zip'
        archive(source, {**SOURCE, '_capture.json': b'{}'})
        files['assets/filament_rack_source.zip'] = source.read_bytes()
        for name in list(files):
            if name.startswith('pages/'):
                data = files.pop(name).replace(b'v1.0.0', version.encode())
                files[name.replace('v1.0.0', version)] = data
    return fixture(root, change)


class FakeGitHub:
    def __init__(self):
        self.tags = {}
        self.releases = {}
        self.bytes = {}
        self.mutations = []
        self.dispatches = []
        self.public = {}
        self.bad_source = False
        self.fail_upload = False
        self.bad_public = False
        self.annotation = None

    def json(self, method, path, data=None, missing=False):
        if method == 'GET':
            if path == '': return {'full_name': 'example/rack', 'private': False}
            if path == '/git/commits/' + COMMIT: return {'sha': COMMIT, 'tree': {'sha': 'tree'}}
            if path == '/git/trees/tree?recursive=1':
                return {'truncated': False, 'tree': [{'path': k, 'type': 'blob', 'mode': '100644',
                    'sha': hashlib.sha1(b'blob ' + str(len(v)).encode() + b'\0' + v).hexdigest()
                           if not self.bad_source else 'wrong'} for k, v in SOURCE.items()]}
            if path.startswith('/git/ref/tags/'):
                sha = self.tags.get(path.removeprefix('/git/ref/tags/'))
                return {'object': {'sha': sha, 'type': 'tag' if self.annotation else 'commit'}} if sha else None
            if path.startswith('/git/tags/'):
                return {'object': {'sha': self.annotation, 'type': 'commit'}}
            if path.startswith('/releases/tags/'):
                return copy.deepcopy(self.releases.get(path.removeprefix('/releases/tags/')))
        self.mutations.append((method, path, data))
        if method == 'POST' and path == '/git/refs':
            self.tags[data['ref'].removeprefix('refs/tags/')] = data['sha']; return {}
        if method == 'POST' and path == '/releases':
            tag = data['tag_name']
            release = {**data, 'id': len(self.releases) + 1, 'html_url': 'https://github.com/example/rack/releases/tag/' + tag,
                       'assets': []}
            self.releases[tag] = release
            return copy.deepcopy(release)
        if method == 'PATCH' and path.startswith('/releases/'):
            release = next(r for r in self.releases.values() if r['id'] == int(path.split('/')[-1]))
            release.update(data); return copy.deepcopy(release)
        if method == 'POST' and path == '/actions/workflows/pages.yml/dispatches':
            self.dispatches.append(data); return None
        raise AssertionError((method, path))

    def listing(self, path):
        if path == '/releases': return copy.deepcopy(list(self.releases.values()))
        ident = int(path.split('/')[2])
        return copy.deepcopy(next(r['assets'] for r in self.releases.values() if r['id'] == ident))

    def upload(self, release_id, name, path):
        value = Path(path).read_bytes()
        ident = len(self.bytes) + 1
        self.bytes[ident] = value
        asset = {'id': ident, 'name': name, 'size': len(value), 'state': 'uploaded',
                 'digest': 'sha256:' + hashlib.sha256(value).hexdigest()}
        next(r for r in self.releases.values() if r['id'] == release_id)['assets'].append(asset)
        self.mutations.append(('UPLOAD', name, None))
        if self.fail_upload:
            self.fail_upload = False
            raise ReleaseError('Injected upload interruption')
        return asset

    def download_asset(self, ident, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.bytes[ident]); return True

    def download(self, url, path, authenticated=False, missing=False):
        parsed = urllib.parse.urlsplit(url)
        if parsed.hostname == 'github.com':
            parts = parsed.path.split('/')
            tag, name = parts[-2], parts[-1]
            release = self.releases[tag]
            if release['draft']: raise ReleaseError('Draft is not public')
            asset = next(a for a in release['assets'] if a['name'] == name)
            value = b'corrupt' if self.bad_public else self.bytes[asset['id']]
        else:
            value = self.public.get(parsed.path)
            if value is None:
                if missing: return False
                raise ReleaseError('Missing public file')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value); return True


class Publishing(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='rack-publisher-')
        self.root = Path(self.temp.name)
        self.bundle = publication_fixture(self.root / 'input')
        self.api = FakeGitHub()
        self.work = self.root / 'publish'

    def tearDown(self): self.temp.cleanup()

    def publish(self, **kwargs):
        return publish(self.bundle, 'example/rack', digest(self.bundle), self.work, api=self.api, **kwargs)

    def test_cli_default_is_local_plan_without_transport(self):
        with patch('rack_release.github.GitHub') as transport, patch('builtins.print'):
            main(['publish', '--bundle', str(self.bundle), '--repository', 'example/rack'])
        transport.assert_not_called()

    def test_cli_execute_requires_reviewed_checksum(self):
        with patch('rack_release.github.GitHub') as transport, self.assertRaises(SystemExit):
            main(['publish', '--execute', '--bundle', str(self.bundle), '--repository', 'example/rack'])
        transport.assert_not_called()

    def test_uncommitted_and_wrong_digest_fail_before_transport(self):
        bundle = publication_fixture(self.root / 'working', mode='working-rehearsal')
        with patch('rack_release.github.GitHub') as transport:
            with self.assertRaisesRegex(ReleaseError, 'committed'):
                publish(bundle, 'example/rack', digest(bundle), self.work)
            with self.assertRaisesRegex(ReleaseError, 'SHA-256'):
                publish(self.bundle, 'example/rack', '0' * 64, self.work)
        transport.assert_not_called()

    def test_remote_source_mismatch_precedes_mutation(self):
        self.api.bad_source = True
        with self.assertRaisesRegex(ReleaseError, 'Remote source'):
            self.publish()
        self.assertEqual(self.api.mutations, [])

    def test_moved_tag_precedes_mutation(self):
        self.api.tags['v1.0.0'] = 'b' * 40
        with self.assertRaisesRegex(ReleaseError, 'another commit'):
            self.publish()
        self.assertEqual(self.api.mutations, [])

    def test_annotated_tag_resolves(self):
        self.api.tags['v1.0.0'] = 'annotation'
        self.api.annotation = COMMIT
        self.assertEqual(tag_commit(self.api, 'v1.0.0'), COMMIT)

    def test_interrupted_upload_resumes_without_duplicate_or_delete(self):
        self.api.fail_upload = True
        with self.assertRaisesRegex(ReleaseError, 'interruption'): self.publish()
        self.assertTrue(self.api.releases['v1.0.0']['draft'])
        state = self.publish(deploy_pages=True, promote=True)
        self.assertEqual(state['phase'], 'pages-dispatched')
        names = [a['name'] for a in self.api.releases['v1.0.0']['assets']]
        self.assertEqual(len(names), len(set(names)))
        self.assertFalse(self.api.releases['v1.0.0']['draft'])
        self.assertEqual(self.api.dispatches[0]['ref'], 'v1.0.0')
        before = len(self.api.mutations)
        self.publish(deploy_pages=True, promote=True)
        self.assertEqual(len(self.api.mutations), before)
        self.publish(deploy_pages=True, promote=True, retry_pages=True)
        self.assertEqual(len(self.api.dispatches), 2)

    def test_conflicting_existing_asset_never_gets_overwritten(self):
        self.publish()
        asset = self.api.releases['v1.0.0']['assets'][0]
        self.api.bytes[asset['id']] = b'damaged'
        before = len(self.api.mutations)
        with self.assertRaisesRegex(ReleaseError, 'bytes differ'): self.publish()
        self.assertEqual(len(self.api.mutations), before)

    def test_missing_published_asset_is_not_added(self):
        self.publish()
        self.api.releases['v1.0.0']['assets'].pop()
        before = len(self.api.mutations)
        with self.assertRaisesRegex(ReleaseError, 'incomplete'): self.publish()
        self.assertEqual(len(self.api.mutations), before)

    def test_bad_anonymous_download_blocks_pages(self):
        self.api.bad_public = True
        with self.assertRaisesRegex(ReleaseError, 'Public release'): self.publish(deploy_pages=True)
        self.assertFalse(self.api.releases['v1.0.0']['draft'])
        self.assertEqual(self.api.dispatches, [])

    def test_tag_changed_during_upload_keeps_draft(self):
        original = self.api.upload
        def moved(*args):
            result = original(*args)
            self.api.tags['v1.0.0'] = 'b' * 40
            return result
        self.api.upload = moved
        with self.assertRaisesRegex(ReleaseError, 'Tag changed during upload'):
            self.publish(deploy_pages=True)
        self.assertTrue(self.api.releases['v1.0.0']['draft'])
        self.assertEqual(self.api.dispatches, [])

    def test_conflicting_release_digest_precedes_mutation(self):
        self.publish()
        self.api.releases['v1.0.0']['body'] = MARKER + '0' * 64
        before = len(self.api.mutations)
        with self.assertRaisesRegex(ReleaseError, 'conflicts'): self.publish()
        self.assertEqual(len(self.api.mutations), before)

    def test_readme_link_is_local_and_handles_account_site(self):
        self.assertEqual(pages_url('Example/rack'), 'https://example.github.io/rack/')
        self.assertEqual(pages_url('Example/Example.github.io'), 'https://example.github.io/')
        path = self.root / 'README.md'
        path.write_text('# Title\n<!-- pages-link:start -->\nPending\n<!-- pages-link:end -->\nTail')
        set_readme_link(self.root, 'example/rack')
        self.assertIn('[Choose parts and download print files](https://example.github.io/rack/)', path.read_text())
        self.assertTrue(path.read_text().endswith('Tail'))

    def test_redirect_removes_authentication(self):
        request = urllib.request.Request('https://api.github.com/a', headers={'Authorization': 'Bearer secret'})
        redirected = PublicRedirect().redirect_request(request, None, 302, '', {}, 'https://storage.example/a')
        self.assertIsNone(redirected.get_header('Authorization'))
        with self.assertRaises(ReleaseError):
            PublicRedirect().redirect_request(request, None, 302, '', {}, 'http://storage.example/a')

    def test_transport_never_sends_token_to_public_host(self):
        api = GitHub('example/rack', token='secret')
        with patch.object(api.opener, 'open') as opened:
            with self.assertRaises(ReleaseError): api.request('https://example.com/')
        opened.assert_not_called()

    def test_http_json_upload_and_anonymous_streaming_contract(self):
        api = GitHub('example/rack', token='secret')
        requests = []
        def opened(request, timeout):
            requests.append(request)
            if request.full_url.startswith('https://uploads.github.com/'):
                return io.BytesIO(b'{"id": 9}')
            if request.full_url.startswith('https://api.github.com/'):
                return io.BytesIO(b'{"draft": true}')
            return io.BytesIO(b'public bytes')
        upload = self.root / 'part.stl'; upload.write_bytes(b'mesh bytes')
        with patch.object(api.opener, 'open', side_effect=opened):
            self.assertTrue(api.json('POST', '/releases', {'draft': True})['draft'])
            self.assertEqual(api.upload(4, 'part.stl', upload)['id'], 9)
            api.download('https://github.com/example/rack/releases/download/v1.0.0/part.stl', self.root / 'download')
        self.assertEqual(requests[0].get_method(), 'POST')
        self.assertEqual(json.loads(requests[0].data), {'draft': True})
        self.assertEqual(requests[0].get_header('Authorization'), 'Bearer secret')
        self.assertEqual(requests[1].data, b'mesh bytes')
        self.assertIsNone(requests[2].get_header('Authorization'))
        self.assertEqual((self.root / 'download').read_bytes(), b'public bytes')

    def test_http_missing_is_distinct_from_denied_and_does_not_mutate(self):
        api = GitHub('example/rack', token='secret')
        def failure(code): return urllib.error.HTTPError('https://api.github.com/', code, '', {}, None)
        with patch.object(api.opener, 'open', side_effect=failure(404)):
            self.assertIsNone(api.json('GET', '/releases/tags/v1.0.0', missing=True))
            self.assertFalse(api.download('https://example.github.io/rack/releases.json', self.root/'missing', missing=True))
        with patch.object(api.opener, 'open', side_effect=failure(403)):
            with self.assertRaisesRegex(ReleaseError, 'HTTP 403'):
                api.json('GET', '/releases/tags/v1.0.0', missing=True)

    def test_http_listing_visits_every_asset_page(self):
        api = GitHub('example/rack', token='secret')
        with patch.object(api, 'json', side_effect=[list(range(100)), [100]]) as request:
            self.assertEqual(len(api.listing('/releases/1/assets')), 101)
        self.assertEqual(request.call_count, 2)
        self.assertIn('page=2', request.call_args.args[1])

    def test_readme_and_workflow_are_source_archive_inputs(self):
        from rack_release.runtime import project_files
        selected = project_files(Path(__file__).resolve().parents[1])
        self.assertIn('README.md', selected)
        self.assertIn('.github/workflows/pages.yml', selected)
        self.assertIn('.gitattributes', selected)
        self.assertIn('build/rack_release/github.py', selected)
        self.assertIn('build/rack_release/pages.py', selected)

    def test_git_checkout_preserves_locked_helper_bytes_with_autocrlf(self):
        root = self.root / 'git-inputs'; root.mkdir()
        source_root = Path(__file__).resolve().parents[1]
        (root / '.gitattributes').write_bytes((source_root / '.gitattributes').read_bytes())
        (root / 'build/_support').mkdir(parents=True)
        original = b'{"locked": true}\r\n'
        (root / 'build/_support/baseline.py').write_bytes(original)
        (root / 'README.md').write_bytes(b'Source text\r\n')
        def git(*args):
            return subprocess.run(['git', '-c', 'core.autocrlf=true', '-C', str(root), *args],
                                  capture_output=True, check=True).stdout
        git('init', '--quiet')
        git('add', '--', '.gitattributes', 'build/_support/baseline.py', 'README.md')
        self.assertEqual(git('show', ':build/_support/baseline.py'), original)
        self.assertEqual(git('show', ':README.md'), b'Source text\n')
        checkout = self.root / 'checkout'
        git('checkout-index', '--all', '--prefix=' + checkout.as_posix() + '/')
        self.assertEqual((checkout / 'build/_support/baseline.py').read_bytes(), original)
        self.assertEqual((checkout / 'README.md').read_bytes(), b'Source text\n')

    def test_first_pages_deployment_requires_promotion(self):
        self.publish()
        with self.assertRaisesRegex(ReleaseError, 'First Pages'):
            prepare_pages('example/rack', 'v1.0.0', digest(self.bundle), 'https://example.github.io/rack/',
                          self.root / 'site-test', api=self.api)
        self.assertFalse((self.root / 'site-test/site').exists())

    def test_pages_preserves_versions_and_landing_until_promoted(self):
        self.publish()
        first = prepare_pages('example/rack', 'v1.0.0', digest(self.bundle), 'https://example.github.io/rack/',
                              self.root / 'first-site', api=self.api, promote=True)
        previous_index = (first / 'releases.json').read_bytes()
        self.api.public['/rack/releases.json'] = previous_index
        second_bundle = publication_fixture(self.root / 'second', version='v2.0.0')
        publish(second_bundle, 'example/rack', digest(second_bundle), self.root / 'publish-second', api=self.api)
        second = prepare_pages('example/rack', 'v2.0.0', digest(second_bundle), 'https://example.github.io/rack/',
                               self.root / 'second-site', api=self.api)
        index = json.loads((second / 'releases.json').read_text())
        self.assertEqual(index['current'], 'v1.0.0')
        self.assertEqual(set(index['versions']), {'v1.0.0', 'v2.0.0'})
        self.assertEqual((first / 'versions/v1.0.0/index.html').read_bytes(),
                         (second / 'versions/v1.0.0/index.html').read_bytes())
        self.assertEqual((first / 'index.html').read_bytes(), (second / 'index.html').read_bytes())
        third = prepare_pages('example/rack', 'v2.0.0', digest(second_bundle), 'https://example.github.io/rack/',
                              self.root / 'third-site', api=self.api, promote=True)
        self.assertIn(b'v2.0.0', (third / 'index.html').read_bytes())

    def test_pages_rejects_missing_old_version(self):
        self.publish()
        self.api.public['/rack/releases.json'] = canonical({'schema': 'filament-rack-pages-v1',
            'repository': 'example/rack', 'current': 'v0.5.0', 'versions': {'v0.5.0': {'bundle_sha256': '0' * 64}}})
        with self.assertRaisesRegex(ReleaseError, 'missing or changed'):
            prepare_pages('example/rack', 'v1.0.0', digest(self.bundle), 'https://example.github.io/rack/',
                          self.root / 'missing-site', api=self.api, promote=True)

    def test_manual_pages_dispatch_cannot_bypass_download_checks(self):
        self.publish()
        self.api.releases['v1.0.0']['assets'].pop(0)
        work = self.root / 'manual-missing'
        with self.assertRaisesRegex(ReleaseError, 'incomplete'):
            prepare_pages('example/rack', 'v1.0.0', digest(self.bundle), 'https://example.github.io/rack/',
                          work, api=self.api, promote=True)
        self.assertFalse((work / 'site').exists())

    def test_pages_rejects_changed_tag_and_bundle(self):
        self.publish()
        self.api.tags['v1.0.0'] = 'b' * 40
        with self.assertRaisesRegex(ReleaseError, 'tag changed'):
            prepare_pages('example/rack', 'v1.0.0', digest(self.bundle), 'https://example.github.io/rack/',
                          self.root / 'moved-site', api=self.api, promote=True)
        self.api.tags['v1.0.0'] = COMMIT
        asset = next(a for a in self.api.releases['v1.0.0']['assets'] if a['name'] == BUNDLE_NAME)
        self.api.bytes[asset['id']] = b'corrupt'
        with self.assertRaisesRegex(ReleaseError, 'checksum'):
            prepare_pages('example/rack', 'v1.0.0', digest(self.bundle), 'https://example.github.io/rack/',
                          self.root / 'bad-site', api=self.api, promote=True)

    def test_deployment_verifies_actual_site_bytes(self):
        self.publish()
        work = self.root / 'check-site'
        output = prepare_pages('example/rack', 'v1.0.0', digest(self.bundle), 'https://example.github.io/rack/',
                               work, api=self.api, promote=True)
        with self.assertRaisesRegex(ReleaseError, 'do not match'): check_pages(work, api=self.api, wait_seconds=0)
        for name in json.loads((work / 'pages_expected.json').read_text())['files']:
            self.api.public['/rack/' + name] = (output / name).read_bytes()
        self.assertEqual(check_pages(work, api=self.api, wait_seconds=0)['phase'], 'pages-verified')

    def test_workflow_is_manual_pinned_and_uses_checked_payload(self):
        import yaml
        path = Path(__file__).resolve().parents[1] / '.github/workflows/pages.yml'
        workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(set(workflow['on']), {'workflow_dispatch'})
        self.assertEqual(workflow['concurrency']['cancel-in-progress'], 'false')
        job = workflow['jobs']['deploy']
        self.assertEqual(job['environment']['name'], 'github-pages')
        self.assertEqual(job['permissions']['contents'], 'read')
        uses = [s['uses'] for s in job['steps'] if 'uses' in s]
        for action in uses: self.assertRegex(action, r'^actions/[a-z-]+@[0-9a-f]{40}$')
        commands = '\n'.join(s.get('run', '') for s in job['steps'])
        self.assertIn('prepare-pages --execute', commands)
        self.assertIn('check-pages --execute', commands)
        self.assertNotIn(' build ', commands)
        self.assertNotIn('${{ inputs.', commands)


if __name__ == '__main__': unittest.main()
