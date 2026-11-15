"""Exercise installed ENTSO-e sensor identity construction without HA/network."""
import ast
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else Path('/config/custom_components/entsoe')


class Description(SimpleNamespace):
    def __init__(self, **kwargs):
        super().__init__(icon=None, suggested_display_precision=None)
        self.__dict__.update(kwargs)


class Base:
    def __init__(self, coordinator):
        self.coordinator = coordinator

    def async_schedule_update_ha_state(self):
        pass


class EntsoeDomainTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse((ROOT / 'sensor.py').read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'EntsoeSensor')
        cls.bases = [ast.Name(id='Base', ctx=ast.Load())]
        cls.body = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '__init__']
        descriptions = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'sensor_descriptions')
        ns = dict(Base=Base, EntsoeCoordinator=object, EntsoeEntityDescription=Description,
                  DOMAIN='entsoe', PERCENTAGE='%',
                  SensorStateClass=SimpleNamespace(MEASUREMENT='measurement'),
                  SensorDeviceClass=SimpleNamespace(TIMESTAMP='timestamp'),
                  DeviceInfo=lambda **kwargs: kwargs, DeviceEntryType=SimpleNamespace(SERVICE='service'),
                  HassJob=lambda callback: callback,
                  slugify=lambda text: re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_'))
        module = ast.fix_missing_locations(ast.Module(body=[descriptions, cls], type_ignores=[]))
        exec(compile(module, 'sensor.py', 'exec'), ns)
        self.sensor = ns['EntsoeSensor']
        self.descriptions = ns['sensor_descriptions']('EUR', 'kWh')
        self.coordinator = SimpleNamespace(config_entry=SimpleNamespace(entry_id='entry'))

    def test_all_named_sensors_use_the_sensor_domain(self):
        self.assertEqual(len(self.descriptions), 9)
        for description in self.descriptions:
            entity = self.sensor(self.coordinator, description, 'Entzog Key')
            with self.subTest(sensor=description.key):
                self.assertTrue(entity.entity_id.startswith('sensor.entzog_key_'))

    def test_all_unnamed_sensors_use_the_sensor_domain(self):
        for description in self.descriptions:
            entity = self.sensor(self.coordinator, description)
            with self.subTest(sensor=description.key):
                self.assertTrue(entity.entity_id.startswith('sensor.'))

    def test_named_unique_ids_and_device_identity_stay_unchanged(self):
        for description in self.descriptions:
            entity = self.sensor(self.coordinator, description, 'Entzog Key')
            self.assertEqual(entity._attr_unique_id, f'entsoe.Entzog Key_{description.key}')
            self.assertEqual(entity._attr_device_info['identifiers'], {('entsoe', 'entry_entsoe')})

    def test_unnamed_unique_ids_stay_unchanged(self):
        for description in self.descriptions:
            entity = self.sensor(self.coordinator, description)
            self.assertEqual(entity._attr_unique_id, f'entsoe.{description.key}')


if __name__ == '__main__':
    unittest.main(verbosity=2)
