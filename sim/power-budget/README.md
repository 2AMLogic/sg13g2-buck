# Preliminary power-path resistance and EM budget (issue #3, milestone D)

A calculation, not a simulation and not an extraction. [`budget.py`](budget.py) reads the 45 rated-load (250 mA) tuples of the [full-filter grid](../pvt-grid/README.md) and applies the SG13G2 process specification Rev. 1.2 ([IHP-Open-PDK 0.3.0](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/v0.3.0/ihp-sg13g2/libs.doc/doc/SG13G2_os_process_spec.pdf)) to an **assumed** floorplan. Conclusions are in [`records/`](records/), numbers in [`results/`](results/).

```sh
python3 sim/power-budget/budget.py OUTDIR      # new budget.json and tables.md, standard library only
```

Use a fresh output directory. The calculator refuses to overwrite either file. To reproduce a historical result, use the calculator revision in its record ID with the recorded grid and design inputs. The [original budget](records/20261231-151204-5df411c.md) used the [5df411c floorplan](https://github.com/2AMLogic/sg13g2-buck/blob/5df411c/sim/power-budget/README.md).

## Process data used

| Item | Value | Section |
|---|---|---|
| Sheet resistance, max (typ), mΩ/sq | M1 135 (110); M2–M5 103 (88); TopMetal1 21 (18); TopMetal2 14.5 (11) | 2.13 |
| Temperature coefficient, ppm/K (from 300 K) | M1 3400; M2–M5 3500; TM1 3700; TM2 3800 | 2.13, A.af |
| Line width delta, min (typ), nm; `R = Rs L / (W + delta)` | M1 −64 (−24); M2–M4 −56 (−16); M5 −50 (−20); TM1 −300 (−100); TM2 −340 (−140) | 2.13, A.i |
| Cut resistance, max (typ), Ω | Cont 22 (17); Via1–4 20 (9); TopVia1 4 (2.2); TopVia2 2.2 (1.1) | 2.14 |
| EM limit, 11 years at 105 °C | M1 at 0.16–0.36 µm carries 0.36 mA, then 1 mA/µm above 0.36 µm. M2–M5 at 0.20–0.30 µm carry 0.6 mA, then 2 mA/µm above 0.30 µm. TM1 and TM2 carry 15 and 16 mA/µm. Cont 0.3, Via1–4 0.4, TopVia1 1.4, TopVia2 10 mA per cut | 2.15, A.v |
| Slits and wide lines | 30 µm widest line without slits (Slt.c); 5 µm space beside long wide TopMetal2 (TM2.bR) | layout rules Rev. 0.4 |

## Assumed floorplan

| Item | Assumption |
|---|---|
| Trunks: VIN pad → HS source, HS drain → SW pad, LS drain → SW pad, LS source → PGND pad | 150 µm each. Four 30 µm TopMetal2 lines over four 30 µm TopMetal1 lines. Each pair has a 4 × 5 TopVia2 array at each end |
| HS array | 2400 fingers of 10 µm (the netlist's `ng`), 12 rows of 200, about 176 × 132 µm |
| LS array | 1200 fingers of 10 µm, 6 rows of 200, about 196 × 66 µm |
| Per finger strip (half as many strips per terminal as fingers) | 25 contacts and 20 vias on each of Via1–Via4. Drawn widths are 0.24 µm on M1–M4 and 0.62 µm on M5 |
| Per terminal over the array | one 3.3 µm TopMetal1 strap per finger row, longest run 44 µm to four 17 µm TopMetal2 stripes |
| TopVia1 / TopVia2 cuts per terminal | 3 TopVia1 per finger strip and 8 TopVia2 per strap/stripe crossing. HS 3600 / 384, LS 1800 / 192 |
| Current sharing | Identical lines share equally. Different parallel layers share in proportion to their conductance at 105 °C for EM. Half the cuts carry all the current in the cut EM screen. Uniform collection gives a loss-equivalent resistance of R/3 |
| Temperature | resistance at −40, 27 and 125 °C; EM at the specification's 105 °C |

Both trunk endpoints are on TM2. Each end has 80 TopVia2 cuts across the four line pairs. A 4 × 5 array of 0.90 µm cuts with 1.06 µm spaces and 0.50 µm enclosure occupies 7.78 × 9.74 µm within the 30 µm line. With no intermediate ties, the TM1 branch adds two end resistances of 2.2 Ω / 80 to the TM1 line at maximum cut resistance. The TM2 line runs in parallel with that branch. Each end carries the same TM1 current, shared by 40 active cuts for EM.

Each 10 µm finger strip holds one column of 25 contacts on a 0.40 µm pitch and 20 vias per lower level on a 0.50 µm pitch. A 0.19 µm Via1 needs 0.21 µm of M1 across the strip. The columns leave at least 0.05 µm of metal beyond their ends. The 0.62 µm M5 strip gives 0.10 µm enclosure on each side of a 0.42 µm TopVia1. At the tightest finger pitch (0.88 µm on HS), adjacent M5 strips have 0.26 µm clearance against a 0.24 µm requirement.

At each M5/TM1 crossing, three TopVia1 cuts in a column take 2.94 µm along the 3.3 µm strap width, including two 0.42 µm spaces and 0.42 µm enclosure at both ends. Each 3.3 × 17 µm TM1/TM2 crossing fits one row of eight TopVia2 cuts. Including 1.06 µm spaces and 0.50 µm enclosure on all sides, its footprint is 1.90 × 15.62 µm. There are 48 crossings per HS terminal and 24 per LS terminal. These checks cover the assumed landings. Full-array DRC and extraction remain pending. [SG13G2 layout rules, Cnt, M1, Mn, V1, Vn, TV1 and TV2](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/v0.3.0/ihp-sg13g2/libs.doc/doc/SG13G2_os_layout_rules.pdf)

Pads, bumps and the package (30 mΩ per path in the fixture), the gate-drive and bias nets, the substrate and well return and all capacitor connections are not budgeted.

## Currents and sign conventions

Signs are those of the [grid traces](../pvt-grid/README.md#current-traces); the budget uses magnitudes.

- The **trunk sizing current** for each statistic is the larger of its package or inductor current and the adjacent switch estimate. Both SW trunks are screened against the full inductor current.
- **Package, inductor and channel measurements** include averages and RMS over 200 settled periods, plus peaks over the whole 305.045 µs run. Individual switch terminal currents were not recorded.
- The **switch terminal estimate** assigns each switch the net SW remainder `r = i_l − (i_hs_ch − i_ls_ch)`, which includes both switches’ non-channel contributions and the 5 pF routing capacitance. Average and RMS use the 200-period channel statistic plus the corresponding statistic of the remainder magnitude over the last two settled periods. Peak sizing uses the larger of the whole-run channel magnitude and the largest sampled `|i_ch| + |r|` in the two retained 1 µs windows. A spike can occur outside either window, and opposite contributions can cancel even inside a window.
- The **105 °C EM screen** treats each sizing statistic as DC. Whole-run switch terminal peaks, the resulting EM margins and peak drops remain pending until individual terminal waveforms are available. The array voltage estimate uses current times loss-equivalent resistance. A uniformly loaded line fed at one end has a far-end drop of I × R/2.
- **Conduction loss** uses measured VIN and PGND package RMS in their respective trunks and each switch’s channel RMS in its SW trunk and both array terminals. The latter terms omit displacement and junction currents.
