# Simulation

Run the [terminal-voltage fixture](vin-envelope/terminal-stimulus.cir) with `ngspice -b sim/vin-envelope/terminal-stimulus.cir` from the repository root. [DR-0001](../spec/decision-records/DR-0001-target-spec.md#terminal-voltage-fixture) records the imposed waveforms and measured extrema.

The [simulation harness](harness/README.md) handles ngspice testbenches and PVT corner results. SG13G2 device-model bring-up is tracked in [issue #2](https://github.com/2AMLogic/sg13g2-buck/issues/2).
