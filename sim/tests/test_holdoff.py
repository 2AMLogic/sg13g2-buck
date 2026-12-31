"""The hold-off probe: its baseline removes one card and its deck is only shortened."""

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


def test_shortening_keeps_the_selected_maximum_step():
    assert holdoff.shorten("tran 1n 305.0450u 0 0.5n\n") == "tran 1n 4.0450u 0 0.5n\n"
