#!/usr/bin/env python3
"""Periodic-steady-state sizing screen for the open-loop buck stage (issue #3 B).

The L/C filter and load are replaced by a triangular current source, so the
stage reaches a periodic state in a few switching periods. This screens switch
width, dead time, PVT and bias tolerance cheaply. It does NOT replace the
startup-to-settled transient the specification asks for.

    screen.py decks CASES.json OUTDIR      # write one deck per case + klt request
    klt sim OUTDIR/request.json --backend batch --wait-for-capacity 600 -o ...
    screen.py score OUTDIR RUNDIR OUT.json # stress, edges and losses per case

CASES.json is a list of objects; missing keys take :data:`DEFAULT`.
"""

from __future__ import annotations

import bisect
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(SIM))

from harness import commutation, gate_stress  # noqa: E402
from harness.corners import CORNERS, PvtPoint  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402
from harness.runner import compose_deck  # noqa: E402
from harness.testbench import load as load_testbench  # noqa: E402

NOMINAL = SIM / "nominal-switching" / "testbench"
_spec = importlib.util.spec_from_file_location("make_testbench", NOMINAL / "make_testbench.py")
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)

PERIOD = bench.PERIOD
EDGE = bench.EDGE
L_FILTER = 4.7e-6
DCR = 0.12
VOUT = 1.2
T_LS = 0.9e-6        # low side on, so the load current has a channel to ramp in
T_EN = 1.5e-6        # first high-side command
PERIODS = 10         # switching periods after T_EN
MEASURED = 4         # the last of them, ...
TAIL = 30e-9         # ... plus room to score the last edge
MAX_STEP = "1n"

DEFAULT = {
    "corner": "tt", "temp_c": 27.0, "vin": 3.0, "load_a": 0.1,
    "w_hs_um": 16000, "w_ls_um": 6000,
    "dt_hl_ns": 5.0, "dt_lh_ns": 3.0, "duty": None,
    "vdrv": 2.4, "vneg": 2.4, "vcas": 3.0, "vdd12": 1.2,
}

#: ammeter name -> rail setting, for the bias currents.
BIAS = {"vbdrv": "vdrv", "vbneg": "vneg", "vbcas": "vcas", "vbdd": "vdd12"}
EXTRA_PROBES = ("v(psw)", "v(pvin)", "v(src)", "i(vin)", *(f"i({name})" for name in BIAS))


def full(case: dict) -> dict:
    unknown = set(case) - set(DEFAULT) - {"id"}
    if unknown:
        raise SystemExit(f"unknown case keys {sorted(unknown)}")
    out = {**DEFAULT, **case}
    if out["duty"] is None:
        out["duty"] = (VOUT + (DCR + 0.35) * out["load_a"]) / out["vin"]
    return out


def ripple_a(case: dict) -> float:
    return (case["vin"] - VOUT) * VOUT / case["vin"] / L_FILTER * PERIOD


def once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"expected exactly one {old!r} in the circuit")
    return text.replace(old, new)


def circuit(case: dict) -> str:
    design = bench.DESIGN.read_text().rstrip()
    for name, width in (("XHS", case["w_hs_um"]), ("XLS", case["w_ls_um"])):
        design, n = re.subn(rf"(?m)^({name} .*?) w=\S+ (l=\S+) ng=\S+",
                            rf"\1 w={width:g}u \2 ng={width // 10:d}", design)
        if n != 1:
            raise SystemExit(f"cannot size {name}")
    fixture = bench.FIXTURE.rstrip()
    fixture = once(fixture, "pwl(0 0 0.1u 0 1.1u 'vdd_val')", "pwl(0 0 0.1u 0 0.6u 'vdd_val')")
    fixture = once(fixture, "pwl(0 0 0.1u 0 1.1u 1.2)", f"pwl(0 0 0.1u 0 0.6u {case['vdd12']:g})")
    for rail, limit in (("Bdrv vdrvs pgnd", 2.4), ("Bneg vin vnegs", 2.4), ("Bcas vin vcass", 3.0)):
        key = {"Bdrv": "vdrv", "Bneg": "vneg", "Bcas": "vcas"}[rail.split()[0]]
        fixture = once(fixture, f"{rail} v = min({limit}, ", f"{rail} v = min({case[key]:g}, ")
    # 0 V ammeters in the bias feeds.
    for old, new in (
        ("Rdrv vdrvs vdrv 2", "Vbdrv vdrvs vdrva 0\nRdrv vdrva vdrv 2"),
        ("Rneg vnegs vneg 2", "Vbneg vneg vnega 0\nRneg vnega vnegs 2"),
        ("Rcas vcass vcas 2", "Vbcas vcas vcasa 0\nRcas vcasa vcass 2"),
        ("Rdd12 vdd12s vdd12 2", "Vbdd vdd12s vdd12a 0\nRdd12 vdd12a vdd12 2"),
    ):
        fixture = once(fixture, old, new)
    head, marker, _ = fixture.partition("Lf psw lf1")
    if not marker:
        raise SystemExit("cannot find the output filter in the fixture")

    load, half = case["load_a"], ripple_a(case) / 2
    current = [(0.0, 0.0), (T_LS + 0.1e-6, 0.0), (T_EN - 0.05e-6, load - half)]
    hs, ls = [(0.0, 0.0)], [(0.0, 0.0), (T_LS, 0.0), (T_LS + EDGE, 1.0)]
    ls += [(T_EN - case["dt_lh_ns"] * 1e-9, 1.0), (T_EN - case["dt_lh_ns"] * 1e-9 + EDGE, 0.0)]
    for k in range(PERIODS + 1):
        start = T_EN + k * PERIOD
        off = start + case["duty"] * PERIOD
        rise, fall = off + case["dt_hl_ns"] * 1e-9, start + PERIOD - case["dt_lh_ns"] * 1e-9
        hs += [(start, 0.0), (start + EDGE, 1.0), (off, 1.0), (off + EDGE, 0.0)]
        ls += [(rise, 0.0), (rise + EDGE, 1.0), (fall, 1.0), (fall + EDGE, 0.0)]
        current += [(start, load - half), (off, load + half)]
    scale = case["vdd12"]
    return "\n".join([
        design, "", head.rstrip(),
        bench.pwl("Iload", "psw", current).replace("Iload psw pgnd", "Iload psw 0"),
        bench.pwl("Vhscmd", "hscmd", [(t, v * scale) for t, v in hs]),
        bench.pwl("Vlscmd", "lscmd", [(t, v * scale) for t, v in ls]),
        "",
    ])


def measure_from() -> float:
    return T_EN + (PERIODS - MEASURED) * PERIOD


def stop_s() -> float:
    return T_EN + PERIODS * PERIOD + TAIL


def commutation_spec(case: dict) -> dict:
    base = json.loads((NOMINAL / "tb.json").read_text())["commutation"]
    return {**base, "settled_from_s": measure_from(), "command_threshold_v": case["vdd12"] / 2}


def planned(case: dict, text: str):
    tb = load_testbench(NOMINAL)
    analyses = [f"tran 1n {stop_s() * 1e6:.4f}u 0 {MAX_STEP}"]
    spec = commutation_spec(case)
    plan = gate_stress.plan(
        text, analyses, tb.options, "wave.raw",
        probes=lambda found: (*commutation.probes(spec, found), *EXTRA_PROBES))
    if plan.problem:
        raise SystemExit(plan.problem)
    return tb, analyses, plan


def write_decks(cases_path: Path, outdir: Path) -> None:
    pdk = find_pdk()
    outdir.mkdir(parents=True, exist_ok=True)
    cases = [full(c) for c in json.loads(cases_path.read_text())]
    decks = []
    for case in cases:
        text = circuit(case)
        tb, analyses, plan = planned(case, text)
        tb.analyses, tb.measure = analyses, {}
        point = PvtPoint(CORNERS[case["corner"]], case["temp_c"], case["vin"])
        fragment = (outdir / "fragment.spice").resolve()
        fragment.write_text(text)
        tb.netlist, tb.netlist_bytes, tb.frozen_netlist = fragment, None, None
        deck = compose_deck(tb, pdk, point, num_threads=1, extra_control=plan.export_lines,
                            pre_control=plan.save_lines)
        deck = once(deck, f'.include "{fragment}"', text)
        # The PDK is rooted on whichever host runs the deck.
        deck = re.sub(rf'"?{re.escape(str(pdk.path.parent))}([^"\s]*)"?', r"$PDK_ROOT\1", deck)
        (outdir / f"{case['id']}.spice").write_text(deck)
        fragment.unlink()
        decks.append({"id": case["id"], "deck": f"{case['id']}.spice",
                      "outputs": ["wave.raw"], "timeout_s": 900})
    (outdir / "cases.json").write_text(json.dumps(cases, indent=1) + "\n")
    (outdir / "request.json").write_text(json.dumps({
        "backend": "batch", "models": {"pdk": pdk.variant}, "decks": decks,
        "batch": {"job_timeout_s": 3600},
        "options": {"threads_per_worker": 1, "mem_per_worker_mb": 1500, "max_workers": 19},
    }, indent=1) + "\n")
    print(f"{len(decks)} decks in {outdir}")


def mean(t, x, a, b) -> float:
    lo, hi = bisect.bisect_right(t, a), bisect.bisect_left(t, b)
    ts = [a, *t[lo:hi], b]
    xs = [commutation._interp(t, x, a), *x[lo:hi], commutation._interp(t, x, b)]
    return commutation._integral(ts, xs) / (b - a)


def switch_losses(t, series, devices, a, b, *, hs_drive_v, ls_drive_v):
    """Channel conduction, gate charge and reverse-conduction power over [a, b]."""
    def v(node):
        return series[node] if node in series else series[f"v({node})"]

    devices = {d.name: d for d in devices}
    i_l = series["i(vmil)"]
    n = len(t)
    switches = {}
    for key, name, gate_d, rg in (("hs", "xhs", "ghd", 10.0), ("ls", "xls", "gld", 20.0)):
        dev = devices[name]
        sign = 1 if "nmos" in dev.model else -1
        ids, sdint = (series[commutation._op(dev, w)] for w in ("ids", "sdint"))
        d, g, src = v(dev.drain), v(dev.gate), v(dev.source)
        # Channel fully on: gate within 10 % of its rail, past the edge.
        rail = hs_drive_v if key == "hs" else ls_drive_v
        on = [sign * (g[k] - src[k]) > 0.9 * rail and abs(d[k] - src[k]) < 0.5 for k in range(n)]
        i_ch = [sdint[k] * ids[k] for k in range(n)]
        loss = [abs((d[k] - src[k]) * i_ch[k]) if on[k] else 0.0 for k in range(n)]
        volt = [sign * (d[k] - src[k]) if on[k] else 0.0 for k in range(n)]
        amp = [i_ch[k] if on[k] else 0.0 for k in range(n)]
        amp_mean = mean(t, amp, a, b)
        charge = [max((v(gate_d)[k] - g[k]) / rg, 0.0) for k in range(n)]
        other = [max((g[k] - v(gate_d)[k]) / rg, 0.0) for k in range(n)]
        switches[key] = {
            "on_fraction": mean(t, [1.0 if x else 0.0 for x in on], a, b),
            "ron_ohm": mean(t, volt, a, b) / amp_mean if abs(amp_mean) > 5e-3 else None,
            "p_cond_w": mean(t, loss, a, b),
            "gate_charge_c": max(mean(t, charge, a, b), mean(t, other, a, b)) * PERIOD,
        }
    # Both gates below threshold and SW outside the rails: reverse conduction.
    vth = {name: series[commutation._op(devices[name], "vth")] for name in ("xhs", "xls")}
    hs, ls = devices["xhs"], devices["xls"]
    dead = []
    for k in range(n):
        off = (v(hs.source)[k] - v(hs.gate)[k] < vth["xhs"][k]
               and v(ls.gate)[k] - v(ls.source)[k] < vth["xls"][k])
        below = v("pgnd")[k] - v("sw")[k]
        above = v("sw")[k] - v("vin")[k]
        dead.append(max(below, 0.0) * max(i_l[k], 0.0) + max(above, 0.0) * max(-i_l[k], 0.0)
                    if off else 0.0)
    p_dead = mean(t, dead, a, b)
    return switches, p_dead


def score_case(case: dict, wave: Path) -> dict:
    text = circuit(case)
    _, _, plan = planned(case, text)
    spec = commutation_spec(case)
    held = {}

    def analyze(time, series):
        held.update(time=time, series=series)
        return commutation.analyze(spec, plan.devices, time, series)

    report = plan.score(wave, case["temp_c"], analyze, "commutation")
    t, s = held["time"], held["series"]
    a, b = measure_from(), measure_from() + MEASURED * PERIOD

    def v(node):
        return s[node] if node in s else s[f"v({node})"]

    i_l = s["i(vmil)"]
    p_in = mean(t, [-x * y for x, y in zip(s["v(src)"], s["i(vin)"])], a, b)
    p_out = mean(t, [x * y for x, y in zip(v("psw"), i_l)], a, b)
    bias = {}
    for meter, rail in BIAS.items():
        amps = mean(t, s[f"i({meter})"], a, b)
        bias[rail] = {"i_a": amps, "p_rail_w": abs(amps) * case[rail]}
    p_bias = sum(x["p_rail_w"] for x in bias.values())

    switches, p_dead = switch_losses(t, s, plan.devices, a, b,
                                     hs_drive_v=case["vneg"], ls_drive_v=case["vdrv"])
    p_cond = switches["hs"]["p_cond_w"] + switches["ls"]["p_cond_w"]
    p_loss = p_in + p_bias - p_out
    p_dcr = DCR * (case["load_a"] ** 2 + ripple_a(case) ** 2 / 12)

    com = report["commutation"]
    edges = [e for e in com["edges"] if e["settled_window"] and "q_c" in e]
    worst = {}
    for kind in ("hs_off_ls_on", "ls_off_hs_on"):
        chosen = [e for e in edges if e["kind"] == kind]
        if not chosen:
            worst[kind] = None
            continue
        q = max(chosen, key=lambda e: e["q_c"])
        dead_times = [e["dead_time_s"] for e in chosen if e["dead_time_s"] is not None]
        worst[kind] = {
            "edges": len(chosen), "q_c": q["q_c"], "q_time_s": q["command_off_s"],
            "overlap_s": max(e["overlap_s"] for e in chosen),
            "overlap_incl_vgd_s": max(e["overlap_incl_vgd_s"] for e in chosen),
            "dead_min_s": min(dead_times, default=None),
            "not_settled": sum(not e["gates_settled"] for e in chosen),
        }
    all_edges = [e for e in com["edges"] if "q_c" in e]

    stress = {}
    for r in report["devices"]:
        entry = {"status": r["quantities"]["VGS"]["status"], "limit_v": r["limit_v"],
                 "peak_vgs_v": r["peak_v"], "peak_time_s": r["time_s"]}
        for q, value in r["quantities"].items():
            entry[q] = [value["min_v"], value["min_time_s"], value["max_v"], value["max_time_s"]]
        for junction, value in r["junctions"].items():
            entry[f"j_{junction}"] = [value["peak_a"], value["peak_time_s"],
                                      value["max_width_s"], value["max_pulse_charge_c"]]
        stress[r["device"]] = entry

    vsw = mean(t, v("psw"), a, b)
    vpins = [x for k, x in enumerate(v("pvin")) if t[k] >= a]
    half = (a + b) / 2
    pin_series = [-x * y for x, y in zip(s["v(src)"], s["i(vin)"])]
    return {
        "case": case, "samples": len(t),
        "vout_equiv_v": vsw - DCR * case["load_a"],
        "vin_pins_v": [min(vpins), max(vpins)],
        "p_in_w": p_in, "p_out_sw_w": p_out, "p_bias_w": p_bias, "bias": bias,
        "p_loss_stage_w": p_loss, "p_cond_w": p_cond, "p_dead_w": p_dead,
        "p_switching_other_w": p_loss - p_cond - p_dead - p_bias,
        "p_dcr_w": p_dcr,
        # Delivered / supplied, DCR included, core loss and output ESR excluded.
        "efficiency": (p_out - p_dcr) / (p_in + p_bias),
        "p_in_half_difference_w": mean(t, pin_series, half, b) - mean(t, pin_series, a, half),
        "switches": switches, "edges": worst,
        "edges_all": {
            "count": len(com["edges"]), "scored": len(all_edges),
            "worst_q_c": max((e["q_c"] for e in all_edges), default=None),
            "worst_overlap_s": max((e["overlap_s"] for e in all_edges), default=None),
        },
        "stress": stress,
    }


def score(outdir: Path, rundir: Path, out: Path) -> None:
    results = []
    for case in json.loads((outdir / "cases.json").read_text()):
        try:
            result = score_case(case, rundir / case["id"] / "wave.raw")
        except (gate_stress.StressError, commutation.CommutationError, OSError) as exc:
            result = {"case": case, "failed": str(exc)}
        deck = (outdir / f"{case['id']}.spice").read_bytes()
        result["deck_sha256"] = hashlib.sha256(deck).hexdigest()
        results.append(result)
        print(case["id"], result.get("failed", "ok"), flush=True)
    out.write_text(json.dumps(results, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    {"decks": write_decks, "score": score}[command](*map(Path, args))
