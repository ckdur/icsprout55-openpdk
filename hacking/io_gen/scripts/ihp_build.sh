# Builds the unchanged reference port with doit: ./run.sh build [doit arguments]
set -e
cd /work/src/port
if [ $# -eq 0 ]; then set -- list; fi
exec uv run --frozen --offline --no-sync doit "$@"
