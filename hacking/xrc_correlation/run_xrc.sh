#!/bin/bash
# run_xrc.sh GDS TOP CDL CORNER OUTDIR [extra xrc fmt options]
# Calibre (2012.2, ". 616cad") LVS to an xRC svdb, then xRC PDB + FMT with the vendor
# plaintext rule decks (local only, never committed) for CORNER (TYP Cbest Cworst RCbest RCworst).
# Writes OUTDIR/TOP.pex.sp.
# STATUS 2026-12-10: blocked.  Calibre 2012.2 stops at rules.C line 6 (xACT version line,
# INP1 "XACT"; with the version faked to SC v2020.2: "Rules file version v2020.2_14.12 is not
# supported by this version of xRC v2012.2_26.20"; faked to SC v2011.4: INP1 on PEX PROFILE).
# The partial Calibre 2022.2 tree parses the decks but has no usable license (vendor daemon
# too old).  See docs/xrc_correlation.md.  CAL=/path/to/calibre selects another binary.
set -e
H=$(dirname $(realpath $0)); R=$(realpath $H/../..)
G=$(realpath $1); T=$2; C=$(realpath $3); K=$4; O=$(realpath -m $5)
X=${XRC_DECKS:-$R/hacking/decrypted_output/calibre_xrc}
S=${XRC_RULEFILE_DIR:-$(ls -d $R/../pdk/*/XRC/rulefile)}/$K
mkdir -p $O; cd $O
# LVS deck: RC_EXTRACT stays FALSE (the RC_EXTRACT TRUE device section uses DFM PROPERTY
# syntax 2012.2 rejects, SYN1); only the svdb is written in XRC mode.
sed -e "s|^SOURCE PATH .*|SOURCE PATH \"$C\"|" -e "s|^SOURCE PRIMARY .*|SOURCE PRIMARY \"$T\"|" \
    -e "s|^LAYOUT PATH .*|LAYOUT PATH \"$G\"|" -e "s|^LAYOUT PRIMARY .*|LAYOUT PRIMARY \"$T\"|" \
    -e 's|^#DEFINE ERC_CHECK TRUE|#DEFINE ERC_CHECK FALSE|' -e 's|^#DEFINE SOFT_CHECK TRUE|#DEFINE SOFT_CHECK FALSE|' \
    -e 's|^MASK SVDB DIRECTORY "svdb" QUERY|MASK SVDB DIRECTORY "svdb" XRC QUERY|' \
    $R/hacking/svrf2klayout/ICsprout_CalLVS_expanded.svrf > lvs.full.svrf
# drop the TVF generated WPE / LOD property layers after the last #ENDCRYPT (only used by the
# RC_EXTRACT TRUE device statements; in xRC mode the compiler rejects their DFM PROPERTY syntax)
n=$(grep -n "^#ENDCRYPT" lvs.full.svrf | tail -1 | cut -d: -f1)
head -$n lvs.full.svrf > lvs.svrf
cat > xrc.rul <<EOR
INCLUDE "lvs.svrf"
INCLUDE "$X/${K}_rules.C.txt"
INCLUDE "$X/${K}_rules.R.txt"
INCLUDE "$S/rules.S"
PEX NETLIST "$T.pex.sp" HSPICE 1 LAYOUT GROUND VSS
EOR
source /usr/local/bin/616cad >/dev/null 2>&1
CAL=${CAL:-calibre}
$CAL -lvs -hier -spice $T.cal.sp xrc.rul > lvs.log 2>&1 || true
grep -m1 -A3 "OVERALL COMPARISON RESULTS" lvs.rep | grep -v "^\s*$" | head -3 || true
$CAL -xrc -pdb ${XRC_PDB_OPT:--rc} xrc.rul > pdb.log 2>&1 || true
$CAL -xrc -fmt ${XRC_FMT_OPT:--rc} xrc.rul > fmt.log 2>&1 || true
grep -h "^ERROR\|ERROR:" lvs.log pdb.log fmt.log | head -10 || true
ls -la $T.pex.sp 2>/dev/null || true
