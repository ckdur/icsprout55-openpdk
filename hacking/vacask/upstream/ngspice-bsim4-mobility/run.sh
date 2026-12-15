#!/bin/sh
# usage: sh run.sh   (NGSPICE=<binary> to choose the ngspice; run it in a folder
# without .spiceinit, a compatibility mode there changes nothing but is not needed)
${NGSPICE:-ngspice} -b lod_wpe_mobility.cir 2>&1 | sed -n '/^BSIM4  /,/^4[5-8] /p; /^4[5-8] /p' | uniq
