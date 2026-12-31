#!/usr/bin/env python3
"""Preliminary power-path resistance and EM budget (issue #3 milestone D).

    budget.py OUTDIR     # budget.json and tables.md from the merged grid results

Currents come from the 45 rated-load (250 mA) tuples of the full-filter grid.
Metal, via and contact data are from the IHP SG13G2 process specification
Rev. 1.2 (IHP-Open-PDK 0.3.0), sections 2.13-2.15. There is no layout yet:
every length, width, cut count and the floorplan below are assumptions that a
layout has to meet or re-budget. Standard library only.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRID = HERE.parent / "pvt-grid" / "results" / "20261231-134500-83323b2"
DESIGN = HERE.parents[1] / "design" / "buck_stage.spice"

# ---- process data -----------------------------------------------------------
#: sheet resistance typ / max (ohm/sq), TC1 (1/K), worst and typical line width
#: delta (um), EM limit (A/um of drawn width, 11 years at 105 C).
M2_TO_M4 = (0.088, 0.103, 3500e-6, -0.056, -0.016, 2e-3)
METAL = {
    "M1": (0.110, 0.135, 3400e-6, -0.064, -0.024, 1e-3),
    "M2": M2_TO_M4,
    "M3": M2_TO_M4,
    "M4": M2_TO_M4,
    "M5": (0.088, 0.103, 3500e-6, -0.050, -0.020, 2e-3),
    "TM1": (0.018, 0.021, 3700e-6, -0.300, -0.100, 15e-3),
    "TM2": (0.011, 0.0145, 3800e-6, -0.340, -0.140, 16e-3),
}
#: resistance typ / max per cut (ohm), EM limit per cut (A).
CUT = {
    "Cont": (17.0, 22.0, 0.3e-3),
    "Via1-4": (9.0, 20.0, 0.4e-3),
    "TopVia1": (2.2, 4.0, 1.4e-3),
    "TopVia2": (1.1, 2.2, 10e-3),
}
T_REF_C = 26.85          # 300 K, the reference of the temperature coefficients
EM_TEMP_C = 105.0
TEMPS_C = (-40.0, 27.0, 125.0)
NARROW_M1_A = 0.36e-3    # M1, drawn width 0.16-0.36 um
NARROW_M2_A = 0.6e-3     # M2-M5, drawn width 0.20-0.30 um

# ---- assumed floorplan -------------------------------------------------------
TRUNK_LENGTH_UM = 150.0  # each of VIN, SW(HS), SW(LS), PGND: array edge to pad
TRUNK_LINES = 4          # parallel lines, each no wider than the 30 um slit limit
TRUNK_LINE_UM = 30.0     # TM2 with an identical TM1 line strapped under it
STRIPES = 4              # TM2 stripes per switch terminal over the array
STRIPE_UM = 17.0          # 5 um apart (TM2.bR), so eight fit the 176 um HS row
STRAP_UM = 3.3           # one TM1 strap per terminal per finger row
STRAP_SEGMENT_UM = 44.0  # longest TM1 run from a finger to a TM2 stripe
ROW_PITCH_UM = 11.0
FINGER_UM = 10.0
STRIP_WIDTH_UM = {"M1": 0.24, "M2": 0.24, "M3": 0.24, "M4": 0.24, "M5": 0.62}
CONTACTS_PER_STRIP = 25  # one column on 0.40 um pitch along the 10 um strip
VIAS_PER_STRIP = 20      # one column on 0.50 um pitch, Via1 to Via4
TV1_PER_STRIP = 3        # one column across the 3.3 um TM1 strap
TV2_PER_CROSSING = 8     # one row along the 17 um TM2 stripe width
CROWDING = 2.0           # cut EM is checked with only 1/CROWDING of the cuts sharing
SWITCH = {
    "hs": {"fingers": 2400, "rows": 12},
    "ls": {"fingers": 1200, "rows": 6},
}
RON_ALLOCATION_OHM = 0.40   # 0.4 R_HS + 0.6 R_LS, specification initial budget

SEGMENTS = {
    "VIN trunk": ("hs", "vin_package"),
    "SW trunk, HS side": ("hs", "inductor"),
    "SW trunk, LS side": ("ls", "inductor"),
    "PGND trunk": ("ls", "pgnd_package"),
}
TRACE_PACKAGE = {"vin_package": "i_vin_pkg", "inductor": "i_l", "pgnd_package": "i_pgnd_pkg"}


# ---- currents ----------------------------------------------------------------
def stats(t, x) -> dict:
    """Time-weighted |mean|, rms and peak magnitude (trapezoidal)."""
    span = t[-1] - t[0]
    pairs = list(zip(t, t[1:], x, x[1:]))
    mean = sum((b - a) * (u + v) / 2 for a, b, u, v in pairs) / span
    square = sum((b - a) * (u * u + v * v) / 2 for a, b, u, v in pairs) / span
    return {"avg": abs(mean), "rms": math.sqrt(square), "peak": max(map(abs, x))}


def read_trace(path: Path) -> dict:
    windows: dict[str, dict[str, list]] = {}
    with gzip.open(path, "rt", newline="") as handle:
        for row in csv.DictReader(handle):
            held = windows.setdefault(row.pop("window"), {k: [] for k in row})
            for key, value in row.items():
                held[key].append(float(value))
    return windows


def remainder(w: dict) -> list[float]:
    """SW-node current that neither channel carries: displacement and junction
    current of both switches, plus the 5 pF routing capacitance."""
    return [i - (h - l) for i, h, l in zip(w["i_l"], w["i_hs_ch"], w["i_ls_ch"])]


def case_currents(result: dict, windows: dict) -> dict:
    """avg / rms / peak of every current the budget uses, for one tuple.

    The switch estimates add the sampled net SW remainder to each channel.
    Per-switch displacement and junction currents can cancel at SW. Only
    the channel, package and inductor peaks span the whole run.
    """
    settled = result["settled"]["currents_a"]
    whole = result["settled"]["current_peaks_whole_run_a"]
    out = {name: {"avg": abs(s["avg"]), "rms": s["rms"],
                  "peak": max(abs(s["min"]), abs(s["max"]), abs(whole[name]))}
           for name, s in settled.items() if name in TRACE_PACKAGE}
    r = stats(windows["settled"]["time_s"], remainder(windows["settled"]))
    absolute = stats(windows["settled"]["time_s"], [abs(v) for v in remainder(windows["settled"])])
    for switch in ("hs", "ls"):
        name = f"i_{switch}_ch"
        channel = settled[name]
        sampled = max(abs(c) + abs(rem) for w in windows.values()
                      for c, rem in zip(w[name], remainder(w)))
        out[switch] = {
            "avg": abs(channel["avg"]) + absolute["avg"],
            "rms": channel["rms"] + r["rms"],
            "peak": max(sampled, abs(channel["min"]), abs(channel["max"]), abs(whole[name]))}
    return out


def worst(per_case: dict, *names: str) -> dict:
    """Largest avg, rms and peak over the cases and over the named currents."""
    out = {}
    for stat in ("avg", "rms", "peak"):
        value, case, name = max((c[n][stat], case, n)
                                for case, c in per_case.items() for n in names)
        out[stat] = {"a": value, "case": case, "from": name}
    return out


# ---- resistance ---------------------------------------------------------------
def sheet(layer: str, temp_c: float, typical: bool = False) -> float:
    typ, high, tc1, *_ = METAL[layer]
    return (typ if typical else high) * (1 + tc1 * (temp_c - T_REF_C))


def line_ohm(layer, length, width, lines, temp_c, typical=False) -> float:
    delta = METAL[layer][4 if typical else 3]
    return sheet(layer, temp_c, typical) * length / (lines * (width + delta))


def cuts_ohm(kind: str, count: int, typical: bool = False) -> float:
    return CUT[kind][0 if typical else 1] / count


def trunk_ohm(temp_c, typical=False, length=TRUNK_LENGTH_UM) -> float:
    g = sum(1 / line_ohm(m, length, TRUNK_LINE_UM, TRUNK_LINES, temp_c, typical)
            for m in ("TM1", "TM2"))
    return 1 / g


def strip_conductance(temp_c: float, typical: bool = False) -> dict:
    return {layer: 1 / line_ohm(layer, FINGER_UM, width, 1, temp_c, typical)
            for layer, width in STRIP_WIDTH_UM.items()}


def terminal_cuts(switch: str) -> dict:
    s = SWITCH[switch]
    strips = s["fingers"] // 2
    return {"Cont": strips * CONTACTS_PER_STRIP, "Via1-4": strips * VIAS_PER_STRIP,
            "TopVia1": strips * TV1_PER_STRIP, "TopVia2": s["rows"] * STRIPES * TV2_PER_CROSSING}


def array_parts(switch: str, temp_c: float, typical: bool = False) -> dict:
    """Series resistance of ONE terminal (source or drain) of a switch array.
    Uniform collection along a line gives one third of its end-to-end value."""
    s = SWITCH[switch]
    strips = s["fingers"] // 2
    cuts = terminal_cuts(switch)
    strip_g = sum(strip_conductance(temp_c, typical).values())
    segments = s["rows"] * STRIPES
    return {
        "contacts": cuts_ohm("Cont", cuts["Cont"], typical),
        "Via1-4": 4 * cuts_ohm("Via1-4", cuts["Via1-4"], typical),
        "M1-M5 strips": 1 / (3 * strip_g * strips),
        "TopVia1": cuts_ohm("TopVia1", cuts["TopVia1"], typical),
        "TM1 straps": line_ohm("TM1", STRAP_SEGMENT_UM, STRAP_UM, segments, temp_c, typical) / 3,
        "TopVia2": cuts_ohm("TopVia2", cuts["TopVia2"], typical),
        "TM2 stripes": line_ohm("TM2", s["rows"] * ROW_PITCH_UM, STRIPE_UM, STRIPES,
                                temp_c, typical) / 3,
    }


def array_ohm(switch, temp_c, typical=False) -> float:
    return sum(array_parts(switch, temp_c, typical).values())


def path_ohm(switch, temp_c, typical=False, length=TRUNK_LENGTH_UM) -> float:
    """Die interconnect in series with one switch: two trunks, both terminals."""
    return 2 * (trunk_ohm(temp_c, typical, length) + array_ohm(switch, temp_c, typical))


# ---- EM ------------------------------------------------------------------------
def required_width_um(current_a: float, layer: str) -> float:
    return current_a / METAL[layer][5]


def trunk_em(current_a: float) -> dict:
    """Density of each layer of a trunk, the current split by conductance at 105 C."""
    ohm = {m: line_ohm(m, 1.0, TRUNK_LINE_UM, TRUNK_LINES, EM_TEMP_C) for m in ("TM1", "TM2")}
    total = 1 / sum(1 / v for v in ohm.values())
    return {m: {"a_per_um": current_a * total / ohm[m] / (TRUNK_LINES * TRUNK_LINE_UM),
                "margin": METAL[m][5] * TRUNK_LINES * TRUNK_LINE_UM
                / (current_a * total / ohm[m])} for m in ohm}


def line_limit_a(layer: str, width: float) -> float:
    if layer == "M1" and width <= 0.36:
        return NARROW_M1_A
    if layer in ("M2", "M3", "M4", "M5") and width <= 0.30:
        return NARROW_M2_A
    return METAL[layer][5] * width


def array_em(switch: str, current_a: float) -> list[dict]:
    """Every series element of one switch terminal at ``current_a``."""
    s = SWITCH[switch]
    strips = s["fingers"] // 2
    rows = []
    for kind, count in terminal_cuts(switch).items():
        load = current_a / (count / CROWDING)
        limit = CUT[kind][2]
        rows.append({"item": kind, "provided": f"{count} cuts", "load_a": load, "limit_a": limit,
                     "needed": math.ceil(current_a / limit), "margin": limit / load})

    # The five stacked lines share current according to conductance at 105 C.
    conductance = strip_conductance(EM_TEMP_C)
    total_g = sum(conductance.values())
    strip_a = current_a / strips
    lines = [(layer + " strip", layer, STRIP_WIDTH_UM[layer], strip_a * g / total_g)
             for layer, g in conductance.items()]
    lines += [
        ("M1 local pickup per via pitch", "M1", STRIP_WIDTH_UM["M1"], strip_a / VIAS_PER_STRIP),
        ("TM1 strap segment", "TM1", STRAP_UM, current_a / (s["rows"] * STRIPES)),
        ("TM2 stripe", "TM2", STRIPE_UM, current_a / STRIPES),
    ]
    for item, layer, width, load in lines:
        limit = line_limit_a(layer, width)
        rows.append({"item": item, "provided": f"{width:g} um", "load_a": load,
                     "limit_a": limit, "needed": None, "margin": limit / load})
    return rows


def segment_losses(settled: dict, temp_c: float) -> dict:
    """Settled I_rms² R, with package RMS for the supply trunks and channel RMS
    as a proxy on the switch side of each supply trunk."""
    rms = settled["currents_a"]
    trunk = trunk_ohm(temp_c)
    losses = {"VIN trunk": rms["vin_package"]["rms"] ** 2 * trunk,
              "PGND trunk": rms["pgnd_package"]["rms"] ** 2 * trunk}
    for switch in SWITCH:
        channel_sq = rms[f"i_{switch}_ch"]["rms"] ** 2
        losses[f"SW trunk, {switch.upper()} side"] = channel_sq * trunk
        losses[f"{switch.upper()} array, both terminals"] = channel_sq * 2 * array_ohm(switch, temp_c)
    return losses


# ---- report ----------------------------------------------------------------------
def build() -> dict:
    with gzip.open(GRID / "cases.json.gz", "rt") as handle:
        cases = json.load(handle)
    rated = {n: r for n, r in cases.items() if n.endswith("_i250")}
    if len(rated) != 45 or any("settled" not in r or "failed" in r for r in rated.values()):
        raise SystemExit(f"need 45 completed rated-load tuples, found {len(rated)}")
    hashes, per_case = {}, {}
    for name, result in rated.items():
        path = GRID / "currents" / result["trace"]["file"]
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        per_case[name] = case_currents(result, read_trace(path))

    segments = {}
    for name, (switch, package) in SEGMENTS.items():
        w = worst(per_case, switch, package)
        segments[name] = {
            "current": w,
            "tm2_width_um": {k: required_width_um(v["a"], "TM2") for k, v in w.items()},
            "tm1_width_um": {k: required_width_um(v["a"], "TM1") for k, v in w.items()},
            "em": {k: trunk_em(v["a"]) for k, v in w.items()},
            "topvia2_min_cuts": {k: math.ceil(v["a"] / CUT["TopVia2"][2]) for k, v in w.items()},
            "ohm": {f"{t:g}": trunk_ohm(t) for t in TEMPS_C},
            "ohm_typ_27": trunk_ohm(27, True),
            "drop_v_125": {k: v["a"] * trunk_ohm(125) for k, v in w.items()},
        }
    arrays = {}
    for switch in SWITCH:
        w = worst(per_case, switch)
        arrays[switch] = {
            "current": w,
            "em": array_em(switch, w["peak"]["a"]),
            "parts_ohm_per_terminal": {f"{t:g}": array_parts(switch, t) for t in TEMPS_C},
            "ohm_both_terminals": {f"{t:g}": 2 * array_ohm(switch, t) for t in TEMPS_C},
            "effective_drop_v_125": {k: v["a"] * 2 * array_ohm(switch, 125) for k, v in w.items()},
        }

    allocation = []
    for name, result in cases.items():
        if "settled" not in result or "failed" in result or name.endswith("_i0"):
            continue
        sw, temp = result["settled"]["switches"], result["case"]["temp_c"]
        device = 0.4 * sw["hs"]["ron_ohm"] + 0.6 * sw["ls"]["ron_ohm"]
        metal = 0.4 * path_ohm("hs", temp) + 0.6 * path_ohm("ls", temp)
        allocation.append({"case": name, "device": device, "metal": metal, "temp_c": temp})
    # Longest trunk that still meets the allocation in the tightest case.
    def length_limit(row):
        arrays_only = (0.4 * 2 * array_ohm("hs", row["temp_c"])
                       + 0.6 * 2 * array_ohm("ls", row["temp_c"]))
        per_um = 2 * trunk_ohm(row["temp_c"], length=1.0)
        return (RON_ALLOCATION_OHM - row["device"] - arrays_only) / per_um

    tight = max(allocation, key=lambda r: r["device"] + r["metal"])
    added = {}
    for load in ("i100", "i250"):
        losses = {}
        for name, result in cases.items():
            if name.endswith(load) and "settled" in result and "failed" not in result:
                parts = segment_losses(result["settled"], result["case"]["temp_c"])
                added_w = sum(parts.values())
                losses[name] = {"segments_w": parts, "added_w": added_w,
                                "loss_with_metal_w": result["settled"]["power_w"]["loss"] + added_w}
        largest = max(losses, key=lambda n: losses[n]["added_w"])
        largest_total = max(losses, key=lambda n: losses[n]["loss_with_metal_w"])
        added[load] = {"case": largest, **losses[largest], "largest_total_case": largest_total,
                       "largest_total_w": losses[largest_total]["loss_with_metal_w"]}
    diode = max((r["stress"]["xls"]["junctions"]["drain"]["peak_a"], n) for n, r in rated.items())
    return {
        "design_sha256": hashlib.sha256(DESIGN.read_bytes()).hexdigest(),
        "cases_sha256": hashlib.sha256((GRID / "cases.json.gz").read_bytes()).hexdigest(),
        "trace_sha256": hashes, "per_case_currents_a": per_case,
        "current_basis": {
            "whole_run_peak_vectors": ["vin_package", "pgnd_package", "inductor", "i_hs_ch", "i_ls_ch"],
            "switch_terminal_estimates": "Channel statistics with a net SW remainder sampled in two "
                                         "1 us windows. Opposing terminal contributions can cancel.",
            "whole_run_switch_terminal_peak_a": {"hs": None, "ls": None},
            "peak_em_and_drop": "pending full-run individual terminal currents",
            "array_drop": "Effective I times loss-equivalent resistance. Maximum finger drop pending.",
            "loss": "Package RMS in VIN/PGND trunks and channel RMS in each SW trunk and array.",
        },
        "segments": segments, "arrays": arrays,
        "path_ohm": {s: {**{f"{t:g}": path_ohm(s, t) for t in TEMPS_C},
                         "typ_27": path_ohm(s, 27, True)} for s in SWITCH},
        "allocation": {"limit_ohm": RON_ALLOCATION_OHM, "tightest": tight,
                       "total_ohm": tight["device"] + tight["metal"],
                       "tuples": len(allocation),
                       "over": sorted(r["case"] for r in allocation
                                      if r["device"] + r["metal"] > RON_ALLOCATION_OHM),
                       "max_trunk_um": min(map(length_limit, allocation))},
        "added_loss": added,
        "ls_drain_junction_peak_a": {"a": diode[0], "case": diode[1]},
    }


def table(head, rows) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(str(c) for c in r) + " |" for r in rows), ""]


def tables(b: dict) -> str:
    seg = b["segments"]
    out = ["# Power-path budget tables (generated by `budget.py`)", "",
           "## Currents used for sizing, largest over 45 rated-load tuples (A)", "",
           "Package and inductor peaks span the whole run. HS and LS use whole-run channel peaks "
           "and a terminal correction sampled in two 1 µs windows. Opposing terminal currents "
           "can cancel at SW. Full-run terminal peaks and the resulting peak EM margins and "
           "drops remain pending for the arrays and adjoining trunks.", ""]
    currents = {**seg, **{f"{s.upper()} array, per terminal": a for s, a in b["arrays"].items()}}
    out += table(["segment", "average", "RMS", "peak used for sizing"], [
        (n, *(f"{v['current'][k]['a']:.4f} (`{v['current'][k]['case']}`, {v['current'][k]['from']})"
              for k in ("avg", "rms", "peak"))) for n, v in currents.items()])
    out += ["## Trunk EM screen at 105 °C", "",
            f"Provided per trunk: {TRUNK_LINES} x {TRUNK_LINE_UM:g} um in TM2 and the same in TM1. "
            "Required widths assume that one layer carries everything (average / RMS / peak held "
            "as DC). Margin is limit over load with the current split between the layers.", ""]
    out += table(["segment", "TM2 width needed (um)", "TM1 width needed (um)",
                  "TM2 margin (avg / RMS / peak)", "TM1 margin (avg / RMS / peak)",
                  "TopVia2 cuts needed if the trunk changes layer"], [
        (n, *(" / ".join(f"{v[w][k]:.1f}" for k in ("avg", "rms", "peak"))
              for w in ("tm2_width_um", "tm1_width_um")),
         *(" / ".join(f"{v['em'][k][m]['margin']:.1f}" for k in ("avg", "rms", "peak"))
           for m in ("TM2", "TM1")),
         " / ".join(str(v["topvia2_min_cuts"][k]) for k in ("avg", "rms", "peak")))
        for n, v in seg.items()])
    out += ["## Array EM screen at 105 °C with the estimated terminal peak held as DC", "",
            f"Cut margins use 1/{CROWDING:g} of the cuts (crowding allowance). "
            "Loads and limits are per active cut or individual line. Via1–4 counts apply to each "
            "level. M1 local pickup is the current injected over one via pitch under uniform loading. "
            "Each element applies to one terminal.", ""]
    for s, a in b["arrays"].items():
        out += [f"**{s.upper()}**, {a['current']['peak']['a']:.4f} A", ""]
        out += table(["element", "provided", "active cuts needed", "load (mA)", "limit (mA)",
                      "screen margin"], [
            (r["item"], r["provided"], r["needed"] or "-", f"{r['load_a'] * 1e3:.3f}",
             f"{r['limit_a'] * 1e3:g}", f"{r['margin']:.2f}") for r in a["em"]])
        limiting = min((r for r in a["em"] if r["item"].endswith(" strip")), key=lambda r: r["margin"])
        out += [f"Smallest lower-metal margin at this estimate is {limiting['margin']:.2f} "
                f"on the {limiting['item']}.", ""]
    out += ["## Resistance, maximum sheet and cut values (mOhm)", "",
            "Cut resistances have no published temperature coefficient and are held constant.", ""]
    rows = [(f"one trunk ({TRUNK_LENGTH_UM:g} um)",
             *(f"{seg['VIN trunk']['ohm'][t] * 1e3:.2f}" for t in ("-40", "27", "125")))]
    for s, a in b["arrays"].items():
        parts = a["parts_ohm_per_terminal"]
        rows += [(f"{s.upper()} {k}, one terminal",
                  *(f"{parts[t][k] * 1e3:.2f}" for t in ("-40", "27", "125")))
                 for k in parts["27"]]
    rows += [(f"**{s.upper()} path: 2 trunks + 2 terminals**",
              *(f"**{v[t] * 1e3:.2f}**" for t in ("-40", "27", "125")))
             for s, v in b["path_ohm"].items()]
    out += table(["element", "-40 C", "27 C", "125 C"], rows)
    out += ["Typical sheet, width delta and cut values at 27 C: "
            + ", ".join(f"{s.upper()} path {v['typ_27'] * 1e3:.1f} mOhm"
                        for s, v in b["path_ohm"].items()) + ".", "",
            "## Estimated drops at 125 °C (mV), average / RMS / sizing peak", "",
            "Array drops use loss-equivalent resistance (R/3 for each uniformly loaded line). "
            "The furthest finger on a one-ended line sees I × R/2. Maximum finger voltage drop "
            "and whole-run terminal drops remain pending.", ""]
    drops = {n: v["drop_v_125"] for n, v in seg.items()}
    drops.update({f"{s.upper()} array, effective across both terminals": a["effective_drop_v_125"]
                  for s, a in b["arrays"].items()})
    out += table(["segment", "drop"], [
        (n, " / ".join(f"{v[k] * 1e3:.2f}" for k in ("avg", "rms", "peak")))
        for n, v in drops.items()])
    al = b["allocation"]
    t = al["tightest"]
    out += ["## On-resistance allocation, 0.4 R_HS + 0.6 R_LS", "",
            f"Tightest of {al['tuples']} completed loaded tuples: `{t['case']}`, device "
            f"{t['device'] * 1e3:.1f} mOhm + die interconnect {t['metal'] * 1e3:.1f} mOhm = "
            f"{al['total_ohm'] * 1e3:.1f} mOhm against {al['limit_ohm'] * 1e3:.0f} mOhm. "
            f"Tuples over the allocation: {len(al['over'])}. "
            + (f"Longest trunk that keeps every tuple inside it: {al['max_trunk_um']:.0f} um."
               if al["max_trunk_um"] > 0 else
               "The assumed switch arrays alone exceed the headroom, so no trunk length meets it."),
            ""]
    if al["over"]:
        out += [", ".join(f"`{n}`" for n in al["over"]), ""]
    out += ["## Estimated added conduction loss", "",
            "VIN and PGND trunks use their measured package RMS. SW trunks and array terminals "
            "use the corresponding channel RMS, which omits non-channel terminal currents.", ""]
    out += table(["load", "largest added, at", "added (mW)", "largest grid + interconnect, at",
                  "combined (mW)"], [
        (k[1:] + " mA", f"`{v['case']}`", f"{v['added_w'] * 1e3:.3f}",
         f"`{v['largest_total_case']}`", f"{v['largest_total_w'] * 1e3:.2f}")
        for k, v in b["added_loss"].items()])
    d = b["ls_drain_junction_peak_a"]
    out += [f"Largest LS drain-junction peak over the rated-load tuples: {d['a'] * 1e3:.1f} mA "
            f"(`{d['case']}`).", ""]
    return "\n".join(out)


def main() -> int:
    outdir = Path(sys.argv[1])
    outdir.mkdir(parents=True, exist_ok=True)
    result = build()
    (outdir / "budget.json").write_text(json.dumps(result, indent=1) + "\n")
    (outdir / "tables.md").write_text(tables(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
