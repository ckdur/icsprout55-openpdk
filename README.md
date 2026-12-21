# ICSprout 55nm (ICS55/ics55) general purpose Open-Source Implementation

ICSprout 55nm (Technically called  `ICsprout 55LLULP 1P6M`) is an Open-Source PDK released 
recently for preview purposes, with the latest files released at late Jul - early Aug/2026.


## Credits

Credit to:

- For PDK development:
    - **ICsprout Integrated Circuit Co. (ICsprout)**
    - **College of Integrated Circuits Zhejiang University**
- For Open-Source maintaining (repository maintainers, etc.)
    - **ECOS Team, Institute of Computing Technology, Chinese Academy of Sciences (ECOS Team)**

## Why the existence of this repository?

Although the ECOS Team claims the release of ICS55 is Open-Source, is tightly implemented
in the ECOS Open-Source ecosystem. Originally, you need to use the following tools:

- *iEDA, Intrastructure and tools from Netlist to GDS.* It hosts all the algorithms and tools,
  containing but not limited to: 
  - iCTS: Clock Tree Synthesis
  - iDRC: Design Rule Check (Width, spacing, and enclosures only)
  - iEMIR: EM and IR extraction
  - iFP: Floorplaning and Placement tool
  - iLVS: Layout-vs-Schematic (block-level)
  - iRCX: RC extraction
  - iRT: Global and Detail Router
  - iSTA: Static Timing Analysis
  - iZH: Antenna, Fanout, Filler and Metal Filler engines
  
  These only contains the actual algorithms, and will be exported into libraries.

  Download and build from here:
  [https://github.com/openecos-projects/ecc-tools](https://github.com/openecos-projects/ecc-tools)

- *ECOS Chip Compiler (ECC):* A tool to make RTL-to-GDS design flow. Contains the actual CLI interface.
  This tool can be accessed using Python (via the chipcompiler package) or directly using tcl scripts.
  
  Download and build from here:
  [https://github.com/openecos-projects/ecc](https://github.com/openecos-projects/ecc)

- *ECOS frontend*, and its dependencies will contain the actual GUI elements.

  Download from here:
  [https://github.com/openecos-projects/ecc-fe](https://github.com/openecos-projects/ecc-fe)

- *ECOS Studio:* The GUI for the ECC tool. It will offer a very-informative GUI for building ASICs.
  It facilitates the implementation of the following PDKs: `sky130`, `ihp-sg13g2`, and `ics55`.
  
  Download and build from here:
  [https://github.com/openecos-projects/ecos-studio](https://github.com/openecos-projects/ecos-studio)

With this ecosystem explained, some of the implementations of the PDKs are harcoded into the software.
Specially regarding ICS55, the RCX extraction and the Signoff (and therefore everything related to these steps)
are actually closed to the public. It may be related to the fact that RCX files are written originally for StarRC.
I am more inclined to believe that this is a way to boost the usage of their EDA tools.

**I definitely encourage the usage of the ECOS software**. It is by principle open-source, and it is compatible
with the existing OpenPDKs. **What I am against** is making the new releases of the ICS55 PDK tied to a single
piece of software. This is why Open-Source exists in principle (according to me, at least)

So, I offer this repository to implement the same RTL-to-GDS, but using the regular librelane Open-Source flow.

## Missing features

This is a list of known features that ECOS offer, and their state in this repository:

- DRC. KLayout DRC (`icsprout55/libs.tech/klayout/tech/ics55.drc`) is generated from the vendor Calibre runset
  (`icsprout55-pdk/pv/DRC`) by `hacking/svrf2klayout`: the complete rule set with the Calibre values, including the
  connectivity-based rules and density. It was checked against Calibre with pass/fail critical shapes per rule and
  on the standard cell and IO libraries (`hacking/svrf2klayout/README.md`). Approximations: density windows
  (BACKUP/GRADIENT), `DRAWN ACUTE/OFFGRID`, enclosure against 45-degree edges. The separate antenna runset (`.ant`) is
  translated too (`ics55_antenna.drc`, LibreLane `KLayout.Antenna`), with the same results as Calibre on an antenna
  test layout; dummy fill is not translated. Magic DRC carries the part of the deck Magic's rule language can express
  (~160 of 711 rules, `hacking/magic/README.md`); KLayout is the signoff DRC.
- LVS. KLayout LVS (`icsprout55/libs.tech/klayout/tech/ics55.lvs`) is generated the same way from the vendor Calibre
  runset (`icsprout55-pdk/pv/LVS`), with all its devices. Verified against Calibre on the standard cells and the IO
  library (core svt/hvt/lvt and 3.3V MOS, diodes, poly resistors); BJT, MOM, varactors, the other resistors and the
  native/2.5V/SRAM MOS are translated but untested, ERC and WPE/LOD parameters are not translated.
  LibreLane only runs KLayout LVS for the IHP PDKs, so this PDK ships a
  LibreLane plugin with the step `ICS55.KLayoutLVS` (see below).
  Magic extraction + Netgen LVS work too: the Magic tech file and the netgen setup are generated from the same
  Calibre runset (`hacking/magic/gen_magic_tech.py`), with the core / 3.3V MOS, diodes and poly resistors; per cell
  they give the same verdicts as KLayout on the standard cell and IO libraries (`hacking/magic/README.md`).
  Full-chip KLayout LVS runs in `demo_chip` (0.9 mm chip with fill: about 8 min).
- RCX. The OpenRCX rules (`icsprout55/libs.tech/librelane/rcx/`) are field solved from the vendor StarRC ITF
  files (`icsprout55-pdk/techfile/itf/ICsprout55_<corner>.itf`, the full cross-section: dielectric
  thicknesses and permittivities, metal heights and thicknesses, sheet and via resistances, per RC corner) with
  FasterCap 2D by `generate_rcx_rules/itf2rcx.py`, including the 0.9 half node shrink of the ITF. They agree with
  the vendor Innovus cap tables to within a few percent (`generate_rcx_rules/README.md`). The ITF files are the
  same data as `hacking/decrypted_output/kItf*.txt` recovered from the ECOS binary. Corners: `nom_*` TYP,
  `max_*` RCworst, `min_*` RCbest; the wire and via resistance of each corner is in its tech LEF
  (`N551P6M_ecos{,_max,_min}.lef`), since LibreLane extracts with `-lef_res`.

## Missing PDK features

The vendor PDK (`icsprout55-pdk`) now includes the SPICE models (HSPICE, adapted for ngspice in
`icsprout55/libs.tech/ngspice`, see `demo_sim`, and translated from there for VACASK in
`icsprout55/libs.tech/vacask`, see `hacking/vacask/README.md`) and the Calibre DRC/LVS runsets, whose layer maps give the GDS
layer and datatype of every layer. Still missing for a reliable implementation:

- A complete DRC document, to check the translated rules against.

The cross-section for RCX is not missing: it is in the StarRC ITF files of the full vendor kit (see RCX above).

## Standard cells: the vendor 9-track cells or our own

Two sets of standard cells are installed by `install.sh`. Pick one per design with LibreLane's `--scl`:

| `--scl` | Cells | Height | Vt |
|---|---|---|---|
| `ICsprout55_9TSVT_basic` (default) | vendor 9-track (ICS55 v2) | 1.8 um | standard |
| `ICsprout55_9THVT_basic` | vendor 9-track | 1.8 um | high |
| `ICsprout55_9TLVT_basic` | vendor 9-track | 1.8 um | low |
| `ics55t9` | our own, 9-track, generated by [stdcell-gen](https://github.com/ckdur/stdcell-gen) | 1.8 um | standard |
| `ics55t7` | our own, 7-track, generated | 1.4 um | standard |

```bash
librelane --pdk icsprout55 config.json --manual-pdk                    # vendor 9-track SVT
librelane --pdk icsprout55 --scl ics55t9 config.json --manual-pdk      # our 9-track cells
librelane --pdk icsprout55 --scl ics55t7 config.json --manual-pdk      # our 7-track cells
```

The cell names and pins differ between the two sets (`INVX1_9TSVT`, pin `Y` / `INVD1`, pin `zn`), so netlists
that instantiate cells by name are not interchangeable; synthesized RTL is. Do not mix the sets in one design.

What was checked (`demo_counter` with all five; our cells also on two 4000-5000 cell test designs): detailed
routing without violations, Netgen and KLayout LVS clean, KLayout DRC only `CHIPEDGE_EN_1`; for our cells every
cell is also Calibre LVS clean and Calibre DRC agrees with KLayout on the test designs. **Nothing here is silicon
proven.**

- **Vendor 9-track:** the recommended set. Netgen does not check the separate well pins (KLayout LVS does).
  Synthesis does not use the delay, clock and scan cells (clock tree, hold repair and scan insertion,
  `ICS55.ScanInsertion`, do).
- **Our cells:** open, generated, and **not ready for a production tapeout**. Their timing is characterized by us:
  about 8 % faster than the vendor's method on vendor cells, setup / hold tables with a single clock slew, three
  corners. Some cells are excluded (`libs.tech/librelane/<lib>/synth_exclude.cells`); `ics55t7` has no usable
  flip-flop with both set and reset. `ics55t9` designs with many hold paths need
  `PL_RESIZER_HOLD_MAX_BUFFER_PERCENT` and `GRT_RESIZER_HOLD_MAX_BUFFER_PERCENT` set to 100. Details:
  `stdcell_gen/README.md`.

The vendor 7-track libraries (ICS55 v1) are deprecated and no longer installed.

## IO cells

The default IO library of this PDK is `ics55io` (`--pad ics55io`): our own, generated with c4m-flexio
(`hacking/io_gen`, `iocell_gen/ics55io`), **experimental**, DRC / LVS checked; see below. The vendor ICS55 v2 IO
library `IC055L_GPIO3P3V_CDG` (separate bond pads, `--pad IC055L_GPIO3P3V_CDG`) can be used for place and route, but its
GDS has no active and no gate poly layers: LVS cannot extract the transistors of the IO cells and the front-end DRC
rules fire inside them. The LibreLane config therefore treats its cells as **black boxes at signoff**: DRC and antenna
skip the IO cells (density windows over them are not checked), LVS compares the chip level netlist with the IO cells as
black boxes (instances, pins and their connections; a wrong pad connection is still an error). **The IO cell
internals and their interface to the chip level rules are not verified**; the flow logs the black-boxed instances.
Use `ics55io` for a design that needs a complete check. The ICS55 v1 IO (`ICsprout_55LLULP1233_IO_251013`) is
deprecated and not installed.

`ics55io` is not silicon proven and **not ESD or latch-up qualified** (the ESD MOS layout rules are not
evaluated on it). It has a power-on control (outputs Hi-Z while VDD is off); **bring VDD up before IOVDD** to avoid a short pulse while IOVDD ramps. Its
output drive differs from the cell names and its liberty has no power data. Read `iocell_gen/ics55io/README.md`
before using it. `demo_chip` is a chip with these pads.

## How to use this repository:

First, we download the PDK and organize them into a OpenPDK infrastructure

```bash
bash ./install.sh
```

Besides copying the vendor libraries, `install.sh` converts their CDL netlists into LVS-ready ones
(`hacking/cdl_convert.py`), generates ngspice netlists (`hacking/cdl_to_spice.py`) and from those the netgen
reference netlists `spice/<lib>_lvs.spice` (`hacking/magic/lvs_netlist.py`).

Next, you need to set the `PDK_ROOT` and `PDK` environment variables:

```bash
export PDK_ROOT=$(pwd)
export PDK=icsprout55
```

Finally, you can use the librelane flow. You can use the included `counter` example (`demo_counter/run.sh`):

```bash
export PYTHONPATH=$PDK_ROOT/$PDK/libs.tech/librelane${PYTHONPATH:+:$PYTHONPATH}
librelane --pdk icsprout55 config.json --run-tag debug_ics --manual-pdk
```

The `PYTHONPATH` entry loads the PDK LibreLane plugin. `demo_counter/config.json` runs Magic DRC, Magic extraction +
Netgen LVS and, after it, KLayout LVS of the stream-out:

```json
"meta": {
  "substituting_steps": {
    "Checker.IllegalOverlap": null,
    "KLayout.XOR": null,
    "Checker.XOR": null,
    "-Netgen.LVS": "OpenROAD.WriteCDL",
    "+Netgen.LVS": "ICS55.KLayoutLVS"
  }
}
```

`ICS55.KLayoutLVS` adds its error count to Netgen's, so `Checker.LVS` fails if either LVS fails. To use KLayout LVS
alone, replace Netgen with it: `"Netgen.LVS": "ICS55.KLayoutLVS"` instead of the `+Netgen.LVS` entry.

KLayout DRC (and Magic DRC) still report some findings of the standard cells themselves (see `icsprout55/libs.tech/klayout/tech/testing/README.md`), so the demos set
`ERROR_ON_KLAYOUT_DRC: false` and `ERROR_ON_MAGIC_DRC: false`.

`demo_chip` is a small full chip (0.9 x 0.9 mm, 16 `ics55io` pads, seal ring and fill) that uses the `counter` as a
macro, so run `demo_counter` first. Its flow runs Netgen and full-chip KLayout LVS, KLayout DRC (deep mode, about
40 min, up to 7.5 GB) and density; run one such flow at a time.

The DRC and LVS decks have a regression on the standard cells and the IO library:

```bash
cd icsprout55/libs.tech/klayout/tech/testing
python3 run_regression.py
```

All the tools are available in the `factory.symbioticeda.com/asic-all:dev` container, e.g.:

```bash
docker run --rm -v "$PWD":/work -w /work/demo_counter factory.symbioticeda.com/asic-all:dev bash -lc 'bash run.sh'
```
