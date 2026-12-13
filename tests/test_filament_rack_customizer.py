"""CLI checks for companion defaults, visibility expressions and shared geometry.

Set SCADMAXX_EXE and OPENSCAD_EXE to run native checks. OPENSCADPATH supplies the libraries.
RACK_BASELINE_SCAD optionally compares the original scene before the shared-include refactor.
All test scratch follows TEMP; configure it on the active build drive before running.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / 'models'
NATIVE = MODELS / 'filament_rack.scadmaxx'
STANDARD = MODELS / 'filament_rack.scad'


def annotations():
    result = {}
    for match in re.finditer(r'@\{(.*?)\}\s*(\$?\w+)\s*=\s*([^;]+);', NATIVE.read_text(), re.S):
        metadata, name, value = match.groups()
        hidden = re.search(r'(?:^|,)\s*hidden:\s*(.*?)\s*$', metadata, re.S)
        result[name] = {'default': value.strip(), 'hidden': hidden.group(1) if hidden else 'false'}
    return result


class Customizer(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='rack-customizer-')
        self.work = Path(self.temp.name)
        self.native = os.environ.get('SCADMAXX_EXE')
        self.standard = os.environ.get('OPENSCAD_EXE')

    def tearDown(self): self.temp.cleanup()

    def run_scad(self, executable, scene, output, parameters=None):
        command = [executable, '--backend', 'Manifold', '--summary', 'all', '-o', str(output)]
        if output.suffix == '.stl': command.extend(['--export-format', 'binstl'])
        for name, value in (parameters or {}).items(): command.extend(['-D', name + '=' + json.dumps(value)])
        result = subprocess.run([*command, str(scene)], capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotRegex(result.stdout + result.stderr, r'(?i)warning:|error:')
        self.assertTrue(output.is_file() and output.stat().st_size > 0)
        if output.suffix == '.stl':
            self.assertIn('NoError', result.stderr + result.stdout)
            self.assertIn('manifold', (result.stderr + result.stdout).lower())
        return output

    def test_both_entries_share_scene_and_parameter_names_and_defaults(self):
        parsed = annotations()
        standard = dict(re.findall(r'^(\$?\w+)\s*=\s*([^;]+);', STANDARD.read_text(), re.M))
        self.assertEqual({name: item['default'] for name, item in parsed.items()}, standard)
        for scene in (STANDARD, NATIVE):
            self.assertEqual(scene.read_text().count('include <lib/filament-rack/scene.scad>'), 1)
            self.assertNotIn('module body(', scene.read_text())

    def test_native_parameter_export_matches_standard(self):
        if not self.native or not self.standard: self.skipTest('Set SCADMAXX_EXE and OPENSCAD_EXE')
        outputs = []
        for executable, scene, name in ((self.native, NATIVE, 'native'), (self.standard, STANDARD, 'standard')):
            path = self.run_scad(executable, scene, self.work / (name + '.param'))
            outputs.append({p['name']: p for p in json.loads(path.read_text())['parameters']})
        native, standard = outputs
        self.assertEqual(set(native), set(standard))
        for name in native: self.assertEqual(native[name]['initial'], standard[name]['initial'])
        # Native choice labels must keep the same stable IDs and printable/test/view categories.
        self.assertEqual(native['$content_selected']['options'], standard['$content_selected']['options'])

    def test_visibility_expressions_in_native_interpreter(self):
        if not self.native: self.skipTest('Set SCADMAXX_EXE')
        parsed = annotations()
        cases = [
            ({}, ['variant','bay_count','side_layout','stack_foot_lead_in','finish_edges','label_position'],
             ['side_clearance','side_projection','side_reinforcement','virtual_top_grooves','level_bottom','label_width','coupon_return_width','joint_clearance']),
            ({'$content_selected':'filament_rack_clip'}, ['$content_selected','fast_preview','spine_width'], None),
            ({'$content_selected':'filament_rack_side_round_test'}, ['$content_selected','fast_preview','coupon_return_width','coupon_bed_thickness'], None),
            ({'$content_selected':'filament_rack_joint_lip_test'}, ['$content_selected','fast_preview','joint_projection','joint_reinforcement'], None),
            ({'$content_selected':'filament_rack_joint_socket_test'}, ['$content_selected','fast_preview','joint_clearance','joint_projection','joint_reinforcement'], None),
            ({'$content_selected':'filament_rack_joint_pair_test'}, ['$content_selected','fast_preview','joint_clearance','joint_projection','joint_reinforcement'], None),
            ({'$content_selected':'filament_rack_joint_fit_view'}, ['$content_selected','fast_preview','joint_clearance','joint_projection','joint_reinforcement'], None),
            ({'label_position':'bottom'}, ['label_width','label_height','label_face_height','label_recess_depth','label_face_thickness'], []),
            ({'side_layout':'extension'}, ['side_clearance','side_projection','side_reinforcement'], []),
            ({'variant':'top','bay_count':3}, ['virtual_top_grooves','stack_foot_lead_in'], ['level_bottom']),
            ({'variant':'middle','bay_count':3}, [], ['virtual_top_grooves']),
            ({'variant':'single','bay_count':3}, ['virtual_top_grooves','level_bottom'], ['stack_foot_lead_in']),
            ({'variant':'bottom'}, ['level_bottom'], ['stack_foot_lead_in','virtual_top_grooves']),
            ({'variant':'bottom','stack_lean':0}, [], ['level_bottom']),
            ({'finish_edges':False}, [], ['edge_style','edge_size','inside_round','inside_bevel','virtual_top_grooves']),
            ({'variant':'top','side_layout':'linked','finish_edges':False}, ['edge_size'], ['edge_style','inside_round','inside_bevel']),
            ({'$content_selected':'filament_rack_inside_round'}, ['edge_size'], ['edge_style','inside_round','inside_bevel']),
            ({'inside_round':2}, ['inside_round'], ['inside_bevel']),
            ({'inside_bevel':2}, ['inside_bevel'], ['inside_round']),
            ({'$content_selected':'filament_rack_assembly'}, ['rack_width','stack_foot_lead_in','level_bottom','label_position'], ['variant','bay_count','side_layout','side_projection','virtual_top_grooves']),
            ({'$content_selected':'filament_rack_shared_row','variant':'top','bay_count':3}, ['variant','bay_count','side_projection','virtual_top_grooves'], ['side_layout']),
        ]
        fixture = 'include <' + (MODELS / 'lib/filament-rack/customizer.scad').as_posix() + '>\n'
        fixture += '\n'.join(f'{name}={item["default"]};' for name,item in parsed.items()) + '\n'
        assertions = 0
        for index, (overrides, shown, hidden) in enumerate(cases):
            if hidden is None: hidden = list(set(parsed) - set(shown))
            fixture += 'let(' + ','.join(name+'='+json.dumps(value) for name,value in overrides.items()) + ') {\n' if overrides else '{\n'
            for names, expected in ((shown, 'false'), (hidden, 'true')):
                for name in names:
                    fixture += f'assert(({parsed[name]["hidden"]})=={expected}, "case {index}: {name}");\n'
                    assertions += 1
            fixture += '}\n'
        fixture += f'echo("VISIBILITY_ASSERTIONS",{assertions}); difference() {{ cube(2); cube(1); }}\n'
        path = self.work / 'visibility.scadmaxx'; path.write_text(fixture)
        self.run_scad(self.native, path, self.work / 'visibility.stl')

    def test_shared_geometry_exports_match(self):
        if not self.native: self.skipTest('Set SCADMAXX_EXE')
        import numpy as np
        import trimesh
        cases = [
            ('body', {}),
            ('label_joint', {'variant':'top','bay_count':2,'side_layout':'linked','side_clearance':.1,
                            'side_projection':6,'edge_style':'chamfer','inside_round':2,
                            'label_position':'bottom','micro_features':'junctions'}),
            ('clip', {'$content_selected':'filament_rack_clip'}),
            ('joint_pair', {'$content_selected':'filament_rack_joint_pair_test','joint_clearance':.1,'joint_projection':6}),
            ('side_coupon', {'$content_selected':'filament_rack_side_round_test'}),
        ]
        def render(case):
            name, parameters = case
            paths = [self.run_scad(self.native, scene, self.work/(name+'_'+kind+'.stl'), parameters)
                     for kind,scene in (('standard',STANDARD),('native',NATIVE))]
            meshes = [trimesh.load_mesh(path, process=True) for path in paths]
            for mesh in meshes:
                self.assertTrue(mesh.is_watertight)
                self.assertTrue(mesh.is_winding_consistent)
                self.assertGreater(mesh.volume, 0)
            np.testing.assert_array_equal(meshes[0].bounds, meshes[1].bounds)
            # Compare exact triangle coordinates independent of vertex/face ordering.
            def triangles(mesh):
                result = [tuple(sorted(tuple(v) for v in face)) for face in mesh.triangles]
                return sorted(result)
            self.assertEqual(triangles(meshes[0]), triangles(meshes[1]), name)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(render, cases))
        baseline = os.environ.get('RACK_BASELINE_SCAD')
        if baseline and self.standard:
            paths = [self.run_scad(self.standard, scene, self.work/(name+'.stl'))
                     for name,scene in (('before',Path(baseline)),('after',STANDARD))]
            meshes = [trimesh.load_mesh(path, process=False) for path in paths]
            np.testing.assert_array_equal(meshes[0].triangles, meshes[1].triangles)


if __name__ == '__main__': unittest.main()
