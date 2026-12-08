# ics55io: ESD robustness estimates of the ESD device arrays (2026-12-07; IOPadIn arrays: patch 0017; RC trigger capacitor 2026-12-08)

**Estimates, not a qualification.** No TLP, HBM, CDM or latch-up measurement of any ICS55 device or
of these cells exists, and the foundry cannot be asked. Everything below is derived from the
cell netlists, the ICS55 v2 ngspice models and explicitly stated assumptions. The DRM target
is 2 kV HBM; the numbers here say whether the layout and the sizes make that plausible, not
whether the chip will pass.

Harness: `sim/esd_sim.py OUTDIR` (ngspice in the tools container, tt models, 25 C), results of
the library build in `work/out/lib/esd/results.txt`; the former unballasted cells
(`ICS55IO_ESD=0`) in `work/out/noesd/esd/results.txt`; with the IOPadIn arrays (patch 0017, also
power-on control) in `work/out/padin/esd/results.txt`.

## Structures

| structure | cells | devices (netlist) | ESD role |
|---|---|---|---|
| rail clamp | IOPadIOVdd (iovdd -> iovss), IOPadVdd (vdd -> iovss) | RC trigger (276 kohm, MOS capacitor ~3.35 pF + ~1.4 pF inverter input, tau ~1.3 us; before 2026-12-08 145 kohm / ~7.3 pF, see "Step 9" below) + inverter driving **28 x 38 um = 1064 um** `nmod3p3_lp`, L 0.5, ESDIOE, SAB ballast 1.30 um, ESD1 | main discharge path IOVDD -> IOVSS (active clamp; also a ballasted snapback device) |
| digital pad driver | IOPadOut / TriOut / InOut 4, 16, 30 mA | **6 x 30 = 180 um NMOS** + **10 x 31 = 310 um PMOS** on the pad, all ballasted (ESDIOE, SAB, ESD1 on N); 1 / 3 / 5 N and 1 / 4 / 7 P fingers driven, the rest gate-off through a ~2.2 kohm poly resistor | secondary path: drain junction diodes (forward), snapback of the N array (PS) |
| input pad (patch 0017) | IOPadIn | same 180 / 310 um arrays, all fingers gate-off, 726 ohm + secondary diodes before the input stage | as the analog pad |
| analog pad | IOPadAnalog | same 180 / 310 um arrays, all fingers gate-off (gates via ~2.2 kohm to the source rail), 726 ohm + secondary diodes to the core side | as above |
| pad diodes | every signal pad | DCPDiode pad -> iovdd (p+ / n-well), DCNDiode iovss -> pad (n+ / p-sub), 1.2 V types, 70 um2 / 116 um perimeter each | in parallel to the array junctions (IOPadIn before patch 0017: the only primary diodes) |
| VSS / IOVSS | IOPadVss | n+ diode iovss -> vss, p+ diode vss -> iovdd | unchanged (one direction only, see "left open") |

## Assumptions (all of them)

1. **HBM source**: 100 pF charged to V, 1.5 kohm, 7.5 uH series (rise ~10 ns): 2 kV = 1.33 A
   peak ideally, 1.22 A in the simulation with the device voltage drop.
2. **Diodes**: the PDK diode models are HSPICE `LEVEL=3`; ngspice reads their `rs` as an area
   scaled value (~43 kohm per 35 um2 finger: the diode never conducts more than ~50 uA at
   1.5 V). The harness therefore uses the model's sidewall saturation current (`jsw * pj`, the
   models have no area term), its emission coefficient and breakdown, and a series resistance of
   **150 ohm um / perimeter** (ASSUMPTION, typical STI bounded diodes are 100 .. 300 ohm um):
   1.3 ohm per pad diode. The MOS drain junctions use the BSIM junction model as is.
3. **No snapback**: the BSIM models have no avalanche / snapback and no self heating. A MOS
   conducts in the simulation only as a transistor (gate driven) or through its forward biased
   drain junction. For the snapback paths an assumed trigger voltage **Vt1 = 7 .. 8 V** and
   holding voltage **Vh ~5 V** of a 3.3 V (2.5 V OD) NMOS are used (generic 55 nm values; vendor
   data do not exist for us). The ESD implant ESD1 is meant to lower Vt1; we do not know by how
   much.
4. **It2 (second breakdown current per um)**: ballasted (SAB, 1.3 um) NMOS **3 .. 7 mA/um**,
   unballasted silicided NMOS 1 .. 2 mA/um (literature range for 3.3 V devices in 65 .. 40 nm).
   Cross check with the vendor sizing: the vendor v1 IO puts 1000 um of ballasted NMOS in every
   supply cell for a 2 kV (1.33 A) target, i.e. it budgets >= 1.33 mA/um with margin.
5. **Bus**: 0.37 ohm per rail between the pad and the clamp cell (ESD_LATCHUP_REVIEW.md S9,
   demo_chip worst pad before the second supply pair; with one IOVDD / IOVSS pair per side as in
   today's demo_chip the distance is shorter). Only one clamp cell is simulated; every further
   IOVDD / VDD cell in the ring adds a clamp in parallel.
6. **Unpowered chip**: vdd / vss / iovdd nodes not tied to the zap reference are floating
   (1 Gohm), core inputs of the pad (c2p, c2p_en) tied to vss through 1 kohm.

## Results (ngspice, tt, 25 C)

Pad diodes and array junctions, forward DC (pad -> iovdd / iovss -> pad):

| cell | V at 10 mA | V at 100 mA | I at 1.5 V | I at 2.0 V |
|---|---|---|---|---|
| IOPadIn before patch 0017 (pad diodes only, assumption 2) | 0.92 V | 1.10 V | 0.39 A | 0.76 A |
| IOPadIn with the arrays (patch 0017) | 0.65 V | 0.72 V | 29 A up / 17 A down | 49 / 29 A |
| IOPadOut30mA / IOPadAnalog (diodes + 180 / 310 um array junctions, BSIM) | 0.65 V | 0.72 V | 29 A up / 17 A down | 49 / 29 A |

The big array junctions dominate on the output / analog pads (the BSIM junction current has no
series resistance of the drain ballast, so these numbers are optimistic; the diodes' own
resistance assumption only matters for IOPadIn).

HBM, peak voltages (rail clamp in one IOPadIOVdd, RBUS 0.37 ohm per rail):

| zap | 1 kV | 2 kV | 4 kV | 2 kV, former cells (`ICS55IO_ESD=0`) |
|---|---|---|---|---|
| rail IOVDD+ vs IOVSS: V(iovdd), clamp gate | 3.6 V, 3.55 V | **7.1 V**, 6.8 V | 10.7 V, 9.5 V | 9.1 V, 8.4 V (757 um) |
| IOPadOut30mA PS (pad+ vs IOVSS) | 4.5 V | **7.5 V** | 10.8 V | 10.0 V |
| IOPadOut30mA NS (pad- vs IOVSS) | -0.78 V | -0.81 V | -0.86 V | |
| IOPadOut30mA PD (pad+ vs IOVDD) | 0.77 V | 0.78 V | 0.82 V | |
| IOPadOut30mA ND (pad- vs IOVDD) | -4.7 V | **-8.5 V** (iovss at -7.7 V; -8.8 V with the power-on control, `work/out/padin`) | -9.8 V | |
| IOPadIn PS / NS / PD / ND, pad diodes only (before patch 0017) | | 10.6 / -2.6 / 2.6 / -10.1 V | | 11.3 V (PS) |
| IOPadIn PS / NS / PD / ND, with the arrays (patch 0017) | | **8.8** / -0.81 / 0.78 / **-8.8** V | | |
| IOPadAnalog PS / NS / PD / ND | | 8.8 / -0.81 / 0.78 / -8.8 V | | 10.7 V (PS) |

The clamp gate is driven to the bus voltage by the RC inverter within the first ns
(`gate_at20n` = the peak value) and stays there for the whole pulse (tau 1.1 us >> 150 ns).
The rail clamp conducts 1.2 A at 7.1 V as an active transistor (1.15 mA/um at Vgs ~6.8 V).

## Reading

- **Rail clamp (1064 um, active)**: at 1 kV the clamp alone holds IOVDD at 3.6 V, without any
  snapback. At 2 kV it needs 7.1 V as an active MOS, i.e. it reaches the assumed snapback
  trigger range: then the ballasted array snaps back (Vh ~5 V) and the SAB ballast spreads the
  current over the 28 fingers. With It2 3 .. 7 mA/um (assumption 4) the array carries 3.2 ..
  7.4 A in snapback, i.e. 4.8 .. 11 kV HBM equivalent for the clamp itself. Gate oxide: the clamp
  gate sees ~6.8 V for ~100 ns at 2 kV (TGOX 5.7 nm, 2.5 V device); no transient oxide limit is
  available, a 2.5 V oxide is usually rated well above that for HBM durations (not verified).
  The 1064 um replace the former 757 um unballasted clamp (9.1 V at 2 kV: more than any snapback
  trigger, with unballasted silicided fingers that turn on non-uniformly).
- **Digital pads**: PD / NS are forward diode / junction paths (< 0.9 V at 4 kV). PS and ND go
  through the rail clamp plus the bus: 7.5 V / -8.5 V at 2 kV. At these voltages the pad NMOS
  (180 um, ballasted, ESD1) is at or above its assumed Vt1 (PS) and snaps back in parallel with the
  clamp path; 180 um x 3 .. 7 mA/um = 0.54 .. 1.26 A. Together with the clamp path (which at Vh
  ~5 V still carries ~0.8 A: 1 kV run, 0.6 A at 4.5 V) the 1.33 A of 2 kV are covered under the
  assumptions. The gates of the driven fingers hang on the unpowered pre-driver (its supply
  iovdd rises with the zap through the pad diode); the simulation contains the whole pad netlist,
  so whatever conduction that gives is included in the 7.5 V, but the trigger behaviour of
  those fingers in snapback is not known. ND relies on the rail clamp in
  the other direction (iovdd -> clamp -> iovss -> n diode / NMOS junction -> pad).
- **IOPadIn**: before patch 0017 pad diodes + rail clamp only: PS 10.6 V at 2 kV, about 3 V above
  the output pads, because the 1.2 V pad diodes (1.3 ohm each, assumption 2) carried the whole
  current; estimated 1 .. 2 kV, the weakest pad type. Patch 0017 adds the analog pad's gate-off
  arrays (180 um N + 310 um P, ballasted, ESD1 on N; same footprint, the cell stays 80 x 180 um):
  the cell now behaves exactly like IOPadAnalog in all four zaps (PS 8.8 V, NS -0.81 V, PD 0.78 V,
  ND -8.8 V at 2 kV; the forward paths now go through the array junctions, < 0.9 V). PS / ND
  reach the assumed Vt1 of the 180 um N array, which then snaps back in parallel to the clamp
  path as on the analog / output pads. The input gates sit behind the 726 ohm secondary
  protection (secondary diodes to iovdd / secondiovss clamp them), unchanged. Estimate: **~2 kV,
  like the analog pad**, under the same assumptions. The pads with output drivers come out
  ~1.3 V lower on PS (7.5 V) because the driven fingers couple to the pre-driver; the gate-off
  arrays do not have that.
- **IOPadAnalog**: 8.8 V PS at 2 kV (the arrays are gate-off and only add junctions; the
  difference to the output pads is the gate coupling of the driven fingers, which the analog pad
  does not have). Snapback of its 180 um N array covers PS as for the output pads.

**Conclusion (estimate):** under assumptions 1 .. 6, **~2 kV HBM is plausible** for the output /
bidirectional / analog / input pads and the rail (IOPadIn since patch 0017; before it 1 .. 2 kV); before (unballasted 757 um
clamp, 4.4 / 6.66 um silicided fingers) the review estimated 0.5 .. 1 kV. This rests on snapback
of ballasted devices whose Vt1 / Vh / It2 we do not know and on a 2-ohm-class diode assumption;
**not qualified**. CDM is not analysed.

## Density change of 2026-12-08 (README "Step 8")

Not an ESD change: the arrays, the rail clamp, the diodes and the netlists are the same (CDL
identical). The substrate / n-well taps under the iovss / iovdd tracks are now strips (~3.7 um, 4.2 um
gaps; contacts per supply pad 106248 -> 62356) and the cells carry dummy poly. The taps are not in
the HBM paths simulated here (the harness uses the netlist, which has no substrate resistance); a
higher substrate resistance under the supply pads only matters for latch-up, which the LU_* rules
check on PadRow / PadRing (0 markers before and after). The over-dense cells of ACT_D_1_max were
IOPadVss / IOPadIOVss, which have no ESD array, so no array was reduced.

## RC trigger change of 2026-12-08 (README "Step 9")

The MOS capacitor of the RC trigger was halved (gate area 1197 -> 554 um2, ~7.3 -> ~3.35 pF) to
bring the AA density of the supply pad windows down (ACT_D_3 on demo_chip); the resistor went from
145 to 276 kohm so that the time constant stays (R x (C + inverter input) 1.26 -> 1.31 us). The
clamp array (1064 um, ballast, ESD1), the inverter widths (NMOS 108 um, PMOS 350 um), the pad
arrays and diodes are unchanged. `sim/esd_sim.py` (now also the clamp gate at 300 ns), before
(`work/out/esd_dens`, = the Step 8 cells) / after (`work/out/rc`):

| zap / test | before | after |
|---|---|---|
| rail IOVDD+ vs IOVSS 2 kV: V(iovdd), clamp gate at 20 ns, at 300 ns | 7.13 V, 6.83 V, 1.69 V | 7.04 V, 6.45 V, 1.67 V |
| rail 4 kV: V(iovdd) | 10.75 V | 10.41 V |
| IOPadOut30mA PS / ND 2 kV | 7.52 / -8.83 V | 7.52 / -8.74 V |
| IOPadIn, IOPadAnalog PS / ND 2 kV | 8.81 / -8.83 V | 8.72 / -8.74 V |
| clamp leakage at 3.3 V (DC) | 0.74 nA | 0.74 nA |
| power-up iovdd 0 -> 3.3 V in 1 us: peak clamp current (false trigger) | 0.45 A | 0.29 A |
| same in 10 us / 100 us | 2.2 uA / 0.22 uA | 1.2 uA / 0.12 uA |

The clamp gate is driven ~0.4 V lower in the first ns (the smaller capacitor lets the PMOS gate
coupling lift the trigger node more), but the clamp still conducts the full HBM current as an
active transistor and the peak voltages are equal or slightly lower. Power-up ramp: test `ramp_*` of
`sim/esd_sim.py` (iovdd ramped, iovss 0, peak iovss current).
**The ~2 kV estimate is unchanged** under assumptions 1 .. 6; still not qualified.

## Left open

- TLP data (Vt1, Vh, It2) of the ballasted OD NMOS / PMOS with and without ESD1; whether the
  foundry accepts ESD1 on the v2 OD devices (DRM device table lists ESD NMOS = TGOX + NP + ESD1 +
  SAB + ESDIOE for the 3.3 V TG devices).
- VSS <-> IOVSS back-to-back diodes (only iovss -> vss today).
- More supply pad pairs in a ring (ESD_LATCHUP_REVIEW.md fix 1). (The IOPadIn array is done, patch 0017.)
- CDM, power-on control (SYMBI-91).
