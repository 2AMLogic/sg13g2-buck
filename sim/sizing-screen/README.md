# Sizing screen (issue #3, part of milestone B)

This periodic screen compared switch widths and dead times across PVT, load and bias tolerances. Its full-filter TT baseline used 5 ns HS-off, 2 ns LS-off and a 40 µs soft start. The subsequent twelve-point checkpoint selected 7 ns HS-off and 120 µs soft start for the deterministic grid. [Design selection](../startup-checkpoint/records/20261231-092633-1b703ab.md)

## Method

[`screen.py`](screen.py) takes `design/buck_stage.spice` and the milestone A fixture, sizes `XHS`/`XLS`, and replaces the inductor, output capacitor and load with a triangular current source (mean = load, peak-to-peak = `(VIN - 1.2) * 1.2 / VIN / 4.7 uH / 2 MHz`). The stage is then periodic within a few cycles:

- supplies ramp 0.1-0.6 us, low side on at 0.9 us, first high-side command at 1.5 us;
- ten 500 ns periods; powers and edges are taken over the last four (3.0-5.0 us after the first command);
- the stress monitors and the commutation integrals of `sim/harness` run on every accepted step from t = 0.

What this leaves out: the output filter's response, soft start, load current that reacts to the stage, any start-up from an unpowered filter, and all layout resistance and capacitance. The current ripple is prescribed, so it does not follow the duty or the voltage drops. Input capacitors are not guaranteed to be periodic; `p_in_half_difference_w` records the difference between the two halves of the window.

Stage loss is `P(VIN) + P(bias rails) - mean(v(psw) * i_L)`. Conduction is `v_DS * i_channel` while a gate is within 10 % of its rail. Dead-time loss is the SW excursion outside the rails times inductor current while both gates are below threshold. "Switching and remainder" is what is left, so it includes package and on-die resistive loss. The bias rails are ideal sources; their power is at the rail voltage. `VOUT equivalent` is `mean(v(psw)) - 0.12 ohm * load`.

## Reproduce

From `sim/`, with `PDK_ROOT` / `PDK` pointing at IHP-Open-PDK 0.3.0:

```sh
python3 sizing-screen/cases.py width /tmp/width.json        # or dead, grid1, grid2 (needs grid1's score)
python3 sizing-screen/screen.py decks /tmp/width.json /tmp/width
klt sim /tmp/width/request.json --backend batch --wait-for-capacity 600 \
    --require-pdk-match -o /tmp/width-out
python3 sizing-screen/screen.py score /tmp/width /tmp/width-out /tmp/width.scored.json

python3 sizing-screen/startup.py decks /tmp/startup 0.4133   # full bench from zero, one deck
klt sim /tmp/startup/request.json --backend batch --wait-for-capacity 600 -o /tmp/startup-out
python3 sizing-screen/startup.py score /tmp/startup /tmp/startup-out /tmp/startup.json

python3 sizing-screen/report.py sizing-screen/results/<record-id>
```

Each screen deck takes about 30 s on one core and writes about 60 MB. The start-up deck takes about 16 minutes and writes 2.3 GB; scoring it needs about 12 GB of RAM. Waveforms are not retained.

## Records

[`records/`](records/) holds the conclusions, [`results/`](results/) the per-case measurements (with each deck's SHA-256) they were computed from.
