"""Behavioral release checks, independent of OpenSCAD, Bambu and GitHub credentials."""
from pathlib import Path
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'build'))
from rack_release.integrity import ReleaseError, archive, canonical, digest, safe_name, verify_bundle
from rack_release.runtime import cached_stage, configure_environment, workspace_lock
from rack_release.engine import reserved_placement, capture_inputs
from rack_release.site import check_links
from rack_release.cli import main, publication_plan, rehearse_publication


def fixture(root, change=None, extra=None):
    raw=b'unit mesh bytes'
    checksum=hashlib.sha256(raw).hexdigest()
    mesh={'sha256':checksum,'parameters':{'bay_count':1}}
    source=root/'source.zip'; archive(source,{'_capture.json':b'{}'})
    kit=root/'kit.zip'; archive(kit,{'part.stl':raw,'README.md':b'readme','parameters.json':canonical({'part':mesh})})
    files={'assets/part.stl':raw,'assets/kit.zip':kit.read_bytes(),'assets/filament_rack_source.zip':source.read_bytes(),
           'offline/index.html':b'<a href="../assets/kit.zip">Download</a>',
           'pages/index.html':b'<a href="versions/v1.0.0/">Version</a>',
           'pages/versions/v1.0.0/index.html':b'<a href="https://github.com/example/rack/releases/download/v1.0.0/kit.zip">Download</a>'}
    manifest={'schema':'filament-rack-release-v1','version':'v1.0.0','repository':'example/rack',
              'source':{'files':{}},'toolchain':{'dependencies':{}},'definition':{'allow_unavailable_estimates':True},
              'meshes':{'part':mesh},'images':{},'expected_image_ids':[],
              'counts':{'kits':1,'distributed_meshes':1,'meshes':1,'images':0,'estimates':1},
              'expected_estimate_ids':['part_minimal'],
              'estimates':{'part_minimal':{'model_id':'part','stl_sha256':checksum,'validated':True,
                                         'status':'sliced','grams':1,'seconds':2,'settings_digest':'settings'}},
              'kits':[{'id':'kit','members':['part']}]}
    if change:change(manifest,files)
    manifest['files']=[{'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
                       for name,data in sorted(files.items())]
    files['release_manifest.json']=canonical(manifest)
    sums={name:hashlib.sha256(data).hexdigest() for name,data in files.items()}
    files['SHA256SUMS']=''.join(value+'  '+name+'\n' for name,value in sorted(sums.items())).encode()
    if extra:files.update(extra)
    target=root/'bundle.zip';archive(target,files)
    return target


class Releases(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='rack-tests-')
        self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()

    def test_complete_bundle_and_repeated_archive(self):
        path=fixture(self.root)
        self.assertEqual(verify_bundle(path)['counts']['kits'],1)
        first=path.read_bytes()
        fixture(self.root)
        self.assertEqual(first,path.read_bytes())

    def test_missing_estimate_rejected_even_if_count_changed(self):
        def change(m,f):m['estimates']={};m['counts']['estimates']=0
        with self.assertRaisesRegex(ReleaseError,'coverage'):verify_bundle(fixture(self.root,change))

    def test_kit_and_individual_bytes_must_match(self):
        with self.assertRaisesRegex(ReleaseError,'Individual geometry'):
            verify_bundle(fixture(self.root,lambda m,f:f.update({'assets/part.stl':b'different'})))

    def test_current_version_links_required(self):
        def change(m,f):f['pages/versions/v1.0.0/index.html']=b'<a href="https://github.com/example/rack/releases/latest/download/kit.zip">wrong</a>'
        with self.assertRaisesRegex(ReleaseError,'version/target'):verify_bundle(fixture(self.root,change))

    def test_extra_unsealed_file_rejected(self):
        with self.assertRaisesRegex(ReleaseError,'member list'):verify_bundle(fixture(self.root,extra={'extra.txt':b'extra'}))

    def test_changed_manifest_checksum_rejected(self):
        path=fixture(self.root)
        with zipfile.ZipFile(path) as z:files={n:z.read(n) for n in z.namelist()}
        files['release_manifest.json']=files['release_manifest.json'].replace(b'"kits": 1',b'"kits": 2')
        archive(path,files)
        with self.assertRaisesRegex(ReleaseError,'checksum'):verify_bundle(path)

    def test_unavailable_is_explicit_not_a_numeric_estimate(self):
        def change(m,f):m['estimates']['part_minimal'].update(status='placement_unavailable',reason='printer reservation')
        with self.assertRaisesRegex(ReleaseError,'unavailable'):verify_bundle(fixture(self.root,change))

    def test_finite_manifest_numbers(self):
        with self.assertRaises(ValueError):canonical({'grams':float('nan')})

    def test_safe_zip_paths_and_collisions(self):
        for name in ('../secret','/secret','a//b','a\\b','C:/secret'):
            with self.subTest(name=name),self.assertRaises(ReleaseError):safe_name(name)
        with self.assertRaises(ReleaseError):archive(self.root/'bad.zip',{'a':b'1','A':b'2'})

    def test_resume_checks_inputs_and_bytes(self):
        target=self.root/'mesh.stl';receipt=self.root/'stage.json';calls=[]
        def run():calls.append(1);target.write_bytes(b'correct');return {'validated':True}
        self.assertFalse(cached_stage(receipt,{'label':50},{'mesh':target},run)[1])
        self.assertTrue(cached_stage(receipt,{'label':50},{'mesh':target},run)[1])
        target.write_bytes(b'corrupt')
        self.assertFalse(cached_stage(receipt,{'label':50},{'mesh':target},run)[1])
        self.assertFalse(cached_stage(receipt,{'label':60},{'mesh':target},run)[1])
        receipt.write_text('{interrupted')
        self.assertFalse(cached_stage(receipt,{'label':60},{'mesh':target},run)[1])
        self.assertEqual(len(calls),4)

    def test_printer_reservation_and_too_large(self):
        reservation={'front_reservation_mm':28,'clearance_mm':.05}
        rotate,x,y=reserved_placement((0,84,0,220,0,219),reservation)
        self.assertGreater(y-(84 if rotate else 220)/2,28)
        with self.assertRaises(ReleaseError):reserved_placement((0,250,0,250,0,219),reservation)

    def test_local_and_online_link_validation(self):
        check_links('<a href="../assets/a.zip">a</a>',{'assets/a.zip'},'offline')
        with self.assertRaises(ReleaseError):check_links('<a href="../../a">a</a>',set(),'offline')

    def test_publish_without_execute_cannot_launch_processes(self):
        with patch('subprocess.run') as process,self.assertRaises(SystemExit) as error:
            main(['publish','--bundle','nonexistent.zip','--repository','example/rack'])
        self.assertEqual(error.exception.code,2)
        process.assert_not_called()

    def test_workspace_concurrency_guard_releases(self):
        with workspace_lock(self.root):
            with self.assertRaises(ReleaseError):
                with workspace_lock(self.root):pass
        with workspace_lock(self.root):pass

    def test_publication_target_mismatch_has_no_side_effect(self):
        bundle=fixture(self.root)
        with self.assertRaisesRegex(ReleaseError,'destination'):
            publication_plan(bundle,'someone/else')

    def test_committed_source_capture_uses_scoped_tree_and_rejects_dirty_input(self):
        (self.root/'models').mkdir();model=self.root/'models/test.scad';model.write_bytes(b'cube(1);')
        def selected(root,*args):
            if args[:2]==('rev-parse','--verify'):return b'a'*40+b'\n'
            if args==('rev-parse','--show-prefix'):return b'design/\n'
            if args[0]=='ls-tree':
                self.assertIn('--full-name',args);return b'design/models/test.scad\n'
            if args[0]=='show':return b'cube(1);'
            self.fail(args)
        with patch('rack_release.engine.git',side_effect=selected):
            files,source=capture_inputs(self.root,'v1.0.0')
            self.assertEqual(source['mode'],'committed');self.assertEqual(list(files),['models/test.scad'])
            model.write_bytes(b'cube(2);')
            with self.assertRaisesRegex(ReleaseError,'differs'):capture_inputs(self.root,'v1.0.0')

    def test_failed_pages_retries_same_bytes_and_preserves_landing_page(self):
        bundle=fixture(self.root)
        store=self.root/'simulated'
        with patch('rack_release.cli.configure_environment',side_effect=lambda p:Path(p)):
            store.mkdir();(store/'pages').mkdir();(store/'pages/index.html').write_bytes(b'previous site')
            with self.assertRaisesRegex(ReleaseError,'Pages failure'):
                rehearse_publication(bundle,'example/rack',store,True,'pages')
            self.assertEqual((store/'pages/index.html').read_bytes(),b'previous site')
            state=rehearse_publication(bundle,'example/rack',store,True)
            self.assertEqual(state['phase'],'deployed')
            state=rehearse_publication(bundle,'example/rack',store,True)
            self.assertTrue(state['simulation'])
            (store/'releases/v1.0.0/assets/part.stl').write_bytes(b'changed remote asset')
            with self.assertRaisesRegex(ReleaseError,'asset differs'):
                rehearse_publication(bundle,'example/rack',store,True)


if __name__=='__main__':unittest.main()
