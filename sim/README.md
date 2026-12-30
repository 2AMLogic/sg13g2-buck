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

[`nominal-switching/`](nominal-switching/testbench/tb.json): the switch stage and drivers of [`design/`](../design/) in a package, filter and load fixture at 3.00 V, 100 mA, 2.0 MHz, TT, 27 C. Open loop, from power-up to a settled window at 90-110 us, with every MOSFET monitored and both commutations measured ([`harness/commutation.py`](harness/commutation.py)). Records are under [`nominal-switching/records/`](nominal-switching/records/). Reproduce from `sim/` (about 15 min on one core, ~1 GB of memory, a few GB of scratch waveform that is not committed):

```
python3 nominal-switching/testbench/make_testbench.py   # only after editing design/ or the stimulus
python3 -m harness.cli run nominal-switching --num-threads 1 --timeout 1800 --subset-reason "<why>"
```

The `gear` integration and tight tolerances in `tb.json` are needed for convergence: with default tolerances, or with 0 V ammeters in series with the power-switch drains, the transient stops with "timestep too small" at a switching edge. A change to the circuit or stimulus can bring that back.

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
