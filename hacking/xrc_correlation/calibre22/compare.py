#!/usr/bin/env python3
"""Normalized Calibre xRC vs OpenRCX on demo_counter.
Calibre net C = wire + cell-internal pin C. Subtract per cell type pin C (standalone extraction of each cell)
for every instance pin on the net; compare the remainder with the OpenRCX D_NET total (same corner)."""
import re, sys, statistics as st, glob, os
S='/opt/ext/claude-scratch/snn'; LIB=glob.glob('/home/ckdur/Documents/SymbioticEDA/ics55/icsprout55-openpdk/icsprout55/libs.ref/ICsprout55_9TSVT_basic/cdl/ICsprout55_9TSVT_basic.cdl')[0]
def pex_nets(path, prefix):
    d={}; cur=None
    for l in open(path):
        m=re.match(r'\.subckt PM_%s%%(\S+)'%re.escape(prefix),l)
        if m: cur=m.group(1); d[cur]=0.0; continue
        if cur and l[:1]=='c': d[cur]+=float(l.split()[3].rstrip('f'))
    return d
pins={}
for l in open(LIB):
    if l.startswith('.SUBCKT'): p=l.split(); pins[p[1]]=p[2:]
inst=[]; buf=''
for l in open(f'{S}/counter_nf_body.cdl'):
    if l.startswith('+'): buf+=' '+l[1:].strip(); continue
    if buf: inst.append(buf)
    buf=l.strip() if l.startswith('X') else ''
if buf: inst.append(buf)
conn=[]
for l in inst:
    t=l.split(); cell=t[-1]
    if cell in pins: conn.append((cell,dict(zip(pins[cell],t[1:-1]))))
def spef(path):
    mp={}; d={}; unit=1e-12
    for l in open(path):
        if l.startswith('*C_UNIT'):
            v,u=l.split()[1:3]; unit=float(v)*{'PF':1e-12,'FF':1e-15}[u.upper()]
        m=re.match(r'\*(\d+) (\S+)$',l.strip())
        if m: mp[m.group(1)]=m.group(2)
        if l.startswith('*D_NET'):
            p=l.split(); n=p[1]; d[mp.get(n.lstrip('*'),n)]=float(p[2])*unit*1e15
    return d
corners={'TYP':'typ','Cworst':'cworst','Cbest':'cbest','RCbest':'rcbest','RCworst':'rcworst'}
for K,k in corners.items():
    cal=pex_nets(f'{S}/cal/counter_nf_{K}/distributed.dist.pex','counter')
    sp=spef(f'/opt/ext/claude-scratch/rcxval/etch/after/{k}.spef')
    spb=spef(f'/opt/ext/claude-scratch/rcxval/etch/before/{k}.spef')
    cellc={}
    for c in set(c for c,_ in conn):
        p=f'{S}/cal/cell_{c}_{K}/distributed.dist.pex'
        if os.path.exists(p): cellc[c]=pex_nets(p,c)
    intr={}
    for c,pm in conn:
        for pin,net in pm.items():
            if pin in ('VDD','VSS','VNW','VPW'): continue
            intr[net]=intr.get(net,0)+cellc.get(c,{}).get(pin,0)
    rows=[]
    for n in sp:
        if n in cal and n in intr:
            w=cal[n]-intr[n]
            if w>0.05: rows.append((n,cal[n],intr[n],w,sp[n],spb.get(n,0)))
    ea=[100*(r[4]/r[3]-1) for r in rows]; eb=[100*(r[5]/r[3]-1) for r in rows]
    print(f'{K:8s} nets {len(rows):2d}  wire C cal {sum(r[3] for r in rows):7.2f} fF  openrcx after {sum(r[4] for r in rows):7.2f} ({100*(sum(r[4] for r in rows)/sum(r[3] for r in rows)-1):+5.1f}%) before {sum(r[5] for r in rows):7.2f} ({100*(sum(r[5] for r in rows)/sum(r[3] for r in rows)-1):+5.1f}%)  median per net after {st.median(ea):+5.1f}% before {st.median(eb):+5.1f}%')
    if K=='TYP':
        for r in sorted(rows,key=lambda r:-r[3])[:8]: print('   %-14s cal %7.3f intr %7.3f wire %7.3f  openrcx %7.3f'%r[:5])
