# Full-filter PVT/load grid (issue #3, milestone B)

One start-up-from-zero transient with the real L/C filter for each of TT/FF/SS/FS/SF × −40/27/125 °C × 2.70/3.00/3.15 V × 0/100/250 mA (135 tuples). Conclusions are in [`records/`](records/), measurements in [`results/`](results/).

## Fixture and stimulus

The stage is [`design/buck_stage.spice`](../../design/buck_stage.spice) in the [milestone A fixture](../nominal-switching/testbench/make_testbench.py), built by the [checkpoint bench](../startup-checkpoint/checkpoint.py). Timing is that of the [long nominal run](../nominal-switching/records/20261231-101659-96db7d9.md): 7 ns HS-off to LS-on, 2 ns LS-off to HS-on, 120 µs raised-cosine soft start, stop at 305.045 µs, 1 ns maximum step.

- **Source** is set to the VIN target. The record reports what the package pins actually see; no source adjustment is made.
- **Load** is 1 MΩ, 12 Ω or 4.8 Ω.
- **Duty** is open loop: each tuple takes its value from the [periodic screen's grid](../sizing-screen/results/20261231-012200-181d15f/cases.csv), except TT / 27 °C / 3.00 V / 100 mA, which keeps the long nominal run's 0.4133. That tuple repeats the long run as a check of this pipeline.
- **Bias rails** are nominal (2.4 / 2.4 / 3.0 / 1.2 V). Their ±5 % tolerance is an assumption; its extremes are only covered by the periodic screen's 64 bias cases and the three `bias*` [checkpoint points](../startup-checkpoint/README.md).

## Windows

| Quantity | Window |
|---|---|
| Stress, junctions, edges | 0 – 305.045 µs |
| Settled pins, power, currents | 205 – 305 µs (200 periods) |
| Doubled-window check | mean VOUT over 255 – 305 µs against 205 – 305 µs |

## Running

A waveform is about 3.4 GB and ngspice peaks near 17 GB, so [`grid.py`](grid.py) simulates and scores on the same machine and keeps only the measurements, deck, solver log and, at 250 mA, a short current trace. On the fleet that is one `repo-script` job per tuple on the `sim` profile, about 31 minutes each. From the repository root:

```sh
2am/infra/aws/repo-script-submit.py --source-dir . --script sim/pvt-grid/grid.py \
    --image-profile sim --needs pdk:ihp-sg13g2 --needs tool:ngspice \
    --shard "run tt_p27_v300_i100 sim/pvt-grid/_build/out" \
    --output sim/pvt-grid/_build/out --wait-for-capacity 600 --out ./run
python3 sim/pvt-grid/grid_report.py pack RESULTS ./run ./retry   # retry: failed cases only
python3 sim/pvt-grid/grid_report.py tables RESULTS
```

`grid_report.py compare BASE NEW` reports the per-quantity change between two result sets over the tuples both scored, and names the tuples only one of them has.

A failed start is retried once with `--max-step-ns 0.5` appended to the shard arguments; the first outcome stays in the packed result. Timestep convergence uses the same switch at 0.5 and 0.25 ns, compared with `grid_report.py convergence`.

A tuple that still does not converge can be retried with extra solver options, such as `--option reltol=3e-4` appended to the shard arguments. They are recorded in the case and must also be run on a completed tuple to show their effect. Pass the same options in the same order to the merge command.

```sh
python3 sim/pvt-grid/grid_report.py merge NEW BASE --option reltol=3e-4 --option method=trap RUNDIR
```

The positional form `merge NEW BASE reltol=3e-4 RUNDIR` still works. Each merge requires a fresh destination. Use a previous merge as `BASE` to retry its remaining failures. Each replacement keeps the preceding result under `previous_attempt`, including its own history. The new `retries.json.gz` retains the earlier batches and appends all runs from `RUNDIR`, including controls. Every `trace.file` in either archive resolves relative to `NEW/currents/`. Additional traces with shared filenames have separate paths under `currents/retries/`.

`python3 sim/pvt-grid/grid.py list` prints the 135 ids. For a milestone C sample, `run ID OUTDIR --mismatch-seed K --stop-us 173.045` inherits the recorded B settings for that tuple and stops at the sampled window. `--stop-us` is required with a seed; alone it runs the tuple's matched control. The [mismatch bench](../mismatch/README.md) documents the window ladder, seed controls and campaign report.

## Current traces

`results/<run>/currents/<id>.currents.csv.gz` holds, for every 250 mA tuple that completed, the last two settled periods (`settled`) and ±0.5 µs around the largest inductor current (`startup_peak`), at every solver step. Amperes; `i_l` leaves SW towards the filter (it is also the SW package current), `i_hs_ch` flows VIN to SW, `i_ls_ch` SW to PGND, `i_vin_pkg` from the VIN pin to the die, `i_pgnd_pkg` from die PGND to the pin. Average, RMS and peak over the full 200 periods are in `cases.json.gz`.
