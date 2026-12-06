"""attr.py WORKDIR [rule-regex]: per rule and per v1 cell marker counts (KLayout | Calibre), by marker centre x"""
import sys, re, json, collections
sys.path.insert(0, '/home/ckdur/Documents/SymbioticEDA/ics55/icsprout55-openpdk/hacking/svrf2klayout')
import klayout_run as K, calibre_run as C
w = sys.argv[1]; rx = re.compile(sys.argv[2] if len(sys.argv) > 2 else '.')
X = [('CORNER',0,111),('CUT',111.5,177.5),('FILLERS',177.5,274.615),('PAR',274.615,340.615),('PAR_5',340.615,406.615),
     ('PBMUX',406.615,473.03),('PWE',473.03,604.86),('VDD1A',604.86,670.86),('VDD1',670.86,738.35),('VDD3',738.35,806.34),
     ('VDDIO3',806.34,872.84),('VSS1',872.84,938.84),('VSS3',938.84,1004.84),('VSSIO3',1004.84,1070.84),('VSS1A',1070.84,1137)]
def cellof(x):
    for n,a,b in X:
        if a <= x < b: return n
    return '?'
kl = K.parse_lyrdb(w + '/kl.lyrdb'); _, cal = C.parse_ascii_db(w + '/cal/out.db')
def bb(g):
    k,d=g; xs=[p[0] for p in d] if k=='p' else [e[0] for e in d]+[e[2] for e in d]; return (min(xs)+max(xs))/2
for r in sorted(set(kl)|set(cal)):
    if not rx.search(r): continue
    a=collections.Counter(cellof(bb(g)/1000) for g in kl.get(r,[])); b=collections.Counter(cellof(bb(g)/1000) for g in cal.get(r,[]))
    if not a and not b: continue
    print('%-16s' % r, ' '.join('%s=%d|%d' % (c, a[c], b[c]) for c,_,_ in X+[('?',0,0)] if a[c] or b[c]))
