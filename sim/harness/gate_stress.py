"""Gate-to-source stress check on every SG13G2 MOS device, at every sample.

BLOCK-SPECIFIC LAYER on the generic core. The waveform export follows the
approach of 2AMLogic/sg13g2-charge-pump's ``waveform.py``; the checker here
is deliberately narrower: |V(G) - V(S)| only. VGD, VDS and body-diode bias,
which every *switching* bench must also check, are NOT covered yet.

A testbench whose circuit instantiates an SG13G2 MOSFET is checked
automatically -- there is no per-testbench device list that could leave one
out. Everything the check cannot see is refused rather than skipped, and a
refused point is a failed point:

- a MOSFET inside a ``.subckt`` (terminal nodes are not resolved through
  hierarchy), or instantiated other than as
  ``X<name> d g s b sg13_{hv,lv}_{n,p}mos``;
- ``analyses`` other than exactly one ``tran`` from t = 0 (``meas`` / ``let``
  may accompany it);
- the ``interp`` option, which would replace the solver's timesteps;
- waveforms that are missing, malformed, nonfinite or end before the planned
  stop time.

Samples are the solver's own accepted timesteps; an excursion narrower than
the step between two of them is not seen, so bound it with the ``tran``
statement's ``tmax``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .testbench import _logical_lines, directive_kind

#: Maximum |VGS| in volts per device model (README, "Device terminal SOA").
#: Equality is within rating.
LIMITS_V: dict[str, float] = {
    "sg13_hv_nmos": 3.3,
    "sg13_hv_pmos": 3.3,
    "sg13_lv_nmos": 1.65,
    "sg13_lv_pmos": 1.65,
}

GROUND = ("0", "gnd")

_MOS_TOKEN = re.compile(r"sg13(?:g2)?_\w*mos\w*")
_NODE = re.compile(r"\w+")
_NUMBER = re.compile(r"([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)(meg|[tgkmunpfa])?")
_SCALE = {None: 1.0, "t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3,
          "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15, "a": 1e-18}
#: Commands that may accompany the ``tran``: neither can run another transient.
_PASSIVE = ("meas", "measure", "let")


class StressError(ValueError):
    """The stress check cannot be carried out."""


@dataclass(frozen=True)
class Device:
    name: str
    model: str
    gate: str
    source: str

    @property
    def limit_v(self) -> float:
        return LIMITS_V[self.model]


def devices(circuit: str) -> list[Device]:
    """Every SG13G2 MOSFET the circuit text instantiates."""
    found: list[Device] = []
    depth = 0
    for _, card in _logical_lines(circuit):
        tokens = card.lower().split()
        if not tokens:
            continue
        kind = directive_kind(tokens[0])
        if kind == ".subckt":
            depth += 1
        elif kind == ".ends":
            depth -= 1
        if not any(_MOS_TOKEN.fullmatch(t) for t in tokens):
            continue
        if (depth or not tokens[0].startswith("x") or len(tokens) < 6
                or tokens[5] not in LIMITS_V):
            raise StressError(
                f"cannot check MOS card {card!r}: only a top-level "
                f"'X<name> d g s b <model>' with model in {', '.join(LIMITS_V)} is supported")
        gate, source = tokens[2], tokens[3]
        if not (_NODE.fullmatch(gate) and _NODE.fullmatch(source)):
            raise StressError(f"cannot save the gate/source nodes of {card!r}")
        found.append(Device(tokens[0], tokens[5], gate, source))
    return found


def _time(text: str) -> float:
    match = _NUMBER.fullmatch(text.lower())
    if not match:
        raise StressError(f"cannot read {text!r} as a time")
    return float(match[1]) * _SCALE[match[2]]


def stop_time(analyses: Sequence[str], options: Sequence[str] = (), circuit: str = "") -> float:
    """The planned stop time of the one transient the deck runs."""
    cards = [c for _, c in _logical_lines(circuit) if c.lower().startswith(".opt")]
    if any(re.search(r"\binterp\b", text, re.IGNORECASE) for text in [*analyses, *options, *cards]):
        raise StressError("the 'interp' option would replace the solver's timesteps")
    trans = []
    for command in (c.strip() for a in analyses for c in re.split(r"[;\n]", a)):
        word = command.split()[0].lower() if command else ""
        if word == "tran":
            trans.append(command)
        elif word and word not in _PASSIVE:
            raise StressError(f"analysis {command!r}: only one 'tran' (plus meas/let) can be checked")
    if len(trans) != 1:
        raise StressError(f"exactly one 'tran' analysis is required to check stress, got {len(trans)}")
    args = [w for w in trans[0].split()[1:] if w.lower() != "uic"]
    if len(args) < 2 or (len(args) > 2 and _time(args[2]) != 0):
        raise StressError(f"{trans[0]!r}: need 'tran tstep tstop [0 [tmax]]'")
    return _time(args[1])


def check(found: Sequence[Device], time: Sequence[float],
          voltages: Mapping[str, Sequence[float]]) -> list[dict]:
    """Peak |V(G) - V(S)| of each device over every sample. ``voltages`` holds
    one series per non-ground node, aligned with ``time``."""
    if not time:
        raise StressError("no samples")
    results = []
    for device in found:
        series = []
        for node in (device.gate, device.source):
            values = [0.0] * len(time) if node in GROUND else voltages.get(node)
            if values is None or len(values) != len(time):
                raise StressError(f"{device.name}: no complete waveform for node {node!r}")
            series.append(values)
        magnitudes = [abs(g - s) for g, s in zip(*series)]
        if not all(math.isfinite(m) for m in magnitudes):
            raise StressError(f"{device.name}: nonfinite gate or source voltage")
        index = max(range(len(magnitudes)), key=magnitudes.__getitem__)
        results.append({
            "device": device.name, "model": device.model, "limit_v": device.limit_v,
            "peak_v": magnitudes[index], "time_s": time[index],
            "violation": magnitudes[index] > device.limit_v,
        })
    return results


def read_wave(path: Path, nodes: Sequence[str]) -> tuple[list[float], dict[str, list[float]]]:
    """Parse ``wrdata <file> time v(n1) ...``: a (scale, value) column pair
    per vector, every scale equal to the time value."""
    try:
        rows = [[float(t) for t in line.split()]
                for line in path.read_text().splitlines() if line.strip()]
    except (OSError, ValueError) as exc:
        raise StressError(f"cannot read waveform {path.name}: {exc}") from exc
    width = 2 * (len(nodes) + 1)
    if not rows or any(len(r) != width or len({r[1], *r[0::2]}) != 1 for r in rows):
        raise StressError(f"waveform {path.name} is empty or malformed")
    return ([r[1] for r in rows],
            {node: [r[2 * i + 3] for r in rows] for i, node in enumerate(nodes)})


@dataclass(frozen=True)
class Plan:
    """What one deck must save, decided before it is composed."""

    devices: tuple[Device, ...] = ()
    nodes: tuple[str, ...] = ()
    export_lines: tuple[str, ...] = ()
    stop_time_s: float = 0.0
    problem: str = ""

    @property
    def applicable(self) -> bool:
        return bool(self.devices or self.problem)

    def score(self, wave: Path) -> dict:
        if self.problem:
            raise StressError(self.problem)
        time, voltages = read_wave(wave, self.nodes)
        if time[-1] < self.stop_time_s * (1 - 1e-6):
            raise StressError(f"waveform ends at {time[-1]:g} s, before the "
                              f"planned {self.stop_time_s:g} s")
        return {"samples": len(time), "devices": check(self.devices, time, voltages)}


def plan(circuit: str, analyses: Sequence[str], options: Sequence[str], wave_name: str) -> Plan:
    """Plan the check; ``wave_name`` is a bare file name (``wrdata`` cannot
    quote a path) that ngspice writes into its working directory."""
    try:
        found = tuple(devices(circuit))
        if not found:
            return Plan()
        stop = stop_time(analyses, options, circuit)
    except StressError as exc:
        return Plan(problem=str(exc))
    nodes = tuple(sorted({n for d in found for n in (d.gate, d.source)} - set(GROUND)))
    vectors = " ".join(["time", *(f"v({n})" for n in nodes)])
    return Plan(found, nodes, ("setplot tran1", f"wrdata {wave_name} {vectors}"), stop)
