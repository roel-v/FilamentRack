"""Build locally; publishing and deployment require an explicit --execute command."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import zipfile

from .integrity import ReleaseError, digest, verify_bundle, write_json, canonical
from .runtime import configure_environment, workspace_lock, make_lock, ROOT


def preview(bundle, work, port=51465, extract_only=False):
    verify_bundle(bundle)
    root = configure_environment(work) / "previews" / digest(bundle)[:16]
    root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(bundle) as source:
        for name in source.namelist():
            if name.startswith(("offline/", "assets/")):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read(name))
    if extract_only:
        print(root / "offline/index.html")
        return root
    handler = partial(SimpleHTTPRequestHandler, directory=str(root))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/offline/index.html", flush=True)
        server.serve_forever()


def publication_plan(bundle, repository):
    manifest = verify_bundle(bundle)
    if repository != manifest['repository']:
        raise ReleaseError('Publication destination differs from the sealed bundle')
    assets = [entry for entry in manifest['files'] if entry['path'].startswith('assets/')]
    bundle_asset={'path':Path(bundle).name,'bytes':Path(bundle).stat().st_size,'sha256':digest(bundle)}
    if len(assets) + 3 > 1000 or any(entry['bytes'] >= 2 * 1024**3 for entry in [*assets,bundle_asset]):
        raise ReleaseError('Release asset limits exceeded')
    return {'repository':repository,'version':manifest['version'],'bundle_sha256':digest(bundle),
            'source':manifest['source'],'assets':assets,'bundle_asset':bundle_asset,'publication':'local-plan-no-network'}


def rehearse_publication(bundle, repository, store, promote=False, fail_at=None):
    """Local filesystem simulation of upload -> release -> Pages, using sealed bytes only."""
    plan = publication_plan(bundle, repository)
    store = configure_environment(store)
    with workspace_lock(store), zipfile.ZipFile(bundle) as source:
        release = store / 'releases' / plan['version']
        state_path = release / 'state.json'
        previous = json.loads(state_path.read_text()) if state_path.exists() else {}
        for key in ('repository','version','bundle_sha256'):
            if previous and previous.get(key) != plan[key]:
                raise ReleaseError('Existing simulated release conflicts: ' + key)
        release.mkdir(parents=True, exist_ok=True)
        state = {**plan, 'simulation':True, 'phase':previous.get('phase','draft')}
        ranks = {'draft':0,'uploaded':1,'released':2,'deployed':3}
        def checkpoint(phase):
            if ranks[phase] >= ranks[state['phase']]: state['phase']=phase
            write_json(state_path,state)
        def copy_member(name, target):
            contents=source.read(name)
            checksum=__import__('hashlib').sha256(contents).hexdigest()
            if target.exists():
                if digest(target) != checksum:
                    raise ReleaseError('Existing simulated asset differs: ' + target.name)
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            pending=target.with_suffix(target.suffix+'.pending')
            pending.write_bytes(contents)
            if digest(pending) != checksum:raise ReleaseError('Simulated upload verification failed')
            pending.replace(target)
        for entry in plan['assets']:
            copy_member(entry['path'],release/'assets'/Path(entry['path']).name)
        for name in ('release_manifest.json','SHA256SUMS'):
            copy_member(name,release/'assets'/name)
        sealed=release/'assets'/plan['bundle_asset']['path']
        if sealed.exists() and digest(sealed)!=plan['bundle_sha256']:
            raise ReleaseError('Existing simulated sealed bundle differs')
        if not sealed.exists():
            pending=sealed.with_suffix('.zip.pending')
            __import__('shutil').copyfile(bundle,pending)
            if digest(pending)!=plan['bundle_sha256']:raise ReleaseError('Sealed bundle copy differs')
            pending.replace(sealed)
        checkpoint('uploaded')
        if fail_at=='uploaded':raise ReleaseError('Injected local failure after uploads; Pages unchanged')
        checkpoint('released')
        if fail_at=='pages':raise ReleaseError('Injected local Pages failure; release retained, landing page unchanged')
        for name in source.namelist():
            if name.startswith('pages/versions/'):
                copy_member(name,store/name)
        if promote:
            # Root promotion is the last atomic operation, after all version assets exist.
            target=store/'pages/index.html'
            pending=target.with_suffix('.html.pending');pending.parent.mkdir(parents=True,exist_ok=True)
            pending.write_bytes(source.read('pages/index.html'));pending.replace(target)
        checkpoint('deployed')
        return state


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "build"):
        command = commands.add_parser(name)
        command.add_argument("--version", required=True)
        command.add_argument("--repository", required=True, help="Destination identity only; no network request")
        command.add_argument("--source-ref", default="HEAD", help="Committed Git ref, captured, or working rehearsal")
        command.add_argument("--preset", default="recommended", help='A preset from release/definition.json')
        command.add_argument("--bindings", type=Path, required=True, help="Machine-local paths to locked tools/libraries")
        command.add_argument("--work-root", type=Path, required=True, help="Explicit fast disk; D: on Windows")
        command.add_argument("--output-directory", type=Path)
        command.add_argument("--workers", type=int, choices=(1, 2, 4, 8), default=4)
        command.add_argument("--replace-local", action="store_true", help="Replace a different local review bundle")
    command = commands.add_parser("verify")
    command.add_argument("--bundle", required=True, type=Path)
    command = commands.add_parser('lock', help='Explicitly pin installations and profile/helper inputs')
    command.add_argument('--bindings', required=True, type=Path)
    command.add_argument('--work-root', required=True, type=Path)
    command.add_argument('--replace-lock', action='store_true')
    command = commands.add_parser("preview")
    command.add_argument("--bundle", required=True, type=Path)
    command.add_argument("--work-root", required=True, type=Path)
    command.add_argument("--port", type=int, default=51465)
    command.add_argument("--extract-only", action="store_true")
    command = commands.add_parser('set-pages-link', help='Set only the local README guide link before committing')
    command.add_argument('--repository', required=True)
    command = commands.add_parser('publish', help='Local plan by default; --execute performs GitHub publication')
    command.add_argument('--bundle', type=Path, required=True)
    command.add_argument('--repository', required=True)
    command.add_argument('--sha256', help='Exact reviewed bundle checksum; required for execution')
    command.add_argument('--work-root', type=Path)
    command.add_argument('--execute', action='store_true')
    command.add_argument('--deploy-pages', action='store_true')
    command.add_argument('--promote', action='store_true')
    command.add_argument('--retry-pages', action='store_true')
    command = commands.add_parser('prepare-pages', help='Prepare site from published sealed bundles')
    command.add_argument('--repository', required=True)
    command.add_argument('--version', required=True)
    command.add_argument('--sha256', required=True)
    command.add_argument('--site-url', required=True)
    command.add_argument('--work-root', type=Path, required=True)
    command.add_argument('--promote', action='store_true')
    command.add_argument('--execute', action='store_true')
    command = commands.add_parser('check-pages', help='Verify deployed Pages bytes after deployment')
    command.add_argument('--work-root', type=Path, required=True)
    command.add_argument('--wait-seconds', type=int, default=600)
    command.add_argument('--execute', action='store_true')
    for name in ('publish-plan','rehearse-publish'):
        command=commands.add_parser(name,help='Local-only publication checks; never connects to GitHub')
        command.add_argument('--bundle',type=Path,required=True)
        command.add_argument('--repository',required=True)
        if name=='rehearse-publish':
            command.add_argument('--store',required=True,type=Path)
            command.add_argument('--promote',action='store_true')
            command.add_argument('--fail-at',choices=('uploaded','pages'))
    args = parser.parse_args(argv)
    try:
        if args.command == "publish":
            if not args.execute:
                print(json.dumps(publication_plan(args.bundle, args.repository), indent=2))
                return
            if not args.sha256 or not args.work_root:
                raise ReleaseError('publish --execute requires --sha256 and --work-root')
            if (args.promote or args.retry_pages) and not args.deploy_pages:
                raise ReleaseError('--promote and --retry-pages require --deploy-pages')
            from .github import publish
            with workspace_lock(configure_environment(args.work_root)):
                result = publish(args.bundle, args.repository, args.sha256, args.work_root,
                    deploy_pages=args.deploy_pages, promote=args.promote, retry_pages=args.retry_pages)
            print(json.dumps(result, indent=2))
        elif args.command == 'set-pages-link':
            from .github import set_readme_link
            print(set_readme_link(ROOT, args.repository))
        elif args.command in ('prepare-pages', 'check-pages'):
            if not args.execute:
                raise ReleaseError('This command contacts GitHub/Pages; pass --execute when authorized')
            from .pages import prepare_pages, check_pages
            with workspace_lock(configure_environment(args.work_root)):
                if args.command == 'prepare-pages':
                    result = str(prepare_pages(args.repository, args.version, args.sha256, args.site_url,
                                              args.work_root, promote=args.promote))
                else:
                    result = check_pages(args.work_root, wait_seconds=args.wait_seconds)
            print(json.dumps(result, indent=2))
        elif args.command == "verify":
            manifest = verify_bundle(args.bundle)
            print(json.dumps({"verified": True, "sha256": digest(args.bundle), "version": manifest["version"],
                              "counts": manifest["counts"]}, indent=2))
        elif args.command == 'publish-plan':
            print(json.dumps(publication_plan(args.bundle,args.repository),indent=2))
        elif args.command == 'rehearse-publish':
            result=rehearse_publication(args.bundle,args.repository,args.store,args.promote,args.fail_at)
            print(json.dumps({'simulation':True,'phase':result['phase'],'version':result['version']},indent=2))
        elif args.command == 'lock':
            with workspace_lock(configure_environment(args.work_root)):
                print(make_lock(ROOT,args.bindings,args.replace_lock))
        elif args.command == "preview":
            preview(args.bundle, args.work_root, args.port, args.extract_only)
        else:
            from .engine import build, prepare
            if args.command == "build":
                if args.output_directory is None:
                    raise ReleaseError("build requires an explicit --output-directory")
                build(args)
            else:
                with workspace_lock(configure_environment(args.work_root)):
                    state = prepare(args)
                print(json.dumps({"source": state.manifest["source"], "counts": state.manifest["counts"],
                                  "snapshot": str(state.root), "publication": "disabled-local-only"}, indent=2))
    except (ReleaseError, FileNotFoundError, KeyError, AssertionError) as error:
        parser.exit(2, f"Release error: {error}\n")
