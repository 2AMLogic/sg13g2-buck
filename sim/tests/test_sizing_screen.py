"""The sizing screen's case lists and circuit generation (no PDK needed)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sizing-screen"))

import cases  # noqa: E402
import screen  # noqa: E402
import startup  # noqa: E402
from harness import gate_stress  # noqa: E402


def test_grid_covers_every_pvt_load_case_once():
    grid = cases.grid1()
    assert len(grid) == 135
    assert len({cases.key(c) for c in grid}) == 135
    assert len({c["id"] for c in grid}) == 135


def test_bias_extremes_are_independent():
    assert len(cases.BIAS_NOMINAL) == 4
    assert len(cases.BIAS_POINTS) * 2 ** 4 == 64


def test_screen_circuit_sizes_only_the_power_switches_and_keeps_every_mosfet():
    case = screen.full({"id": "x", "w_hs_um": 24000, "w_ls_um": 12000})
    text = screen.circuit(case)
    found = {d.name: d for d in gate_stress.devices(text)}
    original = {d.name: d for d in gate_stress.devices(screen.bench.DESIGN.read_text())}
    assert set(found) == set(original)
    assert found["xhs"].w_m == pytest.approx(24000e-6)
    assert found["xls"].w_m == pytest.approx(12000e-6)
    assert all(found[n].w_m == original[n].w_m for n in found if n not in ("xhs", "xls"))
    assert "Lf psw" not in text and "Iload psw 0" in text


def test_unknown_case_key_is_refused():
    with pytest.raises(SystemExit):
        screen.full({"id": "x", "w_hs": 1})


def test_startup_circuit_is_the_full_bench_at_the_selected_point():
    text = startup.circuit(0.4133)
    found = {d.name: d for d in gate_stress.devices(text)}
    assert found["xhs"].w_m == pytest.approx(cases.SELECTED["w_hs_um"] * 1e-6)
    assert "Lf psw lf1 4.7u" in text and "LS->HS 2 ns" in text
    assert "HS->LS 5 ns" in text and "over 40 us" in text
    tb, plan = startup.planned(text)
    assert plan.stop_time_s == pytest.approx(225.045e-6)
    assert tb.commutation["settled_from_s"] == pytest.approx(125e-6)
