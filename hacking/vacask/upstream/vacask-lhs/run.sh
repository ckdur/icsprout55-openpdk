#!/bin/sh
# usage: sh run.sh   (VACASK=<binary>): 10 Latin hypercube samples of x = aunif(0.5, 0.5)
set -e
${VACASK:-vacask} lhs.sim > run.log 2>&1 || { cat run.log; exit 1; }
${PYTHON:-python3} show.py
