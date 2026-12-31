#!/usr/bin/env python3
"""Start-up hold-off screen: both power switches before the first PWM command.

    holdoff.py OUT.json [--seed K] [--without-keeper] [TUPLE...]

Each tuple runs the first 4.045 us of B's selected full-filter case, which
covers the whole interval before PWM is enabled. No TUPLE means all 135.
``--seed K`` loads the MOS mismatch sections with that seed, as milestone C does.
``--without-keeper`` removes ``Rkhq`` to measure the stage as it was before.
These are short probes: none of them is a milestone C sample.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pvt-grid"))

import grid  # noqa: E402
from harness import commutation, gate_stress, toolchain  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402
from harness.runner import ngspice_version  # noqa: E402

KEEPER = "Rkhq hq pgnd 500k\n"
PROBE_STOP = "4.0450u"


def shorten(deck: str) -> str:
    """The deck with its transient cut to the probe window, same maximum step."""
    full = f"tran 1n {grid.STOP * 1e6:.4f}u 0 "
    return grid.screen.once(deck, full, f"tran 1n {PROBE_STOP} 0 ")


def probe(name: str, seed: int | None, workdir: Path, pdk) -> dict:
    case = grid.selected_cases()[name] if seed is None else grid.mismatch_case(name, seed)
    _, _, spec, plan = grid.planned(case, grid.checkpoint.circuit(case))
    deck = workdir / "probe.spice"
    deck.write_text(shorten(grid.write_deck(case, workdir, pdk).read_text()))
    out = {"deck_sha256": hashlib.sha256(deck.read_bytes()).hexdigest()}
    wave = workdir / "wave.raw"
    wave.unlink(missing_ok=True)
    try:
        with (workdir / "probe.log").open("wb") as log:
            subprocess.run(["ngspice", "-b", deck.name], cwd=workdir, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=600)
        time, series = gate_stress.read_wave(
            wave, (*plan.nodes, *plan.current_names, *plan.probes))
        if time[-1] < float(PROBE_STOP[:-1]) * 1e-6 * (1 - 1e-6):
            raise ValueError(f"transient ended at {time[-1]:g} s")
        out["holdoff"] = commutation.analyze(spec, plan.devices, time, series)["holdoff"]
        if set(out["holdoff"]) != {"hs", "ls"}:
            raise ValueError("no samples before the first PWM command")
    except (subprocess.SubprocessError, gate_stress.StressError,
            commutation.CommutationError, OSError, ValueError) as exc:
        out["failed"] = f"{type(exc).__name__}: {exc}"
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("tuples", nargs="*", metavar="TUPLE")
    parser.add_argument("--seed", type=int, metavar="1..200")
    parser.add_argument("--without-keeper", action="store_true")
    args = parser.parse_intermixed_args()
    names = args.tuples or list(grid.GRID)
    if unknown := set(names) - set(grid.GRID):
        parser.error(f"unknown tuples: {sorted(unknown)}")
    if args.without_keeper:
        stage = grid.checkpoint.circuit
        grid.checkpoint.circuit = lambda case: grid.screen.once(stage(case), KEEPER, "")
    pdk = find_pdk()
    result = {"seed": args.seed, "keeper": not args.without_keeper, "probe_stop": PROBE_STOP,
              "pdk_version": pdk.version, "ngspice": ngspice_version(), "tuples": {}}
    if drifts := toolchain.check(pdk.version, result["ngspice"],
                                 ".".join(map(str, sys.version_info[:3]))):
        raise SystemExit("\n".join(map(str, drifts)))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="holdoff-", dir=args.out.parent) as work:
        for name in names:
            result["tuples"][name] = probe(name, args.seed, Path(work).resolve(), pdk)
            args.out.write_text(json.dumps(result, separators=(",", ":")) + "\n")
            print(name, result["tuples"][name].get("failed", "ran"), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
