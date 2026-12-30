"""Edge measurements on synthetic waveforms, and design/bench consistency.
No PDK and no simulator needed."""

from __future__ import annotations

import importlib.util
from array import array
from pathlib import Path

import pytest

from harness import commutation, gate_stress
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
