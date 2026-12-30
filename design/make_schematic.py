#!/usr/bin/env python3
"""Draw ``buck_stage.sch`` from ``buck_stage.spice`` (one symbol per card,
every pin connected by net label), so the two cannot drift apart silently.

    python3 design/make_schematic.py
    PDK_ROOT=... PDK=ihp-sg13g2 klt netlist design/buck_stage.sch -o /tmp/buck.spice \\
        --rcfile $PDK_ROOT/$PDK/libs.tech/xschem/xschemrc
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
PORTS = ("vin", "pgnd", "sw", "vdd12", "vdrv", "vneg", "vcas", "hscmd", "lscmd")

#: Pin offsets of the PDK and xschem symbols, in netlist order.
PINS = {
    "nmos": ((20, -30), (-20, 0), (20, 30), (20, 0)),   # d g s b
    "pmos": ((20, 30), (-20, 0), (20, -30), (20, 0)),
    "two": ((0, -30), (0, 30)),
}


def cards() -> list[list[str]]:
    lines = (HERE / "buck_stage.spice").read_text().splitlines()
    return [c.split() for c in lines if c.strip() and not c.startswith("*")]


def schematic() -> str:
    out = ["v {xschem version=3.4.7 file_version=1.2}", "G {}", "K {}", "V {}", "S {}", "E {}"]
    labels = 0

    def label(x, y, net, symbol="lab_pin"):
        nonlocal labels
        labels += 1
        out.append(f"C {{devices/{symbol}.sym}} {x} {y} 0 0 {{name=l{labels} lab={net}}}")

    for i, card in enumerate(cards()):
        x, y = 300 * (i % 6), 160 * (i // 6)
        name = card[0]
        if name.startswith("X"):
            model = card[5]
            params = "\n".join(card[6:])
            out.append(f"C {{sg13g2_pr/{model}.sym}} {x} {y} 0 0 "
                       f"{{name={name[1:]}\n{params}\nmodel={model}\nspiceprefix=X\n}}")
            nets, pins = card[1:5], PINS["pmos" if "pmos" in model else "nmos"]
        else:
            symbol = {"R": "res", "V": "vsource"}[name[0]]
            extra = " savecurrent=false" if symbol == "vsource" else " m=1"
            out.append(f"C {{devices/{symbol}.sym}} {x} {y} 0 0 "
                       f"{{name={name} value={card[3]}{extra}}}")
            nets, pins = card[1:3], PINS["two"]
        for net, (dx, dy) in zip(nets, pins, strict=True):
            label(x + dx, y + dy, net)
    for i, port in enumerate(PORTS):
        label(-200, 60 * i, port, "iopin")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    (HERE / "buck_stage.sch").write_text(schematic())
