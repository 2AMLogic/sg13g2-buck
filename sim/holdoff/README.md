# Start-up hold-off screen

Both power switches must stay off until their drivers have valid rails ([input and drive](../../spec/target-spec.md#input-and-drive)). [`holdoff.py`](holdoff.py) runs the first 4.045 µs of each of B's 135 [selected cases](../pvt-grid/README.md), the whole interval before the first PWM command, and reports the smallest margin of each switch's source-referenced gate drive to its modeled turn-on threshold. A negative margin is a turn-on. A probe that stops or yields no measurement is recorded as `failed`, not as held off.

The fixture ramps the source and the bias rails together as B's bench does. It covers that one power-up order. It does not cover shutdown, brown-out, or rails that arrive in another order.

## Running

From the repository root, with the [pinned simulator and models](../README.md#sg13g2-setup):

```sh
python3 sim/holdoff/holdoff.py sim/holdoff/_build/one.json ff_p125_v315_i250                   # one probe
python3 sim/holdoff/holdoff.py sim/holdoff/_build/before.json --without-keeper ff_p125_v315_i250
```

Without tuple names it runs all 135, which belongs on the batch fleet:

```sh
2am/infra/aws/repo-script-submit.py --source-dir . --script sim/holdoff/holdoff.py \
    --image-profile sim --needs pdk:ihp-sg13g2 --needs tool:ngspice \
    --shard 'sim/holdoff/_build/out/before.json --without-keeper' \
    --shard 'sim/holdoff/_build/out/fixed.json' \
    --shard 'sim/holdoff/_build/out/seed001.json --seed 1' \
    --output sim/holdoff/_build/out --wait-for-capacity 600 --out ./collected
```

`--seed K` loads the MOS mismatch sections of [milestone C](../mismatch/README.md). These short probes are not C samples.
