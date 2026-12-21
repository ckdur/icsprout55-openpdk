#!/bin/bash
# Does the regular installation of the PDK: icsprout55/libs.ref from the icsprout55-pdk submodule
# (upstream "ICS55 v2": the public 9-track standard cells and the IC055L IO library), its Release
# archives (GDS, liberty) and the views generated or fixed in this repository.
#
#   bash ./install.sh                     # v2 and the generated libraries
#   STD_LIBERTY=all bash ./install.sh     # every NLDM corner instead of the three STA corners
#   ASSET_DIR=<dir> bash ./install.sh     # where the Release archives are kept (downloads
#                                         # only what is missing; default .cache/assets)
set -euo pipefail
cd "$(dirname "$0")"

# Not recursive: the PLL and DDR PHY submodules of upstream are not part of this PDK
git submodule update --init icsprout55-pdk

PDK_SRC=icsprout55-pdk
ASSET_DIR=${ASSET_DIR:-.cache/assets}
STD_LIBERTY=${STD_LIBERTY:-used}
# the corners of STA_CORNERS in libs.tech/librelane/config.tcl
LIBERTY_CORNERS="tt_v1p2_25c ss_v1p08_125c ss_v1p08_-40c ff_v1p32_-40c ff_v1p32_125c"
RELEASE_TAG=${RELEASE_TAG:-$(sed -n 's/^RELEASE_TAG *?= *//p' $PDK_SRC/Makefile | head -1)}
RELEASE_URL=${RELEASE_URL:-https://github.com/openecos-projects/icsprout55-pdk/releases/download/$RELEASE_TAG}

# Prints the path of a Release archive, downloaded if needed, after checking it against the
# checksum list of the submodule. Upstream's "make unzip" needs all the archives (the CCS
# liberty is far bigger than the NLDM one) and installs into the submodule, so it is not used.
fetch_asset() {
  local name=$1 sum
  sum=$(awk -v n="$name" '$2 == n {print $1}' $PDK_SRC/sha256/release-assets.sha256)
  [ -n "$sum" ] || { echo "$name is not in $PDK_SRC/sha256/release-assets.sha256" >&2; return 1; }
  mkdir -p "$ASSET_DIR"
  if [ ! -f "$ASSET_DIR/$name" ]; then
    echo "[download] $RELEASE_TAG: $name" >&2
    curl --fail --location --silent --show-error --retry 3 -o "$ASSET_DIR/$name.part" "$RELEASE_URL/$name"
    mv "$ASSET_DIR/$name.part" "$ASSET_DIR/$name"
  fi
  echo "$sum  $ASSET_DIR/$name" | sha256sum --check --quiet >&2
  echo "$ASSET_DIR/$name"
}

mkdir -p icsprout55/libs.ref
cp -r $PDK_SRC/prtech icsprout55/libs.ref

# Density filler cells FILLDENS{4..64} of a standard cell library (field poly + floating well-type
# AA, no devices; hacking/stdcell_fix/density_fill9.py, committed in stdcell_fixed/<lib>/filldens):
# own GDS / LEF / CDL / netgen spice, added to the CELL_* views and FILL_CELLS by the LibreLane config.
install_filldens() {
  local lib=$1 src=stdcell_fixed/$1/filldens dst=icsprout55/libs.ref/$1
  mkdir -p "$dst/gds" "$dst/lef" "$dst/cdl" "$dst/spice"
  cp "$src/${lib}_filldens.gds" "$dst/gds/"
  cp "$src/${lib}_filldens.lef" "$dst/lef/"
  cp "$src/${lib}_filldens.cdl" "$dst/cdl/"
  cp "$src/${lib}_filldens.spice" "$dst/spice/"
}

# ----------------------------------------------------------------------------
# Public 9-track standard cells (ICsprout55 SC9T): the default libraries
# ----------------------------------------------------------------------------
# Every cell carries the well bias pins VNW / VPW besides the rails.
for vt in SVT HVT LVT; do
  src=$PDK_SRC/IP/STD_cell/ICsprout55_SC9T_BASIC_$vt
  lib=ICsprout55_9T${vt}_basic
  lib_base=${lib%_basic} # the liberty files are named without the "_basic" suffix
  dst=icsprout55/libs.ref/$lib
  echo "  $lib"
  mkdir -p "$dst/cdl" "$dst/spice" "$dst/liberty" "$dst/gds"
  for view in lef verilog cell_list; do
    mkdir -p "$dst/$view"
    cp "$src/$view"/* "$dst/$view/"
  done
  # without the implant geometry of the VNW / VPW pins, which breaks Magic (hacking/lef_implants.py)
  python3 hacking/lef_implants.py "$dst/lef/$lib.lef" "$dst/lef/$lib.lef"
  archive=$(fetch_asset ICsprout55_SC9T_BASIC_${vt}_gds.tar.bz2)
  tar -xjf "$archive" -C "$dst"
  archive=$(fetch_asset ICsprout55_SC9T_BASIC_${vt}_liberty_nldm.tar.bz2)
  if [ "$STD_LIBERTY" = all ]; then
    tar -xjf "$archive" -C "$dst"
  else
    members=()
    for corner in $LIBERTY_CORNERS; do members+=("liberty/${lib_base}_${corner}_basic_nldm.lib"); done
    tar -xjf "$archive" -C "$dst" "${members[@]}"
  fi
  # LVS-ready CDL (hacking/cdl_convert.py), ngspice netlist and netgen reference
  python3 hacking/cdl_convert.py "$src/cdl/$lib.cdl" "$dst/cdl/$lib.cdl"
  python3 hacking/cdl_to_spice.py "$src/cdl/$lib.cdl" "$dst/spice/$lib.spice"
  # netgen reference: without the well pins, which Magic's abstract views of these cells lack
  # (KLayout LVS checks the wells)
  python3 hacking/magic/lvs_netlist.py "$dst/spice/$lib.spice" "$dst/spice/${lib}_lvs.spice" \
    --tie-pins VNW=VDD,VPW=VSS
  install_filldens "$lib"
done

# ----------------------------------------------------------------------------
# Vendor v2 IO library IC055L_GPIO3P3V_CDG and its bond pads (--pad IC055L_GPIO3P3V_CDG). Place and route; its GDS has
# no active / gate poly layers (SYMBI-94), so LVS and the front-end DRC cannot look inside the IO cells: the LibreLane
# config sets them up as black boxes at signoff (blackbox_cells of the decks). The default IO library is ics55io.
# ----------------------------------------------------------------------------
IO_SRC=$PDK_SRC/IP/IO
IO_DST=icsprout55/libs.ref/IC055L_GPIO3P3V_CDG
mkdir -p $IO_DST/gds $IO_DST/spice
for view in cdl cell_list lef liberty verilog; do
  mkdir -p $IO_DST/$view
  cp $IO_SRC/$view/* $IO_DST/$view/
done
archive=$(fetch_asset ICsprout_55LLULP1225_IO_0901_gds.tar.bz2)
tar -xjf "$archive" -C $IO_DST
# Cells before the cells that place them: Magic needs over half an hour per LibreLane step to read
# the vendor order, 6 s reordered (the blocks are copied unchanged, hacking/gds_order.py)
for f in $IO_DST/gds/*.gds; do python3 hacking/gds_order.py "$f" "$f"; done
# Bond pad cells: LEF class COVER with a pin on the top layer (T4M2) instead of CLASS PAD and obstructions only:
# OpenROAD place_bondpad needs both (PAD-0011, PAD-0032), hacking/pad_lef.py
python3 hacking/pad_lef.py $IO_SRC/lef/IC055L_PAD_1P6M_5IM_T4M2.lef $IO_DST/lef/IC055L_PAD_1P6M_5IM_T4M2.lef
# LVS-ready CDL (the device stubs it includes copied in); --lef: empty subcircuits for the corner,
# filler and bond pad cells, needed by OpenROAD write_cdl
python3 hacking/cdl_convert.py $IO_SRC/cdl/IC055L_GPIO3P3V_CDG.cdl $IO_DST/cdl/IC055L_GPIO3P3V_CDG.cdl \
  --lef $IO_DST/lef/IC055L_GPIO3P3V_CDG_6M.lef --lef $IO_DST/lef/IC055L_PAD_1P6M_5IM_T4M2.lef
# Verilog models with the supply pins of the LEF (the vendor ones have none)
python3 hacking/io_verilog.py $IO_DST/lef/IC055L_GPIO3P3V_CDG_6M.lef $IO_DST/verilog/IC055L_GPIO3P3V_CDG_openpdk.v
python3 hacking/cdl_to_spice.py $IO_DST/cdl/IC055L_GPIO3P3V_CDG.cdl $IO_DST/spice/IC055L_GPIO3P3V_CDG.spice
python3 hacking/magic/lvs_netlist.py $IO_DST/spice/IC055L_GPIO3P3V_CDG.spice $IO_DST/spice/IC055L_GPIO3P3V_CDG_lvs.spice

# ----------------------------------------------------------------------------
# Generated standard cells (stdcell-gen, stdcell_gen/README.md): ics55t9, ics55t7
# ----------------------------------------------------------------------------
# The views are used as delivered: the cell LEF has the per-pin antenna areas and
# DATABASE MICRONS 1000, the liberty the max_capacitance limits and the ANTENNA diode,
# the Verilog models no one-line "if" (stdcell-gen 9dcd1cd). Added here: the netgen
# reference netlist.
for lib in ics55t9 ics55t7; do
  dst=icsprout55/libs.ref/$lib
  rm -rf "$dst"
  mkdir -p "$dst"
  for view in gds lef liberty verilog cdl spice doc cell_list README.md; do
    cp -r "stdcell_gen/$lib/$view" "$dst/"
  done
  # GDS and liberty are committed gzipped
  find "$dst/gds" "$dst/liberty" -name '*.gz' -exec gunzip -f {} +
  python3 hacking/magic/lvs_netlist.py "$dst/spice/$lib.spice" "$dst/spice/${lib}_lvs.spice"
  install_filldens "$lib"
done

# ----------------------------------------------------------------------------
# Generated IO cells (c4m-flexio port, hacking/io_gen, iocell_gen/README.md): ics55io.
# EXPERIMENTAL. The default IO library of this PDK (--pad ics55io).
# ----------------------------------------------------------------------------
# The views are committed as built by hacking/io_gen/views/mkviews.sh (GDS and liberty
# gzipped). Added here: the netgen reference netlist.
dst=icsprout55/libs.ref/ics55io
rm -rf "$dst"
mkdir -p "$dst"
for view in gds lef liberty verilog cdl spice doc cell_list README.md; do
  cp -r "iocell_gen/ics55io/$view" "$dst/"
done
find "$dst/gds" "$dst/liberty" -name '*.gz' -exec gunzip -f {} +
python3 hacking/magic/lvs_netlist.py "$dst/spice/ics55io.spice" "$dst/spice/ics55io_lvs.spice"

# ----------------------------------------------------------------------------
# xschem symbols of the cell libraries (libs.tech/xschem/README.md): <lib>/xschem/<cell>.sym,
# pins from the LEF, pin order from spice/<lib>.spice (hacking/xschem/gen_xschem.py)
# ----------------------------------------------------------------------------
for lib in ICsprout55_9TSVT_basic ICsprout55_9THVT_basic ICsprout55_9TLVT_basic ics55io ics55t9 ics55t7; do
  if [ -d "icsprout55/libs.ref/$lib/spice" ]; then
    rm -rf "icsprout55/libs.ref/$lib/xschem"
    python3 hacking/xschem/gen_xschem.py cells --lib "icsprout55/libs.ref/$lib"
  fi
done
