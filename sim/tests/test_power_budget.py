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


def test_trunk_ties_fit_and_add_two_series_resistances_to_tm1():
    for n, available in zip(budget.TRUNK_TIE_GRID, (budget.TRUNK_LINE_UM, budget.TRUNK_LENGTH_UM / 2)):
        assert n * 0.90 + (n - 1) * 1.06 + 2 * 0.50 <= available
    cuts = budget.TRUNK_LINES * 4 * 5
    assert budget.TRUNK_TIE_CUTS == cuts
    for temp, typical, cut_ohm in [(125, False, 2.2), (27, True, 1.1)]:
        tm1, tm2 = (budget.line_ohm(layer, 150, 30, 4, temp, typical) for layer in ("TM1", "TM2"))
        branch = tm1 + 2 * cut_ohm / cuts
        assert budget.trunk_ohm(temp, typical) == pytest.approx(1 / (1 / branch + 1 / tm2))
    assert budget.trunk_ohm(125) == pytest.approx(0.0197235, abs=1e-7)


def test_trunk_em_uses_tied_branch_current_at_105_c():
    current = 0.682
    em = budget.trunk_em(current)
    tm1 = budget.line_ohm("TM1", 150, 30, 4, 105) + 2 * 2.2 / 80
    tm2 = budget.line_ohm("TM2", 150, 30, 4, 105)
    branch_a = current * tm2 / (tm1 + tm2)
    assert em["TM1"]["current_a"] == pytest.approx(branch_a)
    assert em["TM2"]["current_a"] == pytest.approx(current - branch_a)
    assert em["TM2"]["margin"] == pytest.approx(120 * 0.016 / (current - branch_a))
    assert em["TopVia2"]["current_a"] == pytest.approx(branch_a)
    assert em["TopVia2"]["load_a"] == pytest.approx(branch_a / 40)
    assert em["TopVia2"]["margin"] == pytest.approx(0.010 * 40 / branch_a)
    assert em["TopVia2"]["needed"] == 15


@pytest.mark.parametrize("existing", ["budget.json", "tables.md"])
def test_budget_preserves_existing_evidence(tmp_path, existing):
    path = tmp_path / existing
    path.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        budget.write_budget(tmp_path, budget.build())
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_bytes() == b"original"


def test_terminal_estimate_charges_the_sampled_remainder():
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


def test_each_cut_array_fits_its_landing_metal():
    # Cnt.a/b, V1.a/b/c, Vn.a/b/c, Mn.c1. The last pitch leaves room for both endcaps.
    widths = budget.STRIP_WIDTH_UM
    assert widths["M1"] >= 0.19 + 2 * 0.01
    assert all(widths[m] >= 0.19 + 2 * 0.005 for m in ("M2", "M3", "M4", "M5"))
    assert 0.16 + 0.40 * (budget.CONTACTS_PER_STRIP - 1) + 2 * 0.07 <= budget.FINGER_UM
    assert 0.19 + 0.50 * (budget.VIAS_PER_STRIP - 1) + 2 * 0.05 <= budget.FINGER_UM
    # TV1.a-d: one column across the TM1 strap, within M5 at the tightest finger pitch.
    n = budget.TV1_PER_STRIP
    assert 0.42 + 2 * 0.10 <= widths["M5"] <= 0.88 - 0.24
    assert n * 0.42 + (n - 1) * 0.42 + 2 * 0.42 <= budget.STRAP_UM
    # TV2.a-d: one row across the stripe. Both metals enclose every cut.
    n = budget.TV2_PER_CROSSING
    assert 0.90 + 2 * 0.50 <= budget.STRAP_UM
    assert n * 0.90 + (n - 1) * 1.06 + 2 * 0.50 <= budget.STRIPE_UM

    for switch, s in budget.SWITCH.items():
        cuts = budget.terminal_cuts(switch)
        strips = s["fingers"] // 2
        crossings = s["rows"] * budget.STRIPES
        parts = budget.array_parts(switch, 125)
        assert cuts["TopVia1"] == strips * budget.TV1_PER_STRIP
        assert cuts["TopVia2"] == crossings * budget.TV2_PER_CROSSING
        assert parts["TopVia1"] == pytest.approx(4 / cuts["TopVia1"])
        assert parts["TopVia2"] == pytest.approx(2.2 / cuts["TopVia2"])


def test_narrow_lines_are_checked_at_their_own_conductance_share(monkeypatch):
    # All five 0.20 µm lines draw 2.6 mA together. M1 already exceeds its 0.36 mA limit.
    monkeypatch.setattr(budget, "STRIP_WIDTH_UM", dict.fromkeys(budget.STRIP_WIDTH_UM, 0.20))
    strip_a = 2.6e-3
    rows = budget.array_em("hs", strip_a * budget.SWITCH["hs"]["fingers"] / 2)
    layers = [r for r in rows if r["item"].endswith(" strip")]
    assert len(layers) == 5
    assert sum(r["load_a"] for r in layers) == pytest.approx(strip_a)
    limiting = min(layers, key=lambda r: r["margin"])
    assert limiting["item"] == "M1 strip"
    assert limiting["limit_a"] == pytest.approx(0.36e-3)
    assert limiting["load_a"] / strip_a == pytest.approx(0.152, abs=0.001)
    assert limiting["margin"] * strip_a == pytest.approx(2.37e-3, abs=0.01e-3)


def test_supply_trunk_losses_use_package_rms_and_switch_segments_use_channel_rms():
    rms = {"vin_package": 0.3, "pgnd_package": 0.4, "i_hs_ch": 0.1, "i_ls_ch": 0.2}
    settled = {"currents_a": {key: {"rms": value} for key, value in rms.items()}}
    losses = budget.segment_losses(settled, 125)
    trunk = budget.trunk_ohm(125)
    assert losses == pytest.approx({
        "VIN trunk": 0.3**2 * trunk, "PGND trunk": 0.4**2 * trunk,
        "SW trunk, HS side": 0.1**2 * trunk, "SW trunk, LS side": 0.2**2 * trunk,
        "HS array, both terminals": 0.1**2 * 2 * budget.array_ohm("hs", 125),
        "LS array, both terminals": 0.2**2 * 2 * budget.array_ohm("ls", 125),
    })


def test_sampled_terminal_peaks_only_support_effective_drop_estimates():
    report = budget.build()
    vin = report["segments"]["VIN trunk"]
    assert vin["drop_v_125"]["peak"] == pytest.approx(vin["current"]["peak"]["a"] * budget.trunk_ohm(125))
    assert report["allocation"]["max_trunk_um"] == 0
    assert report["current_basis"]["whole_run_switch_terminal_peak_a"] == {"hs": None, "ls": None}
    for switch, array in report["arrays"].items():
        estimate = array["current"]["peak"]["a"]
        assert array["effective_drop_v_125"]["peak"] == pytest.approx(
            estimate * 2 * budget.array_ohm(switch, 125))
        # A one-ended uniformly loaded TM2 stripe contributes R/3 to that effective drop.
        stripe = budget.line_ohm("TM2", budget.SWITCH[switch]["rows"] * budget.ROW_PITCH_UM,
                                budget.STRIPE_UM, budget.STRIPES, 125)
        assert array["parts_ohm_per_terminal"]["125"]["TM2 stripes"] == pytest.approx(stripe / 3)
