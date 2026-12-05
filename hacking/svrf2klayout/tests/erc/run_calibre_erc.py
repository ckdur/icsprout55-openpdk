#!/usr/bin/env python3
"""Calibre LVS with ERC (the expanded runset) on a layout; writes WORK/erc.results (ASCII),
WORK/erc.summary and WORK/erc.json ({check: [[kind, points], ...]}, coordinates in dbu).

  . 616cad; run_calibre_erc.py GDS TOP CDL WORK [NAME=VALUE ...]   (#DEFINE overrides)
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
import calibre_run as C  # noqa: E402


def main():
    gds, top, cdl, work = sys.argv[1:5]
    defs = dict(a.split('=', 1) for a in sys.argv[5:])
    work = os.path.abspath(work)
    os.makedirs(work, exist_ok=True)
    t = open(os.path.join(HERE, '..', '..', 'ICsprout_CalLVS_expanded.svrf'), encoding='latin-1').read()
    t = re.sub(r'^SOURCE PATH .*$', 'SOURCE PATH "%s"' % os.path.abspath(cdl), t, flags=re.M)
    t = re.sub(r'^SOURCE PRIMARY .*$', 'SOURCE PRIMARY "%s"' % top, t, flags=re.M)
    t = re.sub(r'^LAYOUT PATH .*$', 'LAYOUT PATH "%s"' % os.path.abspath(gds), t, flags=re.M)
    t = re.sub(r'^LAYOUT PRIMARY .*$', 'LAYOUT PRIMARY "%s"' % top, t, flags=re.M)
    t = re.sub(r'^ERC MAXIMUM RESULTS .*$', 'ERC MAXIMUM RESULTS ALL', t, flags=re.M)
    t = re.sub(r'^ERC MAXIMUM VERTEX .*$', 'ERC MAXIMUM VERTEX ALL', t, flags=re.M)
    for k, v in defs.items():
        t, n = re.subn(r'^#DEFINE %s .*$' % k, '#DEFINE %s %s' % (k, v), t, flags=re.M)
        if not n:
            raise SystemExit('no #DEFINE %s' % k)
    open(os.path.join(work, 'rules.svrf'), 'w', encoding='latin-1').write(t)
    for f in ('erc.results', 'erc.summary', 'lvs.rep'):
        if os.path.exists(os.path.join(work, f)):
            os.remove(os.path.join(work, f))
    cmd = 'source /usr/local/bin/616cad >/dev/null 2>&1; cd %s && calibre -lvs -hier -spice %s.cal.sp rules.svrf' % (work, top)
    p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True)
    open(os.path.join(work, 'calibre.log'), 'w').write(p.stdout + p.stderr)
    db = os.path.join(work, 'erc.results')
    if not os.path.exists(db):
        raise SystemExit('no erc.results, see %s/calibre.log' % work)
    prec, res = C.parse_ascii_db(db)
    json.dump({k: v for k, v in res.items()}, open(os.path.join(work, 'erc.json'), 'w'))
    for k, v in sorted(res.items()):
        print('%-36s %d' % (k, len(v)))


if __name__ == '__main__':
    main()
