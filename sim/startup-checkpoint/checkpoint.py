#!/usr/bin/env python3
"""Start-up checkpoint of issue #3 milestone B: full-filter start-up from zero.

    checkpoint.py decks OUTDIR                    # one deck per case + klt request
    klt sim OUTDIR/request.json --backend batch --wait-for-capacity 600 -o RUNDIR
    checkpoint.py score OUTDIR RUNDIR RESULTS     # RESULTS/<case>.json, one at a time
    checkpoint.py table RESULTS                   # markdown summary

The bench is the milestone A fixture with the real L/C filter. Only the items in
a case (corner, VIN, load, duty, bias rails, dead time, soft-start length) differ.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(SIM / "sizing-screen"))

import screen  # noqa: E402  (puts sim/ on the path)
from cases import BIAS_NOMINAL, BIAS_TOL, SELECTED  # noqa: E402
from harness import commutation, gate_stress  # noqa: E402
from harness.corners import CORNERS, PvtPoint  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402
from harness.runner import compose_deck  # noqa: E402

bench = screen.bench
GRID = SIM / "sizing-screen" / "results" / "20261231-012200-181d15f" / "cases.csv"
PERIOD = bench.PERIOD
T_EN = bench.T_EN
TAIL = 45e-9
LATE = 20e-6          # the last part of a short run; NOT a settled window
FULL_STOP = 225.045e-6

#: id: (corner, temp, VIN, load A, bias signs for vdrv/vneg/vcas/vdd12 or None)
POINTS = {
    "nom": ("tt", 27.0, 3.0, 0.1, None),
    "lo0": ("tt", 27.0, 2.7, 0.0, None),
    "lo250": ("tt", 27.0, 2.7, 0.25, None),
    "hi0": ("tt", 27.0, 3.15, 0.0, None),
    "hi250": ("tt", 27.0, 3.15, 0.25, None),
    "ff125hi250": ("ff", 125.0, 3.15, 0.25, None),
    "sf125hi250": ("sf", 125.0, 3.15, 0.25, None),
    "ss125lo250": ("ss", 125.0, 2.7, 0.25, None),
    "ffm40hi0": ("ff", -40.0, 3.15, 0.0, None),
    # Bias extremes picked from the periodic screen's 64 bias cases.
    "biasdead": ("ss", 125.0, 2.7, 0.25, "pmmm"),   # shortest HS-off dead time
    "biasvgs": ("ff", -40.0, 3.15, 0.0, "pppm"),    # largest |VGS|
    "biasvin": ("ff", -40.0, 3.15, 0.25, "mpmm"),   # largest pin VIN
}
#: variant: (commanded HS-off to LS-on ns, soft-start us, maximum solver step ns)
VARIANTS = {"base": (5.0, 40.0, 1.0), "dt7": (7.0, 40.0, 1.0), "ss120": (5.0, 120.0, 1.0),
            "both": (7.0, 120.0, 1.0), "fine": (5.0, 40.0, 0.5)}


#: run as a second job after the first one lost these points to "timestep too small"
RETRIES = ["hi250-fine", "sf125hi250-fine", "ff125hi250-fine", "biasvin-fine",
           "ff125hi250-ss120", "biasvin-ss120"]


def grid_duty(corner: str, temp: float, vin: float, load: float) -> float:
    with GRID.open() as handle:
        for row in csv.DictReader(handle):
            if (row["id"].startswith("g_") and row["corner"] == corner
                    and float(row["temp_c"]) == temp and float(row["vin_v"]) == vin
                    and float(row["load_a"]) == load):
                return float(row["duty"])
    raise SystemExit(f"no grid duty for {(corner, temp, vin, load)}")


def make_case(name: str) -> dict:
    """``<point>-<variant>``, or ``nom-full`` for the 225 us reference."""
    point, variant = name.split("-")
    corner, temp, vin, load, signs = POINTS[point]
    dt_hl, soft, step = VARIANTS["base" if variant == "full" else variant]
    bias = dict(BIAS_NOMINAL)
    if signs:
        bias = {k: round(v * (1 + (BIAS_TOL if s == "p" else -BIAS_TOL)), 4)
                for (k, v), s in zip(BIAS_NOMINAL.items(), signs)}
    if variant == "full":
        stop = FULL_STOP
    else:
        stop = T_EN + round((soft * 1e-6 + 37e-6) / PERIOD) * PERIOD + TAIL
    return {"id": name, "corner": corner, "temp_c": temp, "vin": vin, "load_a": load,
            "duty": 0.4133 if point == "nom" else grid_duty(corner, temp, vin, load),
            "dt_hl_ns": dt_hl, "dt_lh_ns": SELECTED["dt_lh_ns"], "soft_us": soft,
            "stop_s": stop, "max_step_ns": step, **bias}


def circuit(case: dict) -> str:
    bench.DUTY = case["duty"]
    bench.DT_HS_TO_LS = case["dt_hl_ns"] * 1e-9
    bench.DT_LS_TO_HS = case["dt_lh_ns"] * 1e-9
    bench.T_SOFT = case["soft_us"] * 1e-6
    bench.T_STOP = case["stop_s"]
    bench.V_LOGIC = case["vdd12"]
    text = bench.fragment()
    for name, width in (("XHS", SELECTED["w_hs_um"]), ("XLS", SELECTED["w_ls_um"])):
        text, n = re.subn(rf"(?m)^({name} .*?) w=\S+ (l=\S+) ng=\S+",
                          rf"\1 w={width}u \2 ng={width // 10}", text)
        if n != 1:
            raise SystemExit(f"cannot size {name}")
    load = f"Rload vout 0 {1.2 / case['load_a']:g}" if case["load_a"] else "Rload vout 0 1meg"
    text = screen.once(text, "Rload vout 0 12", load)
    text = screen.once(text, "pwl(0 0 0.1u 0 1.1u 1.2)", f"pwl(0 0 0.1u 0 1.1u {case['vdd12']:g})")
    for rail, limit, key in (("Bdrv vdrvs pgnd", 2.4, "vdrv"), ("Bneg vin vnegs", 2.4, "vneg"),
                             ("Bcas vin vcass", 3.0, "vcas")):
        text = screen.once(text, f"{rail} v = min({limit}, ", f"{rail} v = min({case[key]:g}, ")
    return text


def late_from(case: dict) -> float:
    return 125e-6 if case["id"].endswith("-full") else case["stop_s"] - TAIL - LATE


def planned(case: dict, text: str):
    tb = screen.load_testbench(screen.NOMINAL)
    analyses = [f"tran 1n {case['stop_s'] * 1e6:.4f}u 0 {case.get('max_step_ns', 1.0):g}n"]
    spec = {**json.loads((screen.NOMINAL / "tb.json").read_text())["commutation"],
            "settled_from_s": late_from(case), "command_threshold_v": case["vdd12"] / 2}
    plan = gate_stress.plan(
        text, analyses, tb.options, "wave.raw",
        probes=lambda found: (*commutation.probes(spec, found), "v(pvin)", "v(vout)"))
    if plan.problem:
        raise SystemExit(plan.problem)
    return tb, analyses, spec, plan


def write_decks(outdir: Path, names: list[str]) -> None:
    pdk = find_pdk()
    outdir.mkdir(parents=True, exist_ok=True)
    cases, decks = [make_case(n) for n in names], []
    for case in cases:
        text = circuit(case)
        tb, analyses, _, plan = planned(case, text)
        tb.analyses, tb.measure = analyses, {}
        fragment = (outdir / "fragment.spice").resolve()
        fragment.write_text(text)
        tb.netlist, tb.netlist_bytes, tb.frozen_netlist = fragment, None, None
        point = PvtPoint(CORNERS[case["corner"]], case["temp_c"], case["vin"])
        deck = compose_deck(tb, pdk, point, num_threads=1, extra_control=plan.export_lines,
                            pre_control=plan.save_lines)
        deck = screen.once(deck, f'.include "{fragment}"', text)
        deck = re.sub(rf'"?{re.escape(str(pdk.path.parent))}([^"\s]*)"?', r"$PDK_ROOT\1", deck)
        fragment.unlink()
        (outdir / f"{case['id']}.spice").write_text(deck)
        decks.append({"id": case["id"], "deck": f"{case['id']}.spice",
                      "outputs": ["wave.raw"], "timeout_s": 3400})
    (outdir / "cases.json").write_text(json.dumps(cases, indent=1) + "\n")
    (outdir / "request.json").write_text(json.dumps({
        "backend": "batch", "models": {"pdk": pdk.variant}, "decks": decks,
        "batch": {"job_timeout_s": 3600},
        "options": {"threads_per_worker": 1, "mem_per_worker_mb": 3000, "max_workers": 10},
    }, indent=1) + "\n")
    print(f"{len(decks)} decks in {outdir}")


def where(t: float, case: dict) -> dict:
    """Locate an instant against the soft start and the PWM command."""
    if t < T_EN:
        return {"time_s": t, "phase": "ramp"}
    start = T_EN + math.floor((t - T_EN) / PERIOD) * PERIOD
    bench.DUTY, bench.T_SOFT = case["duty"], case["soft_us"] * 1e-6
    into, off = t - start, bench.duty(start) * PERIOD
    return {"time_s": t,
            "phase": "soft-start" if t < T_EN + case["soft_us"] * 1e-6 else "after-soft-start",
            "into_period_ns": into * 1e9, "hs_command_width_ns": off * 1e9,
            "since": "hs-on" if into < off else "hs-off",
            "since_ns": (into if into < off else into - off) * 1e9}


def measure(case: dict, t, s, com: dict) -> dict:
    def v(node):
        return s[node] if node in s else s[f"v({node})"]

    pins, vout, i_l = v("pvin"), v("vout"), s["i(vmil)"]
    end = case["stop_s"]
    soft_end = T_EN + case["soft_us"] * 1e-6
    windows = {"ramp": (0.0, T_EN), "soft_start": (T_EN, soft_end),
               "after_soft_start": (soft_end, end), "late": (late_from(case), end)}
    out = {"vin_pins": {}}
    for name, (a, b) in windows.items():
        index = [k for k, x in enumerate(t) if a <= x <= b]
        if not index or ("aborted_at_s" in case and name == "late"):
            continue
        hi = max(index, key=pins.__getitem__)
        lo = min(index, key=pins.__getitem__)
        out["vin_pins"][name] = {"max_v": pins[hi], "max_at": where(t[hi], case),
                                 "min_v": pins[lo], "min_at": where(t[lo], case),
                                 "i_l_at_max_a": i_l[hi]}
    late = [k for k, x in enumerate(t) if x >= windows["late"][0]]
    out["vout_peak_v"] = max(vout)
    out["il_peak_a"] = max(i_l)
    out["vout_late_v"] = [min(vout[k] for k in late), max(vout[k] for k in late)]

    edges = com["edges"]
    out["edges"] = {"count": len(edges),
                    "unscored": sum("q_c" not in e for e in edges),
                    "not_settled": sum(not e.get("gates_settled", False) for e in edges),
                    "no_dead_time": sum(e.get("dead_time_s") is None for e in edges)}
    for kind in ("hs_off_ls_on", "ls_off_hs_on"):
        for name, (a, b) in (("soft_start", windows["soft_start"]),
                             ("after_soft_start", windows["after_soft_start"])):
            chosen = [e for e in edges
                      if e["kind"] == kind and "q_c" in e and a <= e["command_off_s"] < b]
            if not chosen:
                continue
            timed = [e for e in chosen if e["dead_time_s"] is not None]
            short = min(timed, key=lambda e: e["dead_time_s"])
            worst = max(chosen, key=lambda e: e["q_c"])
            out["edges"][f"{kind}/{name}"] = {
                "edges": len(chosen), "dead_min_s": short["dead_time_s"],
                "dead_min_at": where(short["command_off_s"], case),
                "dead_min_i_l_a": short["i_l_start_a"],
                "overlap_max_s": max(e["overlap_s"] for e in chosen),
                "q_max_c": worst["q_c"], "q_max_time_s": worst["command_off_s"],
            }
    return out


def score(outdir: Path, rundir: Path, results: Path) -> None:
    results.mkdir(parents=True, exist_ok=True)
    for case in json.loads((outdir / "cases.json").read_text()):
        target = results / f"{case['id']}.json"
        if target.exists():
            continue
        wave = rundir / case["id"] / "wave.raw"
        deck = (outdir / f"{case['id']}.spice").read_bytes()
        out = {"case": case, "deck_sha256": hashlib.sha256(deck).hexdigest()}
        log = rundir / case["id"] / "stderr.bin"
        aborted = re.search(r"Timestep too small; time = ([^,]+),",
                            log.read_text(errors="replace") if log.exists() else "")
        if aborted:
            # A failed start. Score what the solver did produce, marked as partial.
            at = float(aborted.group(1))
            case = out["case"] = {**case, "aborted_at_s": at, "stop_s": at - 2e-8}
            out["failed"] = f"timestep too small at {at * 1e6:.3f} us; partial scores only"
        try:
            text = circuit(case)
            _, _, spec, plan = planned(case, text)
            held = {}

            def analyze(time, series):
                com = commutation.analyze(spec, plan.devices, time, series)
                held.update(measure(case, time, series, com))
                return com

            report = plan.score(wave, case["temp_c"], analyze, "commutation")
            out.update(held, samples=report["samples"])
            out["stress"] = {
                r["device"]: {"status": r["quantities"]["VGS"]["status"],
                              "limit_v": r["limit_v"], "peak_vgs_v": r["peak_v"],
                              "time_s": r["time_s"],
                              **{q: [x["min_v"], x["min_time_s"], x["max_v"], x["max_time_s"]]
                                 for q, x in r["quantities"].items()}}
                for r in report["devices"]}
        except (gate_stress.StressError, commutation.CommutationError, OSError,
                ValueError) as exc:
            out["failed"] = f"{out.get('failed', '')} {type(exc).__name__}: {exc}".strip()
        target.write_text(json.dumps(out, indent=1) + "\n")
        print(case["id"], out.get("failed", "ok"), flush=True)


def table(results: Path) -> None:
    print("| case | state | pins max ramp / soft start / after (V) | pins min soft start / after (V) "
          "| over / under source (mV) | HS-off dead min (ns) @ us, A | LS-off dead min (ns) "
          "| overlap (ps) | worst q (nC) | IL peak (A) | VOUT peak (V) | max VGS (V) "
          "| HS VDS min (V) |")
    print("|---|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|")
    for path in sorted(results.glob("*.json")):
        r = json.loads(path.read_text())
        c = r["case"]
        state = (f"ABORTED {c['aborted_at_s'] * 1e6:.1f} us" if "aborted_at_s" in c
                 else "FAILED" if "failed" in r else "ran")
        if "edges" not in r:
            print(f"| {c['id']} | {state} |" + " - |" * 11)
            continue
        p, e = r["vin_pins"], r["edges"]
        kinds = {k: [v for n, v in e.items() if n.startswith(k + "/")]
                 for k in ("hs_off_ls_on", "ls_off_hs_on")}
        hs = min(kinds["hs_off_ls_on"], key=lambda x: x["dead_min_s"])
        ls = min(x["dead_min_s"] for x in kinds["ls_off_hs_on"])
        both = kinds["hs_off_ls_on"] + kinds["ls_off_hs_on"]

        def pin(window, key):
            return f"{p[window][key]:.3f}" if window in p else "-"

        high = max(x["max_v"] for x in p.values())
        low = min(x["min_v"] for n, x in p.items() if n != "ramp")
        print(f"| {c['id']} | {state} | {pin('ramp', 'max_v')} / {pin('soft_start', 'max_v')} / "
              f"{pin('after_soft_start', 'max_v')} | {pin('soft_start', 'min_v')} / "
              f"{pin('after_soft_start', 'min_v')} | {(high - c['vin']) * 1e3:.0f} / "
              f"{(c['vin'] - low) * 1e3:.0f} | {hs['dead_min_s'] * 1e9:.3f} @ "
              f"{hs['dead_min_at']['time_s'] * 1e6:.1f}, {hs['dead_min_i_l_a']:.2f} | "
              f"{ls * 1e9:.2f} | {max(x['overlap_max_s'] for x in both) * 1e12:.0f} | "
              f"{max(x['q_max_c'] for x in both) * 1e9:.3f} | {r['il_peak_a']:.3f} | "
              f"{r['vout_peak_v']:.3f} | "
              f"{max(d['peak_vgs_v'] for d in r['stress'].values()):.3f} | "
              f"{r['stress']['xhs']['VDS'][0]:.2f} |")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "decks":
        names = ["nom-full"] + [f"{p}-base" for p in POINTS] + [
            f"{p}-{v}" for p in ("nom", "hi250", "sf125hi250", "biasdead")
            for v in ("dt7", "ss120")] + ["sf125hi250-both"]
        # Second batch of the record: the starts that did not converge.
        names += RETRIES
        write_decks(Path(args[0]), args[1:] or names)
    elif command == "score":
        score(*map(Path, args))
    else:
        table(Path(args[0]))
