# DR-0001 — Input rail, gate drive and first buck targets

**Status: RATIFIED** for the VIN design input envelope and the stated normal-polarity VGS checks only, on merge of the pull request that carries this record (issue #1). All other rows, and the remainder of device terminal SOA, remain `proposed`.

## Decision for partial ratification

On merge, this PR ratifies **only** the following parts of the [target specification](../target-spec.md).

| README row | Scope taking effect at merge |
|---|---|
| VIN | 2.70–3.15 V delivered at package VIN relative to PGND, inclusive of source tolerance and ripple, as the design input envelope. Use a source-referenced, swing-limited HV driver on each switch. The 2.40 V commanded on-drive is the initial sizing point. |
| Device terminal SOA | Check the normal-polarity VGS magnitude at the published conditions. HV ≤3.30 V at 27 °C for drawn L ≥0.60 µm NMOS and ≥0.50 µm PMOS. LV ≤1.65 V at 125 °C. The terminal table defines polarity and source references. |

**Deferred rows** are VOUT, continuous IOUT, FSW, efficiency, CCM ripple, dead time/shoot-through, both idle-current modes and macro area, including all stretch values. The remainder of SOA is also deferred. In particular, repetitive VGD, VDS, VBS, forward-diode current and extension of VGS ratings across temperature or opposite polarity need reliability evidence. Product qualification across the proposed VIN range remains open. The [acceptance matrix](../target-spec.md#acceptance-matrix) gives the measurement and tracking issue for each row.

The VIN change requires two independent reviews. The EE and market reviewers follow the centrally pinned instructions in separate sessions, and neither may have authored the PR or the design. An EE verdict of `approve` and a market verdict of `competitive` or `adequate-for-catalog` on the same PR head clear the ratification hold. The ordinary review and CI requirements still apply. The rows above take effect at merge, and the operator may veto within 24 hours after merge. [Repository ratification procedure](../../CLAUDE.md) · [Loom gate](../../.loom/docs/ratification-lane.md#the-gate)

To verify PR #6, run `loom-daemon ratification-lane status 6` from the repository. Check that the reported head matches the commit to be merged, both effective reviews refer to it, and the report says `GATE: PASS`. After a push, reviews on the old head leave the new head at `GATE: HOLD` until both reviewers approve it again.

## Why this rail

The integration case assumes a regulated 3.0 V rail and an on-chip 1.2 V point of load. The 2.70 V floor retains the original low line. Even at the highest candidate output of 1.80 V the ideal duty there is 2/3, leaving time in the period for commutation. The converter still has to demonstrate regulation with finite switch resistance and dead time. At high line, a 3.15 V ceiling accommodates a 3.0 V ±5% DC source if total pin error stays within the specified range. It excludes applications that require a nominal 3.3 V input.

The IHP process has 1.2 V and 3.3 V oxide options. At room temperature, full swing from a 3.3 V +10% rail would exceed the published HV VGS magnitude by 0.33 V. A PMOS referenced to VIN and an NMOS referenced to PGND allow independent control of on-drive without a boosted high-side gate. Reducing drive increases the required switch width for a given RON and changes the gate-charge and area budgets. Even a perfect gate clamp leaves an off switch exposed to the drain swing. The off-state, dead-time and package checks therefore remain gates on any operating claim. [IHP SG13G2 v0.3.0 process spec, rev. 1.2, §§1, 2.4–2.5](https://github.com/IHP-GmbH/IHP-Open-PDK/blob/v0.3.0/ihp-sg13g2/libs.doc/doc/SG13G2_os_process_spec.pdf)

For market review, the external TI TPS62262 offers a 1.2 V option in a family specified for 2–6 V input, up to 600 mA and 2.25 MHz. The proposed macro serves a narrower rail and load range. Its integration case depends on sharing the die and supplying the core locally with an external L/C. A package footprint, a typical quiescent current or a peak efficiency at a different load cannot substantiate this macro's die area, no-load PFM current or efficiency at 100 mA. [TI TPS6226x datasheet, §§1, 3, 5](https://www.ti.com/lit/ds/symlink/tps62260.pdf)

## Terminal-voltage fixture

The [ngspice deck](../../sim/vin-envelope/terminal-stimulus.cir) imposes gate, rail and SW waveforms to test the sign convention and tolerance arithmetic. Run from the repository root.

```sh
ngspice -b sim/vin-envelope/terminal-stimulus.cir
```

Recorded 2026-12-30 with ngspice 47 at 27 °C, 0–20 ns, 50 ps output step (deck SHA-256 `66b4a6d74443570d70f7f9fd6a136d33c7d2bd7caedb9d0a70d714cb11fac35c`). The deck uses ideal sources, a 3.15 V input, a 2.40 V source-referenced on-drive and an imposed 0.20 V excursion at each end of the SW swing. Both gates are off during the excursions. The full-swing comparison uses a separate 3.63 V source.

| Measured extremum | Result |
|---|---:|
| HS VGS minimum / LS VGS maximum | −2.40 / +2.40 V |
| HS VGD maximum / LS VGD minimum | +3.35 / −3.35 V |
| HS VDS minimum / LS VDS maximum | −3.35 / +3.35 V |
| SW minimum / maximum (LS VDS) | −0.20 / +3.35 V |
| Unclamped gate swing at 3.3 V +10% | 3.63 V |

This fixture demonstrates how clamped gate drive can coexist with larger gate-to-drain and drain-to-source excursions. As a control, setting `excursion=0` in a copy of the deck gave VGD and VDS extrema of magnitude 3.15 V with the same 2.40 V gate drive. Ring amplitude and timing are inputs. Only the device and package benches can establish actual ringing, diode currents, regulator performance or lifetime.

## Evidence needed for the next decision

- The PVT grid alone does not sample local mismatch. The proposed [mismatch cases](../target-spec.md#local-mismatch-cases) assign VOUT accuracy to [#5](https://github.com/2AMLogic/sg13g2-buck/issues/5) and dead time to [#3](https://github.com/2AMLogic/sg13g2-buck/issues/3), then #5, with seeds, sample count and pass rules. Both rows stay deferred.
- The [model smoke test](https://github.com/2AMLogic/sg13g2-buck/issues/2) exercises the device models. The [device-limits record](../device-limits.md) from [#4](https://github.com/2AMLogic/sg13g2-buck/issues/4) documents the terminal-stress monitors and the remaining polarity-, temperature-, geometry- and pulse-specific rating gaps. Keep each unsupported condition open until a source covers it.
- [Power-stage sizing](https://github.com/2AMLogic/sg13g2-buck/issues/3) supplies per-switch RON, gate charge, cross-conduction, current waveforms and preliminary metal widths. The [integrated qualification](https://github.com/2AMLogic/sg13g2-buck/issues/5) supplies regulation, PFM and shutdown current, package-inclusive efficiency and measured extracted area. Revisit the deferred targets in a new decision record with those results.
