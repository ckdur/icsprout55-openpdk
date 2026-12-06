#!/bin/bash
cd /opt/ext/claude-scratch/v1esd
SV=/home/ckdur/Documents/SymbioticEDA/ics55/icsprout55-openpdk/hacking/svrf2klayout
. 616cad >/dev/null 2>&1
export KLAYOUT_MEMORY=6g
/usr/bin/time -v python3 $SV/compare.py --svrf scripts/cal_chipoff_rec.svrf --drc /home/ckdur/Documents/SymbioticEDA/ics55/icsprout55-openpdk/icsprout55/libs.tech/klayout/tech/ics55.drc \
  --gds $PWD/gds/gds/ICSIOA_N55_3P3_1P6M1TM.gds --top P65_1233_1P6M --work $PWD/asdrawn --rd chip_level=off --rd OPEN_RECOMMENDED_ON=YES --all
