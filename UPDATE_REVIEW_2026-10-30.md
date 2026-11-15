# Software updates — 30 October 2026

All stable updates identified for this Home Assistant installation were installed
or activated. Supervisor's final update inventory is empty. A direct check of
all ten installed HACS repositories found one newer release absent from HACS's
initial cached inventory: Solcast 4.6.3, published earlier on 30 October.

| Component | Before | Final |
|---|---|---|
| Home Assistant Core | 2026.10.3 | 2026.10.4 |
| Home Assistant OS | 18.3; 18.4 staged | 18.4, active slot A |
| Matter Server app | 9.2.0 | 9.3.0 |
| Solcast PV Forecast | v4.6.2 | v4.6.3 |
| Supervisor | 2026.10.5 | 2026.10.5, already current |

The remaining four apps and nine HACS components were current. Stable releases
were compared; pre-release channels and device firmware outside Home Assistant's
update inventory were not enabled or flashed.

## Review and installation

- [Core 2026.10.4](https://www.home-assistant.io/changelogs/core-2026.10/#release-2026104---october-24)
  raises aiohttp client header limits and updates pylutron-caseta. No controller
  configuration migration was identified. Installed with the Supervisor CLI.
- [OS 18.4](https://github.com/home-assistant/operating-system/releases/tag/18.4)
  is a bugfix/security release. Its previously staged installation was activated
  by a host reboot. Final OS API reports 18.4, no pending version and a good
  booted slot A; slot B retains 18.3.
- [Matter Server 9.3.0](https://github.com/home-assistant/apps/blob/master/matter_server/CHANGELOG.md)
  updates its underlying Matter server from 1.4.0 to 1.5.5. The app was already
  on the Matter.js generation, so this does not cross the 9.0 migration boundary.
  Updated with the Supervisor CLI; startup logs confirm server 1.5.5 is listening.
- [Solcast 4.6.3](https://github.com/BJReplay/ha-solcast-solar/releases/tag/v4.6.3)
  includes estimated-actual/adaptive-dampening fixes, certificate verification,
  forecast improvements and a change from watchfiles to asyncinotify. Sensor
  definitions and services.yaml match the installed 4.6.2 source. All 31 Python
  files parse. The official release asset's SHA-256 matches its published digest:
  `1f99a29b081c0b29795fa57851a036b0eb8835c9777033e62e6f25288cf248c4`.
  Installed through HACS's registered update entity using update.install with
  version v4.6.3. All 47 installed non-cache files match the reviewed asset.
  HACS's persisted installed/latest versions both became v4.6.3.

## Backup and preservation

Full backup **9612e35c**, named `Before all software updates 2026-10-30`, is
617,103,360 bytes (588.52 MiB in the Supervisor API). It includes Home Assistant,
the recorder database, all five apps and configured folders. The backup job
finished at 100% with no errors, including every child job. Off-site completion
was not independently checked.

Additional rollback copies and hashes are under
`/config/backups/all-software-20261030/`:

- `components.tar`: configuration, battery model and complete repaired Wattpilot
  integration;
- `solcast-before.tar`: pre-update Solcast integration;
- `baseline.sha256`: five controller/configuration files and all 40 non-cache
  Wattpilot source/support files.

All baseline hashes pass after the updates and OS reboot. The battery model
remains reutlingen-v1.1 and Wattpilot remains the repaired 0.4.0+local.2 build.
No battery tuning, wallbox setting changes, commit or push were performed.
Existing local edits were preserved.

## Verification

- Home Assistant configuration checks passed before updates, under Core
  2026.10.4, with Solcast 4.6.3 installed and again after the OS reboot.
- Final platform inventory contains no available updates. The direct stable
  upstream check covered HACS, Solarman, Solcast, Ortsnetz-Auslastung, Wattpilot,
  ENTSO-e, Kiosk Mode, ApexCharts, Power Flow Card Plus and Sankey Chart.
- Supervisor reports healthy and supported. Resolution reports no issues,
  suggestions, unsupported reasons or unhealthy reasons; no reboot remains
  pending.
- All five apps resumed automatically and are started/current: Terminal & SSH,
  Google Drive Backup, modbus-proxy, File editor and Matter Server.
- Post-reboot logs show no new Solcast import/setup or battery-model exceptions.
  Existing ENTSO-e fetch errors and entity-domain deprecation warnings remain;
  its latest stable release is still v0.7.5. Existing startup voltage/FRITZ
  warnings also remain outside this update scope.
- Final verification used server APIs, source hashes and logs. Authenticated
  sensor-level UI readback after the final OS reboot was not completed because
  the browser was in active use outside Home Assistant. Fresh battery/PV sensor
  values and physical charging were therefore not independently reverified
  after that reboot. No extra Solcast forecast API call was forced.

Private inventories, checksums, package comparisons and command results remain
in ignored `diagnostics/2026-10-30/software-updates/`.
