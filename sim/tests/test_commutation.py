"""Edge measurements on synthetic waveforms, and design/bench consistency.
No PDK and no simulator needed."""

from __future__ import annotations

import importlib.util
import json
import re
from array import array
from dataclasses import replace
from pathlib import Path

import pytest

from harness import cli, commutation, gate_stress
from harness.corners import CORNERS, DEFAULT_TEMPERATURES_C, PvtPoint, build_grid
from harness.report import matrix_conformance
from harness.testbench import load

REPO = Path(__file__).resolve().parents[2]
BENCH = REPO / "sim" / "nominal-switching"
DT = 0.1e-9
N = 1000  # 100 ns


def _module(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _spec():
    return dict(load(BENCH).commutation, settled_from_s=0.0)


def _devices():
    return gate_stress.devices(
        "XHS sw ghs vin vin sg13_hv_pmos w=1u l=0.5u\n"
        "XLS sw gls pgnd pgnd sg13_hv_nmos w=1u l=0.6u\n")


def _series(t, *, ls_on_ns, hs_off_ns=20.0, cross_a=0.0):
    """One HS-off -> LS-on and one LS-off -> HS-on edge with ideal gates.
    HS is commanded off at ``hs_off_ns``; the LS gate rises at ``ls_on_ns``."""
    def wave(f):
        return array("d", (f(x * 1e9) for x in t))

    hs_on = lambda ns: ns < hs_off_ns or ns >= 75          # noqa: E731
    ls_on = lambda ns: ls_on_ns <= ns < 60                 # noqa: E731
    series = {
        "vin": wave(lambda ns: 3.0), "pgnd": wave(lambda ns: 0.0),
        "ghs": wave(lambda ns: 0.6 if hs_on(ns) and ns >= 1 else 3.0),
        "gls": wave(lambda ns: 2.4 if ls_on(ns) else 0.0),
        "sw": wave(lambda ns: 1.0),
        "v(sw)": wave(lambda ns: 1.0), "v(vin)": wave(lambda ns: 3.0),
        "v(pgnd)": wave(lambda ns: 0.0),
        "v(hscmd)": wave(lambda ns: 1.2 if 1 <= ns < 20 or ns >= 74 else 0.0),
        "v(lscmd)": wave(lambda ns: 1.2 if 23 <= ns < 60 else 0.0),
    }
    devices = _devices()
    for device, current in zip(devices, (cross_a, cross_a)):
        prefix = f"@n.{device.name}.n{device.model}"
        series[f"{prefix}[ids]"] = wave(lambda ns: current)
        series[f"{prefix}[sdint]"] = wave(lambda ns: 1.0)
        series[f"{prefix}[vth]"] = wave(lambda ns: 0.65)
        for name in device.junction_vectors():
            series[name] = wave(lambda ns: 0.0)
    for name in ("i(vmil)", "i(vmcsw)"):
        series[name] = wave(lambda ns: 0.0)
    return devices, series


TIME = array("d", (k * DT for k in range(N)))


def test_clean_edges_have_dead_time_and_no_overlap():
    devices, series = _series(TIME, ls_on_ns=23.0)
    report = commutation.analyze(_spec(), devices, TIME, series)
    assert report["total_overlap_s"] == 0
    first = report["summary"]["hs_off_ls_on/all"]
    assert first["meets_overlap"] and first["meets_q"]
    assert first["dead_time_min_s"] == pytest.approx(3e-9, abs=0.2e-9)


def test_overlap_and_cross_conduction_are_reported_as_misses():
    devices, series = _series(TIME, ls_on_ns=18.0, cross_a=0.1)
    series["v(lscmd)"] = array("d", (1.2 if 23e-9 <= t < 60e-9 else 0.0 for t in TIME))
    report = commutation.analyze(_spec(), devices, TIME, series)
    edge = report["summary"]["hs_off_ls_on/all"]
    assert edge["worst_overlap_s"] == pytest.approx(2e-9, abs=0.2e-9)
    assert not edge["meets_overlap"]
    # 0.1 A common to both channels over the whole window (> 2.5 ns).
    assert edge["worst_q_c"] > 0.25e-9 and not edge["meets_q"]


def test_short_pulse_includes_late_cross_conduction_before_next_edge():
    time = array("d", (k * DT for k in range(1600)))
    devices, series = _series(time, ls_on_ns=23.0)
    # HS command 74–104 ns. The old integration stopped at 94 ns and
    # sampled the off state at 114 ns as its on-drive reference.
    for k in range(740, len(time)):
        series["v(hscmd)"][k] = 1.2 if k < 1040 else 0.0
        series["v(lscmd)"][k] = 1.2 if k >= 1090 else 0.0
        drive = min(2.4, (k - 740) * 0.008) if k < 1040 else 0.0
        series["ghs"][k] = 3.0 - drive
        series["gls"][k] = 2.4 if 950 <= k < 980 or k >= 1090 else 0.0
    for device in devices:
        ids = series[f"@n.{device.name}.n{device.model}[ids]"]
        ids[950:980] = array("d", [0.12] * 30)

    report = commutation.analyze(_spec(), devices, time, series)
    incoming, outgoing = report["edges"][1:]
    assert incoming["stop_s"] == pytest.approx(outgoing["start_s"], abs=1e-15)
    assert incoming["q_c"] == pytest.approx(0.36e-9, abs=1e-15)
    assert incoming["overlap_s"] == pytest.approx(report["total_overlap_s"], abs=1e-15)
    assert incoming["overlap_s"] > 3e-9
    scores = report["summary"]["ls_off_hs_on/all"]
    assert scores["meets_q"] is False and scores["meets_overlap"] is False


def test_short_pulse_still_rising_at_window_end_is_unscored():
    devices, series = _series(TIME, ls_on_ns=23.0)
    # The gate is above threshold at 55 ns but reaches full drive only
    # just before the 60 ns command fall.
    series["gls"] = [min(2.4, max(0.0, (t * 1e9 - 45) * 0.17))
                     if t < 60e-9 else 0.0 for t in TIME]
    report = commutation.analyze(_spec(), devices, TIME, series)
    assert report["edges"][0]["status"] == "gates_not_settled"
    scores = report["summary"]["hs_off_ls_on/all"]
    assert scores["meets_q"] is None and scores["meets_overlap"] is None


def test_missing_probe_is_refused():
    devices, series = _series(TIME, ls_on_ns=23.0)
    del series["i(vmil)"]
    with pytest.raises(commutation.CommutationError, match="vmil"):
        commutation.analyze(_spec(), devices, TIME, series)


def test_unknown_spec_key_is_refused():
    with pytest.raises(commutation.CommutationError, match="unknown"):
        commutation.probes(dict(_spec(), typo=1), _devices())


def test_bench_is_generated_from_the_design_netlist():
    generator = _module(BENCH / "testbench" / "make_testbench.py")
    assert (BENCH / "testbench" / "nominal.spice").read_text() == generator.fragment()


def test_schematic_is_generated_from_the_design_netlist():
    generator = _module(REPO / "design" / "make_schematic.py")
    assert (REPO / "design" / "buck_stage.sch").read_text() == generator.schematic()


def test_every_design_mosfet_is_monitored():
    design = gate_stress.devices((REPO / "design" / "buck_stage.spice").read_text())
    bench = gate_stress.devices((BENCH / "testbench" / "nominal.spice").read_text())
    assert design == bench and len(design) > 2


def test_crossings_inside_one_solver_step_are_resolved_before_combining():
    time = array("d", (k * 1e-9 for k in range(101)))
    devices, series = _series(time, ls_on_ns=20.0)
    series["ghs"][19:21] = array("d", [0.6, 3.0])
    series["gls"][19:21] = array("d", [0.0, 2.4])
    series["v(lscmd)"][20:23] = array("d", [1.2, 1.2, 1.2])
    for device, peak in zip(devices, (19, 20)):
        prefix = f"@n.{device.name}.n{device.model}"
        series[f"{prefix}[ids]"][peak] = 1.2
        series[f"{prefix}[vth]"] = array("d", [0.6] * len(time))

    report = commutation.analyze(_spec(), devices, time, series)
    edge = report["edges"][0]
    assert edge["dead_time_s"] == pytest.approx(-0.5e-9, abs=1e-15)
    assert edge["overlap_s"] == pytest.approx(0.5e-9, abs=1e-15)
    assert report["total_overlap_s"] == pytest.approx(0.5e-9, abs=1e-15)
    assert edge["q_c"] == pytest.approx(0.30e-9, abs=1e-15)
    scores = report["summary"]["hs_off_ls_on/all"]
    assert scores["meets_overlap"] is False
    assert scores["meets_q"] is False


def test_coincident_commands_are_consumed_once_per_transition():
    time = array("d", (k * 1e-9 for k in range(317)))
    devices, series = _series(time, ls_on_ns=20)
    high = [k > 0 and (k % 100 < 20 or k % 100 >= 75) for k in range(len(time))]
    low = [20 <= k % 100 < 75 for k in range(len(time))]
    series["v(hscmd)"] = [1.2 if on else 0.0 for on in high]
    series["v(lscmd)"] = [1.2 if on else 0.0 for on in low]
    series["ghs"] = [0.6 if on else 3.0 for on in high]
    series["gls"] = [2.4 if on else 0.0 for on in low]

    report = commutation.analyze(_spec(), devices, time, series)
    edges = report["edges"]
    assert len(edges) == 6
    assert all(edge["status"] == "complete" for edge in edges)
    high_to_low = [e for e in edges if e["kind"] == "hs_off_ls_on"]
    assert [e["command_off_s"] * 1e9 for e in high_to_low] == pytest.approx([19.5, 119.5, 219.5])
    assert all(e["command_on_s"] == e["command_off_s"] for e in edges)


def test_commands_with_incoming_rise_first_still_pair():
    devices, series = _series(TIME, ls_on_ns=18.0)
    series["v(lscmd)"] = [1.2 if 18e-9 <= t < 60e-9 else 0.0 for t in TIME]
    report = commutation.analyze(_spec(), devices, TIME, series)
    first = report["edges"][0]
    assert first["command_on_s"] < first["command_off_s"]
    assert first["status"] == "complete"


def test_gate_that_never_crosses_is_unscored():
    devices, series = _series(TIME, ls_on_ns=23.0)
    series["gls"] = [0.0] * len(TIME)
    report = commutation.analyze(_spec(), devices, TIME, series)
    edge = report["edges"][0]
    assert edge["status"] == "missing_gate_crossing"
    assert edge["dead_time_s"] is None
    assert not edge["gates_settled"]
    scores = report["summary"]["hs_off_ls_on/all"]
    assert scores["edges_without_dead_time"] == scores["edges_not_settled"] == 1
    assert scores["meets_q"] is None
    assert scores["meets_overlap"] is None


def test_truncated_and_missing_command_edges_remain_in_coverage(tmp_path):
    time = TIME[:800]
    devices, series = _series(time, ls_on_ns=23.0)
    report = commutation.analyze(_spec(), devices, time, series)
    assert report["edges"][-1]["status"] == "truncated_window"
    assert report["summary"]["ls_off_hs_on/all"]["meets_q"] is None

    series["v(lscmd)"] = [0.0] * len(time)
    report = commutation.analyze(_spec(), devices, time, series)
    assert [edge["status"] for edge in report["edges"]] == [
        "missing_command_on", "missing_command_off"
    ]
    path = tmp_path / "edges.csv"
    commutation.write_csv(report, path)
    assert "missing_command_off" in path.read_text()
    assert "unscored" in "\n".join(commutation.markdown(report))


@pytest.mark.parametrize("nonfinite", [float("nan"), float("inf")])
def test_nonfinite_commutation_probe_refuses_scoring(tmp_path, nonfinite):
    devices, series = _series(TIME, ls_on_ns=23.0)
    spec = _spec()
    probes = commutation.probes(spec, devices)
    plan = gate_stress.Plan(tuple(devices), ("vin", "pgnd", "ghs", "gls", "sw"), probes=probes)
    bad = probes[0]
    series[bad][len(TIME) // 2] = nonfinite
    wave = tmp_path / "point.wave"
    with wave.open("w") as handle:
        for i, t in enumerate(TIME):
            row = [series[name][i] for name in (*plan.nodes, *plan.current_names, *probes)]
            handle.write(f"{t} {t} " + " ".join(f"{t} {value}" for value in row) + "\n")
    with pytest.raises(gate_stress.StressError, match=r"point\.wave: nonfinite probe .*\[ids\]"):
        plan.score(wave, 27, lambda *_: pytest.fail("scored a nonfinite waveform"), "commutation")


def test_nominal_record_uses_the_converter_supply_grid():
    bench = load(BENCH)
    coverage = matrix_conformance(bench, [PvtPoint(CORNERS["tt"], 27, 3.0)])
    assert "supply: missing 2.70 V, 3.15 V" in coverage["missing"]


@pytest.mark.parametrize("supplies", [[3.0], [3.0, 3.0, 3.0], [2.70, 3.0, 3.30]])
def test_manifest_cannot_reduce_required_converter_grid(tmp_path, supplies):
    bench = load(BENCH)
    manifest = json.loads(bench.captured_manifest())
    manifest["required_supplies_v"] = supplies
    (tmp_path / "tb.json").write_text(json.dumps(manifest))
    (tmp_path / bench.netlist.name).write_bytes(bench.captured_netlist())
    with pytest.raises(ValueError, match="required_supplies_v"):
        load(tmp_path)


def test_nominal_supply_across_all_corners_still_requires_subset_reason():
    bench = replace(load(BENCH), required_supplies_v=())
    points = build_grid(list(CORNERS.values()), DEFAULT_TEMPERATURES_C, [3.0])
    coverage = matrix_conformance(bench, points)
    assert not coverage["full"]
    assert coverage["coverage"]["absent"] == 30
    assert coverage["coverage"]["expected"] == 45
    assert not cli._subset_reason_ok(bench, points, "")
    assert matrix_conformance(bench, build_grid(
        list(CORNERS.values()), DEFAULT_TEMPERATURES_C, [2.70, 3.00, 3.15]))["full"]


def test_nominal_output_doubling_windows_use_complete_pwm_periods():
    bench = load(BENCH)
    generator = _module(BENCH / "testbench" / "make_testbench.py")

    def window(name):
        command = next(a for a in bench.analyses if a.startswith(f"meas tran {name} "))
        return tuple(int(t) * 1e-6 for t in re.findall(r"(?:from|to)=(\d+)u", command))

    long_start, long_end = window("vout_avg")
    short_start, short_end = window("vout_short")
    assert short_end == long_end
    periods = (short_end - short_start) / generator.PERIOD
    assert round(periods) >= 100 and periods == pytest.approx(round(periods))
    assert long_end - long_start == pytest.approx(2 * (short_end - short_start))
    assert bench.commutation["settled_from_s"] == long_start
    assert generator.T_STOP >= long_end + 2 * bench.commutation["window_after_s"]
