"""The |VGS| checker and its wiring into a run."""

from pathlib import Path

import pytest

from conftest import SIM_DIR
from harness import gate_stress, report, runner
from harness.corners import build_grid, resolve_corners
from harness.pdk import find_pdk
from harness.testbench import load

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
                                               "s": [0.0] * 3, "d": [0.0] * 3})[0]

    assert not result(limit)["violation"]
    over = result(limit + 0.01)  # only the intermediate sample is over
    assert over["violation"] and over["device"] == "xdut" and over["time_s"] == 1.0


def test_it_is_gate_minus_source_not_gate_to_ground():
    found = _one("sg13_hv_pmos")
    assert not gate_stress.check(found, [0.0], {"g": [3.6], "s": [3.6]})[0]["violation"]
    assert gate_stress.check(found, [0.0], {"g": [0.0], "s": [3.6]})[0]["violation"]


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


def test_truncated_or_nonfinite_waveform_is_not_scored(tmp_path):
    plan = gate_stress.plan("XM d g 0 0 sg13_lv_nmos", ["tran 1n 2n"], [], "w")
    wave = tmp_path / "w"
    for text in (_wrdata([0.0, 1e-9], [1.0, 1.0]), _wrdata([0.0, 2e-9], [float("nan"), 1.0]), ""):
        wave.write_text(text)
        with pytest.raises(gate_stress.StressError):
            plan.score(wave)


@pytest.mark.parametrize("peak, verdict", [(3.3, "pass"), (3.4, "fail"), (None, "error")])
def test_run_scores_the_waveform_ngspice_wrote(fake_pdk, monkeypatch, tmp_path, peak, verdict):
    tb, pdk = load(SMOKE), find_pdk()
    points = build_grid(resolve_corners(["tt"]), [27.0], [2.5])
    nodes = gate_stress.plan(tb.captured_netlist().decode(), tb.analyses, tb.options, "w").nodes

    def fake_run(argv, *, cwd, **_):
        if peak is not None:  # an intermediate spike on the HV NMOS gate only
            series = [[0.0, peak if n == "hng" else 0.0, 0.0] for n in nodes]
            (Path(cwd) / "tt_27c_2.50v.wave").write_text(_wrdata([0.0, 25e-9, 400e-9], *series))
        out = "".join(f"m_{name} = 100\n" for name in tb.measure)
        return runner.subprocess.CompletedProcess(argv, 0, out, "")

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    results = runner.run_grid(tb, pdk, points, tmp_path / "work", log_dir=tmp_path / "logs")
    analysis = report.analyze_results(tb, points, results)
    assert report.result_verdict(analysis, len(results)) == verdict
    if verdict == "fail":
        assert [f["measurement"] for f in analysis["failures"]] == ["|VGS| of xhn (sg13_hv_nmos)"]
        assert (tmp_path / "logs" / "tt_27c_2.50v.wave").is_file()
    if verdict == "error":
        assert "gate stress unscored" in results[0].message
