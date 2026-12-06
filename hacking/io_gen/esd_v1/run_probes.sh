#!/bin/bash
cd /opt/ext/claude-scratch/v1esd
SV=/home/ckdur/Documents/SymbioticEDA/ics55/icsprout55-openpdk/hacking/svrf2klayout
. 616cad >/dev/null 2>&1
export KLAYOUT_MEMORY=6g
for p in dev cell; do
python3 $SV/compare.py --svrf scripts/cal_chipoff_rec.svrf --drc /home/ckdur/Documents/SymbioticEDA/ics55/icsprout55-openpdk/icsprout55/libs.tech/klayout/tech/ics55.drc   --gds $PWD/probe_$p.gds --top P65_1233_1P6M --work $PWD/probe_$p --rd chip_level=off --rd OPEN_RECOMMENDED_ON=YES --all   --select '^(ESD|LU|SAB|PO_L)' --cal-select 'ESD_A_1 ESD_A_2 ESDN_10 ESDN_11 ESDN_12 ESDN_13_R ESDN_1_SEDP_1 ESDN_2_ESDP_2 ESDN_3 ESDN_4_ESDP_4 ESDN_5_ESDP_5 ESDN_6_ESDP_6 ESDN_7_ESDP_7 ESDN_8_ESDP_8 ESDN_9 ESDP_10_R ESDP_3 ESDP_9 ESD_S_1 ESD_W_1 LU_R_2 LU_S_1a LU_S_1b LU_S_1c LU_S_1d LU_S_2_NTAP LU_S_2_PTAP LU_W_1 PO_L_1 PO_L_2_R SAB_A_1 SAB_A_2 SAB_EX_1 SAB_EX_2 SAB_EX_3 SAB_R_1 SAB_R_2 SAB_S_1 SAB_S_2 SAB_S_3 SAB_S_4 SAB_S_5 SAB_S_6 SAB_W_1 '
done
