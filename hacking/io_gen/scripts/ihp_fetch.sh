# Pinned sources of the reference port (Chips4Makers, IHP SG13G2) and its locked packages.
set -e
PORT_URL=https://gitlab.com/Chips4Makers/c4m-pdk-ihpsg13g2.git
PORT_REV=c7628d7417f76a91a37b38bc015f00da9b3c2ea2
mkdir -p /work/src && cd /work/src
[ -d port ] || git clone -q "$PORT_URL" port
cd port
git -c advice.detachedHead=false checkout -q "$PORT_REV"
# only the PDK the build reads (upstream/ is for patching the IHP repository)
git submodule update --init --depth 1 deps/IHP-Open-PDK
uv sync --frozen
echo "fetched: port $(git rev-parse --short HEAD), IHP-Open-PDK $(git -C deps/IHP-Open-PDK rev-parse --short HEAD)"
uv pip list 2>/dev/null | grep -i -E 'pdkmaster|c4m|klayout|doit|pyspice'
