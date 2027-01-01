"""The start-up checkpoint's case list and circuit generation (no PDK needed)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "startup-checkpoint"))

import checkpoint  # noqa: E402
from harness import gate_stress  # noqa: E402


def cards(text):
    return [line for line in text.splitlines() if line and not line.startswith(("*", "+"))]


def test_reference_case_is_the_full_bench():
    case = checkpoint.make_case("nom-full")
    text = checkpoint.circuit(case)
    assert case["stop_s"] == pytest.approx(225.045e-6)
    assert "Rload vout 0 12" in cards(text) and "Lf psw lf1 4.7u" in cards(text)
    assert "LS->HS 2 ns" in text and "HS->LS 5 ns" in text and "over 40 us" in text
    found = {d.name: d for d in gate_stress.devices(text)}
    assert found["xhs"].w_m == pytest.approx(checkpoint.SELECTED["w_hs_um"] * 1e-6)
    assert found["xls"].w_m == pytest.approx(checkpoint.SELECTED["w_ls_um"] * 1e-6)
    _, _, spec, plan = checkpoint.planned(case, text)
    assert plan.stop_time_s == pytest.approx(225.045e-6)
    assert spec["settled_from_s"] == pytest.approx(125e-6)


def test_case_settings_reach_the_circuit():
    case = checkpoint.make_case("biasdead-both")
    text = checkpoint.circuit(case)
    assert "Rload vout 0 4.8" in cards(text)
    assert "HS->LS 7 ns" in text and "over 120 us" in text
    assert "min(2.52, max(v(pvin), 0))" in text and "min(2.28, max(v(pvin), 0))" in text
    found = {d.name: d for d in gate_stress.devices(text)}
    assert found["xhs"].w_m == pytest.approx(24000e-6)
    assert found["xls"].w_m == pytest.approx(12000e-6)


def test_no_load_and_grid_duty():
    case = checkpoint.make_case("hi0-base")
    assert "Rload vout 0 1meg" in cards(checkpoint.circuit(case))
    assert case["duty"] == checkpoint.grid_duty("tt", 27.0, 3.15, 0.0)


def test_selected_geometry_and_command_schedule_reach_the_nominal_bench():
    case = checkpoint.make_case("nom-both")
    drive = checkpoint.bench.Stimulus()
    assert (drive.hs_to_ls_s * 1e9, drive.ls_to_hs_s * 1e9, drive.soft_s * 1e6,
            drive.duty) == pytest.approx((case["dt_hl_ns"], case["dt_lh_ns"],
                                          case["soft_us"], case["duty"]))
    stage = checkpoint.bench.DESIGN.read_text().strip()
    assert stage in checkpoint.circuit(case)
    assert stage in checkpoint.bench.fragment()


@pytest.mark.parametrize("variant,step_ns", [("both-half", 0.5), ("both-quarter", 0.25)])
def test_refinement_changes_only_solver_step(variant, step_ns):
    base = checkpoint.make_case("ff125hi250-both")
    fine = checkpoint.make_case(f"ff125hi250-{variant}")
    assert fine == {**base, "id": fine["id"], "max_step_ns": step_ns}
    assert checkpoint.circuit(fine) == checkpoint.circuit(base)
    _, analyses, _, _ = checkpoint.planned(fine, checkpoint.circuit(fine))
    assert analyses[0].split()[-1] == f"{step_ns:g}n"
