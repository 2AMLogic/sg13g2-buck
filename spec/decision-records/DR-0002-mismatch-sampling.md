# DR-0002 — Sampled dead-time mismatch campaign for the open-loop stage

**Status: proposed.** This record changes **only the case list, the capture window and the sample count** of the open-loop half of the [dead time and shoot-through mismatch row](../target-spec.md#local-mismatch-cases), owned by [#3][stage]. It keeps that row's pass rule, its model sections, its seeding and accounting rules and its live-model control unchanged. It does not touch the VOUT mismatch row or the integrated dead-time cases owned by [#5][qual], and it changes no acceptance bound anywhere in the [target specification](../target-spec.md).

**No milestone C run may start while the status line above reads `proposed`** (operator direction of 2027-01-01 on [#3][stage]). The record is written to be ratified or rejected before any sample is submitted, not after.

## Decision

| Item | Proposed in the target specification | This record |
|---|---|---|
| Cases | All 135 PVT/load tuples | The 10 sampled tuples below |
| Seeds per case | 200 (`k` = 1…200) | 50 (`k` = 1…50) on the five bounding tuples, 25 (`k` = 1…25) on the five sensitivity tuples |
| Seeded samples | 27,000 | 375, plus one matched control for 376 runs in total |
| Window | Power-up through the settled window, 305.045 µs | Power-up through the end of soft start plus 20 complete settled PWM periods, 133.045 µs |
| Pass rule | Zero gate overlap and ≤0.25 nC on any edge, in every sample | unchanged |
| Accounting | Failed start, non-convergence or missing sample is a failure | unchanged, against the 375 required samples |
| Reporting | Worst sample and seed per case | unchanged, plus the mean, sample standard deviation and margin in standard deviations of each graded measure |

## Why the full matrix is not run

The [pilot](../../sim/mismatch/records/20261231-190932-a8475d5.md) estimated 15,446 worker-hours for 27,000 samples from six local transients. Re-estimated on the current stage from the 29 fleet jobs of the [revised-stage rerun](../../sim/pvt-grid/records/20261231-235400-f7ecd9b.md) — 13.714 instance-hours for 29 full-length transients, 1702.4 s mean and 2089 s worst — the same matrix is **12,768 instance-hours, about $3,831 at an assumed $0.30/hour Spot planning rate and $9,117 at the $0.714/hour on-demand reference**, rising to 15,668 hours ($4,700 / $11,187) if every sample ran as slowly as the worst observed job. The operator did not fund it and directed that the matrix be sampled at key points instead (rulings of 2027-01-01 on [#3][stage]). The standing allowance is $100 of compute per repository before asking.

The on-demand reference is the pilot's pinned `c7i.4xlarge` US East (N. Virginia) rate; the realized fleet mix in the rerun was 17 `c7i.4xlarge`, 9 `c6i.4xlarge` and 3 `m6i.4xlarge`, whose on-demand rates differ. Spot prices vary. These figures exclude instance start-up, queuing, storage, transfer and retries.

## Sampled cases

All ten keep their milestone B case definition — duty, 7 ns / 2 ns commanded dead times, 120 µs soft start, maximum step and solver options — with only the stop time changed. `sf_p27_v300_i0` keeps its `reltol=3e-4`.

| # | Tuple | Seeds | Why it is sampled |
|---|---|---:|---|
| 1 | `ff_p125_v315_i250` | 50 | Largest matched edge charge in the grid (108.75 pC) and shortest matched LS-off → HS-on gap (1.4997 ns). Also one of the pilot's two hold-off failures. |
| 2 | `ss_p125_v315_i250` | 50 | Shortest matched HS-off → LS-on gap in the grid (1.7289 ns). Slow corner, lowest drive overdrive at rated load. |
| 3 | `fs_p125_v315_i250` | 50 | Bounds the FS corner: its largest charge (94.25 pC) and, within 0.6 ps, its shortest gaps (2.0063 ns / 2.0603 ns). |
| 4 | `sf_p125_v315_i250` | 50 | Bounds the SF corner (76.70 pC, 1.9189 ns / 1.7881 ns). Cross corner with skewed N/P strength, the mechanism mismatch perturbs. |
| 5 | `tt_p125_v315_i250` | 50 | Bounds the TT corner (84.86 pC, 1.9527 ns / 1.9390 ns) and anchors the sampled set to the nominal process. |
| 6 | `ff_m40_v315_i250` | 25 | Cold fast corner: shortest cold LS-off → HS-on gap (2.0903 ns). Tests whether mismatch sensitivity grows as the drive slows at −40 °C. |
| 7 | `ss_m40_v315_i250` | 25 | Cold slow corner, the lowest gate overdrive of the grid. The operator named it. Matched gaps are wide (3.0787 ns / 4.2431 ns), so this case measures sensitivity, not matched margin. |
| 8 | `ff_p125_v315_i0` | 25 | No load: inductor current reverses before the HS-on edge, so the commutation is not the rated-load one. Largest no-load matched charge (89.33 pC) with a 1.5039 ns gap. |
| 9 | `sf_p27_v300_i0` | 25 | The pilot's other hold-off failure, and one of the two tuples that needed a looser tolerance to converge. Confirms the keeper fix holds under mismatch at its original point. |
| 10 | `tt_p27_v300_i100` | 25 | The nominal reference of the long [nominal run](../../sim/nominal-switching/records/20261230-232500-0f79aad.md) and of the pilot's two replayed seeds; lets the new samples be compared with existing measurements. |

Seven of the ten already have a matched full-length run on the revised stage. `fs_p125_v315_i250`, `sf_p125_v315_i250` and `ff_p125_v315_i0` do not, and each sampled tuple needs one as its matched baseline; the operator's approved 102-tuple rerun covers them (about 1.4 instance-hours, $0.43 / $1.01).

## The 125 dropped tuples

Across milestone B's 163,080 matched edges the graded measures order cleanly. Direct channel charge on the LS-off → HS-on edge rises monotonically with temperature, with delivered VIN and with load in **all 45** triples of each axis, and the HS-off → LS-on edge carries at most 2.88 fC anywhere in the grid — five orders of magnitude below the 250 pC limit. So within each process corner the 125 °C / 3.15 V / 250 mA point bounds the charge of the other 26 tuples, which is why cases 1–5 are exactly those five points.

The kept set bounds the dropped set on every graded measure of the matched grid:

| Measure | Worst over the 10 kept tuples | Worst over the 125 dropped tuples | Dropped tuple holding it |
|---|---:|---:|---|
| Direct charge, either edge | 108.75 pC | 99.76 pC | `ff_p125_v300_i250` |
| Shortest LS-off → HS-on gap | 1.4997 ns | 1.5003 ns | `ff_p125_v300_i250` |
| Shortest HS-off → LS-on gap | 1.7289 ns | 2.1255 ns | `ss_p125_v300_i250` |

Minimum gaps are not strictly monotonic in delivered VIN. The kept set captures 8 of the 10 measured minima by corner and edge direction. The two exceptions (SS and FS, LS-off edge) are 0.3 ps and 0.6 ps shorter at 3.00 V than at 3.15 V. The six FF tuples at 125 °C and 3.00–3.15 V have gaps of 1.4997–1.5057 ns, a 6.1 ps spread calculated before rounding. Of these, `ff_p125_v315_i250` has the shortest gap and largest charge.

**What this reasoning does not establish.** The envelope above is a matched-device result. Transferring the sampled mismatch spread to the 125 dropped tuples assumes that the spread depends on the devices and the driver topology rather than on the operating point, which the sampled corners test but do not prove for every dropped point — `ff_p125_v300_i250` sits 0.6 ps from the sampled minimum, well inside the measured shift. This is an engineering judgement recorded here, not a measurement. Any later result that moves a dropped tuple's matched charge or gap outside the table above requires that tuple to be sampled.

## Window

Each sample runs from zero to **133.045 µs**. The window covers the supply ramp, hold-off, all 120 µs of soft start and 20 complete settled PWM periods. Soft start ends at 123 µs because the first command pulse is at 3 µs. That grades 260 commutations per direction and 520 edges per sample, or 195,000 edges across the 375 seeded samples. The pilot graded 1,208 edges per sample and 7,248 in total.

- In **all 135** matched tuples the whole-run maximum charge on the binding edge occurs during soft start, at 11.998–116.498 µs, where the duty ramp gives the shortest gap at the largest inductor current. On the revised stage the seven re-measured kept tuples place it at 11.998–111.498 µs.
- In **all 135** tuples the maximum after soft start occurs at 123.498 µs, the first settled period, inside the retained 20. The window therefore keeps both the whole-run maximum and the post-soft-start maximum of every matched tuple.
- Sampled device offsets are fixed for the whole transient, so settled edges repeat period to period; the retained 20 periods are there to show that repetition, not to average it out.
- Hold-off is graded in every sample. The pilot's two failures occurred at 0.549 µs and 0.726 µs.

**What the shorter window gives up.** It drops the settled VOUT mean and the 0.36 mV doubled-window check, which grade the VOUT row on the deterministic grid and in [#5][qual]. Mismatch samples will no longer report settled regulation. Truncation can also move the reported HS-off → LS-on maximum, whose whole-run maximum falls after 133.045 µs in 27 tuples at values of at most 2.88 fC. Matched settled gaps differ from soft-start gaps by at most 601 ps. In 5 of 270 tuple/direction pairs the settled gap is shorter, by at most 37.8 ps, and remains at least 3.63 ns. Milestone B recorded no timestamp for the gap minimum, so the campaign must report the settled gap minimum with its time, and any sampled tuple whose settled minimum lands in the last two retained periods requires the window to be extended for that tuple.

## What the seed counts prove

- **Direct counting.** With zero failures in `n` independent seed draws for one case, the one-sided 95% upper bound on that case's failure fraction is `1 − 0.05^(1/n)`. This gives approximately 5.8% for 50 seeds and 11.3% for 25 seeds, compared with 1.5% for the original 200 seeds per case.
- **Seed reuse.** All ten cases use seeds 1–25 and the five bounding cases also use seeds 26–50. Under the [seeding rule](../target-spec.md#local-mismatch-cases), a seed identifies the same sampled instance across operating points. The 375 observations therefore cover only 50 distinct instances. Outcomes for a given seed can be correlated across cases, so we report no pooled confidence bound.
- **Extrapolation from the measured spread.** The six pilot samples moved the graded extremum of each measure very little against the matched result for the same tuple on the same stage revision: at most **27.0 ps** of dead-time gap (`ss_p125_v270_i250`, seed 200, HS-off edge, on a 2.2552 ns gap) and at most **1.12 pC** of edge charge (same sample). At the binding tuple the shifts were −13.1 ps on a 1.4997 ns gap and −0.26 pC on 141.2 pC of charge margin. Closing that gap needs a shift about 115× the one measured there, and reaching the charge limit about 540×. Three samples cannot establish a standard deviation, which is why the reduced matrix is sized to estimate one: 50 seeds fix a case's standard deviation to about ±10% and 25 seeds to about ±15% (1σ).
- **Required reporting.** For every case and each edge direction, report the mean, the sample standard deviation and the worst sample of both the minimum gap and the maximum charge, with the seed, the edge time and the margin expressed in sample standard deviations, alongside the absolute pass/fail count. Averages and sigma fits still cannot offset a failing sample: one sample with overlap or more than 0.25 nC on any edge fails the row.
- **Adaptive trigger.** If any case's measured standard deviation of either measure exceeds one tenth of that case's margin to its limit, or if the margin of any sample falls below five sample standard deviations, that case is extended to 200 seeds and the result reported before the campaign is called complete.

## Order of work and spend gate

Sampling follows the hold-off fix, which has landed: [`Rkhq`](../../design/buck_stage.spice) holds the high-side switch off through the ramp, with 0 of 135 tuples crossing threshold with matched devices and 0 of 135 with mismatch seed 1 in the [hold-off screen](../../sim/holdoff/records/20261231-205500-918a4f0.md), and smallest margins of +0.3518 V (HS) and +0.5145 V (LS) across the 29 full-length [reruns](../../sim/pvt-grid/records/20261231-235400-f7ecd9b.md). The campaign runs only on that revision of the stage; the pilot's six samples count no samples towards it.

Calibration runs seeds 1–2 on cases 1–5. These ten samples count toward the 375 required samples. The matched truncation control adds one run to the budget and contributes no mismatch coverage. The remaining 365 samples comprise seeds 3–50 on cases 1–5 and seeds 1–25 on cases 6–10.

| Stage | Seeded samples | Matched controls | Runs | Instance-hours | Spot at $0.30/h | On demand at $0.714/h |
|---|---:|---:|---:|---:|---:|---:|
| Calibration | 10 | 1 | 11 | 2.8 | $0.84 | $1.99 |
| Remainder | 365 | 0 | 365 | 92.4 | $27.71 | $65.96 |
| Total | 375 | 1 | 376 | 95.2 | $28.55 | $67.94 |

The table prices all 376 runs at the worst observed full-length time (2089 s) scaled by the window ratio 133.045/305.045 = 0.4361, or 0.2531 h per run. Totals use unrounded times and costs. At the mean observed time (1702.4 s), the same scaling gives 77.6 instance-hours, $23.27 Spot and $55.37 on demand. If truncation saves no time, 376 runs at 2089 s each would take 218.2 instance-hours and cost $65.46 Spot or $155.78 on demand.

Calibration measures actual runtime. The matched control reruns `ff_p125_v315_i250` at the shorter window and must reproduce that tuple's revised-stage full-length charge maximum, its time and the minimum gaps up to 133.045 µs to the reported precision. If the cost of calibration plus the projected cost of the remaining 365 samples exceeds the $100 standing allowance, post the estimate on [#3][stage] for an operator decision before submitting those samples.

## What this record does not decide

It does not relax any bound: zero gate overlap and ≤0.25 nC per edge still apply to every sampled edge, and every unsupported device rating stays unqualified. It does not promote the dead time and shoot-through row, which needs the campaign's result and then the integrated evidence of [#5][qual]. It does not change the VOUT mismatch row, the 45-point integrated dead-time cases, the deterministic PVT grid, the model sections, the seeding convention or the live-model control. It makes no claim about the 125 unsampled tuples beyond the matched envelope and the transfer argument above, and none about yield.

## Evidence

- [Milestone B grid, 135 matched tuples](../../sim/pvt-grid/records/20261231-155149-bfacaf3.md) · [per-tuple measures](../../sim/pvt-grid/results/20261231-155149-bfacaf3/table.md) · [case data](../../sim/pvt-grid/results/20261231-155149-bfacaf3/cases.json.gz)
- [Revised-stage rerun, 29 tuples with fleet job times](../../sim/pvt-grid/records/20261231-235400-f7ecd9b.md) · [jobs](../../sim/pvt-grid/results/20261231-235400-f7ecd9b/attempts.json)
- [Hold-off defect, fix and re-checks](../../sim/holdoff/records/20261231-205500-918a4f0.md)
- [Mismatch pilot: six samples, controls, runtime and cost](../../sim/mismatch/records/20261231-190932-a8475d5.md) · [coverage](../../sim/mismatch/results/20261231-190932-a8475d5/coverage.csv)
- [Case selection, window and cost, regenerated from the files above](../../sim/mismatch/select_cases.py) — `python3 sim/mismatch/select_cases.py` prints the evidence and staged budget. `--check` verifies the selection, window and spend constraints. [Regression tests](../../sim/tests/test_select_cases.py) compare the schedule and seed counts in this record with the selector.
- [Campaign method and runner](../../sim/mismatch/README.md) · [stage netlist](../../design/buck_stage.spice), SHA-256 `7d33357269bd4bb63afa3dc31b1f58b107847dddd4b252893113b4279094356c`

## Ratification

This record changes a proposed measurement protocol and no acceptance bound. It needs an EE key and a market key from two distinct reviewers, neither of whom authored this pull request or the design, recorded against the head being merged, and `loom-daemon ratification-lane status <PR>` reporting `GATE: PASS` for that head. The status line above merges with the record. [Repository ratification procedure](../../CLAUDE.md) · [Loom gate](../../.loom/docs/ratification-lane.md#the-gate)

[stage]: https://github.com/2AMLogic/sg13g2-buck/issues/3
[qual]: https://github.com/2AMLogic/sg13g2-buck/issues/5
