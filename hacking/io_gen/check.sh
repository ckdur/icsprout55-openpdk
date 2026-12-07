#!/bin/bash
# DRC / LVS of generated cells with the ICS55 KLayout decks (tools container, no network).
#   ./check.sh drc OUTDIR CELL            -> OUTDIR/CELL.drc.lyrdb, summary on stdout
#   ./check.sh lvs OUTDIR CELL [extra -rd args]   (schematic OUTDIR/CELL.cdl) -> CELL.lvsdb
#   ./check.sh ant OUTDIR CELL            antenna deck -> CELL.ant.lyrdb
# OUTDIR is relative to work/ (e.g. out/t1). The decks are read from this worktree.
set -e
here=$(cd "$(dirname "$0")" && pwd)
tech=$(cd "$here/../../icsprout55/libs.tech/klayout/tech" && pwd)
mode=$1 out=$2 cell=$3
# IO device option (ics55io/option.py): deck switches IO (DRC 1825 / 1833, LVS TGOX_25 / TGOX_33)
case "${ICS55IO_IO:-TGOX_25}" in
    TGOX_25) drcio=1825; lvsio=TGOX_25 ;;
    TGOX_33) drcio=1833; lvsio=TGOX_33 ;;
    *) echo "ICS55IO_IO: TGOX_25 or TGOX_33"; exit 1 ;;
esac
shift 3
run() {
    docker run --rm --cpu-shares 128 --memory "${DOCKER_MEM:-8g}" --network none -u "$(id -u):$(id -g)" \
        -v "$tech:/tech:ro" -v "$here/work/$out:/o" -v "$here/tools:/tools:ro" -w /o \
        factory.symbioticeda.com/asic-all:dev "$@"
}
case "$mode" in
    drc)
        run klayout -b -r /tech/ics55.drc -rd input=/o/$cell.gds -rd topcell=$cell \
            -rd report=/o/$cell.drc.lyrdb -rd flat=1 -rd IO=$drcio "$@" > "$here/work/$out/$cell.drc.log" 2>&1 || true
        run python3 /tools/lyrdb_sum.py /o/$cell.drc.lyrdb ;;
    ant)
        run klayout -b -r /tech/ics55_antenna.drc -rd input=/o/$cell.gds -rd topcell=$cell \
            -rd report=/o/$cell.ant.lyrdb -rd flat=1 "$@" > "$here/work/$out/$cell.ant.log" 2>&1 || true
        run python3 /tools/lyrdb_sum.py /o/$cell.ant.lyrdb ;;
    lvs)
        run klayout -b -r /tech/ics55.lvs -rd input=/o/$cell.gds -rd schematic=/o/$cell.cdl \
            -rd topcell=$cell -rd report=/o/$cell.lvsdb -rd target_netlist=/o/$cell.ext.cir -rd IO=$lvsio "$@" \
            > "$here/work/$out/$cell.lvs.log" 2>&1 || true
        grep -E "Netlists match|Netlists don't match|ERROR" "$here/work/$out/$cell.lvs.log" | head -5
        run python3 /tools/lvs_sum.py /o/$cell.ext.cir /o/$cell.cdl ;;
    *) echo "usage: $0 drc|lvs|ant OUTDIR CELL"; exit 1 ;;
esac
