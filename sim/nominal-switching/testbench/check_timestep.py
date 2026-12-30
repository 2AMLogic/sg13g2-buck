#!/usr/bin/env python3
"""Repeat the nominal run at a given tmax and report both switches' junctions.

From sim/: python3 -m harness.cli run nominal-switching ...
Then, with the same PDK and from sim/:
    PYTHONPATH=. python3 nominal-switching/testbench/check_timestep.py 0.5 /path/to/scratch
"""

from __future__ import annotations

import argparse
import csv
import math
import platform
from dataclasses import replace
from pathlib import Path
import subprocess
import sys

from harness import commutation, gate_stress
from harness.corners import CORNERS, PvtPoint
from harness.pdk import find_pdk
from harness.runner import NGSPICE, compose_deck, ngspice_version
from harness.testbench import load
from harness.toolchain import check


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tmax_ns", type=float)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--stop-us", type=float, help="limit the comparison to startup")
    parser.add_argument("--testbench", type=Path, default=Path(__file__).resolve().parent,
                        help="the live or frozen testbench directory")
    args = parser.parse_args()
    if not math.isfinite(args.tmax_ns) or args.tmax_ns <= 0:
        parser.error("tmax_ns must be finite and positive")

    scratch = args.scratch.resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    pdk = find_pdk()
    version = ngspice_version()
    pin_errors = check(pdk.version, version, platform.python_version())
    if pin_errors:
        sys.exit(pin_errors)

    tb = load(args.testbench)
    tran, *analyses = tb.analyses
    command, step, stop, start, _ = tran.split()
    if args.stop_us is not None:
        if not math.isfinite(args.stop_us) or not 0 < args.stop_us * 1e-6 <= gate_stress.stop_time(
                tb.analyses):
            parser.error("--stop-us must be positive and within the nominal transient")
        stop = f"{args.stop_us:g}u"
        analyses = []
        tb = replace(tb, measure={})
    tb = replace(tb, analyses=(f"{command} {step} {stop} {start} {args.tmax_ns:g}n", *analyses))
    point = PvtPoint(CORNERS["tt"], 27, 3.0)
    monitors = gate_stress.plan(
        tb.captured_netlist().decode(), tb.analyses, tb.options, "junctions.wave",
        lambda found: commutation.probes(tb.commutation, found),
    )
    if monitors.problem:
        sys.exit(monitors.problem)
    # Keep the nominal run's save list. Export only the voltages and junction
    # currents needed to apply the same terminal mapping and pulse scoring.
    switch_names = {tb.commutation["high"], tb.commutation["low"]}
    switches = tuple(device for device in monitors.devices if device.name in switch_names)
    nodes = sorted({node for d in switches for node in (d.drain, d.gate, d.source, d.bulk)}
                   - set(gate_stress.GROUND))
    currents = [name for device in switches for name in device.junction_vectors()]
    vectors = " ".join(["time", *(f"v({node})" for node in nodes), *currents])
    wave = scratch / "junctions.wave"
    wave.unlink(missing_ok=True)
    deck = scratch / "junctions.spice"
    deck.write_text(compose_deck(
        tb, pdk, point, num_threads=1, pre_control=monitors.save_lines,
        extra_control=("setplot tran1", f"wrdata {wave.name} {vectors}"),
    ))
    with (scratch / "junctions.log").open("w") as log:
        subprocess.run([NGSPICE, "-b", deck.name], cwd=scratch,
                       stdout=log, stderr=subprocess.STDOUT, check=True)

    time, series = gate_stress.read_wave(wave, [*nodes, *currents])
    if time[-1] < monitors.stop_time_s * (1 - 1e-6):
        sys.exit(f"waveform ends at {time[-1]:g} s, before {monitors.stop_time_s:g} s")
    junction_rows = []
    for result in gate_stress.check(switches, time, series, series, point.temp_c):
        for terminal, junction in result["junctions"].items():
            junction_rows.append({
                "tmax_ns": args.tmax_ns,
                "stop_s": time[-1],
                "samples": len(time),
                "device": result["device"],
                "terminal": terminal,
                "peak_a": junction["peak_a"],
                "peak_time_s": junction["peak_time_s"],
                "peak_forward_v": junction["peak_forward_v"],
                "max_width_s": junction["max_width_s"],
                "max_pulse_charge_c": junction["max_pulse_charge_c"],
                "pulses": junction["pulses"],
            })
    with (scratch / "junctions.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, junction_rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(junction_rows)


if __name__ == "__main__":
    main()
