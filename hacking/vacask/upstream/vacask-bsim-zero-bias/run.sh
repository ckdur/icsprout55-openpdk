#!/bin/sh
# usage: sh run.sh [MODEL [MODULE [PARAMS]]]
#   MODEL : .osdi or .va file; default spice/bsim4v8.osdi (VACASK's VADistiller BSIM4.8)
#   MODULE: its module; default sp_bsim4v8 (the Cogenda port in VACASK: bsim4v8.osdi bsim4)
#   PARAMS: extra model parameters, e.g. "vth0=0.5 tox=4e-9" for BSIM3 (its default
#           card does not conduct at l = 0.1 um, in ngspice either)
set -e
MODEL=${1:-spice/bsim4v8.osdi}
MODULE=${2:-sp_bsim4v8}
PARAMS=${3:-}
sed -e "s#@MODEL@#$MODEL#" -e "s#@MODULE@#$MODULE#" -e "s#@PARAMS@#$PARAMS#" zero_bias.sim > run.sim
${VACASK:-vacask} run.sim > run.log 2>&1 || { cat run.log; exit 1; }
${PYTHON:-python3} show.py y.raw
