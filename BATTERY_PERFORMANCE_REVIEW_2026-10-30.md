# Battery charging review — 30 October 2026

The controller operates, but recent evidence does **not** show strong economic
optimization. It frequently buys before a cheaper tariff and maintains a high
SoC. This review adds a conservative, published-tariff charging cap; it does not
claim measured savings from that change yet.

## Measured performance

Read-only collection recovered 3,706 October records, including 2,857 periodic
snapshots, through 30 October at 20:30 CET, plus the September archive for demand
training. Live copies of the four coupled controller files and `scripts.yaml`
matched the local checkout before editing. Private inputs and outputs are in
ignored `diagnostics/2026-10-30/battery-review/`.

The corrected accounting introduced on 16 October measures estimated AC grid
energy entering the battery. Earlier accounting includes solar contribution and
is excluded from the following comparison. Week boundaries are local midnight;
the last week includes the 25-hour clock-change day.

| Completed cycles ending in period | Cycles | Grid charge | Purchase cost | Gross advantage vs daily average |
|---|---:|---:|---:|---:|
| 16–22 October (corrected series only) | 20 | 36.18 kWh | €14.43 | +€0.56 |
| 23–29 October | 15 | 25.12 kWh | €8.63 | −€0.36 |
| 19–29 October (after annual-model rollout) | 22 | 40.20 kWh | €14.50 | +€0.12 |

The final row overlaps the first two. Its weighted purchase price was
36.06 ct/kWh and gross advantage only 0.30 ct per input kWh. These comparisons
exclude round-trip losses, wear and export opportunity cost. They are not
realized savings against a matched no-control system. Some early cycles also
intersect installation/testing; summaries may omit interrupted cycles.

In the 19–29 October period, 459 of 1,059 valid periodic SoC observations were
at least 95% (43.3%). One zero reading is excluded as invalid, not reported as
an empty battery. Minimum valid periodic SoC was 12%; an event snapshot on
21 October captured 9% followed by reserve recovery. Quarter-hour snapshots
cannot establish the minimum between samples or complete reserve reliability.

## Findings

1. **Buying ahead of cheaper prices.** On 27 October at 21:30, charging began
   at 55% with a 65% target and 47.58 ct/kWh. By the 22:00 periodic snapshot,
   price was 46.33 ct/kWh. Another cycle at 23:15 targeted 95% from 65% at
   45.55 ct/kWh; the midnight snapshot showed 44.09 ct/kWh. Percentile tiers
   classified these prices as acceptable without checking how much energy was
   needed before the lower-price window.
2. **The existing profitability test is incomplete.** It compares current
   cost and wear with the single highest future tariff. It does not establish
   that the entire requested charge can displace household demand at that peak.
   This remains a limitation after the bounded timing fix.
3. **Demand learning has modest recent benefit.** On nine complete eligible
   22:00–05:00 nights starting 19–28 October (ending before 30 October), rolling
   mean demand MAE was 450 Wh versus 472 Wh for flat 320 W. The conservative
   path had 439 Wh MAE. The mean underpredicted by more than 700 Wh twice;
   neither the conservative path nor the flat prior did. A night containing explicitly invalid raw power is
   now excluded by the replay, matching the training validity filter. Including the complete
   night of 29/30 October gives 10 nights and mean MAE 424 Wh. These are
   snapshot-based demand estimates, not battery or financial backtests.
4. **Solar uncertainty and training coverage matter.** Sunset forecast MAE was
   4.82 kWh over 19–29 October. These are updated sunset forecasts, not the
   forecast versions available when overnight charging was planned. The 24-hour
   deficit reached the full 10 kWh capacity in 741 of 1,060 periodic samples.
   Missing raw balcony telemetry prevents learning some daytime hours, leaving
   the configured 1,280 W prior in place. Relaxing that validity check would
   risk learning an incomplete power balance.
5. **Boundary snapshots lagged prices.** The tariff cache and logger both
   triggered at the quarter hour. Some periodic snapshots therefore contained
   the preceding tariff while later charge events showed the updated price.
   Historical examples above are observations, not exact tariff-start times.

## Implemented improvement

The annual model now receives cached published quarter-hour tariffs. For
nonnegative prices, it finds the first contiguous, verified future slot at
least **0.5 ct/kWh cheaper**, within 24 hours. It computes the maximum cumulative
storage deficit until **15 minutes after that slot starts**, using conservative
household demand, discounted PV and charge/discharge efficiencies. Add the
configured reserve and a storage-side buffer of at least **700 Wh**, then round
the resulting SoC cap upward.

Every positive-price charging tier is capped by this bridge target. If present
SoC already covers the bridge, speculative top-ups wait; otherwise only the
bridge quantity is eligible under the existing profitability/tier checks.
This cap never raises a target. It does not promise that an eventual cheap
window has enough duration to reach the full-day target: the controller
re-evaluates every five minutes, and direct grid household supply and independent
reserve recovery remain available.

Manual charging, emergency reserve recovery, negative-price fill policy and
existing grid/inverter interlocks retain their behavior. Missing, conflicting,
invalid or gapped tariffs do not invent a waiting window: the prior charging
policy remains in effect. Optional deferral is bounded rather than based on an
unverified prediction that prices will fall.

Periodic logging waits five seconds for derived states to settle. New snapshots
also record the bridge cap, status, next cheaper timestamp and tariff. The delay
reduces a demonstrated ordering race; it does not guarantee a perfectly
simultaneous hardware snapshot.

## Verification and reproducibility

- 210 Python tests pass, including eight new tariff-cap scenarios and four
  assessment-accounting tests. All ten JavaScript scenarios pass.
- The new tariff-cap tests fail against an isolated copy of the original model.
- Cases include all charging percentile tiers, missing/conflicting tariffs,
  reserve recovery, manual charging and both occurrences of the DST hour.
- Existing register-sequence and inverter safety tests continue to pass.
- `git diff --check` passes. Full test setup additionally required `voluptuous`
  for the existing Ortsnetz tests; no Home Assistant packages are installed.

```sh
python -m unittest discover -s tests
node --test tests/test_energy_flow.cjs tests/test_ortsnetz_card.cjs
python tools/assess_battery_performance.py \
  diagnostics/2026-10-30/battery-review/battery_algorithm* \
  --start 2026-10-19T00:00:00+02:00 --end 2026-10-30T00:00:00+01:00
```

Full historical published-price arrays and PV forecast vintages were not logged.
Consequently the later-price examples cannot support a causal savings estimate
for the new policy. Avoid retuning the demand prior, efficiencies or solar
confidence to these few weeks without independent validation.

Deployment uses verified baseline hashes, a rollback archive at
`/config/backups/price-bridge-20261030/baseline.tar`, Home Assistant configuration
validation and fresh model/log verification. Changes to the command-line sensor
are activated together with the consumer templates and logger. Home Assistant
documents the supported reload behavior for its
[command-line integration](https://www.home-assistant.io/integrations/command_line/).
The deployment result is recorded separately in ignored diagnostics.

Deployment completed on 30 October. Live authenticated readback at 20:49–20:50
CET confirmed v1.1, fresh P10 forecasts, 2,567 accepted history samples and 37
learned hour groups. The bridge cap was 29% until the 21:15 tariff at
52.4 ct/kWh; actual SoC was 79%, normal operation, grid permission on and forced
charging off. The five-second logging delay was observed at 20:45:05. No physical
charge cycle was initiated for verification, and financial improvement remains
unmeasured. The deployed file hashes and Home Assistant configuration check pass.
