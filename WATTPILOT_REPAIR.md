# Wattpilot connection repair — 17 October 2026

The installed Wattpilot 0.3.9 integration returned from failed setup without
closing its bundled client's reconnect worker. Home Assistant setup retries and
the five-minute reconnect watchdog could therefore accumulate orphan sockets.
The live log contained repeated timeouts, connection resets and authentication
errors. A successful connection after cleanup establishes that the configured
credentials still work; the earlier password errors alone were not sufficient
to establish an incorrect stored password.

## Applied repair

- Every failed `async_ConnectCharger` attempt disconnects its client before
  returning, including incomplete initialization and connection exceptions.
- The bundled client has one reconnect owner, guards against duplicate workers,
  and uses an interruptible stop event instead of an unconditional backoff sleep.
- A new hello resets the initialization flag so cached status cannot make a new
  connection appear initialized prematurely.
- The setup exception path initializes its client variable and awaits cleanup.

Production files changed under `/config/custom_components/wattpilot`:
`__init__.py`, `utils.py`, `wattpilot/src/wattpilot/__init__.py`.
The connection repair preserves credentials, entity IDs and registry entries.

## Verification

Eight behavioral regression tests pass, covering unsuccessful setup cleanup,
repeated failures, successful connection preservation, duplicate connect calls,
shutdown during backoff, and shutdown during an active socket run. All three
Python sources parse. `ha core check` passed before the restart. SHA-256 readback
of all three production files matches the tested files. Home Assistant restarted
successfully. Its normally authenticated browser UI shows
`sensor.wattpilot_carconnected = charging`, with activity recorded at 22:03:35
Europe/Berlin, and the dashboard reports approximately 10.7 kW wallbox power.

The current source patch is in `tools/wattpilot-connection-repair.patch`. As of
25 October 2026 it targets upstream v0.4.0, rather than the original v0.3.9
installation. Apply it from the upstream repository root using
`git apply --unidiff-zero` after checking the target version and keeping a backup.
The patch also updates the upstream reconnect test expectation. To test an
extracted copy of the integration without HA or third-party dependencies:

```sh
python3 tools/test_wattpilot_connection.py /path/to/custom_components/wattpilot
```

## Rollback and maintenance

Production rollback archive:
`/config/backups/wattpilot-repair-20261017/baseline.tar`.
Restore its `wattpilot` directory under `/config/custom_components`, run
`ha core check`, and restart Home Assistant if rollback is needed.
An integration/HACS update may overwrite these local corrections; compare its
connection lifecycle with this patch before assuming the repair is retained.

At 22:07:00 the controller logged `car_charging_only`, stable car detection
true, discharge protection true, approximately 10.74 kW wallbox charging,
0 W battery discharge and a 4.6% discharge limit. This verifies the downstream
protection after the configured three-minute hysteresis.

At 22:07:14 grid telemetry separately became `uncertain`; the existing guard
successfully commanded the connected wallbox to Eco. This was not a Wattpilot
disconnection. The final sensor dialog remained available and reported
`complete`. No new Wattpilot connection or authentication errors appeared
in the post-startup log window examined through this check.


## Follow-up: manual Default overridden during grid recovery

The restored connection exposed another existing behavior: the wallbox watchdog
used `grid_control_ready`, which stays off for five minutes after grid readings
recover. At 22:08:54 valid grid evidence returned, but this condition would still
force a manual Default selection back to Eco until the delayed gate opened.

The watchdog now uses the current `grid_connection_status` and triggers on its
changes. Manual Default is allowed when the current status is `grid`. Unknown,
unavailable, uncertain and island readings still enforce Eco. The five-minute
battery and automated cheap-grid recovery gate is unchanged. Regression tests
reproduce manual Default being rejected during valid-grid recovery and verify
that unsafe current evidence takes priority over a stale delayed permission.

Follow-up deployment verified: all 59 Python regression tests pass; `ha core
check` succeeded; live automations SHA-256 matches the reviewed file
`19ac1a33b129b1358125ca0f286c560daed02b87e8cbbc653659535c8b9b6127`.
Automations were reloaded through the normally authenticated HA YAML tools,
without a Core restart. Manual Default was then selected while grid readings
were valid and the five-minute battery gate was still off. It remained Default
after 25 seconds and the car resumed charging at approximately 10.68 kW.
A local verification screenshot is excluded from the public repository.
Rollback automation copy:
`/config/backups/wattpilot-manual-default-20261017/automations.yaml`.


## Iterative follow-up: cancellation and deadline handling

Setup cancellation now explicitly disconnects its client and propagates
`asyncio.CancelledError`. Initialization completed on the final allowed poll is
accepted; incomplete initialization still disconnects. All 11 connection tests
pass, including the two new failure reproducers and an incomplete-status control
case. The cumulative zero-context source patch includes these corrections.


## Upgrade to v0.4.0 with preserved repairs — 25 October 2026

Upstream source: `mk-maddin/wattpilot-HA`, tag `v0.4.0`, commit
`404c197`. The deployed build identifies itself as `0.4.0+local.2`;
the bundled client advances from upstream `0.2.2h` to `0.2.2j` in both
version declarations. The complete component is upgraded; local lifecycle
corrections are then applied without replacing upstream protocol fixes,
secret redaction, configuration merging or hardware filtering.

Preserved corrections:

- Failed new connections and failed reconnects stop their worker.
- Setup cancellation disconnects and re-raises `asyncio.CancelledError`.
- A connection initialized on the final timeout poll is accepted; an
  uninitialized connection still fails and disconnects.
- One reconnect worker owns its stop event. Duplicate `connect()` calls cannot
  spawn a second worker, and disconnect interrupts the reconnect backoff.
- A new hello clears the previous connection's initialization flag.
- The upstream `__on_open` callback retains its `_stop` flag contract, so
  active connections open normally and late handshakes close after disconnect.

Upstream v0.4.0 intentionally excludes live entity attributes from the recorder.
Existing history remains, but attribute history receives no new samples.
The reviewed live YAML matches the repository and does not use Wattpilot
attribute-history charts; the additional storage-mode kiosk dashboard also
does not use them. State history, statistics and live attributes remain usable.
No history purge is needed.

Reproduce offline validation:

```sh
python3 tools/test_wattpilot_connection.py /path/to/custom_components/wattpilot
python -m pytest tests/ -v --tb=short  # in the patched upstream source tree
python -m unittest discover -s tests -v  # in this configuration repository
node --test tests/test_energy_flow.cjs
```

Results before deployment: 22 connection/initialization tests, 68 upstream unit
tests and 139 configuration/controller tests pass; energy-flow checks pass.
The upstream test that retained a failed existing connection is deliberately
adapted to require disconnect, matching the preserved cleanup policy.
The upstream real-Home-Assistant flow suite is not run locally; live setup,
configuration validation and post-restart diagnostics provide deployment checks.

The repair patch is based on the exact v0.4.0 release and includes the local
build version and the adjusted upstream regression expectation. Do not blindly
reapply it to another release. Future HACS updates can overwrite the repairs;
compare and retest before upgrading. HACS was updated through its normal
Home Assistant update action to register v0.4.0, then the tested overlay was
restored and all 40 file hashes were verified again. No HACS storage metadata
was edited manually.


The initial v0.4.0 overlay exposed an additional upstream compatibility detail
on the first live restart: `__on_open` reads `_stop`, which the older worker
repair had replaced with a stop event. Two new tests reproduced the missing
attribute and verify both an active open and a late handshake after disconnect.
The final `0.4.0+local.2` build preserves `_stop` for the callback and keeps the
per-worker stop event for reconnect ownership and interruptible backoff.


Rollback baseline: `/config/backups/wattpilot-v040-20261025/baseline.tar`.
The original component is also retained in `previous-component` in that
folder. The baseline archive includes the integration and registry/HACS
snapshots; only restore registry snapshots while Home Assistant is stopped
and after reviewing any changes made since the backup. For an ordinary
component rollback, restore only `custom_components/wattpilot`, validate the
configuration and restart. The final tested overlay is retained remotely as
`final-build/wattpilot` in the same backup folder.

Registry verification after setup: all 76 pre-existing Wattpilot entity IDs and
unique IDs remain unchanged, with one new entity added by v0.4.0.


Final live verification:

- HACS reports installed/latest v0.4.0 through the normal update dialog.
- The component manifest reports `0.4.0+local.2`; all 40 source hashes match
  the tested overlay after the HACS download and restoration.
- Home Assistant restarted successfully and HTTP returned 200.
- `ha core check` passed before activation and after the final restart.
- Authenticated dashboard readback shows Wattpilot `Eco`, `no car`, and `0 W`.
- The automatic controller record at 08:30 Europe/Berlin reports valid raw
  power inputs, wallbox power `0 W`, and no active car charging.
- No Wattpilot connection/setup error appears after the final startup; the
  usual custom-integration warning remains. Existing dashboard-template and
  other-integration warnings are outside this update's scope.
- No physical charging session was started because no car was connected.

The configuration YAML and existing entity IDs were preserved. The maintenance
files changed in this repository are this document, `tests/README.md`,
`tools/test_wattpilot_connection.py` and `tools/wattpilot-connection-repair.patch`.
No commit or push was requested or performed.

## Runtime follow-up — 15 November 2026

The current deployed overlay is **0.4.0+local.4**. After applying the v0.4.0
connection repair and the Next Trip overlay (`0.4.0+local.3`), apply
`tools/wattpilot-runtime-repair.patch` from the component directory with `-p1`.
It corrects firmware announcement parsing, moves diagnostic metadata reads off
the event loop, uses the current device-registry API, and strengthens departure
confirmation against malformed readback and disconnects. It preserves the
earlier connection lifecycle repairs.

Offline validation covers 22 connection tests, 11 departure tests and nine
runtime tests. The associated charging script rechecks grid permission before
selecting Next Trip; the reconnect watchdog now supplies an explicit entry ID.
See [`BUGFIX_DEPLOYMENT_2026-11-15.md`](BUGFIX_DEPLOYMENT_2026-11-15.md) for
commits, source hashes, live verification and rollback material. Future HACS
updates can replace these local source overlays; compare and retest the repairs
before upgrading.
