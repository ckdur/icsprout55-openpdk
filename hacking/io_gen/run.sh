#!/bin/bash
# Runs the IO generator (third party code) in a container that only sees io_gen/work
# (read-write) and these scripts (read-only): no home directory, no credentials.
#   ./run.sh fetch   download the pinned sources and Python packages (network)
#   ./run.sh build   build the IHP SG13G2 IO example (no network)
set -e
here=$(cd "$(dirname "$0")" && pwd)
#   ./run.sh gen OUTDIR CELL...   generate ICS55 cells with our port (ics55io/, no network)
case "$1" in
    fetch) net=(); script=ihp_fetch ;;
    build) net=(--network none); script=ihp_build ;;
    gen) net=(--network none); script=ics55_gen ;;
    *) echo "usage: $0 fetch|build|gen [args]"; exit 1 ;;
esac
mkdir -p "$here/work/home"
exec docker run --rm --cpu-shares 128 "${net[@]}" -u "$(id -u):$(id -g)" \
    -v "$here/work:/work" -v "$here/scripts:/scripts:ro" -v "$here/ics55io:/ics55/ics55io:ro" -v "$here/patches:/patches:ro" -w /work \
    "${IO_GEN_IMAGE:-factory.symbioticeda.com/asic-all:dev}" \
    env ICS55IO_IO="${ICS55IO_IO:-TGOX_25}" ICS55IO_CLAMP_W="${ICS55IO_CLAMP_W:-4.4,6.66}" ICS55IO_CLAMPFINGERS="${ICS55IO_CLAMPFINGERS:-0}" ICS55IO_DCDIODE_FINGERS="${ICS55IO_DCDIODE_FINGERS:-2}" ICS55IO_IOSTAGE="${ICS55IO_IOSTAGE:-1}" ICS55IO_ESD="${ICS55IO_ESD:-1}" ICS55IO_POC="${ICS55IO_POC:-1}" ICS55IO_DENS="${ICS55IO_DENS:-1}" ICS55IO_DENS_TAP="${ICS55IO_DENS_TAP:-}" ICS55IO_DENS_AA="${ICS55IO_DENS_AA:-1}" ICS55IO_RING_TIE="${ICS55IO_RING_TIE:-1}" ICS55IO_ESD_SET="${ICS55IO_ESD_SET:-}" ICS55IO_RC="${ICS55IO_RC:-}" ICS55IO_ESD_NOIMPLANT="${ICS55IO_ESD_NOIMPLANT:-}" ICS55IO_IOSTAGE_W="${ICS55IO_IOSTAGE_W:-0.6,1.2}" PYOPT="${PYOPT:-}" NOMERGE="${NOMERGE:-}" PADROW="${PADROW:-}" PADROW_NOCORNER="${PADROW_NOCORNER:-}" PADROW_NOBP="${PADROW_NOBP:-}" HOME=/work/home UV_CACHE_DIR=/work/cache UV_PYTHON_DOWNLOADS=never bash "/scripts/$script.sh" "${@:2}"
