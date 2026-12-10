# Magic device generators (icsprout55)

`icsprout55/libs.tech/magic/ics55.tcl` (sourced by `ics55.magicrc`) holds parameterised layout
generators in the style of the sky130 / sg13g2 Magic toolkits: `ics55::<device>_{defaults,
convert,dialog,check,draw}` for `magic::gencell`, a "Devices" menu with a parameter dialog in
the GUI, and batch helpers:

```tcl
# GUI or Tcl console (gencell: device cell <dev>_<hash>, editable later)
magic::gencell nm1p2_svt_lp M1 w 1.0 l 0.06 nf 2
# magic -dnull batch runs: magic::gencell cannot place there (its pushstack / popstack
# leaves the box in the device cell), use
ics55::gencell nm1p2_svt_lp M1 w 1.0 l 0.06 nf 2     ;# same cell and properties
ics55::draw re_ppo_sab_2t w 1.0 l 4.0 doports 1      ;# into the edit cell, no subcell
```

Units are um. Every device is DRC clean by construction (Magic, KLayout and Calibre, see
Verification) and brings its own pickup ring (MOS, diodes; optional for poly resistors), so it
can be placed alone; rings of neighbouring devices may be merged by hand.

## Devices and parameters

### MOS

| device | model | lmin | wmin per finger | notes |
|---|---|---|---|---|
| nm1p2_svt_lp, nm1p2_lvt_lp, nm1p2_hvt_lp | 1.2 V core | 0.06 | 0.12 | lvt / hvt: NVT1 / NVT3 |
| pm1p2_svt_lp, pm1p2_lvt_lp, pm1p2_hvt_lp | 1.2 V core | 0.06 | 0.12 | in NW; PVT1 / PVT3 |
| nnat1p2_lp | 1.2 V native | 0.70 | 0.50 | PSUB, PO_EX 0.32 |
| nm2p5_lp, pm2p5_lp | 2.5 V TGOX | 0.28 | 0.21 | TGOX |
| nnat2p5_lp | 2.5 V native | 2.0 | 0.50 | TGOX + PSUB |
| nmod3p3_lp, pmod3p3_lp | 3.3 V overdrive (OD) | 0.50 / 0.40 | 0.21 | TGOX + OD (the ics55io devices) |
| nnatod3p3_lp | 3.3 V native OD | 2.0 | 0.50 | TGOX + OD + PSUB |

Parameters (defaults: minimum device):

| parameter | meaning | model / CDL |
|---|---|---|
| `w` | total width (all fingers, one multiplier) | `w` (ngspice and CDL: total width, the model divides by `nf`) |
| `l` | gate length | `l` |
| `nf` | fingers (vertical gates, shared S / D) | `nf` |
| `m` | multiplier: m copies of the fingered device side by side in one ring | `mr` (ngspice) / `m` (CDL) |
| `gc` | gate contact bar `top` / `bottom` | layout only |
| `sdconn` | 1: sources joined by an M1 bar on the other side, drains by vias to an M2 bar | layout only |
| `guard` | 1: pickup ring around the device (bulk B); 0: none (NW / TGOX / implants only) | layout only |
| `doports` | 1: ports D G S B (B on the ring) | layout only |

The finger width `w / nf` is snapped to the 5 nm grid (the check routine recomputes `w`).
Extraction gives one device per finger (`X0 D G S B nm1p2_svt_lp w=0.5u l=60n`); netgen merges
parallel fingers (w added), KLayout / Calibre LVS do the same.

### Junction diodes

| device | type | notes |
|---|---|---|
| dio_1p2_np_pw_lp, dio_1p2_np_pw_lvt_lp, dio_1p2_np_pw_hvt_lp | N+ / P-well | P+ ring = PLUS |
| dio_1p2_pp_nw_lp, dio_1p2_pp_nw_lvt_lp, dio_1p2_pp_nw_hvt_lp | P+ / N-well | N+ ring in the NW = MINUS |
| dio_2p5_np_pw_lp, dio_2p5_pp_nw_lp | same in TGOX | |

Parameters `w`, `l` (the diode AA, minimum 0.12 x 0.32 like the vendor default), `guard`
(the ring of the opposite terminal), `doports`.
Model / CDL: `area = w * l`, `pj = 2 (w + l)` (`D ... AREA= PJ=`).

### Resistors

| device | body | wmin | lmin |
|---|---|---|---|
| re_npo_2t, re_ppo_2t | silicided N+ / P+ poly (POLYres) | 0.40 | 0.40 |
| re_npo_sab_2t, re_ppo_sab_2t | unsilicided N+ / P+ poly (SAB + POLYres) | 0.40 | 0.42 (SAB area >= 0.8) |
| re_hrpo_2t | high-R poly (HRP, HRPBLK, P+ heads 0.30 into the SAB) | 2.0 | 1.4 |
| re_m1_2t .. re_m5_2t, re_tm2_2t | metal with METnres marker | M1 0.09, M2-M5 0.10, T4M2 0.40 | = wmin |

Parameters `w`, `l` (the resistor region: between the contact rows for the silicided poly
resistors, the SAB length for the unsilicided / high-R ones, the marker length for metal),
`guard` (poly only: P+ substrate ring, port SUB), `doports`. Model / CDL: `w`, `l`, multiplier
`mr`; series / parallel segments (vendor `segments`, `connection`) are not generated: place
several and wire them, netgen / Calibre merge them.

### Second set (2026-12-05): well diodes, BJTs, varactors (layout only)

| device | type | notes |
|---|---|---|
| dio_1p2_np_psub_nt_lp, dio_2p5_np_psub_nt_lp | native N+ / P-sub | the N+ / P-well diode with the PSUB marker |
| dio_1p2_nw_psub_lp | N-well / P-sub | `w` x `l` = the N-well (>= 1.0), P+ ring = PLUS |
| dio_1p2_dnw_psub_lp | deep N-well / P-sub | `w` x `l` = the DNW (>= 3.0), ring tap = MINUS |
| dio_1p2_pw_dnw_lp | isolated P-well / DNW | `w` x `l` = the P-well (>= 1.5), its P+ tap = PLUS |
| dio_1p2_np_pw_dnw_lp | N+ / P-well in a DNW | `w` x `l` = the diode AA |
| vnpn{1p2,2p5}_{2,5,10}x_lp | vertical NPN (emitter N+ 2 / 5 / 10 um square, base P+ ring, collector N-well ring + DNW) | pins C B E |
| vpnp{1p2,2p5}_{2,5,10}x_lp | vertical PNP (emitter P+, base N+ ring in the NW, collector P+ ring of the substrate) | pins C B E |
| var1p2_npd_nw_lp, var2p5_npd_nw_lp | N-poly gate varactor in an N-well | `wr`, `lr` (>= 0.15 / 0.5), `nf`, `guard`; pins PLUS (gate) MINUS (S/D) |

The Magic tech has no extraction for BJTs, varactors and deep N-well devices (only the layout is generated;
`devices_test.py` compares no netlist for them, `LAYOUT_ONLY`): they are checked by the Magic DRC, the full
KLayout DRC, the XOR against the PCells and the KLayout / Calibre LVS of the PCell library. Not generated in Magic
(KLayout PCells only, `extra2.py`): the 3-terminal resistors (RESCKTLVS 314 / RES3TPOLY 329), `re_nwaa_*`, `re_alpa_*`
and `mom_3t` (MOMLVS1 323): markers above GDS layer 255 cannot be written by Magic. Pin order and values:
BJT `Q0 C B E <model> AREA=<e*e>p` (CDL; all ngspice models are subcircuits `c b e`, ngspice `X<name> c b e <model>`), varactor `X PLUS MINUS <model> wr= lr= nf= mr=1`, `mom_3t` `X PLUS MINUS B mom_3t lf= nf= bm= tm=
shielding= mr=1`, 3-terminal resistors `X PLUS MINUS SUB <model> w= l= mr=1` (subcircuit pins n2 n1 sub).

### RF devices (2026-12-10): RF MOS layout, spiral inductor

Adapted from Yan Lu's Apache-2.0 KLayout PCells (`ics55_rf_mos.py`, `ics55_ind.py` of his icsprout55-pdk
fork): his geometry was the starting point, rewritten in the style of these generators (ics55.tcl and the
KLayout port `ics55_pycell_lib/rf.py`, XOR identical); the notice and the list of changes are in both files.
Not used from that repository: `ics55_mos_analog.py` and `libs.tech/spice/rf/*` (provenance).

| device | layout | netlist / LVS |
|---|---|---|
| nm1p2_{svt,lvt,hvt}_rf, pm1p2_{svt,lvt,hvt}_rf | nf gates on one AA at pitch l + 0.30 (outer S/D 0.24), 0.2 M1 strap per contact column, sources to a via1 row below the AA, drains to one above, an M2 rail on each row (S below, D above, no M2 over the gate bus), gate heads and M1 bus 0.5 above the AA (`gc both`: below too), pickup ring | the core MOS `nm1p2_svt_lp` ... (`M D G S B nm1p2_svt_lp W= L= nf=`): Magic, netgen, KLayout and Calibre LVS extract it as that device |
| ind_tm2 | square spiral on T4M2 (m6), RDL (m7) overpass from a 12 x 6 tap pad (2 RVs) inside the last turn to a T4M2 + RDL pad outside; terminal A a plain T4M2 pad; optional P+ AA ground shield (stripes in four quadrants perpendicular to the legs above, on a contacted P+ ring = B, PSUB over it); INDALL + DMYBLK 8 um past the drawing (KLayout PCell only: layers above 255) | none: layout only |

Parameters: RF MOS `w` (total), `l`, `nf`, `gc` top / both, `sdswap` (drain on the leftmost diffusion),
`guard`, `doports` (D G S B; S / D on the M2 rails); defaults the minimum device (w 0.12, l 0.06, nf 1).
Inductor `nt` (turns, quarter steps 2 .. 8), `dout` (outer size; at least 2 (nt (w + s) + w + 25), 0 =
that minimum), `w` (0.4 .. 20) and `s` (>= 0.5, w + s a multiple of 0.02 so every leg stays on the
grid), `pgs`, `pgsw` / `pgss` (shield stripes >= 0.3), `doports` (PLUS on pad A, MINUS on pad B, B on
the shield ring); defaults 2 turns, w 4, s 2, the smallest `dout` (82 um), shield on.
`ics55_pycell_lib.rf.ind_estimate_nh(p)`: modified Wheeler estimate of a square spiral, not an EM result.

What the vendor decks support (checked in `icsprout55-pdk/pv`):
- Layers verified against the decks / layer map: T4M2 103/1, RV 120/1, RDL 123/1 (`CONNECT T4M2 RDL BY
  RV`), PSUB 261/12, INDDMY 301/12, INDALL 302/12, INDVIA 303/12, NOSHRINK 356/12, DMYBLK 359/12.
- LVS: no inductor device. INDALL / INDVIA / INDDMY are declared and never used; the spiral is a wire, so
  PLUS and MINUS are one net in any extraction. A schematic with an inductor between two nets cannot match;
  the cell gets no LVS reference (`n/a`), and a design has to handle it (e.g. black-box the cell) itself.
  RF MOS: RFSDLVS / RF5TERLVS / RF6TERLVS are declared and unused, RFALL only gates the MOM recognition,
  so there is no RF MOS device either.
- DRC: INDALL waives or relaxes many rules (T4M2 / RDL 89 - 90 degree width / space, metal and T4M2 density,
  PSUB_R_2 / R_3 ...); DMYBLK keeps dummy fill 2 um away; INDDMY only waives the 45 degree check of the
  front-end layers (the shield is Manhattan, not drawn); INDVIA and NOSHRINK are read by no DRC rule
  (NOSHRINK only by the LVS BJT emitters). Whether the foundry keeps inductors out of the 0.9 optical
  shrink (NOSHRINK) is a foundry question; not drawn.
- The source geometry gave 1 T4M2_S_1 (inductor, 45 degree corners) and 4 NP_EN_3 + 4 PO_R_2 (RF MOS:
  gate poly and its contact pads outside the implant) in our KLayout deck; both are fixed here (Manhattan
  spiral; implant over all poly + 0.15). No rule had to be waived.

Verification 2026-12-10 (18 cases in `devices_test.py`: the six RF MOS at minimum size, nf 3 / 4 / 8, gc
both, sdswap, l 0.065 / 0.1 / 1.0, 40 um wide; the inductor at 2, 2.25, 2.5, 2.75 (no shield), 3 turns,
w 0.4 .. 10, shield stripes 0.3 .. 2): XOR KLayout PCell vs Magic identical (INDALL / DMYBLK skipped);
netgen and KLayout LVS match on all RF MOS (inductor n/a); Magic DRC 0, KLayout DRC 0 (on the PCells and on
the Magic GDS without INDALL), Calibre DRC 0 (density ignored), Calibre LVS CORRECT on all RF MOS;
`--negative` on the RF MOS: KLayout and Calibre agree on all 24 variants (W / L +5 % and W +0.2 % fail,
+0.05 % match). On the source geometry both KLayout and Calibre report 1 T4M2_S_1, 4 NP_EN_3, 4 PO_R_2.

### Taps and guard rings

`ptap`, `ntap` (one pickup patch `w` x `l`, ntap with its NW), `pguard`, `nguard` (pickup ring
around an inner opening `w` x `l`), `mv 1` inside TGOX. Ports SUB / WELL.

## Symbol pin order (for xschem)

| class | pins | ngspice subcircuit pins |
|---|---|---|
| MOS | D G S B | d g s b |
| diodes | PLUS MINUS (anode, cathode) | `D` element: anode cathode |
| resistors | PLUS MINUS | n2 n1 |
| MOM (KLayout PCell only) | PLUS MINUS [B] | a b [p] |
| 3-terminal resistors (KLayout PCell only) | PLUS MINUS SUB | n2 n1 sub |
| BJT (Magic layout, KLayout PCell) | C B E | c b e |
| varactor (Magic layout, KLayout PCell) | PLUS MINUS | 1 2 / n1 n2 |
| RF MOS | D G S B | d g s b (the core MOS model) |
| spiral inductor (layout only) | PLUS MINUS [B] | none |

The vendor Virtuoso symbols use the same orders (CDF `termOrder` D G S B, PLUS MINUS).

## Where the numbers come from

The vendor Virtuoso PDK (1225 kit, not in this repository) was examined:

- The device CDF data (`data.dm`) is readable: parameter names, defaults, term order and the
  netlist formats above come from it (MOS: `w` total, `fw` finger width, `fingers`,
  `connectGates`, `connectSD`, `tap`; diodes `w l area pj m`; resistors `segW segL segments
  connection r`; MOM `lr nf bm tm`).
- The pcell code (`layout.oa`) is readable SKILL: the drawing algorithm and the layers each
  device uses are recoverable (e.g. HRP: HRP, HRPBLK, POLY res, P+ heads into the SAB), but
  the spacing values are looked up with `findRule` from the encrypted `callback.ile` and are not.
- The technology file gives the standard via definitions and routing pitches.

So the geometry is derived from the DRC rules (the Calibre deck, `hacking/svrf2klayout/
ICsprout_CalDRC_expanded.svrf`); the values and rule names are the `R` table at the top of
`ics55.tcl`. Where the deck was ambiguous it was settled with Calibre: HRP_O_1 / HRP_R_1 need the
P+ to overlap the SAB by exactly 0.30 um (0.31 fails both in Calibre).

## Verification

`hacking/magic/testing/devices_test.py` draws every case, then checks: Magic extraction +
netgen against a reference netlist from the parameters, Magic DRC (all styles, exemptions), the
full KLayout DRC deck (IO=1825, density off), KLayout LVS (IO=TGOX_25) against a CDL, and with
`--calibre` (host) Calibre DRC and Calibre LVS.

```bash
# in the container, repo root
python3 hacking/magic/testing/devices_test.py --out /opt/ext/<dir> [--sweep 4] [--cases REGEX]
# on the host with Calibre, same directory
. 616cad; python3 hacking/magic/testing/devices_test.py --out /opt/ext/<dir> --calibre
```

Results 2026-12-04 (83 fixed cases: every device at minimum size and larger sizes, nf 2-4,
m 2, gate contact bottom, no S/D bars, wide / long, taps and rings in both oxides; plus a
seeded random sweep `--sweep 4`, see below):

| check | result |
|---|---|
| netgen (Magic extraction) | all match |
| KLayout LVS | all match (negative test: a wrong W fails) |
| Calibre LVS (all 83) | all CORRECT |
| Magic DRC | 0 |
| KLayout DRC | 0, except HRP_O_1 on re_hrpo_2t (KLayout deck flags the exact 0.30; Calibre clean) |
| Calibre DRC (all 83) | 0 (density rules only, no fill around single devices) |

Sweep (`--sweep 4 --seed 1`, 128 random cases: MOS w up to 5 um per finger x nf 1-8, l up
to 2 um or 3 x lmin, m 1-2, gate contact top / bottom; diodes up to 10 x 10 um; resistors w up to
5 um, l up to 50 um): Magic / KLayout DRC clean on all (HRP_O_1 as above), netgen and KLayout LVS
match on all except the 19 cases drawn with `sdconn 0` and several fingers or m 2: without the
S / D bars the fingers are separate devices by design and the one-device reference does not
apply (the sweep now sets `sdconn 1` there). Calibre was run on the fixed cases only.

The tech file changes of this work (PSUB / HRPBLK output, 2.5 V names, metal resistors, wiring /
router / plowing) left `lvs_lib.py ics55io` (15 match) and `drc_lib.py ics55io` unchanged.

KLayout has the same generators as a PCell library (`libs.tech/klayout/python/ics55_pycell_lib`,
library "ICS55", autoloaded with the `ics55` technology): the drawing is ported line by line and
XOR-identical to this generator; it also has the diffusion / N-well resistors and `mom_2t` that
Magic cannot extract. Keep the `R` table and the procedures of both in sync; see
[../klayout_pcells/README.md](../klayout_pcells/README.md).

Not generated here (see README): MOM capacitors (the MOMLVS1 marker is above GDS layer 255 and Magic
has no MOM extraction), diffusion and N-well resistors (no Magic extraction types), varactors,
BJTs, 3-terminal resistors, the vendor's multi-segment resistor and integrated / detached tap
options. The pickup ring of a MOS cannot be switched off yet.
