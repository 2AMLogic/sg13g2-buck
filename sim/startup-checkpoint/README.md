# Start-up checkpoint (issue #3, milestone B)

Start-up from zero of the open-loop stage with the real L/C filter, at line, load, process, temperature and bias extremes. The [selection record](records/20261231-092633-1b703ab.md) compares the twelve startup points. Settled measurements at the selected timing begin with the [longer nominal run](../nominal-switching/records/20261231-101659-96db7d9.md).

## Fixture and stimulus

[`checkpoint.py`](checkpoint.py) uses the committed stage and the milestone A fixture ([`make_testbench.py`](../nominal-switching/testbench/make_testbench.py)): `design/buck_stage.spice` with its package, board, filter and bias fixture, VIN and 1.2 V ramping over 0.1-1.1 us, first command at 3 us, raised-cosine duty from 0.06, maximum solver step 1 ns. A case changes only:

- corner, temperature, source VIN, load resistance (1 Mohm stands for no load);
- the settled duty (from the periodic screen's grid; 0.4133 for `nom`);
- bias rails, +/-5 % for the three `bias*` cases (assumed tolerance);
- commanded HS-off to LS-on dead time, soft-start length, maximum step (1 ns by default, 0.5 ns for `fine` and `both-half`, 0.25 ns for `both-quarter`).

Case names are `<point>-<variant>`: `base` 5 ns / 40 us, `dt7` 7 ns / 40 us, `ss120` 5 ns / 120 us, `both` 7 ns / 120 us, `full` the 225.045 us reference. LS-off to HS-on is 2 ns throughout. Switch sizes are HS 24000/0.5 um and LS 12000/0.6 um.

A short run ends 37 us after the soft start. Its "late" window is the last 20 us, where the output filter may still be ringing; the old `nom-full` baseline measures 125–225 µs at 5 ns / 40 µs.

"Over / under source" is the largest pin excursion above and below the source setting after the ramp (the ramp counts for the maximum).

## Reproduce

From `sim/`, point `PDK_ROOT` and `PDK` at IHP-Open-PDK 0.3.0 with the compiled OSDI models. These six IDs complete the set started in PR #14. Use a new results directory for each run. A fleet host needs its usual submit profile and `KLT_BATCH_PROVISION_SCRIPT` pointing to `2am/infra/aws/batch-fleet-provision.sh`.

```sh
run="$PWD/startup-checkpoint/_build/completion"
python3 startup-checkpoint/checkpoint.py decks "$run/decks" \
    hi0-both lo250-both hi250-both ff125hi250-both biasdead-both biasvgs-both
klt sim "$run/decks/request.json" --backend batch --wait-for-capacity 600 -o "$run/waves"
python3 startup-checkpoint/checkpoint.py score "$run/decks" "$run/waves" "$run/results"
python3 startup-checkpoint/checkpoint.py table "$run/results"
```

To repeat all twelve, add `nom-both lo0-both ffm40hi0-both ss125lo250-both sf125hi250-both biasvin-both` to the deck list. For the step-size comparison use `ff125hi250-both-half ff125hi250-both-quarter` in a separate run directory. Omitting case IDs generates the original comparison campaign.

On a workstation, use `klt sim "$run/decks/request.json" --backend local -o "$run/waves"` for a serial run with the same decks. Use disk-backed scratch for the waveforms. The batch request allows up to three workers and asks for 16,000 MB per worker, including headroom for the longer `nom-full` case. On the three TT line/load repeats, the sampled solver high-water marks ranged from 7.6 to 8.6 GiB of resident memory plus swap. The 0.25 ns repeat reached 9.5 GiB and wrote a 1.74 GiB waveform. The local run staggered the binary exports. The scorer processes one case at a time. The long baseline waveform alone is 2.3 GB and needs about 12 GB of RAM to score.

## Records

[`records/`](records/) holds the conclusions, [`results/`](results/) the per-case measurements with each deck's SHA-256. Waveforms are not retained.
