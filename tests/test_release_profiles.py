"""Local Studio inputs must never travel with the source archive."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'build'))
from rack_release.local_profiles import generate, preset
from rack_release.runtime import project_files


class LocalInputs(unittest.TestCase):
    def test_local_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            presets = root / 'resources/profiles/BBL'
            for folder, name, data in [
                ('machine', 'Bambu Lab X1 Carbon 0.4 nozzle', {'inherits': 'base'}),
                ('machine', 'base', {'include': ['scripts']}),
                ('machine', 'scripts', dict.fromkeys(
                    ['machine_start_gcode', 'machine_end_gcode', 'change_filament_gcode'], 'local')),
                ('process', '0.20mm Standard @BBL X1C', {}),
                ('filament', 'Bambu PETG Basic @BBL X1C', {})]:
                path = presets / folder / (name + '.json')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data))
            out = generate(root / 'studio.exe', root / 'profiles')
            settings = json.loads((out / 'baseline_settings.json').read_text())
            self.assertEqual(settings['machine_start_gcode'], 'local')
            self.assertEqual(ET.parse(out / 'model_template.xml').find('object/part').get('id'),
                             ET.parse(out / 'root_template.xml').find('.//{*}component').get('objectid'))
            self.assertFalse(project_files(root))
            (presets / 'machine/base.json').write_text('{"inherits":"base"}')
            with self.assertRaises(ValueError):
                preset(presets / 'machine', 'base')
