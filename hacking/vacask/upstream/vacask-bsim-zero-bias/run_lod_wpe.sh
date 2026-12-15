#!/bin/sh
# usage: sh run_lod_wpe.sh [MODEL [MODULE]]   (default spice/bsim4v8.osdi sp_bsim4v8)
set -e
MODEL=${1:-spice/bsim4v8.osdi}
MODULE=${2:-sp_bsim4v8}
sed -e "s#@MODEL@#$MODEL#" -e "s#@MODULE@#$MODULE#" lod_wpe.sim > run_lod_wpe.sim
${VACASK:-vacask} run_lod_wpe.sim > run_lod_wpe.log 2>&1 || { cat run_lod_wpe.log; exit 1; }
${PYTHON:-python3} show_lod_wpe.py op1.raw
