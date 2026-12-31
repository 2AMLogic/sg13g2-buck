# Start-up checkpoint (issue #3, milestone B)

Start-up from zero of the open-loop stage with the real L/C filter, at line, load, process, temperature and bias extremes. It picks the dead time and soft-start stimulus for the full-filter grid. It is **not** the grid: short runs do not reach a settled window.

## Fixture and stimulus

[`checkpoint.py`](checkpoint.py) takes the milestone A bench ([`make_testbench.py`](../nominal-switching/testbench/make_testbench.py)): `design/buck_stage.spice` with its package, board, filter and bias fixture, VIN and 1.2 V ramping over 0.1-1.1 us, first command at 3 us, raised-cosine duty from 0.06, maximum solver step 1 ns. A case changes only:

- corner, temperature, source VIN, load resistance (1 Mohm stands for no load);
- the settled duty (from the periodic screen's grid; 0.4133 for `nom`);
- bias rails, +/-5 % for the three `bias*` cases (assumed tolerance);
- commanded HS-off to LS-on dead time, soft-start length, maximum step (`fine`: 0.5 ns).

Case names are `<point>-<variant>`: `base` 5 ns / 40 us, `dt7` 7 ns / 40 us, `ss120` 5 ns / 120 us, `both` 7 ns / 120 us, `full` the 225.045 us reference. LS-off to HS-on is 2 ns throughout. Switch sizes are HS 24000/0.5 um and LS 12000/0.6 um.

A short run ends 37 us after the soft start. Its "late" window is the last 20 us, where the output filter may still be ringing; only `nom-full` has a settled window (125-225 us).

"Over / under source" is the largest pin excursion above and below the source setting after the ramp (the ramp counts for the maximum).

## Reproduce

From `sim/`, with `PDK_ROOT` / `PDK` pointing at IHP-Open-PDK 0.3.0:

```sh
python3 startup-checkpoint/checkpoint.py decks /tmp/ck            # or name the cases
klt sim /tmp/ck/request.json --backend batch --wait-for-capacity 600 -o /tmp/ck-run
python3 startup-checkpoint/checkpoint.py score /tmp/ck /tmp/ck-run /tmp/ck-results
python3 startup-checkpoint/checkpoint.py table /tmp/ck-results
```

A 40 us soft-start deck takes about 10 minutes on one shared core and writes about 0.8 GB; `nom-full` writes 2.3 GB and needs about 12 GB of RAM to score. Score one case at a time. Do not submit all cases with many workers: the 120 us decks have been killed (exit -9) at 11 workers, so submit them with `options.max_workers` 6 and `mem_per_worker_mb` 4000.

## Records

[`records/`](records/) holds the conclusions, [`results/`](results/) the per-case measurements with each deck's SHA-256. Waveforms are not retained.
