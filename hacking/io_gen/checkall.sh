#!/bin/bash
# DRC + LVS of several generated cells, at most 4 at a time (shared machine).
#   ./checkall.sh OUTDIR CELL...      (OUTDIR relative to work/, cells without the C4MIO_ prefix)
# Writes work/OUTDIR/summary.txt
set -e
here=$(cd "$(dirname "$0")" && pwd)
out=$1; shift
cd "$here"
for c in "$@"; do echo "$c"; done | xargs -P ${JOBS:-4} -I{} bash -c \
    './check.sh drc '"$out"' C4MIO_{} > work/'"$out"'/C4MIO_{}.drc.sum 2>&1; ./check.sh lvs '"$out"' C4MIO_{} > work/'"$out"'/C4MIO_{}.lvs.sum 2>&1'
{
for c in "$@"; do
    echo "=== $c"
    grep -v '^\$ exec' "work/$out/C4MIO_$c.drc.sum" | sed 's/^/  /'
    grep -E "SVRF LVS: (layout|schematic)|match" "work/$out/C4MIO_$c.lvs.log" | sed 's/^/  LVS /'
done
} > "work/$out/summary.txt"
cat "work/$out/summary.txt"
