#!/bin/bash
# Calibre LVS of a layout with ics55io cells: hacking/svrf2klayout/calibre_lvs.sh with the deck
# switch IO set to TGOX_25 (the v2 OD IO devices; the expanded deck defaults to TGOX_33) and the
# instances of empty subcircuits (guard rings, tie cells: no devices) removed from the source.
#   . 616cad; ./calibre_lvs.sh GDS TOP CDL OUTDIR
set -e
H=$(cd "$(dirname "$0")/../svrf2klayout" && pwd)
G=$(realpath "$1"); T=$2; C=$(realpath "$3"); O=$(realpath -m "$4")
mkdir -p "$O"; cd "$O"
# without the instances of empty (layout only) subcircuits, which Calibre would keep
python3 "$(dirname "$H")/io_gen/tools/cdl_drop_empty.py" "$C" source.cdl
C=$(realpath source.cdl)
sed -e "s|^SOURCE PATH .*|SOURCE PATH \"$C\"|" -e "s|^SOURCE PRIMARY .*|SOURCE PRIMARY \"$T\"|" \
    -e "s|^LAYOUT PATH .*|LAYOUT PATH \"$G\"|" -e "s|^LAYOUT PRIMARY .*|LAYOUT PRIMARY \"$T\"|" \
    -e "s|^#DEFINE IO .*|#DEFINE IO TGOX_25|" \
    "$H/ICsprout_CalLVS_expanded.svrf" > rules.svrf
grep -q "^#DEFINE IO TGOX_25" rules.svrf
calibre -lvs -hier -spice "$T.cal.sp" rules.svrf > calibre.log 2>&1 || true
grep -m1 -A12 "OVERALL COMPARISON RESULTS" lvs.rep | grep -v "^\s*$" | head -10
grep -i "^ERROR" calibre.log | head -5
