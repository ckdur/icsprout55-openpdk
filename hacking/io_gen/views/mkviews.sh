#!/bin/bash
# Library views of ics55io from the generator output (reproducible; tools container, no network).
#
#   ./run.sh gen /work/out/lib $(cat views/cells.txt)   # generate (work/out/lib)
#   views/mkviews.sh out/lib ../../iocell_gen/ics55io    # views into the repository
#
# Writes OUTLIB/{gds/ics55io.gds.gz, lef/ics55io.lef, cdl/ics55io.cdl, spice/ics55io.spice,
# verilog/ics55io{,_bb}.v, liberty/ics55io_<corner>.lib.gz, cell_list, doc/cells.json}.
# The liberty step (sim/char.py, 5 corners) takes ~20 min with JOBS=4; SKIP_LIB=1 skips it.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
src=$1
outlib=$(mkdir -p "$2" && cd "$2" && pwd)
cells=$(cat "$here/views/cells.txt")
full=$(for c in $cells; do printf "C4MIO_%s," "$c"; done); full=${full%,}

python3 "$here/views/netlist_views.py" "$here/work/$src" "$outlib" $cells

mkdir -p "$outlib/gds" "$outlib/lef" "$outlib/doc" "$outlib/liberty"
docker run --rm --cpu-shares 128 --network none -u "$(id -u):$(id -g)" \
    -v "$here/work/$src:/src:ro" -v "$here/views:/v:ro" -v "$outlib:/out" \
    factory.symbioticeda.com/asic-all:dev \
    klayout -b -r /v/klayout_views.py -rd src=/src -rd cells="$full" \
        -rd gds=/out/gds/ics55io.gds -rd lef=/out/lef/ics55io.lef -rd json=/out/doc/cells.json
gzip -n -9 -f "$outlib/gds/ics55io.gds"

if [ -z "${SKIP_LIB:-}" ]; then
    python3 "$here/sim/char.py" "$outlib/spice/ics55io.spice" "$here/work/char"
    for f in "$here"/work/char/ics55io_*.lib; do
        gzip -n -9 -c "$f" > "$outlib/liberty/$(basename "$f").gz"
    done
fi
echo "views of $src in $outlib"
