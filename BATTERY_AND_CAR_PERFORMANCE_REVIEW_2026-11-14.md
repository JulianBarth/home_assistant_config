# Battery and car charging review — 14 November 2026

The home-battery controller selects prices better than in late October. The
increase in grid charging is consistent with substantially lower solar output
and shorter days. Net financial savings remain unproven. Car protection largely
works once established in Default/Next Trip mode, but startup delays let some
battery energy reach the car. Native Eco charging can consume battery energy
outside Home Assistant's household-reserve budget.

This review applies the user's stated priorities: Default/normal car charging
should leave the home battery available for household use; Eco may use solar
and an affordable battery contribution, while preserving enough for the house.
No controller settings, software or hardware commands were changed.

## Evidence and comparison boundaries

Read-only collection recovered September and October archives plus the active
November log through **14 November, 22:53 CET**. There are 9,190 records with
valid timestamps; one undated legacy object was excluded. The main post-change
comparison is **31 October–13 November**, with all **1,344 expected quarter-hour
snapshots** present. Today's partial day is assessed separately.

The live model, consumer templates, automations, configuration and scripts all
matched the local files by SHA-256. The deployed model is the 30 October v1.1
release with the cheaper-tariff bridge cap. Before/after observations cannot
isolate that change from weather, household activity or market conditions.

Charge accounting uses version 2 completed-cycle summaries, deduplicated by
start time. Energy is estimated AC grid input to the home battery, excluding
solar and car charging. A cycle is assigned to the period in which it finishes;
individual daily totals can include energy charged before midnight.

## Weather, sunshine and season

| Observation | 19–29 Oct, before change | 31 Oct–6 Nov | 7–13 Nov |
|---|---:|---:|---:|
| Measured PV energy at sunset, mean/day | 19.02 kWh | 11.17 kWh | 8.89 kWh |
| Approximate daylight, mean/day | 10 h 24 min | 9 h 52 min | 9 h 30 min |
| Regional measured sunshine, mean/day | 3.82 h | 2.34 h | 1.52 h |
| Nearby mean temperature | 9.3 °C | 4.7 °C | 6.8 °C |
| Grid energy into home battery, mean/day | 3.65 kWh | 6.91 kWh | 6.99 kWh |

Across the two post-change weeks, PV output averaged **10.03 kWh/day**, 47% below
the earlier 19.02 kWh/day. Grid charging rose about 90%, to 6.95 kWh/day.
Eight of these fourteen days produced less than 6 kWh of logged PV energy,
compared with only one of the earlier eleven days. More grid charging is
therefore consistent with the changed solar supply; it is not evidence by
itself of worse control. The periods are too small and different for a causal,
weather-normalized savings claim.

Local astronomical daylight shortened from approximately **10 h 41 min on
19 October to 9 h 21 min on 13 November**. The clock change affects displayed
sunrise/sunset times, not this physical reduction. The model accounts for local
daylight and clock changes, consumes half-hour PV forecasts, and applies
conservative PV and household-demand assumptions. It does not infer available
PV from day length alone or add an unverified temperature/heating uplift.

Weather observations come from [DWD Metzingen](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/recent/tageswerte_KL_03278_akt.zip)
for temperature, approximately 6.7 km from the model coordinates, and
[DWD Stuttgart-Schnarrenberg](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/sun/recent/stundenwerte_SD_04928_akt.zip)
for sunshine, approximately 37.3 km away. These are provisional regional
observations; local fog, shading and roof conditions can differ. Missing daily
sunshine at Metzingen and Stuttgart-Echterdingen was not interpreted as zero.
The installation's own PV measurements are the more direct evidence of
available solar energy. Logged PV totals are sunset readings, not final midnight
meter totals. See the DWD descriptions for [daily weather](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/daily/kl/BESCHREIBUNG_obsgermany-climate-daily-kl_de.pdf)
and [hourly sunshine](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/hourly/sun/DESCRIPTION_obsgermany_climate_hourly_sun_en.pdf).

## Home-battery economics and behavior

| Completed cycles ending in period | Cycles | Grid input | Cost | Average paid | Gross advantage vs daily average |
|---|---:|---:|---:|---:|---:|
| 19–29 October | 22 | 40.20 kWh | €14.50 | 36.06 ct/kWh | +€0.12 |
| 31 October–6 November | 30 | 48.39 kWh | €22.44 | 46.38 ct/kWh | +€2.20 |
| 7–13 November | 27 | 48.90 kWh | €22.19 | 45.37 ct/kWh | +€3.19 |
| Post-change total, 31 October–13 November | 57 | 97.30 kWh | €44.63 | 45.87 ct/kWh | +€5.39 |

The post-change gross tariff advantage is **5.54 ct per input kWh**, compared
with 0.30 ct previously. Absolute purchase prices rose because market prices
were higher; the observed mean tariff rose from 39.38 to 51.44 ct/kWh.

The €5.39 is a purchase-price comparison, not measured savings. For sensitivity,
using the controller's assumed **90% round-trip efficiency** and configured
**2 ct/input-kWh wear allowance**, with discharge valued at the same daily-average
benchmark, gives **−€1.56** for the two weeks:

`0.90 × €50.0197 − €44.6322 − 0.02 × 97.297 kWh = −€1.5604`

This is an illustrative calculation, not evidence of an actual €1.56 loss.
Displacing expensive peak consumption could produce a better result. The
corresponding average break-even displaced tariff is approximately
**53.19 ct/kWh**. The current profitability check uses a future peak price;
it does not prove that enough household demand occurs at that price to justify
the full charge quantity. PV displacement and export opportunity cost are not
included in this sensitivity calculation.

Other observations:

- **Less time nearly full:** SoC at least 95% fell from 43.3% of valid periodic
  observations to 21.3%; median SoC fell from 93% to 65%. This is consistent with
  less stockpiling, but lower solar production also contributes.
- **Reserve recovery operated:** events captured **9% on 2 November at 10:06**
  and **9% on 10 November at 19:16**. Charging restored 15% at approximately
  10:15 and 19:26 respectively. A strict 15% floor was not maintained: the
  implemented emergency trigger is below configured reserve minus five points.
  Quarter-hour minima alone would miss both 9% readings.
- **Many short runs:** median charging duration was approximately 15 minutes;
  13 of 57 runs lasted under 10 minutes. These are controller sessions, not full
  battery-equivalent cycles. Some are expected small bridge top-ups; their
  frequency merits review before adding more aggressive charge behavior.
- **Bridge cap was active:** 1,239 of 1,344 snapshots identified a cheaper
  published slot; SoC already covered that bridge in 1,050. Eighty snapshots
  had insufficient contiguous tariff coverage and fell back to the existing
  policy. Current tariff validity was true in every periodic sample.
- **Timing evidence improved:** starts followed within four hours by a sampled
  price at least 0.5 ct cheaper fell from 15/22 to 10/57. This is descriptive:
  the later starts include necessary reserve/bridge charging, and five-minute
  model updates can lag tariff boundaries. It is not a count of wasted charges.

## Forecast performance

Sunset forecast MAE was **3.55 kWh** across the fourteen post-change days,
improving from 5.81 kWh in the first week to 1.30 kWh in the second. Large
weather misses remain relevant: on **2 November**, the updated forecast was
16.31 kWh versus 5.30 kWh measured; on **5 November**, it was 11.73 kWh versus
23.41 kWh measured. These sunset forecasts are not the vintages used for earlier
overnight decisions, so they cannot establish overnight planning accuracy.

Rolling-origin replay on six complete eligible November nights gave adaptive
mean household-demand MAE **411 Wh**, versus **455 Wh** for the flat 320 W prior.
The conservative path was **482 Wh**. All three underpredicted by more than
700 Wh once. An additional eligible 31 October night had a larger miss under
all three methods. These are small, selected samples excluding incomplete or
car-active validation nights; they do not validate the whole winter.

At collection, the default-settings replay accepted 3,198 historical samples
and had enough coverage to learn all 48 weekday/weekend hourly groups. The
earlier October daytime-coverage limitation has therefore improved. Seven
post-change periodic samples had invalid raw power and were excluded from
eligible learning/validation.

## Car charging against the user's priorities

The structured logs show active car charging on **11 November** and **14
November** during the assessed recent period. No custom boost or cheap-grid
start events occurred after 30 October. This does not mean the car never
charged: native Wattpilot charging is visible in power and mode history.

To resolve mode and startup behavior, authenticated Home Assistant History
exports supplied **125,387 records for 11 November** and **55,154 for 14 November**,
covering mode, EV power, battery power/SoC, house load, discharge limits and boost
controls. All times below are CET.

| Observed mode/session | Approximate EV energy in export | Battery discharge beyond household load | Assessment |
|---|---:|---:|---|
| Next Trip, 11 November | 41.62 kWh | 0.45 kWh | Protection works once engaged; startup gaps drain the battery into the car |
| Default, 14 November, 10:38–12:50 | 18.54 kWh | 0.05 kWh | Broadly matches household-only battery use, with small transients |
| Eco, 14 November, from 12:50 | 9.77 kWh | 1.81 kWh | Uses battery energy outside the HA household-reserve loan budget |

These are power-history estimates. Battery discharge is estimated from the
inverter balance, not a dedicated calibrated battery meter. To avoid attributing
household use to the car, estimated excess is
`min(EV power, max(0, battery discharge − max(house load, smoothed house load)))`.
States are carried forward at two-second intervals. One-, seven- and ten-second
sampling gives approximately 1.81–1.82 kWh for Eco and 0.053–0.055 kWh for
Default. Attribution remains approximate because sensor updates are asynchronous
and conversion losses are not independently measured.

### Normal/Default and Next Trip

Next Trip is also treated as non-Eco by the existing protection. On 11 November,
two clear excess-discharge intervals occurred at approximately **02:00:28–02:02:18**
and **03:01:20–03:04:04**, with peak excess around **5.4 kW**. They align with
the delay before the car-charging protection gate becomes active. Across the
export, that gate changed 34 times; charging-state interruptions can repeatedly
reset its three-minute qualification period.

Today's established Default session discharged approximately 2.34 kWh from the
home battery while the car was active, but almost all was within concurrent
household demand. A drop in battery SoC during car charging does not by itself
mean the car is draining it. Four watchdog records today nevertheless show
actual discharge-rate settings approximately 6.8–7 percentage points above
newly requested limits. Thus the requirement is mostly met in steady operation,
with imperfect transient enforcement.

### Eco and household reserve

On 14 November, native Eco charging ran while **HA's battery-loan budget was
zero, boost viability was off, and the Wattpilot Boost switch was off** throughout
the detailed export. Despite this, battery discharge exceeded household demand
by more than 500 W for approximately **67 minutes in aggregate**, including
continuous intervals of roughly 11–21 minutes. At 15:30, the structured snapshot
showed car power 5.21 kW, battery discharge 3.38 kW and household demand 0.96 kW.

The estimated 1.81 kWh contribution beyond household demand is material relative
to the 10 kWh battery. It does not prove an eventual reserve breach: PV also
recharged the battery during the afternoon. It **does** show that the custom
loan calculation is not a comprehensive limit on native Eco behavior.

The cause visible in the configuration is that the discharge-protection gate
requires a non-Eco mode. Eco operation therefore normally releases the inverter
to unrestricted household discharge; the custom boost budget only gates boosts
initiated by HA. Native Wattpilot Eco can still draw battery energy during
surplus-tracking/phase-control behavior. The stored 40% boost cutoff cannot be
assumed to govern an inactive boost's native Eco charging.

The stored safety margin for surplus calculations is **0 Wh**, extra surplus
discharge allowance **0 W**, and boost current **16 A**. The effective boost
floor is 40% from a 30% minimum plus 10-point load margin. These are checkpoint
settings, not proof that an HA boost ran; none did in this recent period.

## Runtime reliability and next priorities

The available runtime log contains repeated Modbus mismatched/late replies and
one read timeout during the completed post-change period. It also records
**184 “Set Dynamic Discharge Limit: Already running” warnings**, mostly on
11 November, plus another twenty on 14 November. A saved checkpoint later shows
the script off, with no current execution. The warnings warrant tracing; they
do not alone prove the battery supplied the car. The four drift records today
are separate evidence of delayed limit tracking. No changed-model or related
template runtime exception was found in the reviewed post-change log entries.

Recommended order of further work:

1. **Make the household-reserve budget apply to native Eco charging.** Coordinate
   Wattpilot behavior and inverter limits so an inactive HA boost cannot bypass
   the permitted battery contribution. Validate across phase changes and clouds.
2. **Close non-Eco startup/requalification gaps.** Use sustained real charging
   power alongside charger status, preserving existing grid and manual-control
   gates. Investigate long-running discharge-limit calls and verify actual
   register response before changing timing.
3. **Evaluate charge quantity against consumption at future tariffs.** Retain
   weather/PV uncertainty and household reserve; a single expensive future slot
   is insufficient justification for a large purchase.
4. **Improve evidence for the next review.** Log charger mode, native boost and
   HA flags, household budget, actual discharge limit, forecast vintage and
   published tariff schedule alongside decisions. Record per-session EV energy
   separately from the since-plug-in counter. Measure net economics using
   discharge timing, losses and PV opportunity cost.

## Reproduction and files

Private source snapshots, downloaded DWD archives, CSV exports and analysis
outputs are under ignored `diagnostics/2026-11-14/battery-review/`.

```sh
python3 diagnostics/2026-11-14/battery-review/analyze.py
python3 diagnostics/2026-11-14/battery-review/weather_context.py
python3 diagnostics/2026-11-14/battery-review/analyze_car.py
python3 -m unittest discover -s tests -p test_battery_assessment.py
```

The four existing assessment checks pass. No controller code was edited and
no charge, discharge, mode change, restart or deployment was initiated.
