"""Conservative migration of a confirmed, uninstalled HACS duplicate."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from repair_hacs_catalog import repair_catalog


class HacsCatalogRepairTests(unittest.TestCase):
    def catalog(self):
        return {'version': 1, 'minor_version': 1, 'key': 'hacs.repositories', 'data': {
            '1374033446': {'full_name': 'Joery/hass-afvalhulp', 'category': 'integration', 'new': True},
            '1453745002': {'full_name': 'Joery/hass-afvalhulp', 'category': 'integration', 'new': True},
            'other': {'full_name': 'hacs/integration', 'installed': True, 'installed_version': '2.0.5'}}}

    def test_duplicate_fails_the_same_unique_name_invariant_as_hacs(self):
        original = self.catalog()
        names = [value['full_name'].casefold() for value in original['data'].values()]
        self.assertLess(len(set(names)), len(names))
        fixed = repair_catalog(original, '1453745002')
        names = [value['full_name'].casefold() for value in fixed['data'].values()]
        self.assertEqual(len(names), len(set(names)))
        self.assertNotIn('1374033446', fixed['data'])
        self.assertIn('1453745002', fixed['data'])

    def test_never_mutates_input_or_unrelated_metadata(self):
        original = self.catalog()
        before = copy.deepcopy(original)
        fixed = repair_catalog(original, '1453745002')
        self.assertEqual(original, before)
        self.assertEqual(fixed['data']['other'], original['data']['other'])
        self.assertEqual(fixed['version'], original['version'])
        self.assertEqual(fixed['data']['1453745002'], original['data']['1453745002'])

    def test_any_installed_duplicate_requires_manual_review(self):
        for key in ('1374033446', '1453745002'):
            for flag, value in [('installed', True), ('installed_version', '1.0'),
                                ('installed_commit', 'abc'), ('new', False)]:
                original = self.catalog()
                original['data'][key][flag] = value
                with self.subTest(key=key, flag=flag), self.assertRaises(ValueError):
                    repair_catalog(original, '1453745002')

    def test_wrong_canonical_id_or_missing_record_cannot_delete_data(self):
        for canonical in ('1374033446', '123', '', None):
            with self.subTest(canonical=canonical), self.assertRaises(ValueError):
                repair_catalog(self.catalog(), canonical)
        original = self.catalog()
        del original['data']['1453745002']
        with self.assertRaises(ValueError):
            repair_catalog(original, '1453745002')

    def test_case_variants_are_duplicates_but_a_different_repository_is_rejected(self):
        original = self.catalog()
        original['data']['1374033446']['full_name'] = 'joery/HASS-afvalhulp'
        self.assertNotIn('1374033446', repair_catalog(original, '1453745002')['data'])
        original['data']['1374033446']['full_name'] = 'someone/another-repository'
        with self.assertRaises(ValueError):
            repair_catalog(original, '1453745002')

    def test_repeat_application_is_safe(self):
        fixed = repair_catalog(self.catalog(), '1453745002')
        self.assertEqual(repair_catalog(fixed, '1453745002'), fixed)
