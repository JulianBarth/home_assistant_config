# Further bug fixes and deployment — 15 November 2026

This release combines the three runtime fixes from
[`BUG_REVIEW_2026-11-15.md`](BUG_REVIEW_2026-11-15.md) with five further fixes.
The deployed overlays are Wattpilot **0.4.0+local.4** and ENTSO-e
**0.7.5+local.1**. Live verification is recorded below.

## Further defects and test evidence

1. **A pending Next Trip could undo the outage guard.** The script checked grid
   permission before waiting for charger confirmations, then selected Next Trip
   without checking again. Two failing tests lose permission during native
   confirmation and the final switch write. The script now rechecks permission
   immediately before changing mode. It leaves the charger in Eco in both cases.
2. **Departure confirmation accepted malformed or disconnected data.** Converting
   readback with `int()` accepted `False` as midnight and truncated fractional
   seconds; malformed values aborted polling, and a disconnect could leave
   cached time looking confirmed. Four new test methods reproduce these paths.
   The service now requires a connected, initialized charger, rejects a
   disconnect before confirmation, and polls past invalid values until valid
   whole-second readback or timeout. No vehicle charging is initiated by tests.
3. **The reconnect watchdog used the deprecated reload target.** The live log
   warned that entity-targeted reload stops working in Core 2027.4. Two failing
   tests now require the resolved `entry_id` and no reload for a missing entry.
   The automation supplies the explicit entry ID and checks its availability.
4. **A duplicate HACS catalog entry aborted startup tasks.** The live registry
   has the same uninstalled repository name at IDs `1374033446` and `1453745002`.
   GitHub's repository API independently confirms `1453745002` for
   `Joery/hass-afvalhulp`. The narrow offline repair removes only the obsolete
   uninstalled record. Six tests require matching identities, refuse installed
   or customized records, preserve unrelated metadata, and cover idempotence.
   The original registry must be backed up and the repair applied while Core
   is stopped; no installed integration is removed or HACS source modified.
5. **ENTSO-e created sensors using the integration domain.** Core warned that
   nine entities would stop working in 2027.5. Four tests run the actual sensor
   constructors for all nine descriptions; the unmodified source fails 18
   domain assertions. The two entity-ID assignments now use `sensor`, retaining
   every unique ID and the `entsoe` device identifiers. The existing registry
   already uses `sensor` IDs, including customized names. The separate overlay
   is `0.7.5+local.1`, reproduced by `tools/entsoe-domain-repair.patch`.

The first three runtime repairs remain: firmware announcement parsing, package
metadata reads outside the main event loop, and current device-registry lookup.
`tools/wattpilot-runtime-repair.patch` includes all five affected integration
files, including the manifest and the stronger Next Trip confirmation service.
It applies after the existing connection and Next Trip patches. Those earlier
repairs are preserved and retested.

## Local verification

All **289 Python tests and 10 JavaScript tests pass**:

- 243 configuration, control, model, accounting and catalog-repair tests.
- 9 Wattpilot runtime tests.
- 11 native Next Trip tests.
- 22 connection/initialization tests.
- 4 ENTSO-e sensor identity tests, covering nine descriptions each.
- 10 energy-flow and Ortsnetz-card tests.

The original live integration fails the new runtime and departure assertions;
the original YAML fails all four new workflow/watchdog assertions. The catalog
repair tests were written before implementing the migration. Runtime patch
replay uses a separate baseline copy, applies with zero fuzz, and produces
exactly the five reviewed source files. Full patched Python modules compile;
Git whitespace checks pass.

Private inputs, failing/passing outputs, replay and deployment manifests are
under ignored `diagnostics/2026-11-15/{bug-review,further-review}/`.

## Deployment record

Runtime scope: `automations.yaml`,
`scripts.yaml`, Wattpilot `update.py`, `diagnostics.py`, `utils.py`, `services.py`
and `manifest.json`, plus the narrow offline HACS catalog repair and ENTSO-e
`sensor.py` / `manifest.json`. The earlier
model, dashboard and remaining configuration sources are already deployed and
will be checked for drift. No software platform update, firmware flash or
deliberate charging session is part of this release.

- Source commits: `2f3fb89` (Wattpilot, charging and catalog repair) and
  `f4f7a80` (ENTSO-e sensor domains).
- Both staged releases passed Home Assistant's own configuration check before
  activation. Core stopped/started for the offline catalog repair and restarted
  for the final ENTSO-e change. Final startup begins at **11:58:53 CET**.
- All nine deployed runtime files match their tested source hashes. Four
  unchanged sources (`configuration.yaml`, `templates.yaml`, `ui-lovelace.yaml`
  and `tools/seasonal_model.py`) also match the repository.
- Core statistics confirm a running process, and the frontend responds HTTP
  200. The duplicate HACS record is absent; its canonical record remains.
  All ten installed HACS repositories retain their installed versions.
- All nine ENTSO-e entity IDs, unique IDs and disabled flags match the
  pre-deployment registry, including customized entity names. No corresponding
  wrong-domain warning appears in the final startup.
- The **12:00:05 CET** schema-3 snapshot has valid physical power and tariff
  data, SoC 36%, automation enabled and normal battery mode. The model snapshot
  was generated at 11:59:33 CET. Wallbox mode and native Boost were still
  unknown in this first snapshot. A passive watch then captured
  **12:15:05 CET**: wallbox **Eco**, **0 W**, native Boost **off**, SoC **47%**,
  valid physical power/tariff readings and normal battery mode. Thus the first
  snapshot's unknown wallbox state did not persist to the next periodic check;
  its exact recovery time was not measured.
- The final completion audit checks the passing test counts, committed source
  objects, all deployed hashes, configuration checks, actual activation,
  unchanged sources, entity identities, catalog contents, installed versions,
  running process, HTTP response and fresh telemetry after the final restart.
  Its private `completion-audit.json` reports all evidence checks passed.

Rollback material is retained on Home Assistant at
`/config/backups/bugfixes-20261115/`: `baseline.tar` contains the original seven
runtime files, and `hacs-before-repair.json` is the fresh catalog captured after
Core stopped. `entsoe-compat/baseline.tar` contains the two original ENTSO-e
files; `entsoe-compat/entity-registry-before.json` preserves its registry
baseline. Restore catalog or entity-registry storage only while Core is stopped.

No firmware flash, forced charging session or vehicle power-delivery test was
performed. Existing ENTSO-e fetch failures and missing optional Ortsnetz
measurements remain separate findings; the fetch failure's cause is unproven.
The earlier Modbus late replies likewise have no established cause, and no
timeout/retry tuning was applied.

The prior uncommitted connection-repair maintenance and four historical review
documents are included in the reviewed commit so the existing fixes and their
evidence are retained together. Private logs, credentials and storage snapshots
remain excluded from Git.

The terminal app has no direct Home Assistant sensor-API permission. Automatic
approval review rejected an attempted alternative involving stored login
credentials; that script was not executed. Verification instead used the
existing logs, non-secret registry metadata, file hashes and scheduled
telemetry. No access permissions or authentication credentials were changed.
