# Running the project tests

`test_charging_policy.py` exercises household-first Default/Next Trip and Eco
protection, execution ordering, native request units and confirmations, and
quantity-aware economic dispatch. `tools/test_wattpilot_next_trip.py` checks
the installed departure-time service overlay, including DST and failed readback:

```sh
python3 tools/test_wattpilot_next_trip.py /path/to/custom_components/wattpilot
```

From the project root, create an isolated environment and install the
dependencies pinned in `requirements.txt`:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tests/requirements.txt
.venv/bin/python -m unittest discover -s tests -v
node --test tests/test_energy_flow.cjs
```

The tests run locally without contacting Home Assistant or changing hardware.
They render production YAML templates, simulate control action sequences and
exercise logger concurrency using temporary files. The action harness checks
that intermediate charge/discharge register values form a valid power window.
Dashboard tests check templates, availability and energy-flow scenarios.

`test_control_edge_cases.py` adds control transitions, reserve recovery, raw SOC
loss with a stale validity flag, invalid SOC/target ranges, and discharge
fallback power balances including balcony generation. The iterative review in [`BUG_REVIEW.md`](../BUG_REVIEW.md) covers corrected
raw-SoC loss, invalid manual targets, setup cancellation and timeout boundary
handling. The expanded suite passes without expected-failure markers.

`GridUncertaintyTests` also reproduces inverter sleep (inverter 0 Hz, meter
50 Hz) through frequency selection, grid classification and manual-wallbox
permission. It covers invalid sources, retained island priority, abnormal
frequency, and the meter's verified SunSpec register mapping.

The harness is deliberately smaller than Home Assistant. Passing tests do not
replace its configuration check, observation of fresh live telemetry, or a
physical backup-power test.

`test_usage_forecast.py` checks private historical input recovery, filtering,
deduplication and chronological holdout isolation. `test_seasonal_model.py`
checks Reutlingen's annual solar calendar, leap years, actual elapsed time over
DST transitions, recent-demand learning and fallback, half-hour PV units and
forecast freshness, pre-sunrise reserves and the actual production command
payload and shared YAML consumers. See `YEAR_ROUND_MODEL.md` for evidence,
deployment scope and the distinction between scenario tests and winter data.

Run only the new ongoing-charge scenarios:

```sh
.venv/bin/python -m unittest discover -s tests -p test_control_edge_cases.py -k RunningChargeTelemetryTests -v
```

The validity-flag recovery case bounds the original reproduction: it showed a
raw-versus-derived telemetry gap, not a demonstrated permanent live failure.

The separate Wattpilot helper tests run against an extracted installation:

```sh
python3 tools/test_wattpilot_connection.py /path/to/custom_components/wattpilot
```

All **22 connection/initialization tests** pass against the repaired v0.4.0
build, covering new clients, existing-client reconnects and initialization reset
on a fresh hello. The source patch
is `tools/wattpilot-connection-repair.patch`; see `WATTPILOT_REPAIR.md` for the
installation baseline and application instructions.

`tools/test_wattpilot_runtime.py` adds nine offline regressions for firmware
announcements, diagnostics running outside the event loop, and charger device
lookup using the current Home Assistant API. Run against an extracted install:

```sh
.venv/bin/python tools/test_wattpilot_runtime.py /path/to/custom_components/wattpilot
```

The matching `tools/wattpilot-runtime-repair.patch` applies to the installed
v0.4.0 overlay after the connection and Next Trip repairs. See
`BUG_REVIEW_2026-11-15.md` for the failing baseline, successful patch replay,
remaining log findings and deployment boundary.

The follow-up adds execution-time grid-loss tests for Next Trip, reload-entry
resolution, strict departure readback and disconnect handling (11 native
departure tests total). Six `test_hacs_catalog_repair.py` tests cover the
confirmed uninstalled Afvalhulp catalog duplicate, preserving installed entries
and unrelated metadata. The runtime patch now produces `0.4.0+local.4` from
the installed Next Trip overlay `0.4.0+local.3`.

Four additional identity tests cover the ENTSO-e sensor-domain correction,
including all nine sensor descriptions and unchanged unique/device IDs:

```sh
.venv/bin/python tools/test_entsoe_domain.py /path/to/custom_components/entsoe
```

`tools/entsoe-domain-repair.patch` applies to v0.7.5 and produces the local
`0.7.5+local.1` overlay. Live registry comparison checks that existing entity IDs
and customized names remain unchanged.

`DischargeCommandBoundaryTests` covers delayed watchdog execution after master-off
and rejects invalid percentages before Modbus register conversion.

The 18 October follow-up adds grid/battery telemetry independence, finite SoC
validation, execution-time charge/hold permission, and simultaneous car/battery
reserve recovery. The reserve scenario runs actual production decisions and
register actions from 9% through the 15% target, retaining manual Default and
car discharge protection. Capacity checks reject invalid load readings and lost
upstream power even when a derived house estimate remains numeric. Signed
import/export readings remain supported; the two tariff sensors intentionally
use EUR/kWh and Cent/kWh and are compared after conversion.

`DiagnosticReloadTests` reproduces the two live errors caused by missing entity
check attributes during reload, verifies an unavailable-data message instead of
an exception or false all-clear, and retains normal healthy/problem reports.

`test_price_bridge.py` covers conservative charging caps until published cheaper
tariffs, gaps/conflicts, negative prices, the repeated DST hour and production
payload/target wiring. `test_battery_assessment.py` checks corrected-accounting
selection, cycle deduplication, invalid telemetry and timestamp boundaries.
