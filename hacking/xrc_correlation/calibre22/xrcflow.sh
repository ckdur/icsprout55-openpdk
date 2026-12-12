#!/bin/bash
# xrcflow.sh TOP CORNER [turbo]  in ~/Documents/ics55/test; GDS TOP.gds, CDL TOP.cdl; Calibre 2022.2 (init_vlsi.sh)
# The vendor flow: LVS with RC_EXTRACT TRUE / FLOW XRC (writes the xRC svdb), then xrc -pdb, xrc -fmt.
# (A user-written "PEX NETLIST" line in the rule file segfaults calibre; the one in the LVS deck is fine.)
T=$1; K=$2; N=${3:-4}; PRIM=${4:-$T}; B=$HOME/Documents/ics55; O=$B/test/run_${T}_$K; rm -rf $O; mkdir -p $O; cd $O
zsh -c 'source ~/init_vlsi.sh >/dev/null 2>&1; env' | grep -E '^(PATH|LM_LICENSE_FILE|MGLS_LICENSE_FILE|MGC_HOME|CALIBRE_HOME|LD_LIBRARY_PATH|USE_CALIBRE_VCO|MENTOR|PATH_MENT)=' | sed 's/^/export /; s/=/="/; s/$/"/' > env.sh; . ./env.sh
sed -e "s|^SOURCE PATH .*|SOURCE PATH \"$B/test/$T.cdl\"|" -e "s|^SOURCE PRIMARY .*|SOURCE PRIMARY \"$PRIM\"|" \
    -e "s|^LAYOUT PATH .*|LAYOUT PATH \"$B/test/$T.gds\"|" -e "s|^LAYOUT PRIMARY .*|LAYOUT PRIMARY \"$PRIM\"|" \
    -e 's|^#DEFINE ERC_CHECK TRUE|#DEFINE ERC_CHECK FALSE|' -e 's|^#DEFINE SOFT_CHECK TRUE|#DEFINE SOFT_CHECK FALSE|' \
    -e 's|^#DEFINE RC_EXTRACT FALSE|#DEFINE RC_EXTRACT TRUE|' -e 's|^#DEFINE RC_EXTRACT_FLOW CCI|#DEFINE RC_EXTRACT_FLOW XRC|' \
    $B/test/ICsprout_CalLVS_expanded.svrf > lvs.svrf
printf 'INCLUDE "lvs.svrf"\nINCLUDE "%s/xrc/%s/rules.C"\nINCLUDE "%s/xrc/%s/rules.R"\nINCLUDE "%s/xrc/%s/rules.S"\n' $B $K $B $K $B $K > xrc.rul
calibre -lvs -hier -turbo $N -spice $T.cal.sp xrc.rul > lvs.log 2>&1; grep -m1 "^  *CORRECT\|INCORRECT" lvs.rep
cp $T.cal.sp svdb/$PRIM.sp
calibre -xrc -pdb -rc -turbo $N xrc.rul > pdb.log 2>&1; echo pdb rc=$?
calibre -xrc -fmt -rc xrc.rul > fmt.log 2>&1; echo fmt rc=$?; grep -h "xRC Errors" pdb.log fmt.log; ls distributed.dist* 2>&1
