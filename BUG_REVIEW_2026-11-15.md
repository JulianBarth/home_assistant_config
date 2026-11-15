# Log-driven bug review — 15 November 2026

The initial local-only review below is followed by the additional fixes,
commit and deployment recorded in
[`BUGFIX_DEPLOYMENT_2026-11-15.md`](BUGFIX_DEPLOYMENT_2026-11-15.md).

Three Wattpilot runtime defects have tested local fixes in
[`tools/wattpilot-runtime-repair.patch`](tools/wattpilot-runtime-repair.patch).
**This review did not deploy changes, restart Home Assistant, or issue hardware
commands.** The integration is maintained as an installed HACS overlay, so the
deliverable follows the existing source-patch and offline-test convention.

## Evidence and TDD

Read the latest 600 Core log lines over the existing SSH connection and copied
the affected live source files. The returned log ends at 15 November 10:39:43
CET and includes older entries; a historical warning is not evidence of a new
failure after today's charging deployment. Private evidence is retained under
ignored `diagnostics/2026-11-15/bug-review/`.

Added nine behavioral regressions in
[`tools/test_wattpilot_runtime.py`](tools/test_wattpilot_runtime.py) before
changing the extracted production source. The unmodified source produces 15
failing assertions, including subcases (`red.txt`). The repaired source passes.
The final patch was then applied with zero fuzz to a separate copy of the
baseline; that copy also passes all nine tests (`replay-tests.txt`).

### Firmware announcements can break version selection

Six reviewed log entries report `Invalid version: ''`, most recently at
10:34:45 on 15 November. The parser can generate empty version keys, and a
single non-string entry discards the entire announcement. Missing announcements
also reach an undefined-name fallback, and an empty list reaches `latest[-1]`.

The repair filters invalid entries individually, normalizes valid versions with
the actual `packaging.version.Version` parser, and retains original strings for
firmware commands. An empty announcement clears stale install candidates and
uses the known installed version for display; it does not invent a version or
offer the installed firmware as a new download. Tests retain release ordering,
supported prefixes and prereleases, mixed valid/invalid entries, and the fully
unknown case. No firmware installation was attempted.

### Diagnostics read package metadata on the event loop

At 10:09:47 on 15 November, Core reports blocking `listdir`, `read_text`, and
`open` calls from the diagnostics version lookup. All five package metadata
lookups now run through `hass.async_add_executor_job`. The regression executes
the production diagnostic function, asserts metadata runs on another thread,
and checks that configuration and charger secrets remain redacted.

### Charger commands use the deprecated device registry API

At 10:37:27 on 15 November, a charger command accesses
`DeviceEntry.config_entries`; Core warns this will stop working in 2027.10.
Both lookup helpers now use `config_entry_id` through one shared lookup. A
missing device or unloaded entry consistently returns `None`, matching the
Next Trip service's availability check, instead of returning `False` after an
attribute error. Tests resolve both helpers using a device exposing only the
current API, reject any deprecated-property access, and cover missing devices
and unloaded entries.

## Validation

All **271 Python tests and 10 JavaScript tests pass**:

- 233 existing configuration, control, model and accounting tests.
- 9 new runtime regressions against the independently replayed patch.
- 22 existing connection/initialization regressions.
- 7 existing native Next Trip regressions against the current service source.
- 10 existing energy-flow and Ortsnetz-card regressions.

The first Next Trip compatibility run accidentally used the archived
pre-deployment service source and failed. Replacing that fixture with the
current read-only live source made all seven tests pass; the new repair does
not modify that service. Full repaired modules also pass Python syntax
compilation. Git whitespace checks pass. These offline tests use lightweight
Home Assistant boundaries and do not replace a deployment check.

To reproduce against a copy of the installed overlay (v0.4.0 with the existing
connection and Next Trip repairs):

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tests/requirements.txt
# Preserve an unchanged copy first to reproduce the failing assertions.
.venv/bin/python tools/test_wattpilot_runtime.py /path/to/unchanged/wattpilot
patch --batch --fuzz=0 -p1 -d /path/to/copied/wattpilot < tools/wattpilot-runtime-repair.patch
.venv/bin/python tools/test_wattpilot_runtime.py /path/to/copied/wattpilot
.venv/bin/python tools/test_wattpilot_connection.py /path/to/copied/wattpilot
.venv/bin/python tools/test_wattpilot_next_trip.py /path/to/copied/wattpilot
.venv/bin/python -m unittest discover -s tests -v
node --test tests/test_energy_flow.cjs tests/test_ortsnetz_card.cjs
```

Exact live baseline SHA-256 hashes for the three patched files:

```text
783794d8d6a3d691f651d38afc9cf5fdafe6df95eb378d75696f02bd01668e60  diagnostics.py
72851a8dd1e26180da193599ef6c220e1b7b5e894cf61e2b4e77c3cc00a38287  update.py
56dac7c4d08473b7e117c644f9c675395dddb2ffa8457ee0dd15ae410bad225a  utils.py
```

## Remaining log findings

- The twenty discharge-script “Already running” warnings in this log are from
  **14 November**, before today's serialized-writer deployment. No new such
  warning appears in the returned post-deployment entries. This does not prove
  a future charging session is free of contention.
- Modbus late/mismatched replies and one read timeout remain unexplained.
  The source evidence does not establish device, network or proxy causation;
  timeout and retry settings were left unchanged.
- The old dashboard `constraint_floor_wh` error at 10:34:49 belongs to the
  startup version replaced by today's later UI correction. Current source
  reads the new reserve fields. This review did not redeploy the dashboard.
- HACS raises a duplicate repository-ID exception for `joery/hass-afvalhulp`.
  Its registry and implementation are outside this source repair; no HACS
  storage was edited.
- ENTSO-E reports upcoming entity-domain incompatibilities; Ortsnetz reports
  missing optional measurements; device logs include charger reachability,
  Solarman timeout and Apple TV connection failures. These remain separate
  integration/data/connectivity findings, without demonstrated local fixes.

Existing unrelated working-tree edits were preserved. No commit or push was
performed.
