"""Aggregate private algorithm logs; no network requests or hardware writes.

Accounting v2 cycle totals are a gross daily-average tariff comparison, not net
savings. Observed later tariffs illustrate timing only: full historic published
price arrays and PV forecast vintages are not available for an executable replay.
"""
import argparse
from collections import Counter
from datetime import timedelta
import json
from pathlib import Path

from backtest_seasonal_model import backtest
from seasonal_model import instant, iter_log_records, number


def assess(records, start, end):
    selected, history = [], []
    for record in records:
        try:
            when = instant(record['ts'])
            if when < instant(end):
                history.append(record)
            if instant(start) <= when < instant(end):
                selected.append(record)
        except (KeyError, TypeError, ValueError):
            continue
    periodic = sorted((r for r in selected if r.get('trigger') == 'periodic'),
                      key=lambda r: instant(r['ts']))
    # A delayed duplicate outcome must not double-count a cycle.
    cycles = {r['started']: r for r in selected
              if r.get('event') == 'charge_cycle_summary'
              and r.get('accounting_version') == 2 and r.get('started')}
    kwh = sum(r['kwh'] for r in cycles.values())
    cost = sum(r['cost_eur'] for r in cycles.values())
    valid_soc = [float(r['soc']) for r in periodic
                 if number(r.get('soc'), None, .01, 100) is not None]
    solar = [r for r in selected if r.get('event') == 'solar_forecast_vs_actual'
             and number(r.get('forecast_kwh'), None, .01, 1000) is not None
             and number(r.get('actual_kwh'), None, 0, 1000) is not None]
    timing = []
    for r in selected:
        if (r.get('trigger') != 'charging_flag_changed'
                or not r.get('flags', {}).get('charging')
                or r['flags'].get('manual')):
            continue
        when = instant(r['ts'])
        later = next((p for p in periodic
                      if when < instant(p['ts']) <= when + timedelta(hours=4)
                      and p.get('sensors', {}).get('price_data_valid') is True
                      and p.get('price_ct', 999) <= r.get('price_ct', 0) - .5), None)
        if later:
            timing.append(dict(started=r['ts'], soc=r['soc'], target=r['target'],
                               price_ct=r['price_ct'],
                               observed_lower_at=later['ts'],
                               observed_lower_price_ct=later['price_ct'],
                               minutes_until=round((instant(later['ts']) - when).total_seconds()/60)))
    # Preserve earlier observations for rolling-origin fitting; only validation
    # nights are restricted by start/end. Complete nights naturally omit gaps.
    return dict(
        start_inclusive=start, end_exclusive=end, records=len(selected),
        periodic_samples=len(periodic), invalid_soc_samples=len(periodic)-len(valid_soc),
        minimum_valid_periodic_soc=min(valid_soc, default=None),
        samples_soc_at_least_95=sum(s >= 95 for s in valid_soc),
        decisions=dict(Counter(r.get('decision', 'missing') for r in periodic)),
        completed_v2_cycles=len(cycles), grid_charge_kwh=round(kwh, 4),
        grid_charge_cost_eur=round(cost, 4),
        weighted_charge_price_ct=round(cost/kwh*100, 3) if kwh else None,
        gross_day_average_advantage_eur=round(sum(r['saved_eur'] for r in cycles.values()), 4),
        solar_days=len(solar),
        sunset_solar_mae_kwh=round(sum(abs(r['actual_kwh']-r['forecast_kwh']) for r in solar)/len(solar), 3) if solar else None,
        solar_note='Sunset updated forecasts; not the overnight planning forecast vintage.',
        demand_replay=backtest(history, start[:10]),
        retrospective_cheaper_price_examples=timing,
        limitations=__doc__.strip())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', nargs='+', type=Path)
    parser.add_argument('--start', required=True, help='Offset-aware inclusive timestamp')
    parser.add_argument('--end', required=True, help='Offset-aware exclusive timestamp')
    args = parser.parse_args()
    print(json.dumps(assess(list(iter_log_records(args.logs)), args.start, args.end), indent=2))
