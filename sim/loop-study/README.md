# Voltage-mode compensation study (issue #34)

One type III candidate, an averaged model of the power stage, and a behavioral switching comparison. No transistor-level amplifier, ramp or comparator is involved and no specification row changes. Results are in [`records/`](records/).

```sh
python3 sim/loop-study/loop_study.py sweep OUTDIR        # 144 cases, standard library only, 20 s
python3 sim/loop-study/loop_study.py step OUTDIR/step    # two local ngspice runs, 30 s, 250 MB of scratch
```

Python 3.12 and ngspice 47 were used. Output directories must not exist.

## Candidate

| Part | Value | | Location |
|---|---|---|---|
| R1 (VOUT to FB, upper divider) | 200 kΩ | integrator unity gain | 11.6 kHz |
| R2 + C1 (FB to amplifier output) | 180 kΩ, 68 pF | zero 1 | 13.0 kHz |
| R3 + C3 (across R1) | 4 kΩ, 30 pF | zero 2 | 26.0 kHz |
| | | pole 1 (R3, C3) | 1.33 MHz |
| C2 (FB to amplifier output) | 0.6 pF | pole 2 (R2, C2) | 1.49 MHz |
| RB (FB to ground) | 400 / 200 / 100 kΩ for 0.90 / 1.20 / 1.80 V | | |

**Why type III.** The filter resonates at 19–30 kHz and its ESR zero is at 0.66–4 MHz, above crossover. At the crossovers found here the plant and delay leave 6–21° of margin. A type II network adds at most 0° (−90° from its integrator, +90° from its zero), so it could not exceed that at the same crossover.

## Model

- **Averaged plant** (forced synchronous PWM): `L di/dt = d(VIN − R_H i) − (1 − d) R_L i − R_C i − vout`. `R_H` and `R_L` are each switch plus 30 mΩ of package. `R_C` is 120 mΩ DCR plus the 30 mΩ SW package path. These are the [grid fixture](../nominal-switching/testbench/nominal.spice)'s values, and 120 mΩ is the specification's hot maximum.
- **Operating point**: `D = (VOUT + I(R_L + R_C)) / V_E` with `V_E = VIN − I(R_H − R_L)`. VIN is the delivered pin voltage.
- **Load**: the resistor VOUT/IOUT. A constant-current load is a sensitivity run.
- **PWM**: trailing edge, naturally sampled. The ramp is 0.30–0.90 V, so the duty gain is 1/0.6 V. Amplitude does not depend on VIN or FSW and there is no VIN feed-forward, so loop gain follows VIN (+17 % from 2.70 to 3.15 V). Comparator, logic and gate drive are one 50 ns delay, an assumed budget.
- **Divider**: VREF is 0.60 V, so the DC feedback factor is 0.667 / 0.500 / 0.333 at 0.90 / 1.20 / 1.80 V. FB is a virtual ground, so RB affects the loop only through the amplifier's finite gain.
- **Amplifier**: 60 dB DC gain, one pole, 20 MHz GBW, zero output resistance. These are assumptions for the candidate.
- **Idealized**: dead time, switching loss, package and capacitor inductance, input-source impedance, FB pin capacitance, L and C variation with current or frequency.

### Switch resistance at unmeasured points

Each study point takes the channel resistances of one TT 27 °C [grid case](../pvt-grid/README.md):

- **VIN**: the source setting equal to the study VIN. Mean pin voltage is within 1.3 mV of it.
- **Load**: 250 mA uses the 250 mA case. 50 mA uses the 100 mA case, the lowest loaded grid point. From 100 to 250 mA resistance changes by less than 2 %.
- **VOUT**: 0.90 and 1.80 V reuse the 1.20 V grid. Gate drive is fixed at 2.4 V, so on-resistance does not follow VOUT.
- **Stage revision**: the [hold-off-fixed run](../pvt-grid/records/20261231-235400-f7ecd9b.md) if it has the case (all 250 mA points), otherwise the [earlier full grid](../pvt-grid/records/20261231-155149-bfacaf3.md) (all 50 mA points). `cases.csv` names the case, run and stage commit in every row.

## Conventions

- Loop gain `T` is broken at the amplifier output with the negative-feedback sign removed. Phase is unwrapped from 10 Hz and the search ends at FSW/2.
- **Phase margin** is 180° + phase at unity gain. With several unity crossings the smallest is reported and the case fails. With none the case is `unresolved`.
- **Gain margin** is −|T| in dB at the −180° crossings above crossover, smallest first. With none it is a bound, −|T| at FSW/2. A −180° crossing below crossover is a separate gain-reduction margin (`low_gm_db`).
- **Study objectives**: phase margin ≥ 50°, gain margin ≥ 10 dB, crossover from 58 kHz (twice the highest lossless filter resonance) to 200 kHz (FSW/10). They are design aims of this study, not specification rows.

## Switching frequency

The sweep uses 2.0 MHz. In this model FSW changes only the ripple, so the crossovers and margins are the same at 1.7 and 2.3 MHz, provided the ramp amplitude is held. Lower FSW brings the crossover closer to the sampling limit and increases reverse current. `cases.csv` therefore also gives the minimum inductor current at 1.7 MHz.

## Load step

[`step.cir`](results/20270102-152538-87a6ca0/step/step.cir) holds two converters with identical cards except the modulator: a comparator against the ramp, or the averaged duty. Conditions are 3.00 V, 1.20 V, 4.7 µH, 10 µF, 10 mΩ ESR, 2.0 MHz. A 24 Ω resistor carries 50 mA and a current source adds 200 mA in 100 ns, then removes it. Each direction is run at four positions in the switching period.

- **Ripple**: both outputs pass through the same centred 500 ns (one-period) mean. The unfiltered switching peak is reported separately.
- **Peak deviation** is measured from that model's own final mean, the last 20 periods of the window.
- **Recovery** is the last time outside ±6 mV (0.5 % of VOUT) of the final mean, from the start of the load edge. The window is 99.5 µs.
