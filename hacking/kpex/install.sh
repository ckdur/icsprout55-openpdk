#!/usr/bin/env bash
# Install KLayout-PEX (kpex) into a Python venv outside the repository.
#
# The venv is created with the Python of the tools container (asic-all:dev, Python 3.12) and
# --system-site-packages, so it reuses the container's KLayout Python module; KLayout itself
# (the LVS step of kpex runs `klayout -b -r`), FasterCap and Magic come from the container too.
# The venv lives on the host (default /opt/ext/kpex-venv) and is used by mounting it into the
# container at the same path: run kpex through hacking/kpex/kpex.sh.
#
#   bash hacking/kpex/install.sh                 # klayout-pex 0.11.1 into /opt/ext/kpex-venv
#   KPEX_VENV=~/.local/kpex-venv KPEX_VERSION=0.11.1 bash hacking/kpex/install.sh
#
# Why not the container's own kpex: asic-all:dev (2026-11-15) has klayout-pex 0.6.10, which works
# (the "No module named klayout_pex_protobuf.kpex" error was an earlier image whose wheel lacked
# the generated protobuf modules), but 0.6.10 has no technology catalog (--corner, --tech-catalog),
# which the ics55 technology (typ / rcworst / rcbest) uses. The image is not modified.
set -euo pipefail

IMAGE=${IMAGE:-factory.symbioticeda.com/asic-all:dev}
KPEX_VENV=${KPEX_VENV:-/opt/ext/kpex-venv}
KPEX_VERSION=${KPEX_VERSION:-0.11.1}

mkdir -p "$KPEX_VENV"
KPEX_VENV=$(cd "$KPEX_VENV" && pwd -P)

# The container sets PYTHONPATH to its site-packages (with klayout-pex 0.6.10), which would shadow
# the venv: unset it (kpex.sh does the same).
docker run --rm --memory 8g -u "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONPATH= \
    -v "$KPEX_VENV:$KPEX_VENV" "$IMAGE" bash -c "
set -e
unset PYTHONPATH
python3 -m venv --system-site-packages '$KPEX_VENV'
'$KPEX_VENV/bin/pip' install -q --upgrade pip
'$KPEX_VENV/bin/pip' install -q 'klayout-pex==$KPEX_VERSION'
'$KPEX_VENV/bin/python' -c 'import klayout_pex.kpex_cli, klayout_pex_protobuf.kpex.tech.tech_pb2, klayout.db as k; print(\"klayout\", k.__version__)'
'$KPEX_VENV/bin/kpex' --version
"
echo "kpex installed in $KPEX_VENV (use it through hacking/kpex/kpex.sh)"
