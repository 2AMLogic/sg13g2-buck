"""Fixtures for tests that need neither a PDK nor ngspice."""

import json
import sys
from pathlib import Path

import pytest

SIM_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM_DIR))


NGSPICE_BANNER = "ngspice-46 : Circuit level simulation program"


@pytest.fixture
def fake_pdk(tmp_path, monkeypatch):
    """An empty-file install with the layout sim/pdk.json names."""
    root = tmp_path / "ihp-sg13g2"
    config = json.loads((SIM_DIR / "pdk.json").read_text())
    libs = [rel for family in config["model_libs"].values() for rel in family]
    for rel in libs + config["osdi"]:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).touch()
    (root / ".fetched-version").write_text("0.3.0\n")
    for name in ("PDK", "PDK_ROOT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SG13G2_PDK_PATH", str(root))
    return root
