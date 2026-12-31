#!/usr/bin/env python3
"""The selected geometry and timing from zero on the full milestone A bench.

    startup.py decks OUTDIR DUTY          # one deck plus its klt request
    klt sim OUTDIR/request.json --backend batch --wait-for-capacity 600 -o RUNDIR
    startup.py score OUTDIR RUNDIR OUT.json

One TT / 27 C / 3.00 V / 12 ohm transient with the real L/C filter.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import screen
from cases import SELECTED
from harness import commutation, gate_stress
from harness.corners import CORNERS, PvtPoint
from harness.pdk import find_pdk
from harness.runner import compose_deck, parse_measurements

POINT = ("tt", 27.0, 3.0)


def circuit(duty: float) -> str:
    bench = screen.bench
    drive = bench.Stimulus(duty=duty, soft_s=40e-6, stop_s=225.045e-6,
                         hs_to_ls_s=SELECTED["dt_hl_ns"] * 1e-9,
                         ls_to_hs_s=SELECTED["dt_lh_ns"] * 1e-9)
    text = bench.fragment(drive)
    for name, width in (("XHS", SELECTED["w_hs_um"]), ("XLS", SELECTED["w_ls_um"])):
        text, n = re.subn(rf"(?m)^({name} .*?) w=\S+ (l=\S+) ng=\S+",
                          rf"\1 w={width}u \2 ng={width // 10}", text)
        if n != 1:
            raise SystemExit(f"cannot size {name}")
    return text


def planned(text: str):
    # The sizing baseline used milestone A's 125–225 us measurement windows.
    tb = screen.load_testbench(screen.NOMINAL.parent / "corners" /
                               "20261230-232500-0f79aad" / "frozen")
    plan = gate_stress.plan(text, tb.analyses, tb.options, "wave.raw",
                            probes=lambda found: commutation.probes(tb.commutation, found))
    if plan.problem:
        raise SystemExit(plan.problem)
    return tb, plan


def write_decks(outdir: Path, duty: str) -> None:
    pdk = find_pdk()
    outdir.mkdir(parents=True, exist_ok=True)
    text = circuit(float(duty))
    tb, plan = planned(text)
    fragment = (outdir / "fragment.spice").resolve()
    fragment.write_text(text)
    tb.netlist, tb.netlist_bytes, tb.frozen_netlist = fragment, None, None
    deck = compose_deck(tb, pdk, PvtPoint(CORNERS[POINT[0]], *POINT[1:]), num_threads=1,
                        extra_control=plan.export_lines, pre_control=plan.save_lines)
    deck = screen.once(deck, f'.include "{fragment}"', text)
    deck = re.sub(rf'"?{re.escape(str(pdk.path.parent))}([^"\s]*)"?', r"$PDK_ROOT\1", deck)
    fragment.unlink()
    (outdir / "startup.spice").write_text(deck)
    (outdir / "duty").write_text(duty + "\n")
    (outdir / "request.json").write_text(json.dumps({
        "backend": "batch", "models": {"pdk": pdk.variant},
        "batch": {"job_timeout_s": 3600},
        "decks": [{"id": "startup", "deck": "startup.spice", "outputs": ["wave.raw"],
                   "timeout_s": 3400}],
        "options": {"threads_per_worker": 1, "max_workers": 1},
    }, indent=1) + "\n")


def score(outdir: Path, rundir: Path, out: Path) -> None:
    duty = float((outdir / "duty").read_text())
    tb, plan = planned(circuit(duty))
    log = (rundir / "startup" / "stdout.bin").read_text(errors="replace")
    report = plan.score(rundir / "startup" / "wave.raw", POINT[1],
                        lambda t, s: commutation.analyze(tb.commutation, plan.devices, t, s),
                        "commutation")
    commutation.write_csv(report["commutation"], out.with_suffix(".edges.csv"))
    com = report.pop("commutation")
    com.pop("edges")
    out.write_text(json.dumps({
        "duty": duty, "selected": SELECTED,
        "deck_sha256": hashlib.sha256((outdir / "startup.spice").read_bytes()).hexdigest(),
        "measurements": parse_measurements(log), "commutation": com, **report,
    }, indent=1) + "\n")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "decks":
        write_decks(Path(args[0]), args[1])
    else:
        score(*map(Path, args))
