# Remaining Home Assistant updates — 25 October 2026

## Reviewed scope

| Component | Before | Reviewed target |
| --- | --- | --- |
| Home Assistant Core | 2026.10.2 | 2026.10.3 |
| Solcast PV Forecast | v4.6.1 | v4.6.2 |
| Sankey Chart Card | v6.4.2 | v6.4.4 |

These are the remaining updates offered by this installation. Supervisor
2026.10.3, OS 18.3 and all five installed apps were already current according
to their update APIs. The public Core changelog also lists 2026.10.4; this
installation offered 2026.10.3 at the review, so the update targets that
reviewed, offered version rather than forcing a different release.

## Compatibility review

- [Core 2026.10.3](https://www.home-assistant.io/changelogs/core-2026.10/#release-2026103---october-23)
  is a patch release covering bug fixes, runtime/base-image updates and a
  frontend update. No required migration was identified for the installed
  integration domains or current YAML. The FRITZ!SmartHome lock-sensor
  correction does not apply because that integration is not installed.
- [Solcast v4.6.2](https://github.com/BJReplay/ha-solcast-solar/releases/tag/v4.6.2)
  adds DNS-timeout retries and fixes forecast fetching around the end of
  daylight-saving time. Sensor, coordinator and service definitions match
  v4.6.1. Live component hashes match v4.6.1 except the manifest version label
  (`v4.6.1` versus `4.6.1`); there are no local code repairs to preserve.
  The complete new Python source parses. Existing Solcast entity IDs,
  detailedForecast attributes and configuration consumers remain relevant.
- [Sankey v6.4.3](https://github.com/MindFreeze/ha-sankey-chart/releases/tag/v6.4.3)
  fixes passthrough-flow allocation; [v6.4.4](https://github.com/MindFreeze/ha-sankey-chart/releases/tag/v6.4.4)
  fixes quote_decimal number formatting. No configuration migration is
  announced. The frontend must load the new resource after updating.

## Backup and preservation

Full pre-update backup: `696955b8`, named
`Before remaining updates 2026-10-25`.

Additional component/metadata rollback archive:
`/config/backups/remaining-updates-20261025/components.tar`.
Configuration and repaired Wattpilot source baseline hashes:
`/config/backups/remaining-updates-20261025/baseline.sha256`.
The Wattpilot repair remains build `0.4.0+local.2` and must survive these updates.
Do not restore HACS metadata snapshots into a running instance.

## Execution and verification

Core 2026.10.3 was installed using `ha core update --version 2026.10.3`.
Supervisor reported Core RUNNING successfully; the update API reports no newer
eligible Core release. HACS normally installed Sankey v6.4.4 and Solcast v4.6.2.
Their update dialogs both report installed/latest versions equal.

All 47 installed Solcast files match the reviewed v4.6.2 source except the
HACS-prefixed version label in the manifest. The Sankey file served at
`/hacsfiles/ha-sankey-chart/ha-sankey-chart.js` has SHA-256
`9e7cf52b4c3012205faaa6d2a804385e849c61966141ab1aa765056cc2bfdcc3`,
matching the installed asset. The combined `ha core check` passed before the
final restart. All five configuration hashes and both repaired Wattpilot
source hashes match the pre-update baseline.

Final verification completed after the restart:

- The post-restart `ha core check` passed.
- Core is 2026.10.3; Supervisor remains healthy and supported, with no
  resolution issues. All five apps remain started and current.
- The frontend has no update badges, and the authenticated template tool
  renders `Pending updates = []`; both HACS update entities are `off`.
- Wattpilot remains `0.4.0+local.2`. Its mode is `Eco`, connection state is
  `no car` and raw charging power is `0 W`; `grid_control_ready` is `on`.
- Solcast today is 4.1692 kWh, tomorrow 25.5502 kWh and remaining today
  4.0293 kWh. Today's detailed forecast contains 50 half-hour periods, covering
  this 25-hour daylight-saving transition day. Last successful API timestamp
  is `2026-10-25T07:06:26+00:00`; values are available from the normal cache,
  without an extra forced API refresh or any claim that this fetch followed
  the update.
- HTTP returns 200. The served Sankey asset hash matches the installed file.
- Configuration and repaired Wattpilot hashes remain unchanged.

Verification screenshot is saved locally under
`diagnostics/remaining-updates-20261025-verified.png` and excluded from Git.
No configuration migration, code repair, physical charging session, commit
or push was performed for these remaining updates. Pre-existing diagnostic
warnings were not treated as new update regressions.
