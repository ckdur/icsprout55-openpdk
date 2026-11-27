#!/bin/bash
# Does the regular installation of the PDK: icsprout55/libs.ref from the icsprout55-pdk submodule
# (upstream "ICS55 v2": the public 9-track standard cells and the IC055L IO library), its Release
# archives (GDS, liberty) and the views generated or fixed in this repository.
#
#   bash ./install.sh                     # v2 and the generated libraries
#   INSTALL_V1=1 bash ./install.sh        # also the ICS55 v1 data: the experimental 7-track
#                                         # libraries and the former IO library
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
  sum=$(awk -v n="$name" '$2 == n {print $1}' $PDK_SRC/release-assets.sha256)
  [ -n "$sum" ] || { echo "$name is not in $PDK_SRC/release-assets.sha256" >&2; return 1; }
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
done

# ----------------------------------------------------------------------------
# IO library (IC055L GPIO 3.3 V, CDG) and its bond pads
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
# LVS-ready CDL (the device stubs it includes copied in); --lef: empty subcircuits for the corner,
# filler and bond pad cells, needed by OpenROAD write_cdl
python3 hacking/cdl_convert.py $IO_SRC/cdl/IC055L_GPIO3P3V_CDG.cdl $IO_DST/cdl/IC055L_GPIO3P3V_CDG.cdl \
  --lef $IO_DST/lef/IC055L_GPIO3P3V_CDG_6M.lef --lef $IO_DST/lef/IC055L_PAD_1P6M_5IM_T4M2.lef
# Verilog models with the supply pins of the LEF (the vendor ones have none)
python3 hacking/io_verilog.py $IO_DST/lef/IC055L_GPIO3P3V_CDG_6M.lef $IO_DST/verilog/IC055L_GPIO3P3V_CDG_openpdk.v
python3 hacking/cdl_to_spice.py $IO_DST/cdl/IC055L_GPIO3P3V_CDG.cdl $IO_DST/spice/IC055L_GPIO3P3V_CDG.spice
python3 hacking/magic/lvs_netlist.py $IO_DST/spice/IC055L_GPIO3P3V_CDG.spice $IO_DST/spice/IC055L_GPIO3P3V_CDG_lvs.spice

# ----------------------------------------------------------------------------
# ICS55 v1: the experimental 7-track libraries and the former IO library
# ----------------------------------------------------------------------------
# Upstream moved them to its branch ics55-v1. They are taken from the commit this repository
# was verified with, whose own Makefile downloads the matching Release.
V1_COMMIT=dc12bb4691c7cacdd37f6a78e7d30a0ecebb27c9
if [ "${INSTALL_V1:-0}" = 1 ]; then
  V1_SRC=$PWD/.cache/ics55-v1
  if [ ! -d "$V1_SRC" ]; then
    git -C $PDK_SRC cat-file -e "$V1_COMMIT^{commit}" 2>/dev/null || git -C $PDK_SRC fetch origin ics55-v1
    git -C $PDK_SRC worktree add --detach "$V1_SRC" $V1_COMMIT
  fi
  make -C "$V1_SRC" start download unzip RELEASE_TAG=v1.10.103

cp -r $V1_SRC/IP/IO/ICsprout_55LLULP1233_IO_251013 icsprout55/libs.ref
for lib in ics55_LLSC_H7CH ics55_LLSC_H7CL ics55_LLSC_H7CR; do
  cp -r $V1_SRC/IP/STD_cell/ics55_LLSC_H7C_V1p10C100/$lib icsprout55/libs.ref
done

# 7-track cells with the DRC violations fixed (GDS and cell LEFs; liberty, CDL and the
# cells listed in stdcell_fixed/<lib>/unusable.cells are the vendor ones), made by
# hacking/stdcell_fix/make_fixed.py
for lib in ics55_LLSC_H7CH ics55_LLSC_H7CL ics55_LLSC_H7CR; do
  for f in stdcell_fixed/$lib/gds/*.gz stdcell_fixed/$lib/lef/*.gz; do
    view=$(basename $(dirname $f))
    gunzip -c $f > icsprout55/libs.ref/$lib/$view/$(basename $f .gz)
  done
done

# density filler cells (hacking/stdcell_fix/density_fill.py): own GDS / LEF / CDL per library
for lib in ics55_LLSC_H7CH ics55_LLSC_H7CL ics55_LLSC_H7CR; do
  mkdir -p icsprout55/libs.ref/$lib/spice
  cp stdcell_fixed/$lib/filldens/${lib}_filldens.gds icsprout55/libs.ref/$lib/gds/
  cp stdcell_fixed/$lib/filldens/${lib}_filldens.lef icsprout55/libs.ref/$lib/lef/
  cp stdcell_fixed/$lib/filldens/${lib}_filldens.cdl icsprout55/libs.ref/$lib/cdl/
  cp stdcell_fixed/$lib/filldens/${lib}_filldens.cdl icsprout55/libs.ref/$lib/spice/${lib}_filldens.spice
done

# The installed CDLs are converted from the vendor ones (LVS-ready, see hacking/cdl_convert.py)
# and the ngspice-compatible copies are generated from the vendor CDLs too
STD_SRC=$V1_SRC/IP/STD_cell/ics55_LLSC_H7C_V1p10C100
for lib in ics55_LLSC_H7CH ics55_LLSC_H7CL ics55_LLSC_H7CR; do
  python3 hacking/cdl_convert.py $STD_SRC/$lib/cdl/$lib.cdl icsprout55/libs.ref/$lib/cdl/$lib.cdl
  mkdir -p icsprout55/libs.ref/$lib/spice
  python3 hacking/cdl_to_spice.py $STD_SRC/$lib/cdl/$lib.cdl icsprout55/libs.ref/$lib/spice/$lib.spice
  # netgen reference netlist (helper subcircuits inlined, split gates reduced, see hacking/magic/lvs_netlist.py)
  python3 hacking/magic/lvs_netlist.py icsprout55/libs.ref/$lib/spice/$lib.spice icsprout55/libs.ref/$lib/spice/${lib}_lvs.spice
  # cell LEF with the per-pin antenna data (gate / diffusion area from Magic's LEF writer,
  # libs.tech/librelane/<lib>/antenna.pins, see hacking/magic/lef_antenna.py)
  python3 hacking/magic/lef_antenna.py merge icsprout55/libs.ref/$lib/lef/${lib}_ecos.lef \
    icsprout55/libs.tech/librelane/$lib/antenna.pins icsprout55/libs.ref/$lib/lef/${lib}_ecos_openpdk.lef
  # liberty of the antenna diode cells ANT2/ANT4, which the vendor liberty lacks (DIODE_CELL)
  python3 hacking/antenna_liberty.py icsprout55/libs.ref/$lib/cdl/$lib.cdl icsprout55/libs.ref/$lib/lef/${lib}_ecos.lef \
    icsprout55/libs.tech/ngspice/dio/dio_core.mdl $lib icsprout55/libs.ref/$lib/liberty/${lib}_antenna.lib
done
IO_SRC=$V1_SRC/IP/IO/ICsprout_55LLULP1233_IO_251013
IO_DST=icsprout55/libs.ref/ICsprout_55LLULP1233_IO_251013
# --lef: empty subcircuits for the corner / spacer cells, needed by OpenROAD write_cdl
python3 hacking/cdl_convert.py $IO_SRC/cdl/ICSIOA_N55_3P3.cdl $IO_DST/cdl/ICSIOA_N55_3P3.cdl \
  --lef hacking/ICSIOA_N55_3P3_1P6M1TM_openpdk.lef
mkdir -p $IO_DST/spice
python3 hacking/cdl_to_spice.py $IO_SRC/cdl/ICSIOA_N55_3P3.cdl $IO_DST/spice/ICSIOA_N55_3P3.spice
python3 hacking/magic/lvs_netlist.py $IO_DST/spice/ICSIOA_N55_3P3.spice $IO_DST/spice/ICSIOA_N55_3P3_lvs.spice

# The vendor _ecos.lef has the pad terminals on the top metal; this one moves them to
# RDL, where they belong. PAD_LEFS (libs.tech/librelane/config.tcl) uses this file.
cp hacking/ICSIOA_N55_3P3_1P6M1TM_openpdk.lef icsprout55/libs.ref/ICsprout_55LLULP1233_IO_251013/lef/ICSIOA_N55_3P3_1P6M1TM_openpdk.lef
fi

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
done
