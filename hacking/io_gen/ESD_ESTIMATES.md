# ics55io: ESD robustness estimates of the ESD device arrays (2026-12-07)

**Estimates, not a qualification.** No TLP, HBM, CDM or latch-up measurement of any ICS55 device or
of these cells exists, and the foundry cannot be asked. Everything below is derived from the
cell netlists, the ICS55 v2 ngspice models and explicitly stated assumptions. The DRM target
is 2 kV HBM; the numbers here say whether the layout and the sizes make that plausible, not
whether the chip will pass.

Harness: `sim/esd_sim.py OUTDIR` (ngspice in the tools container, tt models, 25 C), results of
the library build in `work/out/lib/esd/results.txt`; the former unballasted cells
(`ICS55IO_ESD=0`) in `work/out/noesd/esd/results.txt`.

## Structures

| structure | cells | devices (netlist) | ESD role |
|---|---|---|---|
| rail clamp | IOPadIOVdd (iovdd -> iovss), IOPadVdd (vdd -> iovss) | RC trigger (145 kohm, MOS capacitor ~7.3 pF, tau ~1.1 us) + inverter driving **28 x 38 um = 1064 um** `nmod3p3_lp`, L 0.5, ESDIOE, SAB ballast 1.30 um, ESD1 | main discharge path IOVDD -> IOVSS (active clamp; also a ballasted snapback device) |
| digital pad driver | IOPadOut / TriOut / InOut 4, 16, 30 mA | **6 x 30 = 180 um NMOS** + **10 x 31 = 310 um PMOS** on the pad, all ballasted (ESDIOE, SAB, ESD1 on N); 1 / 3 / 5 N and 1 / 4 / 7 P fingers driven, the rest gate-off through a ~2.2 kohm poly resistor | secondary path: drain junction diodes (forward), snapback of the N array (PS) |
| analog pad | IOPadAnalog | same 180 / 310 um arrays, all fingers gate-off (gates via ~2.2 kohm to the source rail), 726 ohm + secondary diodes to the core side | as above |
| pad diodes | every signal pad | DCPDiode pad -> iovdd (p+ / n-well), DCNDiode iovss -> pad (n+ / p-sub), 1.2 V types, 70 um2 / 116 um perimeter each | primary diodes of IOPadIn; in parallel to the array junctions elsewhere |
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
| IOPadIn (pad diodes only, assumption 2) | 0.92 V | 1.10 V | 0.39 A | 0.76 A |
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
| IOPadOut30mA ND (pad- vs IOVDD) | -4.7 V | **-8.5 V** (iovss at -7.7 V) | -9.8 V | |
| IOPadIn PS / NS / PD / ND | | 10.6 / -2.6 / 2.6 / -10.1 V | | 11.3 V (PS) |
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
- **IOPadIn** (no array): pad diodes + rail clamp only: PS 10.6 V at 2 kV, i.e. about 3 V above
  the output pads because the 1.2 V pad diodes (1.3 ohm each, assumption 2) carry the whole
  current. The input gates sit behind the 726 ohm secondary protection (secondary diodes clamp
  them). Estimated 1 .. 2 kV; it is the weakest pad type now. A gate-off 180 um NMOS array (the
  analog pad's) would bring it to the output pads' level (not done, space: see README).
- **IOPadAnalog**: 8.8 V PS at 2 kV (the arrays are gate-off and only add junctions; the
  difference to the output pads is the gate coupling of the driven fingers, which the analog pad
  does not have). Snapback of its 180 um N array covers PS as for the output pads.

**Conclusion (estimate):** under assumptions 1 .. 6, **~2 kV HBM is plausible** for the output /
bidirectional / analog pads and the rail, **1 .. 2 kV** for IOPadIn; before (unballasted 757 um
clamp, 4.4 / 6.66 um silicided fingers) the review estimated 0.5 .. 1 kV. This rests on snapback
of ballasted devices whose Vt1 / Vh / It2 we do not know and on a 2-ohm-class diode assumption;
**not qualified**. CDM is not analysed.

## Left open

- TLP data (Vt1, Vh, It2) of the ballasted OD NMOS / PMOS with and without ESD1; whether the
  foundry accepts ESD1 on the v2 OD devices (DRM device table lists ESD NMOS = TGOX + NP + ESD1 +
  SAB + ESDIOE for the 3.3 V TG devices).
- VSS <-> IOVSS back-to-back diodes (only iovss -> vss today).
- A clamp array in IOPadIn, more supply pad pairs in a ring (ESD_LATCHUP_REVIEW.md fix 1).
- CDM, power-on control (SYMBI-91).
