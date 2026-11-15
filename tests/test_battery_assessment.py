"""Assessment accounting boundaries and corrupt telemetry handling."""
import sys
from datetime import datetime, timedelta
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from assess_battery_performance import assess
from backtest_seasonal_model import backtest


class AssessmentTests(unittest.TestCase):
    def test_invalid_raw_power_excludes_the_whole_validation_night(self):
        start = datetime.fromisoformat('2026-10-23T22:00:00+02:00')
        rows = [dict(ts=(start+timedelta(minutes=15*i)).isoformat(), trigger='periodic',
                     inverter=dict(grid_w=0, ac_w=320, power_valid=True),
                     car=dict(wallbox_w=0)) for i in range(28)]
        self.assertEqual(backtest(rows, '2026-10-23')['2026-10']['nights'], 1)
        rows[13]['inverter']['power_valid'] = False
        self.assertEqual(backtest(rows, '2026-10-23'), {})

    def test_old_accounting_and_duplicate_cycles_are_not_added_to_v2(self):
        cycle = dict(ts='2026-10-23T08:00:00+02:00', started='cycle1',
                     event='charge_cycle_summary', accounting_version=2,
                     kwh=2, cost_eur=.8, saved_eur=.1)
        result = assess([cycle, cycle, dict(cycle, accounting_version=1, started='legacy')],
                        '2026-10-23T00:00:00+02:00', '2026-10-24T00:00:00+02:00')
        self.assertEqual(result['completed_v2_cycles'], 1)
        self.assertEqual(result['grid_charge_kwh'], 2)
        self.assertEqual(result['gross_day_average_advantage_eur'], .1)
        self.assertEqual(result['weighted_charge_price_ct'], 40)

    def test_invalid_timestamps_and_soc_do_not_become_reserve_breaches(self):
        result = assess([{}, dict(ts='broken'), dict(ts='2026-10-23T02:00:00+02:00',
                        trigger='periodic', soc=0)],
                        '2026-10-23T00:00:00+02:00', '2026-10-24T00:00:00+02:00')
        self.assertEqual(result['invalid_soc_samples'], 1)
        self.assertIsNone(result['minimum_valid_periodic_soc'])

    def test_exclusive_end_uses_real_instants_on_clock_change(self):
        rows = [dict(ts=t, trigger='periodic', soc=50) for t in
                ['2026-10-25T02:30:00+02:00', '2026-10-25T02:30:00+01:00']]
        result = assess(rows, '2026-10-25T02:00:00+02:00', '2026-10-25T02:30:00+01:00')
        self.assertEqual(result['periodic_samples'], 1)
