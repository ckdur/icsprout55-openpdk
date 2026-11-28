#!/bin/bash
# Full check of the generated IO cells: generate, KLayout DRC + LVS, negative LVS control.
#   ./regress.sh TAG [CELL...]      (default cell list below; results in work/out/TAG)
set -e
case "${ICS55IO_IO:-TGOX_25}" in TGOX_25) lvsio=TGOX_25 ;; *) lvsio=TGOX_33 ;; esac
here=$(cd "$(dirname "$0")" && pwd)
cd "$here"
tag=$1; shift
cells=${*:-"IOPadIOVss IOPadIOVdd IOPadVss IOPadVdd IOPadAnalog IOPadIn IOPadOut4mA IOPadOut16mA IOPadOut30mA IOPadTriOut4mA IOPadTriOut16mA IOPadTriOut30mA IOPadInOut4mA IOPadInOut16mA IOPadInOut30mA Corner Filler200 Filler400 Filler1000 Filler2000 Filler4000 Filler10000 Bondpad"}
./run.sh gen /work/out/$tag $cells
./checkall.sh out/$tag $cells > /dev/null
# negative control: one swapped connection must make LVS fail
for c in $cells; do
    o=work/out/$tag
    python3 tools/mutate_cdl.py $o/C4MIO_$c.cdl $o/NEG_$c.cdl > $o/NEG_$c.mut 2>&1 || true
done
for c in $cells; do echo $c; done | xargs -P ${JOBS:-4} -I{} bash -c \
    'docker run --rm --cpu-shares 128 --network none -u '"$(id -u):$(id -g)"' -v '"$here"'/../../icsprout55/libs.tech/klayout/tech:/tech:ro -v '"$here"'/work/out/'"$tag"':/o -w /o factory.symbioticeda.com/asic-all:dev klayout -b -r /tech/ics55.lvs -rd input=/o/C4MIO_{}.gds -rd schematic=/o/NEG_{}.cdl -rd topcell=C4MIO_{} -rd IO='"$lvsio"' > work/out/'"$tag"'/NEG_{}.lvs.log 2>&1 || true'
# optional: the 4 x 2 pad ring of tools/padring.py (needs IOPadVss IOPadIn IOPadVdd
# IOPadOut4mA IOPadIOVss IOPadTriOut4mA IOPadIOVdd IOPadAnalog Corner Bondpad in the list)
if [ -n "$RING" ]; then
    docker run --rm --cpu-shares 128 --network none -u "$(id -u):$(id -g)" \
        -v "$here/work/out/$tag:/o" -v "$here/tools:/tools:ro" factory.symbioticeda.com/asic-all:dev \
        python3 /tools/padring.py /o
    cells="$cells PadRing"
    ./check.sh lvs out/$tag C4MIO_PadRing > work/out/$tag/C4MIO_PadRing.lvs.sum 2>&1
    ./check.sh drc out/$tag C4MIO_PadRing > work/out/$tag/C4MIO_PadRing.drc.sum 2>&1
    ./check.sh ant out/$tag C4MIO_PadRing > work/out/$tag/C4MIO_PadRing.ant.sum 2>&1
    python3 tools/mutate_cdl.py work/out/$tag/C4MIO_PadRing.cdl work/out/$tag/NEG_PadRing.cdl
    docker run --rm --cpu-shares 128 --network none -u "$(id -u):$(id -g)" \
        -v "$here/../../icsprout55/libs.tech/klayout/tech:/tech:ro" -v "$here/work/out/$tag:/o" -w /o \
        factory.symbioticeda.com/asic-all:dev klayout -b -r /tech/ics55.lvs -rd input=/o/C4MIO_PadRing.gds \
        -rd schematic=/o/NEG_PadRing.cdl -rd topcell=C4MIO_PadRing -rd IO=$lvsio > work/out/$tag/NEG_PadRing.lvs.log 2>&1 || true
fi
{
printf "%-18s %-40s %-28s %s\n" cell "DRC (rules: markers, density rules omitted)" "LVS" "negative control"
for c in $cells; do
    o=work/out/$tag
    drc=$(python3 - "$o/C4MIO_$c.drc.lyrdb" <<'PY'
import sys, xml.etree.ElementTree as ET
from collections import Counter
try:
    r = ET.parse(sys.argv[1]).getroot()
except Exception as e:
    print("no report"); sys.exit()
c = Counter(i.findtext("category").strip("'") for i in r.iter("item"))
c = {k: v for k, v in c.items() if "_D_" not in k}
print(" ".join(f"{k}:{v}" for k, v in sorted(c.items())) or "clean")
PY
)
    lvs=$(grep -h -o "Netlists match\|Netlists don't match" $o/C4MIO_$c.lvs.log | head -1)
    devs=$(grep -h "SVRF LVS: layout" $o/C4MIO_$c.lvs.log | sed 's/.*nets, devices //' | head -1)
    neg=$(grep -h -o "Netlists match\|Netlists don't match" $o/NEG_$c.lvs.log | head -1)
    mod=$(python3 tools/check_models.py $o/C4MIO_$c.ext.cir ${ICS55IO_IO:-TGOX_25} 2>&1 | cut -d" " -f1-2)
    printf "%-18s %-40s %-28s %s | %s | %s\n" "$c" "$drc" "${lvs:-none}" "${neg:-none}" "$mod" "$devs"
done
} | tee work/out/$tag/regress.txt
