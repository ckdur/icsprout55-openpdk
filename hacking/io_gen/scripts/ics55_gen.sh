# Generates ICS55 IO cells with our port (/ics55/ics55io, read-only): ./run.sh gen OUTDIR CELL...
# c4m-flexio is copied from the locked venv to /work/patched and our patches (/patches) are
# applied to the copy, which comes first on sys.path; the venv itself stays unchanged.
set -e
site=$(echo /work/src/port/.venv/lib/python3*/site-packages)
mkdir -p /work/patched/c4m/flexio
cp -f "$site"/c4m/flexio/*.py /work/patched/c4m/flexio/
for p in /patches/*.patch; do
    [ -e "$p" ] || continue
    patch -s -p1 -d /work/patched < "$p"
done
cd /ics55
exec /work/src/port/.venv/bin/python -I ${PYOPT:-} -c 'import sys; sys.path[:0] = ["/work/patched", "/ics55"]; from ics55io.gen import main; main(sys.argv[1:])' "$@"
