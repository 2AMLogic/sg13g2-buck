"""The hold-off probe: its baseline removes one card, for that run only."""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "holdoff"))

import holdoff  # noqa: E402

grid = holdoff.grid


def test_the_baseline_differs_from_the_stage_by_the_keeper_card_only():
    case = grid.selected_cases()["ff_p125_v315_i250"]
    stage = grid.checkpoint.circuit(case)
    assert stage.count(holdoff.KEEPER) == 1
    assert stage.replace(holdoff.KEEPER, "") != stage


def test_the_keeper_choice_does_not_outlast_its_run(fake_pdk, tmp_path, monkeypatch):
    name = "tt_p27_v300_i0"  # selected with a 0.5 ns maximum step
    decks = []

    def ngspice(command, cwd, **_):
        decks.append((cwd / command[-1]).read_text())
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(holdoff.subprocess, "run", ngspice)
    monkeypatch.setattr(holdoff, "ngspice_version", lambda: "stub")
    monkeypatch.setattr(holdoff.toolchain, "check", lambda *_: [])
    flags = []
    for out, options in ((tmp_path / "before.json", ["--without-keeper"]),
                         (tmp_path / "fixed.json", [])):
        monkeypatch.setattr(sys, "argv", ["holdoff.py", str(out), *options, name])
        assert holdoff.main() == 0
        flags.append(json.loads(out.read_text())["keeper"])

    without, with_keeper = decks
    assert flags == [False, True]
    assert holdoff.KEEPER not in without
    assert with_keeper.count(holdoff.KEEPER) == 1
    assert with_keeper.replace(holdoff.KEEPER, "") == without
    assert "tran 1n 4.0450u 0 0.5n" in without
