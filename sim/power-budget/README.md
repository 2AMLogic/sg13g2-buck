# Preliminary power-path resistance and EM budget (issue #3, milestone D)

A calculation, not a simulation and not an extraction. [`budget.py`](budget.py) reads the 45 rated-load (250 mA) tuples of the [full-filter grid](../pvt-grid/README.md) and applies the SG13G2 process specification Rev. 1.2 ([IHP-Open-PDK 0.3.0](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/v0.3.0/ihp-sg13g2/libs.doc/doc/SG13G2_os_process_spec.pdf)) to an **assumed** floorplan. Conclusions are in [`records/`](records/), numbers in [`results/`](results/).

```sh
python3 sim/power-budget/budget.py OUTDIR      # budget.json and tables.md, standard library only
```

## Process data used

| Item | Value | Section |
|---|---|---|
| Sheet resistance, max (typ), mΩ/sq | M1 135 (110); M2–M5 103 (88); TopMetal1 21 (18); TopMetal2 14.5 (11) | 2.13 |
| Temperature coefficient, ppm/K (from 300 K) | M1 3400; M2–M5 3500; TM1 3700; TM2 3800 | 2.13, A.af |
| Line width delta, min (typ), nm; `R = Rs L / (W + delta)` | M1 −64 (−24); M2 −56 (−16); M5 −50 (−20); TM1 −300 (−100); TM2 −340 (−140) | 2.13, A.i |
| Cut resistance, max (typ), Ω | Cont 22 (17); Via1–4 20 (9); TopVia1 4 (2.2); TopVia2 2.2 (1.1) | 2.14 |
| EM limit, 11 years at 105 °C | M1 1, M2–M5 2, TM1 15, TM2 16 mA/µm; M2–M5 lines 0.2–0.3 µm 0.6 mA; Cont 0.3, Via1–4 0.4, TopVia1 1.4, TopVia2 10 mA per cut | 2.15, A.v |
| Slits and wide lines | 30 µm widest line without slits (Slt.c); 5 µm space beside long wide TopMetal2 (TM2.bR) | layout rules Rev. 0.4 |

## Assumed floorplan

| Item | Assumption |
|---|---|
| Trunks: VIN pad → HS source, HS drain → SW pad, LS drain → SW pad, LS source → PGND pad | 150 µm each; four 30 µm TopMetal2 lines with four 30 µm TopMetal1 lines strapped under them |
| HS array | 2400 fingers of 10 µm (the netlist's `ng`), 12 rows of 200, about 176 × 132 µm |
| LS array | 1200 fingers of 10 µm, 6 rows of 200, about 196 × 66 µm |
| Per finger strip (half as many strips per terminal as fingers) | 25 contacts; 20 vias on each of Via1–Via4; M1–M5 stacked, 0.2 µm wide |
| Per terminal over the array | one 3.3 µm TopMetal1 strap per finger row, longest run 44 µm to four 17 µm TopMetal2 stripes |
| TopVia1 / TopVia2 cuts per terminal | HS 4000 / 480; LS 2000 / 240 |
| Current sharing | uniform between parallel lines; cut EM checked with half the cuts carrying everything; a line that collects current uniformly has one third of its end-to-end resistance |
| Temperature | resistance at −40, 27 and 125 °C; EM at the specification's 105 °C |

Pads, bumps and the package (30 mΩ per path in the fixture), the gate-drive and bias nets, the substrate and well return and all capacitor connections are not budgeted.

## Currents and sign conventions

Signs are those of the [grid traces](../pvt-grid/README.md#current-traces); the budget uses magnitudes.

- **Trunks**: package or inductor current (`i_vin_pkg`, `i_l`, `i_pgnd_pkg`) or the adjacent switch envelope, whichever is larger. Both SW trunks are sized for the full inductor current.
- **Switch envelopes**: the traces hold channel currents only. The SW-node remainder `r = i_l − (i_hs_ch − i_ls_ch)` is the displacement and junction current of both switches plus the 5 pF routing capacitance. Each switch is charged the whole of it: RMS = `rms(i_ch)` + `rms(r)`, average likewise with `|r|`, peak = largest `|i_ch| + |r|`. This assumes the two switches' capacitive currents add at the SW node, so neither exceeds `|r|`.
- **Averages, RMS and channel or package peaks** come from the 200-period and whole-run figures in `cases.json.gz`. `rms(r)` comes from the two retained settled periods. The remainder's contribution to a peak is sampled only in the two retained windows.
- **EM basis**: the specification gives one limit per metal or cut and no rule for pulsed or bidirectional current. Margins are reported for average, RMS and whole-run peak, each held as DC.
