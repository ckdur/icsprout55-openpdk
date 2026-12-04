#!/usr/bin/env bash
# Run kpex (KLayout-PEX) from the venv made by hacking/kpex/install.sh, inside the tools container.
#
#   hacking/kpex/kpex.sh extract --pdk ics55 --gds cell.gds --cell INV --2.5D --out-dir out
#   hacking/kpex/kpex.sh extract --pdk sky130A --gds x.gds --fastercap ...
#
# Every argument goes to kpex. Besides the bundled PDKs, `--pdk ics55` selects the technology in
# icsprout55/libs.tech/kpex (registered by its launcher kpex_ics55.py, without patching kpex).
# The current directory, the repository, $HOME and /opt/ext are mounted (paths stay the same).
#
# Environment: KPEX_VENV (default /opt/ext/kpex-venv), IMAGE (default asic-all:dev),
# KPEX_MEMORY (container memory limit, default 30g; FasterCap needs several GB per net group).
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
REPO=$(cd "$HERE/../.." && pwd -P)
IMAGE=${IMAGE:-factory.symbioticeda.com/asic-all:dev}
KPEX_VENV=${KPEX_VENV:-/opt/ext/kpex-venv}
KPEX_MEMORY=${KPEX_MEMORY:-30g}

if [ ! -f "$KPEX_VENV/pyvenv.cfg" ]; then  # bin/python links to the container python
    echo "kpex venv $KPEX_VENV missing: run hacking/kpex/install.sh" >&2
    exit 1
fi

mounts=(-v "$REPO:$REPO" -v "$KPEX_VENV:$KPEX_VENV" -v "$PWD:$PWD")
for d in "$HOME" /opt/ext; do
    [ -d "$d" ] && mounts+=(-v "$d:$d")
done

tty=()
[ -t 1 ] && tty=(-t)

# PYTHONPATH of the container points to its own (older) klayout-pex: unset it
exec docker run --rm "${tty[@]}" --memory "$KPEX_MEMORY" -u "$(id -u):$(id -g)" -e HOME=/tmp \
    -e PYTHONPATH= -e COLUMNS="${COLUMNS:-120}" "${mounts[@]}" -w "$PWD" "$IMAGE" \
    env -u PYTHONPATH "$KPEX_VENV/bin/python" "$REPO/icsprout55/libs.tech/kpex/kpex_ics55.py" "$@"
