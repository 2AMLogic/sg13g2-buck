"""The terminal stress monitors and their wiring into a run."""

from array import array
from pathlib import Path

import pytest

from conftest import SIM_DIR
from harness import gate_stress, report, runner
from harness.corners import build_grid, resolve_corners
from harness.pdk import find_pdk
from harness.testbench import Testbench as Bench, load

SMOKE = SIM_DIR / "smoke"
TRAN = ["tran 1n 400n 0 1n"]
MODELS = sorted(gate_stress.LIMITS_V)


def _one(model):
    return gate_stress.devices(f"XDUT d g s b {model} w=1u l=1u")


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("sign", [1, -1])
def test_limit_is_inclusive_and_any_sample_counts(model, sign):
    limit = {"hv": 3.3, "lv": 1.65}[model.split("_")[1]]
    found = _one(model)
    time = [0.0, 1.0, 2.0]

    def result(middle):
        return gate_stress.check(found, time, {"g": [0.0, sign * middle, 0.0],
                                               "s": [0.0] * 3,
                                               "d": [0.0] * 3, "b": [0.0] * 3})[0]

    assert not result(limit)["violation"]
    over = result(limit + 0.01)  # only the intermediate sample is over
    assert over["violation"] and over["device"] == "xdut" and over["time_s"] == 1.0


def test_it_is_gate_minus_source_not_gate_to_ground():
    found = _one("sg13_hv_pmos")
    assert not gate_stress.check(found, [0.0], {"g": [3.6], "s": [3.6], "d": [0.0], "b": [3.6]})[0]["violation"]
    assert gate_stress.check(found, [0.0], {"g": [0.0], "s": [3.6], "d": [0.0], "b": [3.6]})[0]["violation"]


def test_every_smoke_device_is_inventoried():
    found = gate_stress.devices(load(SMOKE).captured_netlist().decode())
    assert {d.model for d in found} == set(MODELS)


@pytest.mark.parametrize("circuit", [
    ".subckt a g\nXM d g s b sg13_lv_nmos\n.ends\n",
    "M1 d g s b sg13g2_lv_nmos_psp\n",
    "XM d g s sg13_lv_nmos\n",
    "XM d g s b\n+ sg13_new_mos\n",
])
def test_uncheckable_devices_are_refused(circuit):
    with pytest.raises(gate_stress.StressError):
        gate_stress.devices(circuit)


@pytest.mark.parametrize("analyses, options", [
    (["op"], []),
    (["tran 1n 1u", "tran 1n 2u"], []),
    (["tran 1n 1u 500n"], []),
    (["tran 1n 1u", "run"], []),
    (TRAN, ["interp"]),
])
def test_uncheckable_analyses_are_refused(analyses, options):
    plan = gate_stress.plan("XM d g 0 0 sg13_lv_nmos", analyses, options, "w")
    assert plan.applicable and plan.problem and not plan.export_lines


def _wrdata(time, *series):
    return "".join(
        " ".join(f"{t!r} {v!r}" for v in (t, *values)) + "\n"
        for t, *values in zip(time, *series))


def test_grid_scores_the_hook_device_in_each_deck(fake_pdk, monkeypatch, tmp_path):
    fragment = tmp_path / "drive.spice"
    fragment.write_text("Vdrive gate 0 1\n")
    tb = Bench(directory=tmp_path, name="hook", netlist=fragment, analyses=("tran 1n 2n",))
    pdk = find_pdk()
    points = build_grid(resolve_corners(["tt", "ff"]), [27.0], [2.5])
    cards = []

    def extra_subckts(pdk):
        card = f"Xhook{len(cards) + 1} 0 gate 0 0 sg13_lv_nmos w=1u l=0.13u"
        cards.append(card)
        return [card]

    def fake_run(argv, **_):
        # One gate voltage and two junction currents for the injected MOSFET.
        Path(argv[-1]).with_suffix(".wave").write_text(
            _wrdata([0.0, 2e-9], [1.0, 1.0], [0.0, 0.0], [0.0, 0.0]))
        return runner.subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    results = runner.run_grid(tb, pdk, points, tmp_path, extra_subckts=extra_subckts)
    assert len(cards) == len(points)
    for card, result in zip(cards, results, strict=True):
        assert result.status == "ok", result.message
        assert card in result.deck_path.read_text().splitlines()
        assert [d["device"] for d in result.stress["devices"]] == [card.split()[0].lower()]


def test_truncated_or_nonfinite_waveform_is_not_scored(tmp_path):
    plan = gate_stress.plan("XM d g 0 0 sg13_lv_nmos", ["tran 1n 2n"], [], "w")
    wave = tmp_path / "w"
    for text in (_wrdata([0.0, 1e-9], [1.0, 1.0]), _wrdata([0.0, 2e-9], [float("nan"), 1.0]), ""):
        wave.write_text(text)
        with pytest.raises(gate_stress.StressError):
            plan.score(wave)


def test_binary_transient_keeps_every_sample_and_checks_vector_order(tmp_path):
    wave = tmp_path / "point.wave"
    header = (b"Title: test\nPlotname: Transient Analysis\nFlags: real\n"
              b"No. Variables: 3\nNo. Points: 3\nVariables:\n"
              b"0 time time\n1 v(g) voltage\n2 i(@n.x[ijd]) current\nBinary:\n")
    data = array("d", [0, 0, 0, 1e-9, 3.4, 0.2, 2e-9, 0, 0]).tobytes()
    names = ("g", "@n.x[ijd]")
    wave.write_bytes(header + data)
    time, series = gate_stress.read_wave(wave, names)
    assert list(time) == [0, 1e-9, 2e-9]
    assert list(series["g"]) == [0, 3.4, 0]
    assert list(series["@n.x[ijd]"]) == [0, 0.2, 0]
    with pytest.raises(gate_stress.StressError, match="unexpected vector"):
        gate_stress.read_wave(wave, names[::-1])
    for damaged in (data[:-1], data + b"\0"):
        wave.write_bytes(header + damaged)
        with pytest.raises(gate_stress.StressError):
            gate_stress.read_wave(wave, names)


@pytest.mark.parametrize("peak, verdict", [(3.3, "pass"), (3.4, "fail"), (None, "error")])
def test_run_scores_the_waveform_ngspice_wrote(fake_pdk, monkeypatch, tmp_path, peak, verdict):
    tb, pdk = load(SMOKE), find_pdk()
    points = build_grid(resolve_corners(["tt"]), [27.0], [2.5])
    plan = gate_stress.plan(tb.captured_netlist().decode(), tb.analyses, tb.options, "w")
    nodes = plan.nodes

    def fake_run(argv, *, cwd, **_):
        if peak is not None:  # an intermediate spike on the HV NMOS gate only
            series = [[0.0, peak if n == "hng" else 0.0, 0.0] for n in nodes]
            series += [[0.0] * 3 for _ in plan.current_names]
            (Path(cwd) / "tt_27c_2.50v.wave").write_text(_wrdata([0.0, 25e-9, 400e-9], *series))
        out = "".join(f"m_{name} = 100\n" for name in tb.measure)
        return runner.subprocess.CompletedProcess(argv, 0, out, "")

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    results = runner.run_grid(tb, pdk, points, tmp_path / "work", log_dir=tmp_path / "logs")
    analysis = report.analyze_results(tb, points, results)
    assert report.result_verdict(analysis, len(results)) == verdict
    if verdict == "fail":
        assert [f["measurement"] for f in analysis["failures"]] == [
            "|VGS| of xhn (sg13_hv_nmos), rule IHP-PS1.2-2.4-VGS"]
        assert (tmp_path / "logs" / "tt_27c_2.50v.wave").is_file()
    if verdict != "error":
        text = "\n".join(report._stress_section(
            {"points": [r.as_dict() for r in results]}))
        assert "SOA is NOT qualified" in text
        assert ("**VIOLATION**" in text) == (verdict == "fail")
    if verdict == "error":
        assert "gate stress unscored" in results[0].message


def _run(model, l, temp_c, **volts):
    """Monitor one device over three samples; each of d/g/s/b is one level
    held only at the middle sample (0 V otherwise)."""
    found = gate_stress.devices(f"XDUT d g s b {model} w=10u l={l} m=2")
    series = {n: [0.0, volts.get(n, 0.0), 0.0] for n in "dgsb"}
    return gate_stress.check(found, [0.0, 1e-9, 2e-9], series, temp_c=temp_c)[0]


# model, rated L, a shorter L, rated temperature, sign of normal on-drive
RATED = [("sg13_hv_nmos", "0.6u", "0.45u", 27.0, 1), ("sg13_hv_pmos", "0.5u", "0.4u", 27.0, -1),
         ("sg13_lv_nmos", "0.13u", None, 125.0, 1), ("sg13_lv_pmos", "0.13u", None, 125.0, -1)]


@pytest.mark.parametrize("model, l, short, temp, sign", RATED)
def test_vgs_rule_passes_only_at_its_published_conditions(model, l, short, temp, sign):
    rule = gate_stress.RULES[model]
    good = _run(model, l, temp, g=sign * rule.limit_v)
    assert good["quantities"]["VGS"]["status"] == "pass" and not good["violation"]

    bad = _run(model, l, temp, g=sign * (rule.limit_v + 0.01))
    assert bad["violation"] and bad["device"] == "xdut" and bad["rule"] == rule.rule_id
    assert bad["quantities"]["VGS"]["status"] == "violation"

    outside = [_run(model, l, 85.0, g=sign), _run(model, l, None, g=sign),
               _run(model, l, temp, g=-sign * 0.5), _run(model, "lpar", temp, g=sign)
               if rule.min_l_m else _run(model, l, -40.0, g=sign)]
    if short:
        outside.append(_run(model, short, temp, g=sign))
    for result in outside:
        vgs = result["quantities"]["VGS"]
        assert vgs["status"] == "unqualified" and vgs["reason"]
    # The magnitude screen still rejects, whatever the conditions.
    for g in (sign, -sign):
        assert _run(model, short or l, 85.0, g=g * (rule.limit_v + 0.01))["violation"]


def test_unrated_quantities_are_signed_and_never_pass():
    result = _run("sg13_hv_nmos", "0.6u", 27.0, d=-1.0, g=0.5, b=0.2, s=0.1)
    quantities = result["quantities"]
    expect = {"VGS": 0.4, "VGD": 1.5, "VDS": -1.1, "VBS": 0.1, "VDB": -1.2}
    for name, value in expect.items():
        q = quantities[name]
        extreme = q["max_v"] if value > 0 else q["min_v"]
        assert extreme == pytest.approx(value)
        assert q["status"] == ("pass" if name == "VGS" else "unqualified")
    # Even a gross VDS is reported, not judged.
    assert not _run("sg13_lv_nmos", "0.13u", 125.0, d=50.0)["violation"]


@pytest.mark.parametrize("model, forward", [("sg13_hv_nmos", -0.8), ("sg13_hv_pmos", 0.8)])
def test_junction_current_is_attributed_to_the_netlist_terminal(model, forward):
    """Drain pulsed past the rails: PSP reports that current as 'ijs' because
    it swaps D/S internally; two pulses 100 ns apart."""
    found = gate_stress.devices(f"XDUT d 0 0 0 {model} w=10u l=0.6u")
    time = [0.0, 1e-9, 2e-9, 101e-9, 102e-9, 103e-9]
    drain = [0.0, forward, 0.0, 0.0, forward, 0.0]
    ijs, ijd = found[0].junction_vectors()
    current = {ijs: [abs(v) * 1e-3 for v in drain], ijd: [-1e-17] * 6}
    junctions = gate_stress.check(found, time, {"d": drain}, current, 27.0)[0]["junctions"]
    hit = junctions["drain"]
    assert hit["status"] == "unqualified" and hit["peak_a"] == pytest.approx(0.8e-3)
    assert hit["pulses"] == 2 and hit["repetition_hz"] == pytest.approx(1e7, rel=0.02)
    assert hit["max_width_s"] == pytest.approx(2e-9)
    assert hit["max_pulse_charge_c"] == pytest.approx(0.8e-12)
    assert hit["peak_a_per_um_width"] == pytest.approx(0.8e-4)
    assert junctions["source"]["peak_a"] == 0.0 and junctions["source"]["pulses"] == 0


def test_missing_junction_waveform_is_refused():
    found = gate_stress.devices("XDUT d 0 0 0 sg13_hv_nmos w=1u l=1u")
    with pytest.raises(gate_stress.StressError, match="xdut.*junction current"):
        gate_stress.check(found, [0.0], {"d": [0.0]}, {}, 27.0)
