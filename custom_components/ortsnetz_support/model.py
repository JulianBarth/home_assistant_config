"""Deterministic quotes. No I/O, location, credentials or hardware access."""
from __future__ import annotations
from datetime import datetime, timedelta
import math


def number(value, low=-math.inf, high=math.inf):
    if isinstance(value,bool):
        raise ValueError('Boolescher Wert ist kein Messwert')
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('Messwert fehlt oder ist nicht numerisch') from None
    if not math.isfinite(n) or not low <= n <= high:
        raise ValueError('Messwert außerhalb des gültigen Bereichs')
    return n


def stamp(value):
    d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('Zeitstempel ohne Zeitzone')
    return d


def tariff_segments(rows, start, end):
    """Require exact coverage; never extend a stale last price into the future."""
    by_time = {}
    for row in rows:
        at,price=stamp(row['startsAt']),number(row['total'],-5,10)
        if at in by_time and by_time[at]!=price:
            raise ValueError('Widersprüchliche Preise für dasselbe Intervall')
        by_time[at]=price
    points=sorted(by_time.items())
    cursor = start
    result = []
    for i, (at, price) in enumerate(points):
        # Tibber is explicitly configured for QUARTER_HOURLY in this installation.
        until = min(at + timedelta(minutes=15), points[i+1][0]) if i+1 < len(points) else at + timedelta(minutes=15)
        lo, hi = max(start, at), min(end, until)
        if hi <= lo:
            continue
        if lo > cursor:
            raise ValueError('Preisdaten decken den Zeitraum nicht vollständig ab')
        result.append(((hi-lo).total_seconds()/3600, price))
        cursor = hi
    if cursor < end or not result:
        raise ValueError('Preisdaten decken den Zeitraum nicht vollständig ab')
    return result


def bill(power_w, price, export_price):
    """Signed hourly grid bill: import cost minus export revenue."""
    return max(power_w, 0)/1000*price + min(power_w, 0)/1000*export_price


def battery_grid(power_w, eta_charge, eta_discharge):
    return power_w/eta_charge if power_w >= 0 else power_w*eta_discharge


def quote(x, direction, power_w=1000, minutes=15):
    """Short-session scenario versus keeping the current battery power constant.

    This counterfactual is an estimate, never a measured causal saving.
    Charge power is DC; discharge is self-consumption only, not forced export.
    """
    now = stamp(x['when'])
    minutes = number(minutes, 5, 30)
    power = number(power_w, 250, 2000)
    if direction not in ('charge', 'discharge'):
        raise ValueError('Keine aktive Batterieempfehlung')
    if not x.get('grid_ready') or not x.get('inverter_valid') or not x.get('master_on'):
        raise ValueError('Netz oder Batterieregelung nicht freigegeben')
    if x.get('manual') or x.get('car_busy'):
        raise ValueError('Manuelles Laden oder Fahrzeugladen hat Vorrang')
    age = number(x.get('telemetry_age'), 0, 30)
    rec_age = number(x.get('recommendation_age'), 0, 420)
    if x.get('recommendation') != direction:
        raise ValueError('Empfehlung hat sich geändert')
    capacity = number(x['capacity_kwh'], .1, 150)
    soc = number(x['soc'], .01, 100)
    floor = number(x['floor_soc'], 0, 100)
    eta_c = number(x['eta_charge'], .5, 1)
    eta_d = number(x['eta_discharge'], .5, 1)
    # AC grid charging is bounded by inverter AC rating, independently of WChaMax.
    power = min(power, number(x['ac_limit_w'], 1, 30000)*eta_c,
                number(x['dc_limit_w'], 1, 30000))
    grid = number(x['grid_w'], -100000, 100000)
    baseline = number(x['battery_w'], -30000, 30000)
    wear = number(x['wear_eur_kwh'], 0, 2)
    export = number(x['export_eur_kwh'], -5, 10)
    refill = number(x['reference_eur_kwh'], -5, 10)
    hours = minutes/60
    if direction == 'charge':
        room_dc = max(0, (95-soc)/100*capacity)
        power = min(power, room_dc*1000/hours)
        target = power
        stored_dc = power/1000*hours
        future_value = stored_dc*eta_d*refill
    else:
        room_dc = max(0, (soc-floor)/100*capacity)
        # House/PV net demand excluding the current battery effect.
        demand_ac = max(0, grid-battery_grid(baseline, eta_c, eta_d))
        power = min(power, demand_ac/eta_d, room_dc*1000/hours)
        target = -power
        stored_dc = -power/1000*hours
        future_value = stored_dc/eta_c*refill
    if power < 100:
        raise ValueError('Zu wenig Speicherplatz, Reserve oder Eigenverbrauch')
    delta_grid = battery_grid(target, eta_c, eta_d)-battery_grid(baseline, eta_c, eta_d)
    if (direction == 'charge' and delta_grid <= 0) or (direction == 'discharge' and delta_grid >= 0):
        raise ValueError('Der bestehende Betrieb stützt das Netz bereits mindestens so stark')
    segments = tariff_segments(x['prices'], now, now+timedelta(minutes=minutes))
    scenario_bill = sum(h*bill(grid+delta_grid, p, export) for h,p in segments)
    baseline_bill = sum(h*bill(grid, p, export) for h,p in segments)
    delta_bill = scenario_bill-baseline_bill
    throughput = abs(stored_dc)
    # Difference in stored energy versus the assumed unchanged baseline.
    delta_stored = (target-baseline)/1000*hours
    storage_value = delta_stored*(eta_d*refill if delta_stored >= 0 else refill/eta_c)
    wear_cost = (abs(target)-abs(baseline))/1000*hours*wear
    extra = delta_bill-storage_value+wear_cost
    # Conservative modeled budget: no future benefit is deducted. Conservative
    # refill uses the nonnegative reference price; no guaranteed monetary cap.
    budget = max(0, delta_bill)+max(0, -delta_stored)/eta_c*max(0,refill)+max(0,wear_cost)
    return dict(direction=direction, power_w=math.floor(power*10)/10, minutes=minutes,
                energy_kwh=round(throughput,4), grid_bill_delta_eur=round(delta_bill,4),
                estimated_extra_eur=round(extra,4), budget_eur=round(budget,4),
                reference_eur_kwh=refill, export_eur_kwh=export,
                eta_charge=eta_c, eta_discharge=eta_d, wear_eur_kwh=wear,
                baseline_battery_w=baseline, baseline_grid_w=grid,
                floor_soc=floor, initial_soc=soc,
                max_price_eur_kwh=max(p for _,p in segments),
                explanation='Modellvergleich mit unveränderter momentaner Batterieleistung; keine garantierten Mehrkosten.',
                expires_at=(now+timedelta(seconds=60)).isoformat())


def command_percent(power_w, register_base_w):
    """Convert DC watts using actual SunSpec WChaMax, not inverter AC rating."""
    return max(1, min(10000, math.floor(number(power_w,1,30000)/number(register_base_w,1,100000)*10000)))


def interval(previous, current):
    """Integrate left endpoint only while both samples are valid and gap <=30s."""
    seconds = (stamp(current['when'])-stamp(previous['when'])).total_seconds()
    if not (0 < seconds <= 30 and previous.get('valid') and current.get('valid')):
        return {'covered_seconds': 0, 'gap_seconds': max(0,seconds)}
    if previous.get('price') != current.get('price'):
        # Price changed inside the interval; don't attribute all seconds to
        # either tariff without knowing the exact boundary. Show a small gap.
        return {'covered_seconds':0, 'gap_seconds':seconds}
    hours = seconds/3600
    grid = number(previous['grid_w'])
    batt = number(previous['battery_w'])
    return dict(covered_seconds=seconds, gap_seconds=0,
                import_kwh=max(grid,0)/1000*hours,
                export_kwh=max(-grid,0)/1000*hours,
                battery_throughput_kwh=abs(batt)/1000*hours,
                grid_bill_eur=bill(grid,number(previous['price']),number(previous['export_price']))*hours)


def window_stats(samples, key, now, seconds=300):
    """Full trailing window, LOCF time weighting, bounded sampling gaps."""
    points = sorted((at, number(values[key])) for at,values in samples)
    cutoff = now-timedelta(seconds=seconds)
    if len(points)<2 or points[0][0]>cutoff or not 0 <= (now-points[-1][0]).total_seconds() <= 30:
        raise ValueError('Fünfminutenfenster noch nicht vollständig')
    if any((b[0]-a[0]).total_seconds()>30 for a,b in zip(points,points[1:])):
        raise ValueError('Lücke im Statistikfenster')
    area=0.;values=[]
    for i,(at,value) in enumerate(points):
        end=points[i+1][0] if i+1<len(points) else now
        span=(min(now,end)-max(at,cutoff)).total_seconds()
        if span>0:
            area+=value*span;values.append(value)
    values.append(points[-1][1])
    return {'min':min(values),'max':max(values),'avg':area/seconds}
