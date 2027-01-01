# DR-0002 — Sampled dead-time mismatch campaign for the open-loop stage

**Status: RATIFIED** for the open-loop dead-time mismatch case list, capture window and sample counts, with the accounting, reporting and spend gate that go with them, on merge of the pull request that carries this record (issue [#3][stage]). The [dead time and shoot-through row](../target-spec.md#acceptance-matrix) and its 0.25 nC limit remain `proposed`, because this record does not promote them.

This record changes **only the case list, the capture window and the sample count** of the open-loop half of the [dead time and shoot-through mismatch row](../target-spec.md#local-mismatch-cases), owned by [#3][stage]. It keeps that row's pass rule, its model sections, its seeding and accounting rules and its live-model control unchanged. It does not touch the VOUT mismatch row or the integrated dead-time cases owned by [#5][qual], and it changes no acceptance bound anywhere in the [target specification](../target-spec.md).

**No milestone C run may start until this record has merged with that status** (operator direction of 2027-01-01 on [#3][stage]). On an unmerged branch the status line permits nothing. The record is written to be ratified or rejected before any sample is submitted, not after.

## Decision

| Item | Previously proposed in the target specification | This record |
|---|---|---|
| Cases | All 135 PVT/load tuples | The 10 sampled tuples below |
| Seeds per case | 200 (`k` = 1…200) | 50 (`k` = 1…50) on the five bounding tuples, 25 (`k` = 1…25) on the five sensitivity tuples |
| Seeded samples | 27,000 | 375, plus one matched control for 376 runs in total |
| Window | Power-up through the settled window, 305.045 µs | Power-up through 100 PWM periods after soft start, 173.045 µs. The last 40 must pass the [settled-repetition test](#window), or the window is extended |
| Pass rule | Zero gate overlap and ≤0.25 nC on any edge, in every sample | unchanged |
| Accounting | Failed start, non-convergence or missing sample is a failure | unchanged, against the [required set](#required-samples-and-extensions): 375 samples plus every sample an extension adds |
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
| 10 | `tt_p27_v300_i100` | 25 | The nominal reference of the long [nominal run](../../sim/nominal-switching/records/20261231-101659-96db7d9.md) and of the pilot's two replayed seeds; lets the new samples be compared with existing measurements. |

Seven of the ten already have a matched full-length run on the revised stage. `fs_p125_v315_i250`, `sf_p125_v315_i250` and `ff_p125_v315_i0` do not, and each sampled tuple needs one as its matched baseline; the operator's approved 102-tuple rerun covers them (about 1.4 instance-hours at the mean job time, $0.43 / $1.01). The [spend gate](#spend-gate) counts them.

## The 125 dropped tuples

Across milestone B's 163,080 matched edges the graded measures order cleanly. Direct channel charge on the LS-off → HS-on edge rises monotonically with temperature, with delivered VIN and with load in **all 45** triples of each axis, and the HS-off → LS-on edge carries at most 2.88 fC anywhere in the grid — five orders of magnitude below the 250 pC limit. So within each process corner the 125 °C / 3.15 V / 250 mA point bounds the charge of the other 26 tuples, which is why cases 1–5 are exactly those five points.

The kept set bounds the dropped set on every graded measure of the matched grid:

| Measure | Worst over the 10 kept tuples | Worst over the 125 dropped tuples | Dropped tuple holding it |
|---|---:|---:|---|
| Direct charge, either edge | 108.75 pC | 99.76 pC | `ff_p125_v300_i250` |
| Shortest LS-off → HS-on gap | 1.4997 ns | 1.5003 ns | `ff_p125_v300_i250` |
| Shortest HS-off → LS-on gap | 1.7289 ns | 2.1255 ns | `ss_p125_v300_i250` |

Minimum gaps are not strictly monotonic in delivered VIN. The kept set captures 8 of the 10 measured minima by corner and edge direction. The two exceptions (SS and FS, LS-off edge) are 0.3 ps and 0.6 ps shorter at 3.00 V than at 3.15 V. The six FF tuples at 125 °C and 3.00–3.15 V have gaps of 1.4997–1.5057 ns, a 6.1 ps spread calculated before rounding. Of these, `ff_p125_v315_i250` has the shortest gap and largest charge.

**What this reasoning does not establish.** The envelope above is a matched-device result. Transferring the sampled mismatch spread to the 125 dropped tuples assumes that the spread depends on the devices and the driver topology rather than on the operating point, which the sampled corners test but do not prove for every dropped point — `ff_p125_v300_i250` sits 0.6 ps from the sampled minimum, well inside the measured shift. This is an engineering judgement recorded here, not a measurement. Any later result that moves a dropped tuple's matched charge or gap outside the table above requires that tuple to be sampled with seeds 1–50, as an [extension](#required-samples-and-extensions).

## Window

Each sample runs from zero to **173.045 µs**, or longer if it has not settled by then. The window covers the supply ramp, hold-off, all 120 µs of soft start and 100 PWM periods after it. Soft start ends at 123 µs because the first command pulse is at 3 µs. That grades 340 commutations per direction and 680 edges per sample, or 255,000 edges across the 375 seeded samples. The pilot graded 1,208 edges per sample and 7,248 in total.

**Settled repetition.** Device offsets are fixed for the whole transient, but edges repeat only once the output filter stops ringing. A sample has settled when, over its last 40 complete PWM periods and in each edge direction, direct charge varies by at most **1 pC** and the realized gap by at most **2 ps** (maximum minus minimum). Each of the 40 periods must contain exactly one edge per direction with a finite charge and gap. A missing, repeated or unmeasured edge fails the test. Those limits are 0.4% of the charge bound and 0.13% of the shortest matched gap, and both are below the largest shifts the pilot measured (1.12 pC and 27.0 ps).

The [long nominal run](../../sim/nominal-switching/corners/20261231-101659-96db7d9/tt_27c_3.00v.edges.csv) is the only full-length run whose individual edges were kept. It sets the window:

| Periods after soft start | Stop (µs) | LS-off charge spread (pC) | LS-off gap spread (ps) | HS-off gap spread (ps) | Repeats |
|---|---:|---:|---:|---:|---|
| 1–20 | 133.045 | 4.34 | 2.06 | 11.00 | no |
| 21–40 | 143.045 | 0.50 | 0.18 | 1.27 | yes |
| 1–40 | 143.045 | 4.97 | 2.30 | 12.55 | no |
| 41–80 | 163.045 | 1.93 | 0.74 | 4.44 | no |
| 61–100 | 173.045 | 0.42 | 0.23 | 0.99 | yes |
| 81–120 | 183.045 | 0.60 | 0.29 | 1.51 | yes |

- **Why 40 periods.** Charge turns at periods 30, 75 and about 120 after soft start, so half a ring lasts about 45 periods. Twenty periods at a turning point look flat: periods 21–40 pass, yet charge later rises another 1.99 pC. Forty periods span most of a half ring, so a 1 pC spread leaves a ringing amplitude of at most about 1.3 pC.
- **Why 173.045 µs.** In this trace the 40-period test first passes at period 93, with spreads of 0.80 pC and 1.97 ps, and passes at every later stop through 305.045 µs. From period 100 on, the spreads are at most 0.63 pC and 1.51 ps. Stopping at period 100 leaves seven periods of margin. After the stop, no LS-off edge has more charge and no edge in either direction has a shorter gap than the last 40 periods kept.
- **What the trace does not show.** It is one matched tuple at 100 mA. Lower on-resistance or no load damps the filter less and can take longer to settle. Calibration therefore runs the test on every sampled case before the remaining samples are submitted.

**When the window is extended.** A sample is rerun from zero with its stop 20 µs later if it fails the test, or if its whole-run charge maximum (LS-off edge) or shortest gap (either edge) falls in the last 40 periods. This repeats up to 305.045 µs. Samples of that case not yet submitted take the longer stop. The longer run is the one graded and the shorter stays on record, but a failing edge in either fails the sample. A sample still failing the test at 305.045 µs counts as a failure.

**Matched extrema inside the window.**

- In **all 135** matched tuples the whole-run charge maximum on the LS-off edge occurs during soft start, at 11.998–116.498 µs. The maximum after soft start occurs at 123.498 µs, in the first period after the ramp. On the revised stage the seven re-measured kept tuples place the whole-run maximum at 11.998–111.498 µs.
- In all ten kept tuples the shortest gap of each direction also occurs during soft start, at 10.532–119.498 µs matched and 10.532–119.998 µs on the seven revised-stage baselines.
- Five dropped tuples, all at no load and 2.70 V, reach their shortest LS-off gap after soft start, at 143.498–149.998 µs and 3.63–4.70 ns. This window contains all five. A 133.045 µs stop would have missed them.
- `select_cases.py --check` fails if a kept baseline, matched or revised, reaches either extremum after soft start, or if a dropped tuple reaches its shortest gap in the last 40 periods.
- Hold-off is graded in every sample. The pilot's two failures occurred at 0.549 µs and 0.726 µs.

**What the shorter window gives up.** [#3][stage] asks for both edges through the settled window, and the specification's [window rule](../target-spec.md#qualification-conditions) asks for at least 100 periods after steady state. This row keeps 40, because it grades per-edge extrema and not means. It also drops the settled VOUT mean and the 0.36 mV doubled-window check, which grade the VOUT row on the deterministic grid and in [#5][qual], so mismatch samples will not report settled regulation. Truncation moves the reported HS-off → LS-on charge maximum in one tuple, at no more than 2.88 fC. Matched gaps after soft start differ from soft-start gaps by at most 601 ps and are the shorter ones only in the five dropped tuples above, by at most 37.8 ps.

## What the seed counts prove

- **Direct counting.** With zero failures in `n` independent seed draws for one case, the one-sided 95% upper bound on that case's failure fraction is `1 − 0.05^(1/n)`. This gives approximately 5.8% for 50 seeds and 11.3% for 25 seeds, compared with 1.5% for the original 200 seeds per case.
- **Seed reuse.** All ten cases use seeds 1–25 and the five bounding cases also use seeds 26–50. Under the [seeding rule](../target-spec.md#local-mismatch-cases), a seed identifies the same sampled instance across operating points. The 375 observations therefore cover only 50 distinct instances. Outcomes for a given seed can be correlated across cases, so we report no pooled confidence bound.
- **Extrapolation from the measured spread.** The six pilot samples moved the graded extremum of each measure very little against the matched result for the same tuple on the same stage revision: at most **27.0 ps** of dead-time gap (`ss_p125_v270_i250`, seed 200, HS-off edge, on a 2.2552 ns gap) and at most **1.12 pC** of edge charge (same sample). At the binding tuple the shifts were −13.1 ps on a 1.4997 ns gap and −0.26 pC on 141.2 pC of charge margin. Closing that gap needs a shift about 115× the one measured there, and reaching the charge limit about 540×. The six samples use three distinct seeds (1, 2 and 200) and at most two per tuple, too few to establish a standard deviation. The reduced matrix is therefore sized to estimate one: for a roughly normal measure, 50 seeds fix a case's standard deviation to about ±10% and 25 seeds to about ±15% (1σ). These are planning estimates. Skewed, clustered or rare-valued measures are known less well.
- **Required reporting.** For every case and each edge direction, report the mean, the sample standard deviation and the worst sample of both the minimum gap and the maximum charge, with the seed, the edge time, and the case margin and worst sample's margin in sample standard deviations, alongside the absolute pass/fail count. If a measure has zero spread, report its margin in absolute units and the sigma margin as undefined, and repeat the live-model control for that case before accepting it. Averages and sigma fits still cannot offset a failing sample: one sample with overlap or more than 0.25 nC on any edge fails the row.
- **Adaptive trigger.** A sample's margin is its distance to the limit: the minimum gap itself, because the limit is zero, or 250 pC minus the maximum charge. The case margin is the mean of its samples' margins. For either measure and edge direction, if the sample standard deviation exceeds one tenth of the case margin, or if the worst sample's margin is below five sample standard deviations, that case is [extended](#required-samples-and-extensions) to 200 seeds and the result reported before the campaign is called complete.

## Order of work and spend gate

Sampling follows the hold-off fix, which has landed: [`Rkhq`](../../design/buck_stage.spice) holds the high-side switch off through the ramp, with 0 of 135 tuples crossing threshold with matched devices and 0 of 135 with mismatch seed 1 in the [hold-off screen](../../sim/holdoff/records/20261231-205500-918a4f0.md), and smallest margins of +0.3518 V (HS) and +0.5145 V (LS) across the 29 full-length [reruns](../../sim/pvt-grid/records/20261231-235400-f7ecd9b.md). The campaign runs only on that revision of the stage; the pilot's six samples count no samples towards it.

Calibration runs seed 1 on each of the ten cases, which tests settled repetition everywhere before the bulk submission. These ten samples count toward the 375 required samples. The matched truncation control adds one run to the budget and contributes no mismatch coverage. The remaining 365 samples comprise seeds 2–50 on cases 1–5 and seeds 2–25 on cases 6–10.

| Stage | Seeded samples | Matched controls | Runs | Instance-hours | Spot at $0.30/h | On demand at $0.714/h |
|---|---:|---:|---:|---:|---:|---:|
| Calibration | 10 | 1 | 11 | 3.6 | $1.09 | $2.59 |
| Remainder | 365 | 0 | 365 | 120.2 | $36.05 | $85.79 |
| Total | 375 | 1 | 376 | 123.8 | $37.13 | $88.37 |

The table prices all 376 runs at the worst observed full-length time (2089 s) scaled by the window ratio 173.045/305.045 = 0.5673, or 0.3292 h per run. Totals use unrounded times and costs. At the mean observed time (1702.4 s), the same scaling gives 100.9 instance-hours, $30.26 Spot and $72.02 on demand. If truncation saves no time, 376 runs at 2089 s each would take 218.2 instance-hours and cost $65.46 Spot or $155.78 on demand.

Calibration measures actual runtime. The matched control reruns `ff_p125_v315_i250` at the shorter window. It must pass the settled-repetition test and reproduce that tuple's revised-stage full-length charge maximum, its time and the minimum gaps up to 173.045 µs to the reported precision.

### Spend gate

The $100 standing allowance is [set per repository](https://github.com/2AMLogic/sg13g2-buck/issues/3#issuecomment-8272455037), so the gate compares it with the repository's total and not the campaign's alone. It applies to **every** campaign submission after calibration: the remaining 365 samples, and each later extension or rerun.

Before each submission, estimate the total at the on-demand rate and post it on [#3][stage]. The total covers compute since the allowance was set on 2027-01-01:

- **Campaign.** Every job already run, including failed, repeated and superseded ones, plus everything still to run with the new work included.
- **Approved reruns.** The operator approved the [102-tuple rerun](https://github.com/2AMLogic/sg13g2-buck/issues/3#issuecomment-8272406647), and this record does not gate or withdraw that approval. Count each of the 102 once: at its actual time if it has run, including any failed attempts, or at its estimate if it has not. Leave a tuple out only if #3 records that it will not be run.

If the total exceeds $100, submit no more campaign work until the operator decides on #3. An operator decision that gives the reruns their own allowance removes them from the total.

| Repository work counted by the spend gate | Instance-hours | Spot | On demand | On demand at mean time | Operator decision |
|---|---:|---:|---:|---:|---|
| Campaign alone | 123.8 | $37.13 | $88.37 | $72.02 | not required |
| Campaign and the 3 baselines it needs | 125.5 | $37.65 | $89.62 | $73.03 | not required |
| Campaign and all 102 approved reruns | 183.0 | $54.89 | $130.63 | $106.46 | required |

Hours and costs use the worst observed time unless marked, and reruns keep the full 305.045 µs window. **With all 102 reruns still planned, the 365 remaining samples need an operator decision before they are submitted.**

If only the three baselines are run, the plan leaves $10.38 of headroom, so most extensions will still need a decision. Extending one bounding case to 200 seeds adds 150 runs and brings the campaign alone to 526 runs, 173.1 h, $51.94 Spot or $123.63 on demand.

### Required samples and extensions

The required set starts as the 375 samples above. An extension adds to it as soon as its trigger fires, before anything is submitted:

| Trigger | Added to the required set |
|---|---|
| Measured spread or margin crosses the [adaptive trigger](#what-the-seed-counts-prove) | The case's remaining seeds, up to 200 |
| A dropped tuple's matched result leaves the [envelope](#the-125-dropped-tuples) | Seeds 1–50 on that tuple |
| A sample [needs a longer window](#window) | No new seed. The sample counts as missing until its longer run completes |

Each added sample counts as missing, and so as a failure, until it has run and been graded. That includes samples waiting on a spend decision or declined by the operator. The row cannot pass with any outstanding, and only a later decision record can remove them.

## What this record does not decide

It does not relax any bound: zero gate overlap and ≤0.25 nC per edge still apply to every sampled edge, and every unsupported device rating stays unqualified. It does not promote the dead time and shoot-through row, which needs the campaign's result and then the integrated evidence of [#5][qual]. It does not change the VOUT mismatch row, the 45-point integrated dead-time cases, the deterministic PVT grid, the model sections, the seeding convention or the live-model control. It makes no claim about the 125 unsampled tuples beyond the matched envelope and the transfer argument above, and none about yield.

## Evidence

- [Milestone B grid, 135 matched tuples](../../sim/pvt-grid/records/20261231-155149-bfacaf3.md) · [per-tuple measures](../../sim/pvt-grid/results/20261231-155149-bfacaf3/table.md) · [case data](../../sim/pvt-grid/results/20261231-155149-bfacaf3/cases.json.gz)
- [Revised-stage rerun, 29 tuples with fleet job times](../../sim/pvt-grid/records/20261231-235400-f7ecd9b.md) · [jobs](../../sim/pvt-grid/results/20261231-235400-f7ecd9b/attempts.json)
- [Hold-off defect, fix and re-checks](../../sim/holdoff/records/20261231-205500-918a4f0.md)
- [Mismatch pilot: six samples, controls, runtime and cost](../../sim/mismatch/records/20261231-190932-a8475d5.md) · [coverage](../../sim/mismatch/results/20261231-190932-a8475d5/coverage.csv)
- [Case selection, window and cost, regenerated from the files above](../../sim/mismatch/select_cases.py) — `python3 sim/mismatch/select_cases.py` prints the evidence and staged budget. `--check` verifies the selection, window and spend constraints. Both stop without a result if any of the 135 matched tuples is missing, if a charge, gap or edge time they use from the case data is missing or not finite, or unless each of the 29 reruns has exactly one successful, timed job, so incomplete evidence gives no spending advice. [Regression tests](../../sim/tests/test_select_cases.py) compare the schedule, settled-repetition table and seed counts in this record with the selector.
- [Campaign method and runner](../../sim/mismatch/README.md) · [stage netlist](../../design/buck_stage.spice), SHA-256 `7d33357269bd4bb63afa3dc31b1f58b107847dddd4b252893113b4279094356c`

## Ratification

This record replaces a proposed measurement protocol and changes no acceptance bound. It needs an EE key and a market key from two distinct reviewers, neither of whom authored this pull request or the design, recorded against the head being merged, and `loom-daemon ratification-lane status <PR>` reporting `GATE: PASS` for that head. The status line above merges with the record and takes effect at merge. The operator may veto within 24 hours after that. [Repository ratification procedure](../../CLAUDE.md) · [Loom gate](../../.loom/docs/ratification-lane.md#the-gate)

[stage]: https://github.com/2AMLogic/sg13g2-buck/issues/3
[qual]: https://github.com/2AMLogic/sg13g2-buck/issues/5
