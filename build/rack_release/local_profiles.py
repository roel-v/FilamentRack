"""Generate private comparison inputs from the local Bambu Studio installation."""
from pathlib import Path
import json
from xml.etree import ElementTree as ET


def preset(folder, name, parents=()):
    if name in parents or Path(name).name != name or ':' in name:
        raise ValueError(f'Invalid preset reference: {name}')
    data = json.loads((folder / (name + '.json')).read_text(encoding='utf-8-sig'))
    parents = (*parents, name)
    base = data.get('inherits')
    values = preset(folder, base, parents) if base else {}
    for include in data.get('include', []):
        values.update(preset(folder, include, parents))
    metadata = {'name', 'inherits', 'include', 'description', 'type', 'from', 'instantiation',
                'setting_id', 'compatible_printers', 'compatible_prints', 'filament_id'}
    values.update({k: v for k, v in data.items() if k not in metadata})
    return values


def templates(out):
    # Object IDs correspond to the single mesh written by slice_one.
    root = ET.Element('model', {'xmlns': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02',
        'xmlns:p': 'http://schemas.microsoft.com/3dmanufacturing/production/2015/06',
        'xmlns:BambuStudio': 'http://schemas.bambulab.com/package/2021',
        'unit': 'millimeter', 'requiredextensions': 'p', 'xml:lang': 'en-US'})
    # Studio uses these markers to recognize the multipart project and its plate.
    ET.SubElement(root, 'metadata', name='Application').text = 'BambuStudio-02.08.02.61'
    ET.SubElement(root, 'metadata', name='BambuStudio:3mfVersion').text = '1'
    for name in ('Title', 'ProfileTitle', 'Description', 'Origin'):
        ET.SubElement(root, 'metadata', name=name).text = 'Filament Rack'
    obj = ET.SubElement(ET.SubElement(root, 'resources'), 'object', id='14', type='model')
    matrix = '1 0 0 0 1 0 0 0 1 0 0 0'
    ET.SubElement(ET.SubElement(obj, 'components'), 'component',
                  {'p:path': '/3D/Objects/object_14.model', 'objectid': '65550', 'transform': matrix})
    ET.SubElement(ET.SubElement(root, 'build'), 'item', objectid='14', transform=matrix, printable='1')
    ET.ElementTree(root).write(out / 'root_template.xml', encoding='utf-8', xml_declaration=True)

    def metadata(parent, **fields):
        for key, value in fields.items():
            ET.SubElement(parent, 'metadata', key=key, value=str(value))

    config = ET.Element('config')
    obj = ET.SubElement(config, 'object', id='14')
    metadata(obj, name='Rack', extruder=1)
    ET.SubElement(obj, 'metadata', face_count='0')
    part = ET.SubElement(obj, 'part', id='65550', subtype='normal_part')
    metadata(part, name='Rack', source_file='rack.stl', source_offset_x=0,
             source_offset_y=0, source_offset_z=0, matrix='1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1')
    ET.SubElement(part, 'mesh_stat', face_count='0')
    plate = ET.SubElement(config, 'plate')
    metadata(plate, plater_id=1, plater_name='Rack', locked='false', filament_maps=1)
    metadata(ET.SubElement(plate, 'model_instance'), object_id=14, instance_id=0, identify_id=1)
    ET.ElementTree(config).write(out / 'model_template.xml', encoding='utf-8', xml_declaration=True)


def generate(bambu, out):
    out.mkdir(parents=True, exist_ok=True)
    bbl = Path(bambu).resolve().parent / 'resources/profiles/BBL'
    machine = 'Bambu Lab X1 Carbon 0.4 nozzle'
    process = '0.20mm Standard @BBL X1C'
    filament = 'Bambu PETG Basic @BBL X1C'
    settings = preset(bbl / 'machine', machine)
    settings.update(preset(bbl / 'process', process))
    settings.update(preset(bbl / 'filament', filament))
    settings.update(printer_settings_id=machine, print_settings_id=process, filament_settings_id=[filament],
                    filament_ids=['GFG00'], filament_colour=['#000000'], curr_bed_type='Engineering Plate',
                    wall_generator='arachne', skeleton_infill_density='5%', skin_infill_density='5%',
                    nozzle_temperature=['255', '255'], nozzle_temperature_initial_layer=['245', '245'],
                    eng_plate_temp=['70'], eng_plate_temp_initial_layer=['70'],
                    different_settings_to_system=['wall_generator;skeleton_infill_density;skin_infill_density', '', ''])
    if not all(settings.get(k) for k in ('machine_start_gcode', 'machine_end_gcode', 'change_filament_gcode')):
        raise ValueError('Incomplete X1 Carbon machine preset')
    checks = dict(printer_settings_id=machine, print_settings_id=process, filament_type='PETG',
                  curr_bed_type='Engineering Plate', wall_generator='arachne', nozzle_diameter='0.4',
                  nozzle_temperature='255', nozzle_temperature_initial_layer='245',
                  eng_plate_temp='70', eng_plate_temp_initial_layer='70', filament_max_volumetric_speed='15')
    for name, data in [('baseline_settings', settings), ('effective_baseline', checks)]:
        (out / (name + '.json')).write_text(json.dumps(data, sort_keys=True), encoding='utf-8')
    templates(out)
    return out
