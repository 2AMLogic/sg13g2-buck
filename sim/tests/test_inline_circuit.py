"""Composing generated circuit text inline, without a staging file."""

import sys

import pytest

from conftest import SIM_DIR
from harness import runner
from harness.corners import CORNERS, PvtPoint
from harness.pdk import find_pdk
from harness.testbench import freeze, load

sys.path.insert(0, str(SIM_DIR / "sizing-screen"))

import screen  # noqa: E402

SMOKE = SIM_DIR / "smoke"
POINT = PvtPoint(CORNERS["tt"], 27.0, 2.5)


def test_circuit_text_takes_the_include_slot(fake_pdk):
    tb, pdk = load(SMOKE), find_pdk()
    text = "* generated\nR1 a 0 1\n"
    included = runner.compose_deck(tb, pdk, POINT)
    include = f'.include "{tb.netlist.resolve()}"'
    assert included.count(include) == 1
    inline = runner.compose_deck(tb, pdk, POINT, circuit=text)
    assert inline == included.replace(include, text)


def test_default_composition_includes_the_frozen_copy(fake_pdk, tmp_path):
    tb, pdk = load(SMOKE), find_pdk()
    freeze(tb, tmp_path / "frozen")
    deck = runner.compose_deck(tb, pdk, POINT)
    assert f'\n.include "{tb.frozen_netlist.resolve()}"\n' in deck


def test_circuit_text_may_not_assign_pvt_parameters(fake_pdk):
    with pytest.raises(ValueError, match=r"generated circuit.*(.|\n)*vdd_val"):
        runner.compose_deck(load(SMOKE), find_pdk(), POINT, circuit=".param vdd_val=1\n")


def test_batch_writer_leaves_an_existing_fragment_file_alone(fake_pdk, tmp_path):
    cases = tmp_path / "cases.json"
    cases.write_text('[{"id": "x"}]')
    out = tmp_path / "decks"
    out.mkdir()
    (out / "fragment.spice").write_text("sentinel\n")
    screen.write_decks(cases, out)
    assert (out / "fragment.spice").read_text() == "sentinel\n"
    assert screen.circuit(screen.full({"id": "x"})) in (out / "x.spice").read_text()


@pytest.mark.parametrize("directive", [".temp", ".TeMpErAtUrE"])
def test_batch_writer_rejects_inline_temperature(fake_pdk, tmp_path, monkeypatch, directive):
    design = tmp_path / "stage.spice"
    design.write_text(f"{directive} 27\n" + screen.bench.DESIGN.read_text())
    monkeypatch.setattr(screen.bench, "DESIGN", design)
    cases = tmp_path / "cases.json"
    cases.write_text('[{"id": "hot", "temp_c": 125.0}]')
    out = tmp_path / "decks"

    with pytest.raises(ValueError, match="generated circuit") as exc:
        screen.write_decks(cases, out)

    assert f"line 1: {directive} 27" in str(exc.value)
    assert list(out.iterdir()) == []
