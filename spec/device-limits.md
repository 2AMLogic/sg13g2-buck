# Device terminal and body-diode limits for the buck

**Status: proposed.** Engineering record for [issue #4](https://github.com/2AMLogic/sg13g2-buck/issues/4). It changes no spec row, no VIN bound and no SOA rating; the README "Device terminal SOA" row stands as written.

**Result: the converter's repetitive switching SOA is not qualified.** IHP publishes one kind of terminal rule, a `VGS` magnitude at a single temperature. It publishes nothing for `VGD`, `VDS`, `VBS`, drain-to-body bias or body-diode current, and no pulse, duty or lifetime condition for any of them, including `VGS`.

## Sources

All from [IHP-Open-PDK v0.3.0](https://github.com/IHP-GmbH/IHP-Open-PDK/tree/v0.3.0), the version pinned in `sim/toolchain.json`. "PS" is [`SG13G2_os_process_spec.pdf`](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/v0.3.0/ihp-sg13g2/libs.doc/doc/SG13G2_os_process_spec.pdf), Rev. 1.2 (2023-12-20).

| Rule | Source text | Where | Monitor rule id |
|---|---|---|---|
| R1 | `VGS ≤ 3,3V (Maximum) @ 27°C for LG ≥ 0,6 µm` (HV-NMOS) | PS §2.4, p. 9 | `IHP-PS1.2-2.4-VGS` |
| R2 | `VGS ≤ 3,3V (Maximum) @ 27°C for LG ≥ 0,5 µm` (HV-PMOS) | PS §2.5, pp. 9–10 | `IHP-PS1.2-2.5-VGS` |
| R3 | `VGS ≤ 1,65 V @ 125°C` (NMOS) | PS §2.1, pp. 7–8 | `IHP-PS1.2-2.1-VGS` |
| R4 | `VGS ≤ 1,65 V @ 125°C` (PMOS) | PS §2.2, p. 8 | `IHP-PS1.2-2.2-VGS` |

The headings give no polarity. Reading them as the normal on-drive polarity of each device (the signs of the saturation-current conditions, PS Attachment A.b1/A.b2, p. 22) is this record's interpretation, and the opposite polarity is left unrated.

## Public values that are not treated as ratings

| Value | Where | Why it is not a rating |
|---|---|---|
| Drain breakdown `BVDSS` (LV min 2.0 V / −2.2 V; HV min 5.3 V / −5.3 V) | PS §§2.1, 2.2, 2.4, 2.5; conditions A.f1/A.f2, p. 22 | DC leakage-criterion current with `VGS = VBS = 0` on a `W = 10 µm` monitor of one length. No time, duty or lifetime. |
| Junction breakdown, 12 V / −12 V | PS same sections; A.f3, p. 22 | DC current-density criterion on an STI-bounded diode. Reverse breakdown, not forward conduction. |
| "Maximum drain-source voltage" 3.3 (HV), 1.5 (LV) | header comments of `libs.tech/ngspice/models/cornerMOShv.lib`, `cornerMOSlv.lib` | A model-file header. No source says it is a reliability rating. |
| `VGS_MAX`/`VGD_MAX`/`VGB_MAX`/`VDS_MAX` 3.0 (HV), 1.6 (LV); `VDB_MAX`/`VSB_MAX` 1.6 (both) | `libs.tech/ngspice/models/sg13g2_mos{hv,lv}_parm.lib` | Parameters of an optional model warning (`SWSOA = 0`, and compiled only if the Verilog-A is built with `SOAcheck`, which this repo's build does not define). Undocumented, and they disagree with R1–R2 and the header above. |
| Current densities | PS §2.15, p. 16 | Metal, contacts and vias only. |
| Latch-up guidelines LU.a–LU.d1 | [layout rules](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/v0.3.0/ihp-sg13g2/libs.doc/doc/SG13G2_os_layout_rules.pdf) §7.2 | Tie spacing and guard rings. Layout practice, not an allowable injected current. |

A text search of PS found no transistor or body-diode current, pulse-duration or duty rating.

## Limits by device class and quantity

`VXY = V(X) − V(Y)` with netlist terminal names, including when the channel conducts in reverse (the convention proposed in PR #6). The HV driver and LV control classes contain both polarities. The switch-node notes apply to the two power switches.

| Device class | Quantity | Bound and source | Polarity | Geometry | Temperature | Pulse / duty / lifetime | Status |
|---|---|---|---|---|---|---|---|
| HV PMOS high side | VGS | −3.3 to 0 V (normal on-drive) [R2] | − only; positive unrated | drawn L ≥ 0.5 µm | 27 °C only | source silent | supported, monitored |
| HV PMOS high side | VGD | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| HV PMOS high side | VDS | **IHP supplies no rating.** | both (− blocking, + in commutation): unrated | none to state | none to state | source silent | **unqualified** |
| HV PMOS high side | VBS | **IHP supplies no rating.** | both (− forward-biases source junction): unrated | none to state | none to state | source silent | **unqualified** |
| HV PMOS high side | Drain-to-body (VDB) | **IHP supplies no rating.** | both (+ forward-biases drain junction): unrated | none to state | none to state | source silent | **unqualified** |
| HV PMOS high side | Body-diode forward current / density | **IHP supplies no rating.** | forward (drain→well, source→well): unrated | none to state | none to state | source silent | **unqualified** |
| HV NMOS low side | VGS | 0 to +3.3 V (normal on-drive) [R1] | + only; negative unrated | drawn L ≥ 0.6 µm | 27 °C only | source silent | supported, monitored |
| HV NMOS low side | VGD | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| HV NMOS low side | VDS | **IHP supplies no rating.** | both (+ blocking, − in commutation): unrated | none to state | none to state | source silent | **unqualified** |
| HV NMOS low side | VBS | **IHP supplies no rating.** | both (+ forward-biases source junction): unrated | none to state | none to state | source silent | **unqualified** |
| HV NMOS low side | Drain-to-body (VDB) | **IHP supplies no rating.** | both (− forward-biases drain junction): unrated | none to state | none to state | source silent | **unqualified** |
| HV NMOS low side | Body-diode forward current / density | **IHP supplies no rating.** | forward (body→drain, body→source): unrated | none to state | none to state | source silent | **unqualified** |
| HV driver | VGS | PMOS: −3.3 to 0 V [R2]; NMOS: 0 to +3.3 V [R1] | normal polarity only; opposite unrated | PMOS L ≥ 0.5 µm; NMOS L ≥ 0.6 µm | 27 °C only | source silent | supported, monitored |
| HV driver | VGD | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| HV driver | VDS | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| HV driver | VBS | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| HV driver | Drain-to-body (VDB) | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| HV driver | Body-diode forward current / density | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| LV control | VGS | NMOS: 0 to +1.65 V [R3]; PMOS: −1.65 to 0 V [R4] | normal polarity only; opposite unrated | source states no condition | 125 °C only | source silent | supported, monitored |
| LV control | VGD | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| LV control | VDS | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| LV control | VBS | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| LV control | Drain-to-body (VDB) | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |
| LV control | Body-diode forward current / density | **IHP supplies no rating.** | both: unrated | none to state | none to state | source silent | **unqualified** |

For the four `VGS` rows:

- **Magnitude screen.** `|VGS|` above 3.3 V (HV) or 1.65 V (LV) is a violation in either polarity, at any temperature and gate length. This is the README limit, used to reject. Staying under it does not qualify a condition the source does not cover.
- **`pass`** needs all of: within the limit, no opposite-polarity excursion beyond 1 mV (solver noise), the rated temperature, and for HV a netlist gate length at or above the rated one. Otherwise the result is `unqualified`.
- The source gives no pulse width, duty or lifetime, so no overshoot above the limit is allowed for any duration.

## Inductive dead-time commutation

With positive inductor current, SW falls below PGND and the low-side drain junction conducts. With reversed current, SW rises above VIN and the high-side drain junction conducts. Source and body tied together read `VBS = 0` in both events, so `VDB` and the junction currents must be read.

| Item | How it is measured | How it is judged |
|---|---|---|
| Peak diode current | Per device and per junction, PSP103 `ijs`/`ijd` mapped to netlist terminals, at every accepted timestep; halve `tmax` until it converges | **Unqualified**: no IHP limit |
| Current density | Peak divided by total gate width (`w × m`) is reported for comparison only. A junction-area density needs extracted `AD`/`AS`/`PD`/`PS` | **Unqualified** |
| Pulse width | Time the junction voltage exceeds +0.3 V (a reporting threshold, not a limit), edges taken at the neighbouring samples, so an upper bound | **Unqualified** |
| Charge | Trapezoidal integral of forward junction current, per pulse and total | **Unqualified** |
| Repetition | Pulse count and `(pulses − 1) / (last start − first start)`; the lifetime pulse count follows from a mission profile that is not yet specified | **Unqualified** |
| Well / substrate injection | **Not simulated**: the model has no minority-carrier injection, stored charge, reverse recovery or parasitic bipolar. Needs extracted well/tap resistance, a layout check of LU.a–LU.d1 and guard rings, and silicon measurement of substrate current and latch-up trigger margin | **Unqualified**: layout practice can be checked, but no allowable injection is published |

### What the monitor can and cannot see

The HV and LV wrappers instantiate PSP103, whose JUNCAP2 junctions are the body diodes; there is no separate diode element. PSP exchanges drain and source internally when the type-normalised `VDS` is negative, so `ijd` alone does **not** mean the netlist drain: a forward-biased drain appears in `ijs`. The monitor maps the pair back from the sign of `VDS` at each sample. The [body-diode bench](../sim/body-diode/testbench/tb.json) checks the drain junction of an HV NMOS and an HV PMOS against a series bulk ammeter in ngspice (records under [`sim/body-diode/records/`](../sim/body-diode/records/)). This establishes what the model reports, not what silicon does.

## Unqualified operating conditions

Each of these depends on a missing rating:

1. Any blocking state: `VDS`, `VGD` and `VDB` of the off switch, including DC off-state at VIN, startup, PFM sleep and short-circuit.
2. Any commutation: dead-time diode conduction and SW overshoot or undershoot, on both switches.
3. Hard switching with simultaneous drain voltage and current (hot-carrier stress), including current limit.
4. Any `VBS` other than 0, including stacked driver or level-shifter devices.
5. HV `VGS` at any temperature other than 27 °C, and LV `VGS` at any temperature other than 125 °C. That covers most of the −40 to 125 °C matrix.
6. Any opposite-polarity `VGS`.
7. HV devices with L below 0.6 µm (NMOS) or 0.5 µm (PMOS).
8. Operating lifetime and duty for every quantity, `VGS` included.

## Questions for IHP

Not sent. Whether to send them, including by opening a public issue on the PDK, is the operator's decision, and no reply is assumed.

1. What are the maximum repetitive and DC values of `VGD`, `VDS`, `VBS` and drain-to-body voltage for `sg13_hv_nmos`, `sg13_hv_pmos`, `sg13_lv_nmos` and `sg13_lv_pmos`, and at which lengths, temperatures, duty cycles and lifetime?
2. Do the `VGS` limits of process specification Rev. 1.2 §§2.1–2.5 hold from −40 to 125 °C? Do they apply to both polarities? Is a short overshoot above them allowed, and with what duration and duty?
3. Is "Maximum drain-source voltage" 3.3 / 1.5 in the `cornerMOShv.lib` / `cornerMOSlv.lib` headers a reliability rating?
4. What are the `*_MAX` parameters in `sg13g2_mos{hv,lv}_parm.lib` based on, and why do they differ from the process specification (3.0 V against 3.3 V; `VDB_MAX = 1.6` on 3.3 V devices)?
5. What forward current or current density, pulse width, charge and repetition rate may the drain-body diodes carry in inductive switching, over what lifetime?
6. Are there guard-ring, tie-spacing or placement rules beyond §7.2 for a power stage that injects into the well or substrate every cycle, and is latch-up test data available?
7. Is there a hot-carrier or TDDB model, or a safe-operating-area document, for these devices that is not in the open PDK?

## Enforcement

[`sim/harness/gate_stress.py`](../sim/harness/gate_stress.py) runs on every SG13G2 MOSFET of any testbench with such a device, over every accepted transient timestep. A violation fails the run and names the device and rule id. Unrated quantities are reported with signed extremes and status `unqualified`, never `pass`, and every record says SOA is not qualified. A run's overall `pass` refers to its stated checks and this screen, not to SOA. Pass and intentional-violation cases are in [`sim/tests/test_gate_stress.py`](../sim/tests/test_gate_stress.py) (synthetic waveforms; no converter waveforms exist yet).

Limits of the monitor: MOSFETs inside a `.subckt` are refused (hierarchical converter netlists will need that extended), node voltages are those of the netlist (package and well resistance count only if the testbench models them), and self-heating is not modelled.
