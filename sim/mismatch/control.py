#!/usr/bin/env python3
"""Exercise both MOS libraries with seeds 1/2 and replay seed 1 in a fresh process."""

import argparse
import hashlib
import json
import math
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from harness import toolchain
from harness.corners import CORNERS, PvtPoint, mos_mismatch
from harness.pdk import find_pdk
from harness.runner import compose_deck, ngspice_version, parse_measurements
from harness.testbench import Testbench

CURRENTS = {kind: f"i(v{kind})" for kind in ("hn", "hp", "ln", "lp")}
TRIALS = (("off1", False, 1), ("off2", False, 2), ("on1", True, 1),
          ("on2", True, 2), ("replay1", True, 1))


def verify(trials):
    """Fail closed on absent, nonfinite, inactive or nonreproducible controls."""
    for corner, base in CORNERS.items():
        for label, enabled, seed in TRIALS:
            sections = mos_mismatch(base).sections if enabled else base.sections
            trial = trials[corner][label]
            if trial["seed"] != seed or trial["sections"] != list(sections):
                raise ValueError(f"{corner}/{label}: wrong seed or model sections")
        for device in CURRENTS:
            off1, off2, on1, on2, replay = (
                trials[corner][name]["current_a"][device] for name, _, _ in TRIALS)
            if not all(math.isfinite(i) and i != 0 for i in (off1, off2, on1, on2, replay)):
                raise ValueError(f"{corner}/{device}: missing or invalid DC current")
            if off1 != off2 or on1 == on2 or on1 != replay:
                raise ValueError(f"{corner}/{device}: seed control failed")


def run(outdir):
    pdk = find_pdk()
    version = ngspice_version()
    drifts = toolchain.check(pdk.version, version, platform.python_version())
    if drifts:
        raise ValueError("\n".join(map(str, drifts)))
    outdir.mkdir(parents=True, exist_ok=False)
    trials = {}
    for name, base in CORNERS.items():
        trials[name] = {}
        for label, enabled, seed in TRIALS:
            corner = mos_mismatch(base) if enabled else base
            tb = Testbench(HERE, "seed-control", HERE / "control.spice",
                           options=(f"seed={seed}",), measure=CURRENTS)
            deck = compose_deck(tb, pdk, PvtPoint(corner, 27.0, 3.0), num_threads=1,
                                pre_control=("set numdgt=17",), extra_control=("quit",))
            deck = deck.replace(f'.include "{tb.netlist}"', tb.netlist.read_text().rstrip())
            path = outdir / f"{name}-{label}.spice"
            path.write_text(deck)
            proc = subprocess.run(["ngspice", "-b", path.name], cwd=outdir, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
            path.with_suffix(".log").write_text(proc.stdout)
            proc.check_returncode()
            trials[name][label] = {"seed": seed, "sections": list(corner.sections),
                                   "deck_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                   "current_a": parse_measurements(proc.stdout)}

    record = {"ngspice": version, "pdk_version": pdk.version,
              "osdi_sha256": {n: hashlib.sha256((pdk.path / n).read_bytes()).hexdigest()
                              for n in pdk.osdi_rel}, "trials": trials}
    (outdir / "control.json").write_text(json.dumps(record, indent=2) + "\n")
    verify(trials)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outdir", type=Path)
    run(parser.parse_args().outdir)
