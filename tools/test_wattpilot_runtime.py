"""Offline regressions for the installed Wattpilot runtime.

Usage: python tools/test_wattpilot_runtime.py /path/to/custom_components/wattpilot
Loads production methods with lightweight HA boundaries; no hardware access.
"""
import ast
import asyncio
import logging
from pathlib import Path
import re
import sys
import threading
from types import SimpleNamespace
import unittest

from packaging.version import InvalidVersion, Version

ROOT = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else Path('/config/custom_components/wattpilot')


def load_functions(filename, names, namespace):
    tree = ast.parse((ROOT / filename).read_text())
    nodes = [node for node in tree.body
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    assert {node.name for node in nodes} == names
    exec(compile(ast.Module(body=nodes, type_ignores=[]), filename, 'exec'), namespace)


class FirmwareTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse((ROOT / 'update.py').read_text())
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'ChargerUpdate')
        cls.bases = []
        cls.body = [node for node in cls.body if isinstance(node, ast.FunctionDef)
                    and node.name in {'_get_versions_dict', '_update_available_versions'}]
        namespace = dict(Version=Version, InvalidVersion=InvalidVersion, re=re,
                         _LOGGER=logging.getLogger('firmware-test'),
                         GetChargerProp=lambda charger, key, default: charger.get(key, default))
        exec(compile(ast.Module(body=[cls], type_ignores=[]), 'update.py', 'exec'), namespace)
        self.entity = namespace['ChargerUpdate']()
        self.entity._charger_id = 'test'
        self.entity._identifier = 'onv'
        self.entity._attr_installed_version = '41.7'
        self.entity._dummy_version = '0.0.1'
        self.entity._available_versions = {}
        self.entity._charger = {'onv': None}

    def test_empty_announcement_uses_installed_version_without_offering_install(self):
        for announcement in (None, '', [], [''], ['not a version']):
            with self.subTest(announcement=announcement):
                self.entity._charger['onv'] = announcement
                self.assertEqual(self.entity._update_available_versions(return_latest=True), '41.7')
                self.assertEqual(self.entity._available_versions, {})

    def test_bad_entries_do_not_discard_valid_updates_or_change_wire_values(self):
        result = self.entity._get_versions_dict(['', None, 42, 'unknown', '41.8', 'Version 41.9'])
        self.assertEqual(result, {'41.8': '41.8', '41.9': 'Version 41.9'})
        self.assertEqual(self.entity._update_available_versions(['', '41.8', '41.10']), '41.10')

    def test_versions_keep_release_order_and_supported_prefixes(self):
        result = self.entity._get_versions_dict(['v41.8-beta2', 'ver 41.8', '41.9'])
        self.assertEqual(result, {'41.8b2': 'v41.8-beta2', '41.8': 'ver 41.8', '41.9': '41.9'})
        self.assertEqual(self.entity._update_available_versions(list(result.values())), '41.9')

    def test_unknown_installed_and_available_versions_do_not_invent_a_version(self):
        self.entity._attr_installed_version = None
        self.assertIsNone(self.entity._update_available_versions(return_latest=True))
        self.assertEqual(self.entity._available_versions, {})

    def test_lost_announcement_drops_stale_install_candidates(self):
        self.assertEqual(self.entity._update_available_versions(['41.8']), '41.8')
        self.entity._charger['onv'] = ''
        self.assertEqual(self.entity._update_available_versions(), '41.7')
        self.assertEqual(self.entity._available_versions, {})


class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_metadata_reads_run_off_loop_and_secrets_stay_redacted(self):
        loop_thread = threading.get_ident()
        reads = []

        def version(package):
            self.assertNotEqual(threading.get_ident(), loop_thread, 'Package metadata blocks the HA event loop')
            reads.append(package)
            return '1.2.3'

        def redact(value, keys):
            return {key: '**REDACTED**' if key in keys else item for key, item in value.items()}

        namespace = dict(HomeAssistant=object, ConfigEntry=object, Any=object,
                         _LOGGER=logging.getLogger('diagnostics-test'), platform='diagnostics',
                         DOMAIN='wattpilot', CONF_CHARGER='charger', version=version,
                         wattpilot=SimpleNamespace(__file__='/test/wattpilot.py'),
                         REDACT_CONFIG={'password', 'ip_address'}, REDACT_ALLPROPS={'cards', 'wifis'},
                         async_redact_data=redact)
        load_functions('diagnostics.py', {'async_get_config_entry_diagnostics'}, namespace)
        hass = SimpleNamespace(data={'wattpilot': {'entry': {'charger': SimpleNamespace(
            allProps={'cards': 'private-card', 'wifis': 'private-wifi', 'fwv': '41.7'})}}},
            async_add_executor_job=asyncio.to_thread)
        entry = SimpleNamespace(entry_id='entry', as_dict=lambda: {'password': 'secret', 'ip_address': 'private'})
        result = await namespace['async_get_config_entry_diagnostics'](hass, entry)
        self.assertEqual(result['config']['password'], '**REDACTED**')
        self.assertEqual(result['charger_properties']['cards'], '**REDACTED**')
        self.assertEqual(result['charger_properties']['fwv'], '41.7')
        self.assertEqual(result.get('wattpilot_module'), '1.2.3')
        self.assertEqual(set(reads), {'wattpilot', 'pyyaml', 'importlib_metadata', 'aiofiles', 'packaging'})


class DeviceLookupTests(unittest.IsolatedAsyncioTestCase):
    def lookup(self, device, entries):
        namespace = dict(HomeAssistant=object, DOMAIN='wattpilot', CONF_CHARGER='charger', asyncio=asyncio,
                         _LOGGER=logging.getLogger('device-test'),
                         dr=SimpleNamespace(async_get=lambda hass: SimpleNamespace(async_get=lambda key: device)))
        names = {'async_GetDataStoreFromDeviceID', 'async_GetChargerFromDeviceID'}
        load_functions('utils.py', names, namespace)
        return namespace, SimpleNamespace(data={'wattpilot': entries})

    async def test_current_device_api_resolves_both_store_and_charger(self):
        charger = object()
        entry = {'charger': charger}
        namespace, hass = self.lookup(SimpleNamespace(config_entry_id='entry'), {'entry': entry})
        self.assertIs(await namespace['async_GetDataStoreFromDeviceID'](hass, 'device'), entry)
        self.assertIs(await namespace['async_GetChargerFromDeviceID'](hass, 'device'), charger)

    async def test_current_api_never_reads_deprecated_entries(self):
        class Device:
            config_entry_id = 'entry'

            @property
            def config_entries(self):
                raise AssertionError('Deprecated device API accessed')

        charger = object()
        namespace, hass = self.lookup(Device(), {'entry': {'charger': charger}})
        self.assertIs(await namespace['async_GetChargerFromDeviceID'](hass, 'device'), charger)

    async def test_missing_device_or_unloaded_entry_returns_none_for_services(self):
        for device in (None, SimpleNamespace(config_entry_id='unloaded')):
            namespace, hass = self.lookup(device, {})
            for name in ('async_GetDataStoreFromDeviceID', 'async_GetChargerFromDeviceID'):
                with self.subTest(device=device, helper=name):
                    self.assertIsNone(await namespace[name](hass, 'device'))


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    unittest.main(verbosity=2)
