# Simulation

Testbenches and PVT corner results (ngspice). `harness/` is the sim-harness core (see [harness/README.md](harness/README.md)).

## SG13G2 setup

- PDK: IHP-Open-PDK 0.3.0, pinned in `toolchain.json` and read from the install's `.fetched-version`. Model files are named in `pdk.json`; point at an install with `PDK_ROOT` (or `SG13G2_PDK_PATH`).
- Simulator: ngspice 46 or newer. A wrong or unknown PDK version, or an older ngspice, makes `run` and `selftest` exit 3 before simulating.
- Verilog-A (OSDI) models: `sim/tools/build-osdi.sh --check` verifies that they exist and load; `sim/tools/build-osdi.sh` compiles them into the install with a checksum-pinned `openvaf-r` (on a shared install, point it at a copy).

## Checks without a PDK (CI)

```
python3 -m pip install pytest==8.4.2
python3 -m pytest sim/tests
```

## Terminal stress monitors

Every SG13G2 MOSFET in a testbench is found from its netlist and monitored at every timestep of the transient: signed VGS, VGD, VDS, VBS and drain-to-body voltage, and the current of both body junctions. Only |VGS| has a published limit (3.3 V for `sg13_hv_*`, 1.65 V for `sg13_lv_*`, equality allowed); a violation fails the run and names the device and rule, and a deck that cannot be checked fails too (the rules are in [`harness/gate_stress.py`](harness/gate_stress.py)). **Everything else is reported `unqualified`, never as a pass**, so no run qualifies the converter's SOA: see [`spec/device-limits.md`](../spec/device-limits.md).

## Experiments

[`nominal-switching/`](nominal-switching/README.md) exercises the [switch stage and drivers](../design/) in a package, filter and load fixture at a 3.00 V source setting, nominal 100 mA, 2.0 MHz, TT, 27 C. The open-loop bench compares the mean output over 255–305 µs (100 periods) with 205–305 µs (200 periods). The difference must be below 0.36 mV. It monitors all 40 MOSFETs from power-up through 305.045 µs and measures [both commutations](harness/commutation.py) each cycle after enable. The [records](nominal-switching/records/) link to the frozen inputs and logs.

From `sim/`, allow one core, 24 GB of RAM and 4 GB for the binary waveform. The 305 µs solver process reached 16.1 GiB of resident memory plus swap on the reference host. The harness stores the waveform beside the edge CSV under `nominal-switching/corners/<record-id>/`. Git ignores the waveform.

```
python3 nominal-switching/testbench/make_testbench.py   # only after editing design/ or the stimulus
python3 -m harness.cli run nominal-switching --num-threads 1 --timeout 4800 \
    --subset-reason "Milestone B selected timing and geometry, nominal point only"
```

The `gear` integration and tight tolerances in `tb.json` are needed for convergence: with default tolerances, or with 0 V ammeters in series with the power-switch drains, the transient stops with "timestep too small" at a switching edge. A change to the circuit or stimulus can bring that back.

[`sizing-screen/`](sizing-screen/README.md): periodic-steady-state sweeps of switch width and dead time, the PVT/load grid and bias extremes at the selected setting, and one start-up from zero. It is a screen, not the milestone B qualification.

[`startup-checkpoint/`](startup-checkpoint/README.md): full-filter start-up from zero at line, load, PVT and bias extremes, to choose dead time and soft-start length. The [selection record](startup-checkpoint/records/20261231-092633-1b703ab.md) reconciles the twelve points and links the longer nominal reference.

[`pvt-grid/`](pvt-grid/README.md): the 135-tuple full-filter grid of milestone B, with stress, edges, loss and rated-load current traces. The [grid record](pvt-grid/records/20261231-134500-83323b2.md) lists out-of-envelope and non-convergent tuples. The [follow-up record](pvt-grid/records/20261231-155149-bfacaf3.md) completes the two non-convergent ones with a looser solver tolerance.

[`mismatch/`](mismatch/README.md) exercises fixed MOS mismatch seeds on ten cases of the full-filter grid and reports coverage against the 375 seeded samples and one matched control that [DR-0002](../spec/decision-records/DR-0002-mismatch-sampling.md) requires. They replace the original 27,000-sample matrix. The [pilot record](mismatch/records/20261231-190932-a8475d5.md) predates DR-0002: it reports two startup hold-off failures in six sampled transients and estimates the cost of the original matrix. Calibration has started: the [first seven samples](mismatch/records/20270101-200226-1bb8be6.md) give two passes and five that need a longer window. The remaining samples wait for DR-0002's spend gate.

[`holdoff/`](holdoff/README.md): start-up hold-off of both power switches over the 135 tuples, with and without the high-side keeper `Rkhq`. The [record](holdoff/records/20261231-205500-918a4f0.md) reports the defect it fixes.

[`power-budget/`](power-budget/README.md): the preliminary resistance and EM budget of milestone D, calculated from the grid's rated-load currents and an assumed floorplan. The [budget record](power-budget/records/20261231-162608-eef7cff.md) lists the allocation it breaks and the items pending qualification.

[`loop-study/`](loop-study/README.md): behavioral sizing of the voltage-mode type III compensation over 144 filter, line, output and load cases, with the amplifier requirements and a switching load-step comparison. The [record](loop-study/records/20270102-152538-87a6ca0.md) lists the limiting cases.

[`body-diode/`](body-diode/testbench/tb.json): imposed drain excursions that check the junction current the monitors read from the model against a series bulk ammeter. Not a commutation simulation.

[`smoke/`](smoke/testbench/tb.json): one HV and one LV MOSFET of each polarity and a `cap_cmim`, showing the models load and simulate. Its supplies are bench supplies (2.5 V for HV, 1.2 V for LV), not `VIN`, and it says nothing about the converter.

From `sim/`:

```
# one point: tt, 27 C, nominal bench supply
python3 -m harness.cli run smoke --corners tt --nominal-only --subset-reason "<why>"
# process sensitivity and its typical-only negative control (45 + 45 points)
python3 -m harness.cli selftest smoke
```

A single point may run on a dispatch worker. The full selftest is a grid: on a fleet host submit it to the Spot batch fleet with `2AMLogic/2am` `infra/aws/repo-script-submit.py` (`--needs pdk:ihp-sg13g2 --needs tool:ngspice --wait-for-capacity 600`).

**Why the recorded smoke run is one point:** it establishes only that the models load, the devices give finite values and the stress check runs on real waveforms. It characterizes nothing over PVT, so the record is marked as a subset of the mandated matrix.

### Terminal-voltage fixture

Run the [terminal-voltage fixture](vin-envelope/terminal-stimulus.cir) with `ngspice -b sim/vin-envelope/terminal-stimulus.cir` from the repository root. [DR-0001](../spec/decision-records/DR-0001-target-spec.md#terminal-voltage-fixture) records the imposed waveforms and measured extrema.
