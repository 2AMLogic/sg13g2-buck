"""The averaged loop model against hand values, and its sweep accounting (no ngspice)."""

import cmath
import math
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "loop-study"))

import loop_study as study  # noqa: E402

CASE = study.Case(3.76e-6, 8e-6, 0.005, 3.00, 1.20, 0.25)
MODEL, CAND = study.Model(), study.Candidate()


@pytest.fixture(scope="module")
def rows():
    return study.sweep()


def test_dc_gain_matches_hand_value():
    # By hand from tt_p27_v300_i250 (0.3247 / 0.1918 ohm) with 30 mohm in each package path
    # and 120 mohm DCR: R_H = 0.3547, R_L = 0.2218, R_C = 0.150 ohm, R = 1.2 / 0.25 = 4.8 ohm.
    # V_E = 3 - 0.25 (0.3547 - 0.2218) = 2.9668 V; D = (1.2 + 0.25 x 0.3718) / 2.9668 = 0.4358.
    # R_EQ = 0.150 + 0.4358 x 0.3547 + 0.5642 x 0.2218 = 0.4297 ohm.
    # dVo/dD = 2.9668 x 4.8 / (4.8 + 0.4297) = 2.723 V.
    op = study.operating_point(CASE)
    assert op["duty"] == pytest.approx(0.4358, rel=1e-3)
    assert op["req"] == pytest.approx(0.4297, rel=1e-3)
    gain = study.duty_to_output(CASE, op, MODEL, 1e-2)
    assert gain.real == pytest.approx(2.723, rel=1e-3)
    assert abs(gain.imag) < 1e-4


@pytest.mark.parametrize("l, c, hand_khz", [(3.76e-6, 8e-6, 29.02), (5.64e-6, 12e-6, 19.35)])
def test_resonance_matches_hand_value(l, c, hand_khz):
    # Lossless 1 / (2 pi sqrt(LC)) by hand. With R_EQ = 0.4297 and R = 4.8 ohm the natural
    # frequency is higher by sqrt((1 + 0.4297/4.8) / (1 + 0.005/4.8)) = 1.0433.
    case = replace(CASE, l=l, c=c)
    op = study.operating_point(case)

    def phase(f):   # without the ESR zero, the second-order plant is at -90 degrees at f0
        plant = study.duty_to_output(case, op, MODEL, f)
        return math.degrees(cmath.phase(plant / (1 + 2j * math.pi * f * case.esr * case.c)))
    lo, hi = 1e3, 1e5
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if phase(mid) > -90 else (lo, mid)
    assert lo == pytest.approx(hand_khz * 1e3 * 1.0433, rel=1e-3)


def test_resistances_trace_to_grid_cases_and_stage_revision():
    _, _, at_250 = study.switch_resistance(3.15, 0.25)
    assert at_250 == {"case": "tt_p27_v315_i250", "run": "20261231-235400-f7ecd9b",
                      "stage_commit": "f7ecd9bfdb36213acf37412518f3ec5e4bcac8d3"}
    hs, ls, at_50 = study.switch_resistance(2.70, 0.05)
    assert (at_50["case"], at_50["run"]) == ("tt_p27_v270_i100", "20261231-155149-bfacaf3")
    assert (hs, ls) == (pytest.approx(0.3191, abs=1e-4), pytest.approx(0.1931, abs=1e-4))


def test_model_agrees_with_transistor_grid():
    for g in study.grid_check():
        assert g["vout_model_v"] == pytest.approx(g["vout_grid_v"], abs=0.012), g["case"]
        assert g["ripple_model_ma"] == pytest.approx(g["ripple_grid_ma"], rel=0.02), g["case"]


def test_candidate_corners_and_ideal_midband():
    hz = CAND.corners_hz()
    assert hz["zero1"] == pytest.approx(13.0e3, rel=5e-3)     # 180 k, 68 p
    assert hz["zero2"] == pytest.approx(26.0e3, rel=5e-3)     # 204 k, 30 p
    assert hz["pole1"] == pytest.approx(1.326e6, rel=5e-3)    # 4 k, 30 p
    assert hz["pole2"] == pytest.approx(1.487e6, rel=5e-3)    # 180 k, 0.6 p and 68 p in series
    # With an ideal amplifier the lower divider resistor drops out of the loop gain.
    ideal = replace(CAND, ea_gain=1e9, ea_gbw=1e15)
    assert study.compensator(ideal, 0.9, 1e5) == pytest.approx(
        study.compensator(ideal, 1.8, 1e5), rel=1e-5)
    assert CAND.rb(1.2) == pytest.approx(200e3)


def test_sweep_accounts_for_every_case(rows):
    keys = {(r["l_uh"], r["c_uf"], r["esr_mohm"], r["vin_v"], r["vout_v"], r["load_ma"])
            for r in rows}
    assert len(rows) == len(keys) == 144
    assert all(r["outcome"] in ("pass", "fail", "unresolved") and r["reason"] for r in rows)
    reverse = [r for r in rows if r["i_min_ma"] <= 0]
    assert reverse
    assert all("reverse current, not PFM" in r["reason"] for r in reverse)
    assert all(r["load_ma"] == 50 and r["l_uh"] == pytest.approx(3.76) for r in reverse)


def test_margins_of_known_loops():
    # k / (s (1 + s/p)^2): the -180 degree crossing is at p with |T| = k / 2p.
    p = 2 * math.pi * 100e3
    loop = lambda k: lambda f: k / (2j * math.pi * f * (1 + 2j * math.pi * f / p) ** 2)
    m = study.margins(loop(p / 2))
    assert m["gm_db"] == pytest.approx(20 * math.log10(4), abs=1e-3)
    assert (m["unity_crossings"], m["inversions"], m["gm_kind"]) == (1, 1, "crossing")
    assert study.margins(loop(4 * p))["pm_deg"] < 0


def test_absent_and_multiple_crossings_are_explicit():
    flat = study.margins(lambda f: 0.1 + 0j)
    assert flat["fc_hz"] is None
    assert study.verdict(flat, 0.1)[0] == "unresolved"
    single = study.margins(lambda f: 1e4 / (1j * f))
    assert single["gm_kind"] == "bound at FSW/2" and single["gm_db"] == pytest.approx(40, abs=0.1)
    # A lightly damped resonance above crossover brings the gain back over unity.
    w = lambda f: 1 / (1 - (f / 1e5) ** 2 + 0.02j * f / 1e5)
    peaked = study.margins(lambda f: 1e4 / (1j * f) * w(f))
    assert peaked["unity_crossings"] == 3
    outcome, reason = study.verdict(peaked, 0.1)
    assert outcome == "fail" and "3 unity-gain crossings" in reason


def test_step_deck_gives_both_models_the_same_cards():
    deck = study.step_deck()
    switching, averaged = (deck.split(f"* {m} converter\n")[1].split("Is outs")[0].split("* averaged")[0]
                           .splitlines() for m in ("switching", "averaged"))
    strip = lambda lines, tag: [" ".join(w.replace(f"{tag})", ")").removesuffix(tag) for w in
                                line.replace("(g" + tag, "(g").replace("(Vl" + tag, "(Vl").split())
                                for line in lines if not line.startswith("Bm")]
    assert strip(switching, "s") == strip(averaged, "a") and len(switching) == len(averaged) > 15
    sources = [line.split("PWL")[1] for line in deck.splitlines() if line.startswith(("Is ", "Ia "))]
    assert len(sources) == 2 and sources[0] == sources[1]


def test_step_scoring_recovers_a_known_response():
    start, tau = study.SETTLE_S, 10e-6
    grid = [start + k * 20e-9 for k in range(-100, 4900)]
    wave = [1.2 if t < start else 1.2 - 0.020 * math.exp(-(t - start) / tau) for t in grid]
    got = study.response(grid, wave, start, 1)
    assert got["peak_v"] == pytest.approx(0.020, abs=1e-4)
    assert got["recovery_s"] == pytest.approx(tau * math.log(0.020 / study.BAND_V), abs=5e-8)
    # One period of ripple averages out.
    f = study.FSW
    t = [k * 5e-9 for k in range(1000)]
    smooth = study.boxcar(t, [1 + math.sin(2 * math.pi * f * x) for x in t], [2e-6, 2.1e-6])
    assert smooth == pytest.approx([1, 1], abs=1e-3)


def test_outputs_are_never_overwritten(tmp_path):
    for write in (study.write_sweep, study.write_step):
        with pytest.raises(FileExistsError):
            write(tmp_path)
