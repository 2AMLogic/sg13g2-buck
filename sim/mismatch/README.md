# Open-loop dead-time mismatch

Milestone C of [issue #3](https://github.com/2AMLogic/sg13g2-buck/issues/3) applies MOS mismatch seeds to ten of the [135 full-filter cases](../pvt-grid/README.md), as set by [DR-0002](../../spec/decision-records/DR-0002-mismatch-sampling.md). The proposed pass rule requires zero simultaneous local VGS on-time and at most 0.25 nC of direct channel charge on every edge. The [target specification](../../spec/target-spec.md#local-mismatch-cases) defines the cases and the treatment of missing samples.

The [six-sample pilot](records/20261231-190932-a8475d5.md) completed 7,248 commutations across all five process corners. Two samples turned the high-side switch on during the supply ramp while both PWM commands were low. All measured edges had zero local overlap and at most 108.49 pC of direct charge. The [coverage table](results/20261231-190932-a8475d5/coverage.csv) counts the other 26,994 samples of the original 135 × 200 matrix as missing. The record also gives full-matrix runtime and cost estimates.

## Required samples

The full matrix was not funded. On merge of the pull request that carries it, [DR-0002](../../spec/decision-records/DR-0002-mismatch-sampling.md) replaces it with ten sampled tuples, 50 or 25 seeds each, a 173.045 µs window covering power-up, soft start and 100 periods after it, and the same pass rule. The last 40 periods must repeat within 1 pC and 2 ps, or the sample is rerun for longer. The budget covers 375 seeded samples and one matched truncation control, or 376 runs at an estimated 123.8 instance-hours. After calibration, every submission goes through the record's spend gate, which counts the approved milestone B reruns against the same $100 repository allowance. With all 102 reruns planned the total is $130.63 on demand, so the bulk submission needs an operator decision. Seeds repeat across tuples, so confidence bounds apply per case.

`python3 sim/mismatch/select_cases.py` derives the case list, window and cost from the committed milestone B and pilot evidence. `--format list` lists only seeded work. `--check` checks the selection, the time of every matched gap minimum, settled repetition in the nominal edge trace, and the budget. Except for a plain `--format list`, it exits 1 without a result if any of the 135 matched tuples is missing, if a charge, gap or edge time it uses from the case data is missing or not finite, or if any of the 29 timed reruns lacks exactly one successful job.

No campaign run may start before DR-0002 merges (operator direction of 2027-01-01 on [#3](https://github.com/2AMLogic/sg13g2-buck/issues/3)). The runner and report described below still implement the original matrix. They have no window or case-list option for the sampled protocol yet, and the sample JSON does not hold the per-edge spread that settled repetition needs. `select_cases.repeats()` applies the test to a list of scored edges.

## Model and stimulus

Each sample runs the selected [stage](../../design/buck_stage.spice) from zero to 305.045 µs, with 7 ns / 2 ns commanded dead times and 120 µs soft start. Supply, load, duty and solver settings come directly from B’s [135 retained case definitions](../pvt-grid/results/20261231-155149-bfacaf3/cases.json.gz). Three tuples inherit a 0.5 ns maximum step. Two no-load mixed-corner tuples inherit the [selected retry tolerance](../pvt-grid/records/20261231-155149-bfacaf3.md). Source settings and measured package-pin VIN remain separate in the sample JSON.

The deck loads `mos_<corner>_mismatch` in both MOS libraries and sets `.options seed=k` before circuit elaboration. All 40 stage instances inherit `mm_ok=1` from the four pinned IHP wrappers. Device order and dimensions come verbatim from the stage in every sample. Each result records the order, seed, deck hash, PDK version, OSDI hashes and simulator version.

The series gate resistors, off pulls, keepers and bias networks in this revision use ideal SPICE R/C elements. Timing commands come from PWL sources. The 40 MOS wrappers are the fixture’s only PDK device instances. The shared deck includes `cap_typ`, which has no instantiated load in this circuit. Passive/HBT mismatch and best/worst process sections become applicable when physical devices implement those paths.

## Reproduction

Run the controls and two nominal seeds from the repository root using the [pinned simulator and models](../README.md#sg13g2-setup).

```sh
python3 sim/mismatch/control.py sim/mismatch/_build/control
python3 sim/pvt-grid/grid.py run tt_p27_v300_i100 sim/mismatch/_build/runs --mismatch-seed 1
python3 sim/pvt-grid/grid.py run tt_p27_v300_i100 sim/mismatch/_build/runs --mismatch-seed 2
python3 sim/mismatch/report.py sim/mismatch/_build/control/control.json sim/mismatch/_build/runs > coverage.csv
```

The [DC control](control.spice) measures one HV and one LV device of each polarity at fixed biases and 27 °C. It runs each of the five process corners with mismatch off (seeds 1 and 2), on (1 and 2), and on again (1). Each invocation starts a fresh ngspice process. Every device must have finite nonzero current, agree across seeds with mismatch off, differ with it on, and reproduce seed 1 on replay. The control retains the decks, logs and measured currents in a fresh directory.

Each `grid.py run` reserves a fresh `<tuple>-sNNN/` under its output directory. It retains the executed deck, solver log and per-sample JSON, including solver stops. The run command records outcomes. The report command grades them. To reproduce a seed, use a second output root and compare the waveform payload hashes and measurements. Keep replay results outside the roots passed to the report so each tuple and seed counts once.

This fleet shard runs one rated-load sample using B’s entry point.

```sh
2am/infra/aws/repo-script-submit.py --source-dir . --issue 3 --script sim/pvt-grid/grid.py \
    --image-profile sim --needs pdk:ihp-sg13g2 --needs tool:ngspice \
    --shard 'run ff_p125_v315_i250 sim/mismatch/_build/runs --mismatch-seed 1' \
    --output sim/mismatch/_build/runs --wait-for-capacity 600 --out ./collected
```

## Stage revision

The pilot measured the stage without `Rkhq`, the keeper that now holds the high-side switch off during the supply ramp ([hold-off screen](../holdoff/README.md)). `report.py` compares each deck with the current checkout, so recheck the pilot archive from its own revision (`git worktree add <dir> f5a751a`). Pilot samples do not count towards the matrix for the revised stage.

`python3 sim/mismatch/select_cases.py --format list` gives the tuples and seed counts to run. Pass the collected root(s) to `report.py` with a live control from the same toolchain. B's solver and postprocessor can use about 17 GiB for a single transient.

## Reading coverage

Each completed waveform contains 604 HS-off and 604 LS-off commutations. The scorer integrates charge separately for each edge, checks interpolated threshold overlap at both edges and over the whole trace, validates hold-off, and compares the final 100- and 200-period VOUT means against the 0.36 mV settling criterion. The existing terminal monitor scores every stage MOS at every solver step. Missing gate transitions, incomplete measurements, failed starts, solver stops and VGS magnitude violations fail a sample. Unsupported device ratings stay unqualified.

The report emits one CSV row for each of the 135 tuples and expects 200 seeds of each, so it cannot yet pass the sampled campaign. `failed_runs` counts attempted samples that failed, `missing` counts unrecorded seeds, and `failures` includes both. Each measured maximum has its seed, commutation direction and command-off time in seconds. A blank maximum means there was no measured edge. The report exits 1 for any failed or missing sample, including a pilot. It refuses duplicate results, mixed model controls and damaged decks. Each executed deck must match, line for line apart from PDK install paths, the deck this checkout writes for that tuple and seed.
