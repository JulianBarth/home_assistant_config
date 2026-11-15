# Household-first charging and Next Trip

The November 2026 controller protects household battery energy in all charger
modes. Default and Next Trip permit household battery use only. Eco may also
use a bounded contribution that the conservative household/PV model identifies
as available. Manual home-battery charging, grid interlocks, reserve recovery
and the Ortsnetz coordinator retain priority.

## Next Trip in Home Assistant

The **Next Trip** card is available on Overview and Charging:

1. Choose **Ready by**, using local charger time.
2. Enter **Energy to add** in kWh, or select 5, 10, 20 or 30 kWh.
3. Check the today/tomorrow summary and press **Set Next Trip**.

This requests added energy, not the car's final SoC. Wattpilot receives Wh
through its native energy control. The request confirms both energy and the
charger's native departure-time property before selecting Next Trip mode.
The charger returns to Eco after its Next Trip target. **Use Eco** also cancels
the active Next Trip mode. Car authentication and the vehicle's own charge
limit still apply. The native deadline is a time of day: a time already passed
means its next occurrence, not an arbitrary future date.

The installed Wattpilot service overlay uses local seconds since midnight
for `ftt`. It does not convert through a Unix timestamp or add an hour based on
the automatic DST-mode selection. It verifies property readback and emits
`wattpilot_next_trip_applied`; the UI shows the last confirmed deadline.
`tools/wattpilot-next-trip.patch` applies to the verified installed
`0.4.0+local.2` baseline, producing `0.4.0+local.3`. The existing connection
repair is preserved. The overlay tests cover time boundaries, automatic DST
modes, reapplication, invalid requests, failed writes and missing confirmation.

## Car battery protection

- Default/Next Trip protection arms when the car is plugged in, before charging
  power arrives. Real power also engages protection in Eco. A 45-second delayed
  release spans brief pauses; there is no three-minute startup qualification.
- The battery allowance follows the smaller of instantaneous and smoothed
  household demand, with 5% measurement allowance. When household load falls,
  its former allowance is not left available to the car.
- Eco adds at most 1,500 W and no more than the remaining loan energy spread
  over an hour. The loan is reduced as SoC falls after a model snapshot.
  Stale forecasts/model data, exhausted budget, manual or forced battery charging,
  grid uncertainty and disabled controls remove the extra contribution.
- The model reserves conservative household demand through solar recovery,
  the configured battery reserve and **at least 700 Wh** of planning buffer.
  Passive PV charging remains available under an active discharge limit.
- Wattpilot's independent **Discharge PV battery** setting is disabled while
  smart car control is enabled. Native Eco and HA Boost then share HA's bounded
  inverter allowance. The exposed native switch must be enabled in the entity
  registry; deployment verifies this prerequisite.
- A one-time migration sets the planning buffer to 700 Wh and battery-fed
  Boost current to 6 A. It initializes Next Trip to 20 kWh / 07:00 without
  activating a trip. Later restarts preserve user choices. The existing 40%
  effective Boost floor remains a separate lower bound, not an overnight target.

All automatic battery register work goes through the existing queued battery
coordinator. The watchdog requests reconciliation instead of starting a second
writer. While car protection is active, reconciliation occurs every ten seconds;
each dynamic-limit write requests immediate register readback. Repeated ticks
retry from current states, and a short queue avoids replaying stale target
values. Hardware/safety checks still run at execution time. This does not prove
zero transient energy transfer during communications faults.

## Buying energy for the home battery

The pure Python model plans household dispatch over up to 24 hours of contiguous
published quarter-hour tariffs. It includes current stored energy, chronological
conservative PV, household demand, finite battery capacity, charging/discharging
power, efficiencies, wear, and a 0.5 ct/kWh uncertainty margin. Its storage grid
uses 50 Wh increments. Battery export is excluded and unused terminal energy
receives no speculative value. The configured reserve is outside dispatchable
storage. Export valuation defaults to zero until a verified value is supplied.

Only the modeled profitable quantity for the current interval can raise the
positive-price charging target, and the earlier cheaper-tariff bridge cap still
applies. Published coverage shorter than one hour does not authorize speculative
charging. A tariff change invalidates a plan priced for a different interval
until the next model update. Manual charging and protective reserve recovery
remain independent. The established negative-price fill policy remains explicit.

The plan is a bounded forecast optimization, not measured savings. It does not
include vehicle energy in household demand. Forecast errors, power-estimation
errors and operating limits can change the achieved result.

## Evidence and validation

Schema 3 snapshots include charger mode, HA/native Boost state, remaining loan,
actual/requested discharge limits, connection energy, the economic plan, and
periodic published-price and normalized PV-forecast vintages. Car protection
adds minute-by-minute snapshots while active. Connection energy
is a since-plug-in counter; it must not be added repeatedly as session energy.

Offline scenarios exercise production templates and action ordering, zero-budget
Eco charging, pre-armed non-Eco protection, falling household loads, stale budgets,
grid/manual interlocks, kWh/Wh conversion, charger confirmation, and purchase
quantity under existing storage, solar, tariff gaps and small spreads.

Deployment records and private rollback material are under ignored
`diagnostics/2026-11-15/charging-upgrade/`. Live verification must additionally
check Home Assistant's configuration, fresh model/log data, native setting and
time readback, and dashboard controls at desktop and phone sizes.
