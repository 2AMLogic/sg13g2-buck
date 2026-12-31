# design

| File | Content |
|---|---|
| [`buck_stage.spice`](buck_stage.spice) | Open-loop switch stage, gate drivers and level shifters (flat netlist: the stress monitors do not look inside `.subckt`). The source of truth. |
| [`buck_stage.sch`](buck_stage.sch) | The same circuit as an xschem schematic, one symbol per card, connected by net labels. Written by [`make_schematic.py`](make_schematic.py). |

The selected geometry and timing are the inputs to the full-filter grid. That grid, the sizing and checkpoint runs, the mismatch pilot and the power budget were measured before `Rkhq` was added; see the [hold-off screen](../sim/holdoff/README.md) for what has been re-measured. The open-loop bench commands 7 ns from HS off to LS on, 2 ns from LS off to HS on, and a 120 µs raised-cosine soft start. Bias rails and command timing are supplied by the fixture. [Selection and measured limits](../sim/startup-checkpoint/records/20261231-092633-1b703ab.md)

```sh
python3 design/make_schematic.py          # after editing buck_stage.spice
klt netlist design/buck_stage.sch -o /tmp/buck_stage.spice \
    --rcfile "$PDK_ROOT/$PDK/libs.tech/xschem/xschemrc"   # compare device cards
```

The netlist `klt netlist` produces has the same `X`, `R` and `V` cards as `buck_stage.spice` (it appends `m=1` to resistors). `sim/tests/test_commutation.py` checks without a PDK that the schematic and the bench are both generated from this netlist.

## Topology

- **Power switches**: `sg13_hv_pmos` 24000/0.5 µm (2400 fingers) from VIN to SW, `sg13_hv_nmos` 12000/0.6 µm (1200 fingers) from SW to PGND, with 10 and 20 ohm series gate resistors and 100 kohm gate-source pulls.
- **Drivers**: four-stage HV inverter chains. The low side runs between `vdrv` (PGND + 2.4 V) and PGND, the high side between VIN and `vneg` (VIN - 2.4 V), so each gate swings 2.4 V relative to its own source.
- **Level shifters**: 1.2 V LV inverters, a cross-coupled HV shifter to the 2.4 V domain, and for the high side a second cross-coupled latch at VIN with cascode PMOS devices whose gates connect to `vcas` (biased 3.0 V below die VIN in the nominal bench). Keeper resistors default both paths to "off", including the first high-side latch while the rails ramp (`Rkhq`, [hold-off screen](../sim/holdoff/README.md)).
