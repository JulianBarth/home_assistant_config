"""Published-tariff deferral and actual production target integration."""
import ast
from datetime import timedelta
import unittest

from test_battery_control import SENSORS
from test_operational_fixes import TemplateRig, attach_year_model
from test_seasonal_model import settings
from seasonal_model import build_model, instant


def priced(when='2026-10-27T21:30:00+01:00', cheaper_after=1):
    data = settings(when, peak=0)
    start = instant(when)
    data['prices'] = [dict(startsAt=(start + timedelta(minutes=15*i)).isoformat(),
                           total=.4758 if i < cheaper_after else .40)
                      for i in range(100)]
    return data


class PriceBridgeTests(unittest.TestCase):
    def test_high_soc_topup_waits_for_imminent_cheaper_price(self):
        data = priced()
        data.update(soc=55, safety_margin_wh=0)
        battery = build_model(data)['battery']
        self.assertEqual(battery['price_bridge_status'], 'cheaper_slot_bridge')
        self.assertLess(battery['price_bridge_target'], data['soc'])
        self.assertEqual(battery['next_cheaper_at'], '2026-10-27T21:45:00+01:00')
        # Retain the demand target; cap only the discretionary price decision.
        self.assertEqual(battery['calculated_target'], 100)

    def test_bridge_includes_risk_demand_efficiency_buffer_and_ramp_time(self):
        data = priced(cheaper_after=8)
        data.update(day_rate=1000, sleep_hour=24, safety_margin_wh=0)
        battery = build_model(data)['battery']
        # 2.25 h at 1000 W / .95 plus a 700 Wh storage-side buffer.
        self.assertEqual(battery['price_bridge_target'], 46)
        self.assertEqual(battery['price_bridge_required_wh'], 2368)

    def test_missing_conflicting_or_gapped_prices_do_not_invent_a_window(self):
        for variant in ('missing', 'gap', 'conflict', 'nan', 'naive', 'bool'):
            data = priced(cheaper_after=4)
            if variant == 'missing': data['prices'] = []
            if variant == 'gap': data['prices'].pop(2)
            if variant == 'conflict':
                data['prices'].append(dict(data['prices'][2], total=.3))
            if variant == 'nan': data['prices'][2]['total'] = 'nan'
            if variant == 'bool': data['prices'][2]['total'] = False
            if variant == 'naive': data['prices'][2]['startsAt'] = '2026-10-27T21:00:00'
            with self.subTest(variant=variant):
                battery = build_model(data)['battery']
                self.assertEqual(battery['price_bridge_target'], 100)
                self.assertIsNone(battery['next_cheaper_at'])

    def test_no_material_drop_and_negative_current_price_keep_fill_policy(self):
        for current, later in ((.40, .399), (-.02, -.03)):
            data = priced()
            for i, row in enumerate(data['prices']):
                row['total'] = current if i == 0 else later
            self.assertEqual(build_model(data)['battery']['price_bridge_target'], 100)

    def test_clock_change_preserves_the_two_0230_intervals(self):
        data = priced('2026-10-25T02:30:00+02:00', cheaper_after=4)
        battery = build_model(data)['battery']
        self.assertEqual(battery['next_cheaper_at'], '2026-10-25T02:30:00+01:00')
        self.assertGreater(battery['price_bridge_required_wh'], 320)

    def test_capacity_limit_and_missing_pv_cannot_remove_bridge_need(self):
        data = priced(cheaper_after=80)
        data.update(forecast=[], forecast_updated_at='unknown')
        self.assertEqual(build_model(data)['battery']['price_bridge_target'], 100)

    def test_payload_prices_and_all_percentile_tiers_use_cap(self):
        rig = TemplateRig('2026-10-27T21:30:00+01:00')
        data = priced()
        rig.attrs[('sensor.tibber_cached_energy_prices', 'today')] = data['prices']
        model = attach_year_model(rig)
        self.assertEqual(model['battery']['price_bridge_status'], 'cheaper_slot_bridge')
        rig.states['sensor.tibber_cached_energy_prices'] = '.4758'
        rig.states['binary_sensor.battery_charging_is_profitable_enhanced'] = 'on'
        cap = model['battery']['price_bridge_target']
        for percentile in (0, 15, 40, 60):
            rig.states['sensor.tibber_energy_price_percentile_next_12_hours'] = str(percentile)
            with self.subTest(percentile=percentile):
                target = float(rig.render(SENSORS['Battery Optimization Data']['state']))
                self.assertLessEqual(target, cap)
                self.assertGreaterEqual(target, 15)
        debug = ast.literal_eval(rig.render(SENSORS['Battery Optimization Data']['attributes']['calculation_data']))
        self.assertIn('cheaper tariff', debug['decision_reason'])

    def test_manual_stop_target_and_emergency_recovery_ignore_economic_cap(self):
        rig = TemplateRig()
        rig.states.update({'input_boolean.manual_battery_charge': 'on',
                           'input_number.manual_charge_target_soc': '80',
                           'sensor.computed_target_soc': '25'})
        self.assertFalse(rig.truth(rig.render(SENSORS['Should Stop Charging']['state'])))
        rig.states.update({'input_boolean.manual_battery_charge': 'off',
                           'sensor.reading_energy_battery_soc_scaled': '900',
                           'sensor.computed_target_soc': '15',
                           'input_boolean.battery_charging_active': 'off',
                           'binary_sensor.tibber_cached_price_data_valid': 'off'})
        self.assertTrue(rig.truth(rig.render(SENSORS['Should Start Charging']['state'])))
