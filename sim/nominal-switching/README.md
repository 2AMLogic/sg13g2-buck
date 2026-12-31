# Nominal switching bench

The live bench exercises the selected milestone B stage at TT, 27 °C, a 3.00 V source setting and a 12 Ω load. At 2 MHz it ramps the duty from 0.06 to 0.4133 over 120 µs, with 7 ns HS-off and 2 ns LS-off command gaps. It compares 255–305 µs against 205–305 µs and integrates power delivered by VIN and each of the four independent bias supplies. [Nominal record](records/20261231-101659-96db7d9.md) · [Startup checkpoint](../startup-checkpoint/records/20261231-092633-1b703ab.md)

From `sim/` with the pinned PDK and OSDI models installed, run

```sh
python3 -m harness.cli run nominal-switching --num-threads 1 --timeout 4800 \
    --subset-reason "Milestone B selected timing and geometry, nominal point only"
```

The recorded run reached 1.198933 V mean output and drew 99.911 mA at the load. Doubling the window changed the mean by 0.002 mV. Input from VIN and the four bias rails totaled 127.356 mW, with 119.787 mW delivered to the load. The [reference loss breakdown](../startup-checkpoint/records/20261231-092633-1b703ab.md#full-filter-nominal-reference) uses the frozen testbench, its log and the retained local waveform. To reproduce it after a new run, substitute its ID for `<run>`.

```sh
python3 sizing-screen/nominal_loss.py "nominal-switching/corners/<run>/tt_27c_3.00v.wave"
```

## Milestone A baseline

One open-loop point: TT, 27 C, 3.00 V delivered VIN, 12 ohm load, 2.0 MHz. It is **not** a sized design, a PVT characterization or an SOA qualification.

The [nominal record](records/20261230-232500-0f79aad.md) and [edge table](corners/20261230-232500-0f79aad/tt_27c_3.00v.edges.csv) cover 2,276,679 samples and all 888 commutations. The [original run](records/20261230-230146-9a0bd3b.md) finished the transient but its text reader could not decode the binary waveform. The corrected reader scored that same waveform. The [earlier 110 µs record](records/20261230-213028-b4e1cb9.md) used a shorter window.

### Reproduce milestone A

At revision `876bd37`, from `sim/`, with `PDK_ROOT` / `PDK` pointing at IHP-Open-PDK 0.3.0:

```sh
python3 -m harness.cli run nominal-switching --num-threads 1 --timeout 2400 \
    --subset-reason "Milestone A nominal point only"
```

Allow 30 minutes on one core, 12 GB of RAM and 3 GB for the binary waveform. The harness keeps the waveform beside the edge CSV under `nominal-switching/corners/<record-id>/`.

Tools of the recorded run: ngspice 47, IHP-Open-PDK 0.3.0 (`mos_tt`, `cap_typ`), and its compiled models (SHA-256 prefixes: `psp103` `2e4299c4`, `psp103_nqs` `839b1644`, `r3_cmc` `4fead17b`, `mosvar` `25e64a37`).

## Stimulus, fixture and windows

The [frozen milestone A netlist](corners/20261230-232500-0f79aad/frozen/nominal.spice) contains these settings.

| Item | Value |
|---|---|
| Command duty | 0.418 settled (trimmed by hand), raised-cosine soft start from 0.06 over 3-43 us |
| Commanded dead time | 5 ns HS off to LS on, 3 ns LS off to HS on |
| Power-up | VIN and 1.2 V rise 0.1-1.1 us; first command at 3 us |
| Filter and load | 4.7 uH with 120 mohm; 10 uF with 10 mohm and 0.5 nH; 12 ohm |
| Source and board | 10 mohm and 1 nH; 4.7 uF with 5 mohm and 0.3 nH at the pins |
| Package, each of VIN and PGND | 30 mohm and 0.5 nH; the SW bond is the same |
| On die | 200 pF with 0.2 ohm across VIN/PGND; 5 pF on SW |
| Bias rails | ideal sources with 2 ohm: PGND + 2.4 V and VIN - 2.4 V (200 pF each), VIN - 3.0 V cascode bias (20 pF), 1.2 V logic (50 pF) |
| Windows | 175–225 µs (100 periods) and 125–225 µs (200 periods). The transient continues to 225.045 µs for the last commutation. |

The bias sources are ideal and draw no power from VIN. The 125.93 mW input and 118.16 mW output measurements exclude bias power, so the ratio cannot establish converter efficiency.

## Nominal results through 225.045 µs

| Quantity | Value |
|---|---|
| Settled output | 1.190756 V mean over 125–225 µs, 1.459 mVpp, 99.2 mA into 12 Ω |
| Inductor current | 99.25 mA mean, 60.17–138.33 mA, 500.23 mA peak during start-up |
| Settling | 1.190777 V over 175–225 µs. Doubling the window changes the mean by **0.021 mV**, below the 0.36 mV limit |
| Delivered VIN at the pins | 2.952–3.046 V in the window, mean 2.99958 V. The range after the supply ramp is 2.804–3.167 V, **17 mV above the 3.15 V envelope** during start-up |
| SW excursion | down to -2.25 V below PGND; never more than 7 mV above die VIN |
| Gate on-drive (source-referenced) | HS up to 2.41 V, LS up to 2.43 V |
| Hold-off before the first command | HS max 0.16 V (0.46 V under vth), LS 0.02 V |

Hold-off here relies on the idle command stimulus, the gate-source pulls and the latch keepers. Loss of the controller supply while VIN stays up, and shutdown, are not exercised.

### Commutation

The 444 edges in each direction include 200 per direction in the final window. For a short command pulse the integration extends to the start of the following edge window. The incoming drive must reach 90% of the remaining on-state peak within that pulse. All edges had both gate crossings and settled drives.

| Edge | realized dead time, settled / all (ns) | worst charge, all edges (nC) | gate overlap | proposed 0 overlap and ≤0.25 nC |
|---|---|---:|---:|---|
| HS off, LS on | 2.55 / 0.59–2.63 | under 0.000001 | 0 ps | meets |
| LS off, HS on | 3.99 / 3.97–4.00 | 0.01822 | 0 ps | meets |

Counting `VGD` as well as `VGS` shows up to 1.8 ns where both channels can conduct, from the reverse-conducting switch. The criterion as written uses `VGS`; the charge integral is the independent check.

### Stress monitors

All 40 MOSFETs in the netlist are monitored from t = 0: 2 power switches, 8 LV inverter devices, 10 level-shifter devices on the high side, 4 on the low side, and 8 driver devices on each side.

- **0 violations** of the `|VGS|` screens.
- **3 source-supported `VGS` passes**: `xuc1`, `xuc2`, `xh1n`.
- **37 `unqualified`**: opposite-polarity `VGS`, and for the 8 LV devices a rating published at 125 C only.
- `VGD`, `VDS`, `VBS`, drain-to-body and junction current are unrated for all 40. Signed extremes per device are in the record.

Worth attention before sizing:

- **HS `VDS` reaches -5.39 V**, above the 5.3 V minimum DC breakdown of the process specification (a leakage criterion, not a switching rating). It comes from SW undershoot coinciding with ringing on die VIN.
- **Cascode gates need their own bias.** With them at PGND, `|VGS|` reached 3.61 and 3.80 V ([`20261230-210101-0113ecf`](records/20261230-210101-0113ecf.md), FAIL).

### Diode conduction and what to distrust

The LS drain junction shows 887 forward pulses: peak 5.219 mA, up to 4.618 ns and 6.622 pC each. The HS junctions have none. These are small because **the model's channel, not its junction, carries the dead-time current**: a DC check of this geometry at gate 0 gives 7 mA of junction current against 1.5 A of channel current at -2.2 V drain (0.34 mA against 0.10 A at -0.8 V). Real silicon may clamp SW much closer to PGND. Treat the -2.25 V excursion and the diode figures as properties of the compact model, not as predictions.

Displacement current is the remainder of the SW node balance for both switches together, not a per-switch measurement.

## Numerical limits

- The transient is fragile. It needed `gear`, `reltol=1e-4` and `trtol=1`, and stops with "timestep too small" with looser settings or with 0 V ammeters on the switch drains. [`20261230-211154-4079ccd`](records/20261230-211154-4079ccd.md) is such a failure.
- [Timestep comparison](diode-timestep.csv) repeats the first 45.045 µs at successively halved maximum steps. This interval contains the startup peaks and the full soft start. The CSV includes both terminals of both power switches, peak timestamps, junction bias and pulse measurements at each step.

| Maximum step (ns) | LS drain peak (mA) | Peak time (µs) | Longest LS drain pulse (ns) | Largest charge per LS drain pulse (pC) |
|---:|---:|---:|---:|---:|
| 1 | 5.21388 | 11.554165 | 4.61843 | 6.62229 |
| 0.5 | 5.20229 | 12.558698 | 4.61841 | 6.62232 |
| 0.25 | 5.21219 | 13.061114 | 4.61831 | 6.62231 |
| 0.125 | 5.22498 | 11.052060 | 4.61816 | 6.62240 |
| 0.0625 | 5.24804 | 12.558692 | 4.61808 | 6.62214 |

The final halving changed the LS drain peak by 0.023 mA (0.44%), the largest pulse charge by 0.00026 pC, and the longest pulse by 0.000083 ns. The largest sample moved between nearby PWM cycles. The HS drain peak stayed near 1.43 pA with no reported pulses. The startup comparison measures compact-model sensitivity. The IHP data supply no repetitive junction-current rating.

From `sim/`, repeat the startup comparisons against the nominal testbench:

```sh
for step in 1 0.5 0.25 0.125 0.0625
do
    PYTHONPATH=. python3 nominal-switching/testbench/check_timestep.py \
        "$step" "nominal-switching/_build/timestep-$step" --stop-us 45.045 \
        --testbench nominal-switching/corners/20261230-232500-0f79aad/frozen
done
```
