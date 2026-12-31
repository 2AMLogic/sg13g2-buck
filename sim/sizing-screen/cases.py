#!/usr/bin/env python3
"""The case lists of the sizing screen, one JSON file per batch job.

    cases.py width  OUT.json
    cases.py dead   OUT.json
    cases.py grid1  OUT.json               # 135 PVT/load cases, estimated duty
    cases.py grid2  OUT.json GRID1.json    # duty corrected, plus bias extremes

``GRID1.json`` is the scored output of the first grid pass. The duty of each
case moves by the missing output voltage over VIN.
"""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

CORNERS = ("tt", "ff", "ss", "fs", "sf")
TEMPS = (-40.0, 27.0, 125.0)
VINS = (2.70, 3.00, 3.15)
LOADS = (0.0, 0.1, 0.25)

WIDTHS_HS = (8000, 12000, 16000, 24000, 32000)
WIDTHS_LS = (3000, 4500, 6000, 9000, 12000)
#: Selected from the width sweep, then from the dead-time sweep.
SELECTED = {"w_hs_um": 24000, "w_ls_um": 12000, "dt_hl_ns": 5.0, "dt_lh_ns": 2.0}

#: Assumed tolerance of the ideal bias rails; nothing in the block sets it yet.
BIAS_TOL = 0.05
BIAS_NOMINAL = {"vdrv": 2.4, "vneg": 2.4, "vcas": 3.0, "vdd12": 1.2}
BIAS_POINTS = {
    "tt100": {"corner": "tt", "temp_c": 27.0, "vin": 3.0, "load_a": 0.1},
    "ss250": {"corner": "ss", "temp_c": 125.0, "vin": 2.7, "load_a": 0.25},
    "ff250": {"corner": "ff", "temp_c": -40.0, "vin": 3.15, "load_a": 0.25},
    "ff0": {"corner": "ff", "temp_c": -40.0, "vin": 3.15, "load_a": 0.0},
}


def width() -> list[dict]:
    points = {
        "tt100": {"load_a": 0.1}, "tt250": {"load_a": 0.25},
        "ss250": {"load_a": 0.25, "corner": "ss", "temp_c": 125.0, "vin": 2.7},
    }
    return [{"id": f"w_{hs}_{ls}_{tag}", "w_hs_um": hs, "w_ls_um": ls, **kw}
            for hs in WIDTHS_HS for ls in WIDTHS_LS for tag, kw in points.items()]


def dead() -> list[dict]:
    points = {
        "tt100": {}, "tt250": {"load_a": 0.25},
        "ss250": {"load_a": 0.25, "corner": "ss", "temp_c": 125.0, "vin": 2.7},
        "ff0": {"load_a": 0.0, "corner": "ff", "temp_c": -40.0, "vin": 3.15},
        "ff250": {"load_a": 0.25, "corner": "ff", "temp_c": -40.0, "vin": 3.15},
        "fs100": {"corner": "fs", "temp_c": 125.0, "vin": 3.15},
        "sf100": {"corner": "sf", "temp_c": -40.0, "vin": 2.7},
    }
    pairs = [(h, 3.0) for h in (1.5, 2, 2.5, 3, 4, 5, 6, 8)]
    pairs += [(5.0, low) for low in (0, 0.5, 1, 2, 4, 5)]
    return [{"id": f"dt_{h:g}_{low:g}_{tag}".replace(".", "p"), "w_hs_um": SELECTED["w_hs_um"],
             "w_ls_um": SELECTED["w_ls_um"], "dt_hl_ns": h, "dt_lh_ns": low, **kw}
            for h, low in pairs for tag, kw in points.items()]


def key(case: dict) -> tuple:
    return case["corner"], case["temp_c"], case["vin"], case["load_a"]


def grid1() -> list[dict]:
    return [{"id": f"g_{c}_{t:g}_{v:.2f}_{i * 1000:g}".replace("-", "m").replace(".", "p"),
             "corner": c, "temp_c": t, "vin": v, "load_a": i, **SELECTED}
            for c, t, v, i in itertools.product(CORNERS, TEMPS, VINS, LOADS)]


def grid2(first: Path) -> list[dict]:
    duty = {}
    for r in json.loads(first.read_text()):
        case = r["case"]
        # A failed case keeps its estimate and runs again.
        step = 0.0 if "failed" in r else (1.2 - r["vout_equiv_v"]) / case["vin"]
        duty[key(case)] = round(case["duty"] + step, 6)
    cases = [{**c, "duty": duty[key(c)]} for c in grid1()]
    for point, kw in BIAS_POINTS.items():
        for signs in itertools.product((-1, 1), repeat=len(BIAS_NOMINAL)):
            tag = "".join("p" if s > 0 else "m" for s in signs)
            bias = {name: round(nom * (1 + s * BIAS_TOL), 4)
                    for (name, nom), s in zip(BIAS_NOMINAL.items(), signs)}
            cases.append({"id": f"bias_{point}_{tag}", **kw, **SELECTED, **bias,
                          "duty": duty[key(kw)]})
    return cases


if __name__ == "__main__":
    stage, out, *rest = sys.argv[1:]
    build = {"width": width, "dead": dead, "grid1": grid1, "grid2": grid2}[stage]
    Path(out).write_text(json.dumps(build(*map(Path, rest)), indent=1) + "\n")
