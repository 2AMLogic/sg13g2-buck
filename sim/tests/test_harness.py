"""Deck composition, pins, OSDI helpers and the sensitivity selftest."""

import os
import re
import subprocess
from unittest.mock import Mock

import pytest

from conftest import NGSPICE_BANNER, SIM_DIR
from harness import cli, runner
from harness.corners import build_grid, resolve_corners, sabotage, supply_points
from harness.pdk import find_pdk
from harness.testbench import load

SMOKE = SIM_DIR / "smoke"


def _grid(tb, corners):
    return build_grid(corners, tb.temperatures_c,
                      supply_points(tb.nominal_supply_v, tb.supply_tolerance))


def _assert_deck_matches(deck, point):
    name = point.corner.name
    sections = re.findall(r'^\.lib "(\S+)" (\S+)$', deck, re.M)
    assert [(lib.rsplit("/", 1)[1], s) for lib, s in sections] == [
        ("cornerMOShv.lib", f"mos_{name}"), ("cornerMOSlv.lib", f"mos_{name}"),
        ("cornerCAP.lib", "cap_typ")]
    assert f"\n.temp {point.temp_c!r}\n" in deck
    assert f"\n.param vdd_val={point.vdd!r}\n" in deck


def test_full_matrix_is_45_distinct_decks(fake_pdk):
    tb, pdk = load(SMOKE), find_pdk()
    points = _grid(tb, resolve_corners(None))
    decks = [runner.compose_deck(tb, pdk, p) for p in points]
    assert len(set(decks)) == 45
    assert {(p.corner.name, p.temp_c, p.vdd) for p in points} == {
        (c, t, v) for c in ("tt", "ff", "ss", "fs", "sf")
        for t in (-40.0, 27.0, 125.0) for v in (2.25, 2.5, 2.75)}
    for deck, point in zip(decks, points):
        _assert_deck_matches(deck, point)
        for module in ("psp103", "r3_cmc"):
            assert f"\npre_osdi {fake_pdk}/libs.tech/ngspice/osdi/{module}.osdi\n" in deck


def test_compose_deck_inserts_hook_lines_before_testbench(fake_pdk):
    tb, pdk = load(SMOKE), find_pdk()
    point = build_grid(resolve_corners(["tt"]), [27.0], [2.5])[0]
    lines = [".subckt load p n", "Rload p n 1k", ".ends load"]
    hook = Mock(return_value=lines)

    deck = runner.compose_deck(tb, pdk, point, extra_subckts=hook)

    hook.assert_called_once_with(pdk)
    before_fragment, _ = deck.split(f'.include "{tb.include_path}"')
    assert "\n".join(lines) in before_fragment


def test_sweep_stuck_at_typical_fails_the_deck_assertions(fake_pdk):
    tb, pdk = load(SMOKE), find_pdk()
    points = _grid(tb, resolve_corners(None))
    stuck = _grid(tb, sabotage(resolve_corners(None)))
    with pytest.raises(AssertionError):
        for point, wrong in zip(points, stuck):
            _assert_deck_matches(runner.compose_deck(tb, pdk, wrong), point)


def test_fetched_version_is_the_release(fake_pdk):
    assert find_pdk().version == "0.3.0"


@pytest.mark.parametrize("marker, banner", [
    ("0.2.0\n", NGSPICE_BANNER),
    (None, NGSPICE_BANNER),
    ("0.3.0\n", "ngspice-45 : Circuit level simulation program"),
])
def test_toolchain_drift_exits_3_before_simulation(fake_pdk, monkeypatch, marker, banner):
    version = fake_pdk / ".fetched-version"
    version.write_text(marker) if marker else version.unlink()
    monkeypatch.setattr(cli, "ngspice_version", lambda: banner)
    monkeypatch.setattr(cli, "run_grid", lambda *a, **k: pytest.fail("simulated"))
    assert cli.main(["run", str(SMOKE), "--no-write"]) == 3


def test_missing_osdi_model_stops_the_run(fake_pdk, monkeypatch, capsys):
    (fake_pdk / "libs.tech/ngspice/osdi/r3_cmc.osdi").unlink()
    monkeypatch.setattr(cli, "ngspice_version", lambda: NGSPICE_BANNER)
    monkeypatch.setattr(cli, "run_grid", lambda *a, **k: pytest.fail("simulated"))
    assert cli.main(["run", str(SMOKE), "--no-write"]) == 1
    assert "r3_cmc.osdi" in capsys.readouterr().err


def _build_osdi(*args, **env):
    return subprocess.run(["bash", str(SIM_DIR / "tools/build-osdi.sh"), *args],
                          capture_output=True, text=True, env={**os.environ, **env})


def test_build_osdi_check_reports_a_missing_module(fake_pdk):
    (fake_pdk / "libs.tech/ngspice/osdi/psp103.osdi").unlink()
    done = _build_osdi("--check")
    assert done.returncode == 1
    assert "MISSING" in done.stderr and "psp103.osdi" in done.stderr


@pytest.mark.skipif(os.uname().sysname != "Linux" or os.uname().machine != "x86_64",
                    reason="asset name is per platform")
def test_build_osdi_rejects_a_wrong_compiler_checksum(fake_pdk, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    bogus = cache / "openvaf-r-v24.0.1mob-linux-x86_64.tar.gz"
    bogus.write_bytes(b"not the compiler")
    done = _build_osdi(SG13G2_TOOLS_CACHE=str(cache))
    assert done.returncode != 0 and "sha256 mismatch" in done.stderr
    assert list(cache.iterdir()) == []  # discarded, never unpacked


def _fake_simulator(monkeypatch, value_of):
    def run_grid(tb, pdk, points, workdir, **_):
        return [runner.PointResult(point=p, status="ok",
                                   measurements={n: value_of(p) for n in tb.measure})
                for p in points]
    monkeypatch.setattr(cli, "run_grid", run_grid)
    monkeypatch.setattr(cli, "ngspice_version", lambda: NGSPICE_BANNER)


@pytest.mark.parametrize("responds, expected", [(True, 0), (False, 1)])
def test_selftest_needs_process_sensitivity(fake_pdk, monkeypatch, tmp_path, responds, expected):
    speed = {"mos_tt": 2.0, "mos_ff": 3.0, "mos_ss": 1.0, "mos_fs": 2.1, "mos_sf": 1.9}
    _fake_simulator(monkeypatch,
                    lambda p: speed[p.corner.sections[0]] if responds else 2.0)
    assert cli.main(["selftest", str(SMOKE), "--workdir", str(tmp_path / "w")]) == expected
