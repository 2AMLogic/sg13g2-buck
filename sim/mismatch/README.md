# Open-loop dead-time mismatch

Milestone C of [issue #3](https://github.com/2AMLogic/sg13g2-buck/issues/3) applies MOS mismatch seeds to ten of the [135 full-filter cases](../pvt-grid/README.md), as set by [DR-0002](../../spec/decision-records/DR-0002-mismatch-sampling.md). The proposed pass rule requires zero simultaneous local VGS on-time and at most 0.25 nC of direct channel charge on every edge. The [target specification](../../spec/target-spec.md#local-mismatch-cases) defines the cases and the treatment of missing samples.

The [six-sample pilot](records/20261231-190932-a8475d5.md) completed 7,248 commutations across all five process corners. Two samples turned the high-side switch on during the supply ramp while both PWM commands were low. All measured edges had zero local overlap and at most 108.49 pC of direct charge. The [coverage table](results/20261231-190932-a8475d5/coverage.csv) counts the other 26,994 samples of the original 135 × 200 matrix as missing. The record also gives full-matrix runtime and cost estimates.

The [first calibration samples](records/20270101-200226-1bb8be6.md) are seven of eleven runs at 173.045 µs: seed 1 of four 125 °C, 3.15 V, 250 mA cases (`ff`, `fs`, `sf`, `tt`), of `ff_p125_v315_i0`, `ff_m40_v315_i250` and `sf_p27_v300_i0`. All completed with zero overlap and at most 108.52 pC. **The five at 125 °C fail settled repetition on the quiet edge**, by 6.8–14.5 ps of gap spread at rated load and 2.33 ps at no load against 2 ps. The gap rings, and in `fs`, `sf` and `tt` it also steps between two levels about 1 ns apart. Those five wait for a longer window. The cold FF and the SF no-load cases pass and are the campaign's first passing samples. Three calibration runs and the matched control have no result in that record.

## Required samples

The full matrix was not funded. On merge of the pull request that carries it, [DR-0002](../../spec/decision-records/DR-0002-mismatch-sampling.md) replaces it with ten sampled tuples, 50 or 25 seeds each, a 173.045 µs window covering power-up, soft start and 100 periods after it, and the same pass rule. The last 40 periods must repeat within 1 pC and 2 ps, or the sample is rerun for longer. The budget covers 375 seeded samples and one matched truncation control, or 376 runs at an estimated 123.8 instance-hours. After calibration, every submission goes through the record's spend gate, which counts the approved milestone B reruns against the same $100 repository allowance. With all 102 reruns planned the total is $130.63 on demand, so the bulk submission needs an operator decision. Seeds repeat across tuples, so confidence bounds apply per case.

`python3 sim/mismatch/select_cases.py` derives the case list, window and cost from the committed milestone B and pilot evidence. `--format list` lists only seeded work. `--check` checks the selection, the time of every matched gap minimum, settled repetition in the nominal edge trace, and the budget. Except for a plain `--format list`, it exits 1 without a result if any of the 135 matched tuples is missing, if a charge, gap or edge time it uses from the case data is missing or not finite, or if any of the 29 timed reruns lacks exactly one successful job.

No campaign run may start before DR-0002 merges (operator direction of 2027-01-01 on [#3](https://github.com/2AMLogic/sg13g2-buck/issues/3)); it merged as PR #31. The runner and report below implement the sampled protocol: `grid.py run` takes the window, and the sample JSON keeps every scored edge, which is what settled repetition needs.

## Model and stimulus

Each sample runs the selected [stage](../../design/buck_stage.spice) from zero to 173.045 µs, or to a later stop on DR-0002's ladder (at most 305.045 µs) if it has not settled, with 7 ns / 2 ns commanded dead times and 120 µs soft start. Supply, load, duty and solver settings come directly from B’s [135 retained case definitions](../pvt-grid/results/20261231-155149-bfacaf3/cases.json.gz). Three tuples inherit a 0.5 ns maximum step. Two no-load mixed-corner tuples inherit the [selected retry tolerance](../pvt-grid/records/20261231-155149-bfacaf3.md). Source settings and measured package-pin VIN remain separate in the sample JSON.

The deck loads `mos_<corner>_mismatch` in both MOS libraries and sets `.options seed=k` before circuit elaboration. All 40 stage instances inherit `mm_ok=1` from the four pinned IHP wrappers. Device order and dimensions come verbatim from the stage in every sample. Each result records the order, seed, deck hash, PDK version, OSDI hashes and simulator version.

The series gate resistors, off pulls, keepers and bias networks in this revision use ideal SPICE R/C elements. Timing commands come from PWL sources. The 40 MOS wrappers are the fixture’s only PDK device instances. The shared deck includes `cap_typ`, which has no instantiated load in this circuit. Passive/HBT mismatch and best/worst process sections become applicable when physical devices implement those paths.

## Reproduction

Run the controls and two nominal seeds from the repository root using the [pinned simulator and models](../README.md#sg13g2-setup).

```sh
python3 sim/mismatch/control.py sim/mismatch/_build/control
python3 sim/pvt-grid/grid.py run tt_p27_v300_i100 sim/mismatch/_build/runs --mismatch-seed 1 --stop-us 173.045
python3 sim/pvt-grid/grid.py run tt_p27_v300_i100 sim/mismatch/_build/runs --mismatch-seed 2 --stop-us 173.045
python3 sim/pvt-grid/grid.py run ff_p125_v315_i250 sim/mismatch/_build/runs --stop-us 173.045   # matched control
python3 sim/mismatch/report.py sim/mismatch/_build/control/control.json sim/mismatch/_build/runs \
    --samples samples.csv --json report.json > coverage.csv
```

`--stop-us` must lie on the ladder (173.045, 193.045, …, 293.045, 305.045 µs). With `--mismatch-seed` it is required; alone it runs the matched truncation control of that tuple, in `<tuple>-ctl/`. A DR-0002 run lands in `OUTDIR/<id>/<id>.json` and keeps every scored edge in `edge_rows`; it reports no settled regulation.

The [DC control](control.spice) measures one HV and one LV device of each polarity at fixed biases and 27 °C. It runs each of the five process corners with mismatch off (seeds 1 and 2), on (1 and 2), and on again (1). Each invocation starts a fresh ngspice process. Every device must have finite nonzero current, agree across seeds with mismatch off, differ with it on, and reproduce seed 1 on replay. The control retains the decks, logs and measured currents in a fresh directory.

Each `grid.py run` reserves a fresh `<tuple>-sNNN/` under its output directory. It retains the executed deck, solver log and per-sample JSON, including solver stops. The run command records outcomes. The report command grades them. To reproduce a seed, use a second output root and compare the waveform payload hashes and measurements. Keep replay results outside the roots passed to the report so each tuple and seed counts once.

This fleet shard runs one rated-load sample using B’s entry point.

```sh
2am/infra/aws/repo-script-submit.py --source-dir . --issue 3 --script sim/pvt-grid/grid.py \
    --image-profile sim --needs pdk:ihp-sg13g2 --needs tool:ngspice \
    --shard 'run ff_p125_v315_i250 sim/mismatch/_build/runs --mismatch-seed 1 --stop-us 173.045' \
    --output sim/mismatch/_build/runs --wait-for-capacity 600 --out ./collected
```

Before every submission after calibration, post the spend-gate estimate on #3 as DR-0002 requires.

## Stage revision

The pilot measured the stage without `Rkhq`, the keeper that now holds the high-side switch off during the supply ramp ([hold-off screen](../holdoff/README.md)). `report.py` compares each deck with the current checkout, so recheck the pilot archive from its own revision (`git worktree add <dir> f5a751a`). Pilot samples do not count towards the matrix for the revised stage.

`python3 sim/mismatch/select_cases.py --format list` gives the tuples and seed counts to run. Pass the collected root(s) to `report.py` with a live control from the same toolchain. B's solver and postprocessor can use about 17 GiB for a single transient, and about 10 GiB at the sampled window.

## Reading coverage

Each completed waveform at the sampled window contains 340 HS-off and 340 LS-off commutations. The scorer integrates charge separately for each edge, checks interpolated threshold overlap at both edges and over the whole trace, validates hold-off, and compares every edge against zero overlap and 0.25 nC. The existing terminal monitor scores every stage MOS at every solver step. Missing gate transitions, incomplete measurements, failed starts, solver stops and VGS magnitude violations fail a sample. Unsupported device ratings stay unqualified. Settled regulation is not reported: DR-0002 drops it from this row.

The report emits one CSV row for each of the ten sampled cases and reconciles it against the seed numbers the record requires, so an extra seed never stands in for a failed or absent one.

| Column | Meaning |
|---|---|
| `seeds`, `ran` | Required seeds, and how many of them have a run on record |
| `passed`, `failed`, `pending`, `missing` | Every required seed is in exactly one: it passed, failed in any of its runs (an earlier report's included), waits for a longer window or for a run an earlier report graded, or has no run. `failures` is all but `passed` |
| `extra`, `extra_seeds`, `extra_failed_seeds` | Seeds on record that are not required. A failed one still blocks the campaign |
| `extension`, `extension_triggers` | `outstanding` or `fulfilled` once an adaptive trigger has fired, and the measures that fired it. `seeds` is then 200 |
| `next_stop_us` | The window later seeds of this case must take, from every run that needed a longer one |
| `uncollected_runs` | Runs an earlier report graded that are absent now or measure differently, as `seed@stop:grade`. Any of them blocks the campaign |
| `control_repeat` | `required` when a measure has zero spread, `done` with `--repeat-control` |
| `worst_q_*`, `worst_overlap_*` | Largest charge and overlap measured in any run, failed or pending included, with seed, direction and edge time |
| `gap_hl_*`, `q_hl_*`, `gap_lh_*`, `q_lh_*` | Minimum gap and maximum charge per direction (`hl` is HS-off → LS-on, `lh` is LS-off → HS-on): mean, sample standard deviation, worst sample with its seed and that edge's own time, case and worst-sample margins in absolute units and in standard deviations, and whether the trigger fires (`extend`) |

Values are in seconds and coulombs, as in the sample JSON. The spread covers every required sample with a complete, final measurement. That includes one that failed on a fully measured edge, and excludes one still pending a longer window.

**Extensions.** The trigger is tested on the planned 25 or 50 seeds and again on every completed sample, so later samples cannot dilute it away. Once it has fired, seeds 1–200 stay required in every later report. The report covers the ten sampled tuples only: a dropped tuple that leaves DR-0002's matched envelope must first be added to `select_cases.py`.

**Earlier reports bind later ones.** They are the reports retained under `results/*/report.json`, any file given with `--prior`, and the report that `--json` is about to replace. Pass `--prior` for an earlier report that is not committed. Each new report carries forward what it read, so replacing one loses nothing:

- A fired trigger keeps its seeds required.
- Every run an earlier report graded, control or sample, must be collected again with the same measurements. That means every edge, not only the extrema: `edges_sha256` is a digest of the ordered `edge_rows`, so a run that settles cannot replace one with the same extrema that did not. Pass its directory too; the retained samples are unpacked as in their record's reproduction steps. Wall time and host may differ.
- A failure stands. Leaving the failed run out, or replacing it with a clean one at the same or a longer stop, does not clear it. Leaving out a longer run that has yet to settle does not promote the shorter one.
- Once a run of a case needs a longer window, every seed first reported after that takes at least the next stop (`min_stop_us` in the run rows), and stays pending at a shorter one. The run files hold no submission time, so the order is that of the reports: write one after calibration and before the remaining seeds are collected.

**Edge evidence.** A run is credited only if `edge_rows` holds the whole sequence for its window: one HS-off and then one LS-off edge in every period, each complete, settled and with a finite time, charge and gap. The edge counts, largest charge with its time and shortest gap must equal the run's summaries, for the whole run and for each phase (during and after soft start), or the report refuses the file. This applies to shorter runs and controls too. The rows do not carry overlap, so the summaries are held to each other instead: the whole-run maximum must be the larger of the two phase maxima, and that of the phase holding the edge it names.

**Controls and baselines.** The campaign needs the matched `ff_p125_v315_i250` control at 173.045 µs, which must repeat and reproduce that tuple's revised-stage full-length charge maximum, time and gaps to the precision the records report (0.01 pC, 0.1 ps, 1 ns). Any other matched control on record must pass the same check. Every sampled tuple also needs its revised-stage baseline. Three are still missing.

`--samples` writes one row per run on record with its stop, whether that run alone needs a longer window (`needs_longer`), and the sample's verdict. A run that timed out or stopped before it could be scored keeps its row, with the unavailable measurements blank (`null` in the JSON). A sample is graded on its longest run, and a failing edge in a shorter one still fails it.

The report writes every output, lists each reason the campaign does not pass on stderr and under `blockers` in the JSON, and exits 1 if there is any. It refuses duplicate results, mixed model controls, stops off the ladder, damaged decks, and summaries that contradict their edge rows or each other. Each executed deck must match, line for line apart from PDK install paths, the deck this checkout writes for that tuple, seed and stop.
