"""Slice the prebuild catalog with two shell profiles and two wall strategies.

Generates comparison settings and templates from local Bambu presets. Never
contacts a printer. Each row is an actual single-part Bambu CLI slice.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from dataclasses import dataclass
import shutil
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import zipfile

from artifact_paths import TEMPORARY_ROOT, output_directory, output_path
from bambu_3mf import Mesh, read_stl, _child_model, _relationships, _content_types
from build_filament_rack_makerworld import PREBUILDS, Prebuild
from build_scad import (BuildDeclaration, inventory_catalog, openscad_literal,
                        resolve_openscad, validate_build_declaration, BuildSpecification)

ROOT = Path(__file__).resolve().parents[1]
SCENE = ROOT / 'models/filament_rack.scad'
WORK = TEMPORARY_ROOT / 'filament-rack-estimates'
OUT = output_directory('filament-rack')
ESTIMATES = output_path(OUT, 'filament_rack_prebuild_estimates', 'json')
PROFILES = {
    'minimal': {'layer_height': .25, 'top_layers': 2, 'base_top_layers': 3,
                'bottom_layers': 3, 'top_min_mm': 0},
    'fuller': {'layer_height': .2, 'top_layers': 5, 'base_top_layers': 5,
               'bottom_layers': 3, 'top_min_mm': 1},
}
ITEMS = tuple(p for p in PREBUILDS if p.reinforcement in ('plain', 'm1'))


@dataclass(frozen=True)
class LabelEstimate:
    base: Prebuild
    example: BuildSpecification

    @property
    def role(self):
        return self.base.role

    @property
    def reinforcement(self):
        return self.base.reinforcement

    @property
    def specification(self):
        labels = tuple((k, v) for k, v in self.example.parameters if k.startswith('label_'))
        name = self.example.name.replace('filament_rack_overview_', 'filament_rack_')
        return BuildSpecification(name + '_' + self.reinforcement, self.base.specification.output,
                                  'stl', self.base.specification.parameters + labels)

    def metadata(self):
        return {**self.base.metadata(), 'label_example': self.example.name,
                **{k: v for k, v in self.specification.parameters if k.startswith('label_')}}


def estimate_items():
    # Use the illustration's exact label dimensions, but slice the entire body,
    # never a cropped/sectioned presentation mesh. Off views reuse catalog rows.
    from render_filament_rack_overview import LABEL_IMAGES, LABEL_DETAILS
    from build_filament_rack_makerworld import Prebuild
    labels = []
    for example in LABEL_IMAGES + LABEL_DETAILS:
        params = dict(example.parameters)
        if params['label_position'] == 'none':
            continue
        for reinforcement in ('m1', 'plain'):
            base = Prebuild(params['orientation'], params['edge_style'], params['bay_count'],
                            'middle', params['side_layout'], reinforcement)
            labels.append(LabelEstimate(base, example))
    return ITEMS + tuple(labels)


def verified_prebuilds(directory, identity):
    if directory is None:
        return {}
    record = json.loads((directory / 'filament_rack_makerworld_manifest.json').read_text())
    if record.get('status') != 'exported':
        raise ValueError('Prebuild export must be complete')
    fingerprints = record['repository_source_sha256']
    for name, digest in identity['sources'].items():
        if fingerprints.get(name) != digest:
            raise ValueError('Export source differs from estimate source: ' + name)
    return {item['id']: (directory / item['filename'], item) for item in record['artifacts']}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, value):
    # Dropbox's virtualised files can reject replacing an existing file even
    # when ordinary writes succeed. Only the coordinator writes the index;
    # per-slice receipts remain independent resume evidence.
    for attempt in range(20):
        try:
            path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
            break
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(.25)


def read_cache(path):
    """An interrupted generated checkpoint is a cache miss, not a dead end."""
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def sources():
    paths = [SCENE, ROOT / 'build/build_filament_rack_makerworld.py',
             *sorted((ROOT / 'models/lib/filament-rack').glob('*.scad'))]
    from personal_runtime import DEPENDENCY_FILES
    return {**{p.relative_to(ROOT).as_posix(): sha(p) for p in paths},
            **{name: sha(path) for name, path in DEPENDENCY_FILES.items()}}


def run(command, **kwargs):
    return subprocess.run(list(map(str, command)), capture_output=True,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), **kwargs)


def render(item, executable, identity, prebuilds=None):
    import trimesh
    spec = item.specification
    target = output_path(WORK, spec.name, 'stl')
    receipt = output_path(WORK, spec.name, 'json')
    expected = {'inputs': identity, 'parameters': dict(spec.parameters), 'output': spec.output}
    if target.is_file() and receipt.is_file():
        cached = read_cache(receipt)
        if all(cached.get(k) == v for k, v in expected.items()) and cached.get('sha256') == sha(target):
            return target, cached
    exported = (prebuilds or {}).get(spec.name)
    if exported:
        source, metadata = exported
        if metadata['parameters'] != dict(spec.parameters) or metadata['output'] != spec.output:
            raise ValueError('Export parameters differ: ' + spec.name)
        if sha(source) != metadata['stl_sha256']:
            raise ValueError('Export bytes differ: ' + spec.name)
        shutil.copyfile(source, target)
        command = ['verified-prebuild', str(source)]
    else:
        command = [executable, '--backend', 'Manifold', '--summary', 'all',
                   '--export-format', 'binstl', '-o', target,
                   '-D', f'$content_selected="{spec.output}"']
        for key, value in spec.parameters:
            command += ['-D', f'{key}={openscad_literal(value)}']
        command.append(SCENE)
        result = run(command, env=os.environ.copy())
        log = result.stdout + result.stderr
        output_path(WORK, spec.name, 'log').write_bytes(log)
        if (result.returncode or b'WARNING:' in log or b'ERROR:' in log or
                b'NoError' not in log or b'(manifold)' not in log):
            raise RuntimeError(f'{spec.name}: OpenSCAD validation failed')
    mesh = trimesh.load(target, force='mesh')
    shells = mesh.split(only_watertight=False)
    if (not mesh.is_watertight or not mesh.is_winding_consistent or
            sum(s.volume > 0 for s in shells) != 1 or
            any(s.euler_number > 2 or s.euler_number % 2 for s in shells) or
            mesh.area_faces.min() <= 1e-10):
        raise RuntimeError(f'{spec.name}: invalid mesh topology')
    expected.update(sha256=sha(target), bounds=mesh.bounds.tolist(),
                    cavities=int(sum(s.volume < 0 for s in shells)), command=list(map(str, command)))
    write_json(receipt, expected)
    return target, expected


def overrides_for(item, profile):
    recipe = PROFILES[profile]
    top = recipe['base_top_layers'] if item.role in ('bottom', 'single') else recipe['top_layers']
    return {'wall_loops': '1' if item.reinforcement == 'm1' else '2',
        'layer_height': str(recipe['layer_height']),
        'initial_layer_print_height': str(recipe['layer_height']),
        'top_shell_layers': str(top), 'bottom_shell_layers': str(recipe['bottom_layers']),
        'top_shell_thickness': str(recipe['top_min_mm']), 'bottom_shell_thickness': '0',
        'sparse_infill_pattern': 'gyroid', 'sparse_infill_density': '5%',
        'outer_wall_speed': ['40', '40'], 'inner_wall_speed': ['60', '60'],
        'sparse_infill_speed': ['80', '80'], 'enable_prime_tower': '0'}


def edit_xml(executable, path, edits, namespaced=False):
    command = [executable, 'ed']
    if namespaced:
        command += ['-N', 'm=http://schemas.microsoft.com/3dmanufacturing/core/2015/02']
    for xpath, value in edits:
        command += ['-u', xpath, '-v', str(value)]
    result = run(command + [path])
    result.check_returncode()
    return result.stdout


def plate_placement(bounds):
    """Keep the full XY envelope clear of the X1C's 18 x 28 mm corner.

    Try the native in-plane angle, then 90 degrees; never change back-down pose
    or disable the printer's exclusion zone. Small margins are placement only.
    """
    width, depth = bounds[1] - bounds[0], bounds[3] - bounds[2]
    for placement_margin in (.05, .001):
        for rotate in (False, True):
            dx, dy = (depth, width) if rotate else (width, depth)
            for x, y in ((128, 128), (18 + placement_margin + dx/2, 128), (128, 28 + placement_margin + dy/2)):
                x0, x1, y0, y1 = x-dx/2, x+dx/2, y-dy/2, y+dy/2
                if (x0 >= placement_margin and y0 >= placement_margin
                        and x1 <= 256-placement_margin and y1 <= 256-placement_margin
                        and (x0 >= 18+placement_margin or y0 >= 28+placement_margin)):
                    return rotate, x, y
    raise ValueError('Part envelope cannot clear the X1C exclusion corner at 0/90 degrees')


def slice_one(item, profile, stl, inputs, args):
    ident = item.specification.name + '_' + profile
    work = WORK / ident
    work.mkdir(exist_ok=True)
    receipt = output_path(work, ident + '_receipt', 'json')
    job = output_path(work, ident, '3mf')
    overrides = overrides_for(item, profile)
    expected = {'inputs': inputs, 'stl_sha256': sha(stl), 'overrides': overrides}
    if receipt.is_file():
        cached = read_cache(receipt)
        if (all(cached.get(k) == v for k, v in expected.items()) and cached.get('job') == str(job)
                and job.is_file() and sha(job) == cached.get('job_sha256')):
            return cached
    settings = json.loads((args.baseline_directory / 'baseline_settings.json').read_text())
    settings.update(overrides)
    settings['different_settings_to_system'][0] = ';'.join(sorted(
        set(settings['different_settings_to_system'][0].split(';')) | set(overrides)))
    mesh = read_stl(stl)
    bounds = mesh.bounds
    centre = tuple((bounds[i] + bounds[i+1]) / 2 for i in (0, 2, 4))
    centred = Mesh(tuple(tuple(v[i] - centre[i] for i in range(3)) for v in mesh.vertices), mesh.triangles)
    rotate, plate_x, plate_y = plate_placement(bounds)
    if rotate:
        centred = Mesh(tuple((-y, x, z) for x, y, z in centred.vertices), centred.triangles)
    height = bounds[5] - bounds[4]
    root = edit_xml(args.xmlstarlet, args.baseline_directory / 'root_template.xml', [
        ('/m:model/m:metadata[@name="Title"]', ident),
        ('/m:model/m:metadata[@name="ProfileTitle"]', ident),
        ('/m:model/m:metadata[@name="Description"]', 'Parametric derivative; single-part estimate only.'),
        ('/m:model/m:metadata[@name="Origin"]', 'remix'),
        ('/m:model/m:build/m:item/@transform', f'1 0 0 0 1 0 0 0 1 {plate_x} {plate_y} {height/2}')], True)
    edits = [('/config/object/metadata[@key="name"]/@value', ident),
        ('/config/object/metadata/@face_count', len(mesh.triangles)),
        ('/config/object/part/metadata[@key="name"]/@value', stl.name),
        ('/config/object/part/metadata[@key="source_file"]/@value', stl.name),
        ('/config/object/part/mesh_stat/@face_count', len(mesh.triangles)),
        ('/config/plate/metadata[@key="plater_name"]/@value', ident)]
    edits += [(f'/config/object/part/metadata[@key="source_offset_{axis}"]/@value', value)
              for axis, value in zip('xyz', centre)]
    model = edit_xml(args.xmlstarlet, args.baseline_directory / 'model_template.xml', edits)
    project = output_path(work, ident + '_project', '3mf')
    with zipfile.ZipFile(project, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', _content_types())
        archive.writestr('_rels/.rels', _relationships(['/3D/3dmodel.model']))
        archive.writestr('3D/3dmodel.model', root)
        archive.writestr('3D/_rels/3dmodel.model.rels', _relationships(['/3D/Objects/object_14.model']))
        archive.writestr('3D/Objects/object_14.model', _child_model(ident, 65550, 14, centred))
        archive.writestr('Metadata/model_settings.config', model)
        archive.writestr('Metadata/project_settings.config', json.dumps(settings, indent=2))
        archive.writestr('Metadata/slice_info.config', '<config/>')
    command = [args.bambu, '--slice', '1', '--arrange', '0', '--outputdir', work,
               '--export-settings', output_path(work, ident + '_resolved', 'json'),
               '--export-3mf', job.name, project]
    result = run(command, cwd=args.bambu.parent)
    output_path(work, ident, 'log').write_bytes(result.stdout + result.stderr)
    if result.returncode:
        failure = work / 'result.json'
        detail = json.loads(failure.read_text()) if failure.is_file() else {'return_code': result.returncode}
        raise RuntimeError(f'Bambu slice failed: {detail.get("return_code")}: {detail.get("error_string", "No diagnostics")}')
    sliced = json.loads((work / 'result.json').read_text())
    assert sliced['return_code'] == 0 and len(sliced['sliced_plates']) == 1, sliced
    plate = sliced['sliced_plates'][0]
    assert len(plate['objects']) == 1 and len(plate['filaments']) == 1, plate
    with zipfile.ZipFile(job) as archive:
        assert archive.testzip() is None
        gcode = archive.read('Metadata/plate_1.gcode')
        assert hashlib.md5(gcode).hexdigest().upper() == archive.read('Metadata/plate_1.gcode.md5').decode().strip().upper()
    config = dict(re.findall(r'^; ([A-Za-z0-9_]+) = (.*)$', gcode.decode(), re.M))
    for key, value in overrides.items():
        assert config[key] == (value[0] if isinstance(value, list) else value), (key, config[key], value)
    assert config['filament_type'] == 'PETG' and config['printer_model'] == 'Bambu Lab X1 Carbon'
    assert config['nozzle_temperature'] == '255' and config['nozzle_temperature_initial_layer'] == '245'
    baseline = json.loads(args.effective_baseline.read_text())
    changes = {k: [baseline.get(k), config.get(k)] for k in baseline
               if baseline.get(k) != config.get(k)}
    assert not (set(changes) - set(overrides) - {'different_settings_to_system', 'inherits_group'}), changes
    row = dict(expected, id=ident, model_id=item.specification.name, profile=profile,
        **item.metadata(), grams=plate['filaments'][0]['total_used_g'], seconds=plate['total_predication'],
        warning=plate.get('warning_message', ''), bbox=plate['objects'][0]['bbox'],
        job=str(job), job_sha256=sha(job), project_sha256=sha(project),
        gcode_sha256=hashlib.sha256(gcode).hexdigest(), effective_changes=changes,
        placement={'z_rotation_deg': 90 if rotate else 0, 'centre_xy': [plate_x, plate_y]},
        tight_plate_fit=plate_x + (bounds[3]-bounds[2] if rotate else bounds[1]-bounds[0])/2 > 255.98,
        command=list(map(str, command)))
    write_json(receipt, row)
    return row


def main():
    global WORK
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', help='Actually render and slice; otherwise list counts')
    parser.add_argument('--work-directory', type=Path, help='Short temporary path for slicer Windows path limits')
    parser.add_argument('--prebuild-directory', type=Path, help='Reuse verified current kit meshes')
    parser.add_argument('--only', nargs='+', help='Restrict to exact prebuild IDs')
    parser.add_argument('--workers', type=int, choices=(1, 2, 4, 8), default=1,
                        help='Independent job directories; failed parallel slices are retried serially')
    parser.add_argument('--receipts-only', action='store_true',
                        help='Prepare independent retry receipts without writing the shared estimate index')
    parser.add_argument('--baseline-directory', type=Path)
    parser.add_argument('--effective-baseline', type=Path)
    parser.add_argument('--bambu', type=Path, default=Path('C:/Program Files/Bambu Studio/bambu-studio.exe'))
    parser.add_argument('--xmlstarlet', type=Path, default=Path('E:/Dropbox/bin/xmlstarlet-1.6.1/xml.exe'))
    args = parser.parse_args()
    if args.work_directory:
        WORK = args.work_directory.resolve()
    all_items = estimate_items()
    items = all_items
    if args.only:
        unknown = set(args.only) - {p.specification.name for p in all_items}
        if unknown:
            parser.error(f'Unknown prebuilds: {sorted(unknown)}')
        items = tuple(p for p in all_items if p.specification.name in args.only)
    print(f'{len(items)} geometries, {len(items)*len(PROFILES)} individual slices', flush=True)
    if not args.run:
        return
    WORK.mkdir(parents=True, exist_ok=True)
    if bool(args.baseline_directory) != bool(args.effective_baseline):
        parser.error('Supply both baseline options or neither')
    if not args.baseline_directory:
        from rack_release.local_profiles import generate
        args.baseline_directory = generate(args.bambu, WORK / 'profiles')
        args.effective_baseline = args.baseline_directory / 'effective_baseline.json'
    executable, version = resolve_openscad()
    validate_build_declaration(BuildDeclaration(SCENE.as_posix(),
        tuple(p.specification for p in items)), inventory_catalog(executable, SCENE), WORK)
    from personal_runtime import BOSL2_ROOT
    geometry_inputs = {'sources': sources(), 'openscad': version,
        'bosl2': {p.name: sha(p) for p in sorted(BOSL2_ROOT.glob('*.scad'))}}
    prebuilds = verified_prebuilds(args.prebuild_directory, geometry_inputs)
    slice_inputs = {'bambu_sha256': sha(args.bambu), 'effective_baseline_sha256': sha(args.effective_baseline),
        'templates': {name: sha(args.baseline_directory / name)
                      for name in ('baseline_settings.json', 'root_template.xml', 'model_template.xml')}}
    record = {'schema': 'filament-rack-estimates-v1', 'created_utc': datetime.now(timezone.utc).isoformat(),
        'geometry_inputs': geometry_inputs, 'slice_inputs': slice_inputs, 'profiles': PROFILES,
        'expected_rows': len(items if args.receipts_only else all_items)*len(PROFILES), 'rows': {}, 'errors': {}}
    if ESTIMATES.is_file() and not args.receipts_only:
        previous = read_cache(ESTIMATES)
        if all(previous.get(k) == record[k] for k in ('geometry_inputs', 'slice_inputs', 'profiles')):
            record['rows'] = previous['rows']
            record['errors'] = previous.get('errors', {})
    def process(item):
        results = []
        try:
            stl, mesh = render(item, executable, geometry_inputs, prebuilds)
        except Exception as error:
            return item, [], {item.specification.name: str(error)}
        errors = {}
        for profile in PROFILES:
            ident = item.specification.name + '_' + profile
            try:
                row = slice_one(item, profile, stl, slice_inputs, args)
                results.append(row)
            except Exception as error:
                errors[ident] = str(error)
        return item, results, errors

    def accept(result):
        item, results, errors = result
        for ident in (item.specification.name, *(item.specification.name + '_' + p for p in PROFILES)):
            record['errors'].pop(ident, None)
        for row in results:
            record['rows'][row['id']] = row
            print(f'{len(record["rows"])}/{record["expected_rows"]} {row["id"]}: {row["grams"]:.2f} g, {row["seconds"]:.0f} s; {row["warning"]}', flush=True)
        for ident, error in errors.items():
            record['rows'].pop(ident, None)
            print(f'FAILED {ident}: {error}', flush=True)
        record['errors'].update(errors)
        record['complete'] = len(record['rows']) == record['expected_rows'] and not record['errors']
        if not args.receipts_only:
            write_json(ESTIMATES, record)
        return bool(errors)

    retry = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(process, item): item for item in items}
        for future in as_completed(futures):
            if accept(future.result()) and args.workers > 1:
                retry.append(futures[future])
    for item in retry:
        print(f'Serial retry: {item.specification.name}', flush=True)
        accept(process(item))
    record['status'] = 'complete' if record.get('complete') else 'finished_with_errors' if record['errors'] else 'partial'
    record['updated_utc'] = datetime.now(timezone.utc).isoformat()
    if not args.receipts_only:
        write_json(ESTIMATES, record)
    destination = 'independent slice receipts' if args.receipts_only else str(ESTIMATES)
    print(f'Saved {len(record["rows"])} rows, {len(record["errors"])} failures: {destination}', flush=True)
    if record['errors']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
