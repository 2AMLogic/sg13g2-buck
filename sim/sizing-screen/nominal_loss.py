#!/usr/bin/env python3
"""Loss breakdown for the 205–305 µs selected TT nominal reference.

From sim/, after running the full-filter nominal bench:
    python3 sizing-screen/nominal_loss.py "nominal-switching/corners/<run>/tt_27c_3.00v.wave"
"""

from __future__ import annotations

import bisect
import json
import sys
from pathlib import Path

import screen
from harness import commutation, gate_stress
from harness.runner import parse_measurements


def channel_power(t, series, devices, start, end) -> tuple[float, float]:
    """Mean signed power in both channels, and its share while both drives are off."""
    watts = [0.0] * len(t)
    both_off = [True] * len(t)
    for dev in devices:
        if dev.name not in ("xhs", "xls"):
            continue
        sign = -1 if dev.name == "xhs" else 1
        drain, gate, source = (series[node] for node in (dev.drain, dev.gate, dev.source))
        ids, sdint, vth = (series[commutation._op(dev, key)] for key in ("ids", "sdint", "vth"))
        for k in range(len(t)):
            # HS channel current is positive VIN to SW, LS current SW to PGND.
            watts[k] += sign * (drain[k] - source[k]) * sdint[k] * ids[k]
            both_off[k] = both_off[k] and sign * (gate[k] - source[k]) < vth[k]
    off_watts = [p if off else 0.0 for p, off in zip(watts, both_off)]
    return screen.mean(t, watts, start, end), screen.mean(t, off_watts, start, end)


def measure(wave: Path) -> dict:
    tb = screen.load_testbench(wave.parent / "frozen")
    plan = gate_stress.plan(
        tb.captured_netlist().decode(), tb.analyses, tb.options, wave.name,
        lambda devices: commutation.probes(tb.commutation, devices),
    )
    if plan.problem:
        raise ValueError(plan.problem)
    start, end = 205e-6, 305e-6
    if tb.commutation["settled_from_s"] != start:
        raise ValueError("expected the 205–305 us nominal reference")
    t, series = gate_stress.read_wave(wave, (*plan.nodes, *plan.current_names, *plan.probes))
    if t[0] > start or t[-1] < end:
        raise ValueError("waveform does not cover the measurement window")
    # Include one sample on each side for the interpolated integration limits.
    window = slice(max(0, bisect.bisect_left(t, start) - 1), bisect.bisect_right(t, end) + 1)
    for name, values in series.items():
        series[name] = values[window]
    t = t[window]
    switches, dead_estimate = screen.switch_losses(
        t, series, plan.devices,
        start, end, hs_drive_v=2.4, ls_drive_v=2.4,
    )
    measured = parse_measurements(wave.with_suffix(".log").read_text())
    loss = (measured["pin_all_rails_mw"] - measured["pout_mw"]) * 1e-3
    il_rms = measured["il_rms_ma"] * 1e-3
    dcr, sw_bond = screen.DCR * il_rms**2, 0.030 * il_rms**2
    channel, off = channel_power(t, series, plan.devices, start, end)
    fully_on = sum(s["p_cond_w"] for s in switches.values())
    return {"reference_record": wave.parent.name, "start_s": start, "end_s": end,
            "switches": switches, "p_channel_w": channel, "p_both_off_channel_w": off,
            "p_transition_other_channel_w": channel - fully_on - off,
            "p_dead_from_inductor_w": dead_estimate,
            "p_dcr_w": dcr, "p_sw_bond_w": sw_bond, "p_loss_all_rails_w": loss,
            "p_residual_w": loss - channel - dcr - sw_bond}


if __name__ == "__main__":
    print(json.dumps(measure(Path(sys.argv[1])), indent=2))
