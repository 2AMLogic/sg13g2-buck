"""The preliminary power-path budget: its arithmetic and its stated geometry."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "power-budget"))

import budget  # noqa: E402


def test_specification_widths_and_cuts_at_250_ma():
    assert budget.required_width_um(0.25, "TM1") == pytest.approx(16.667, abs=1e-3)
    assert budget.required_width_um(0.25, "TM2") == pytest.approx(15.625)
    assert 0.25 / budget.CUT["TopVia2"][2] == pytest.approx(25)


def test_resistance_uses_width_delta_and_temperature():
    cold = budget.line_ohm("TM2", 100, 30, 1, budget.T_REF_C)
    assert cold == pytest.approx(0.0145 * 100 / (30 - 0.34))
    assert budget.line_ohm("TM2", 100, 30, 1, 125) == pytest.approx(
        cold * (1 + 0.0038 * (125 - budget.T_REF_C)))


def test_switch_envelope_charges_the_whole_remainder():
    w = {"time_s": [0.0, 1.0], "i_l": [0.3, 0.3], "i_hs_ch": [0.2, 0.2], "i_ls_ch": [0.0, 0.0]}
    assert budget.remainder(w) == pytest.approx([0.1, 0.1])
    flat = {"avg": 0.2, "rms": 0.2, "min": 0.2, "max": 0.2}
    result = {"settled": {"currents_a": {
        "i_hs_ch": flat, "i_ls_ch": {"avg": 0, "rms": 0, "min": 0, "max": 0}},
        "current_peaks_whole_run_a": {"i_hs_ch": 0.2, "i_ls_ch": 0.0}}}
    out = budget.case_currents(result, {"settled": w})
    assert out["hs"] == pytest.approx({"avg": 0.3, "rms": 0.3, "peak": 0.3})
    assert out["ls"] == pytest.approx({"avg": 0.1, "rms": 0.1, "peak": 0.1})


def test_assumed_geometry_fits_the_array_and_the_layout_rules():
    for name, s in budget.SWITCH.items():
        row_um = s["fingers"] / s["rows"] * (0.88 if name == "hs" else 0.98)
        stripes = 2 * budget.STRIPES   # source and drain
        assert stripes * budget.STRIPE_UM + (stripes - 1) * 5.0 <= row_um
    assert budget.TRUNK_LINE_UM <= 30.0   # Slt.c, no slits
    design = budget.DESIGN.read_text()
    assert "w=24000u l=0.5u ng=2400" in design and "w=12000u l=0.6u ng=1200" in design
