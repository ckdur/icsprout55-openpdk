"""Measure MOS finger structure, SAB ballast, ESD implant, guard ring distance and diodes
per cell of an IO GDS. measure.py GDS CELL[,CELL..] [min_gate_w_um]
Only measured numbers are printed (no geometry is written)."""
import klayout.db as db, sys, collections
ly = db.Layout(); ly.read(sys.argv[1])
cells = sys.argv[2].split(',')
minw = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
u = ly.dbu
def R(c, l, d):
    i = ly.find_layer(l, d)
    return db.Region() if i is None else db.Region(c.begin_shapes_rec(i)).merged()
def um(x): return round(x * u, 3)
for cn in cells:
    c = ly.cell(cn)
    AA, PO, CT, SAB, ESD, NP, PP, NW, TG, DIO = (R(c, *x) for x in
        [(2,1),(41,1),(72,1),(71,1),(55,1),(52,1),(53,1),(9,1),(28,1),(191,12)])
    gates = (AA & PO)
    print('=' * 8, cn, 'bbox', c.dbbox())
    taps = AA.not_interacting(PO)
    ptap = (taps & PP) - NW; ntap = (taps & NP) & NW
    tot = collections.Counter()
    for aa in AA.each():
        ar = db.Region(aa)
        g = gates & ar
        if g.is_empty(): continue
        gl = [p.bbox() for p in g.each()]
        vert = sum(1 for b in gl if b.height() >= b.width()) >= len(gl) / 2
        Ws = [b.height() if vert else b.width() for b in gl]
        Ls = [b.width() if vert else b.height() for b in gl]
        if max(Ws) * u < minw: continue
        isn = (ar & NP).area() >= (ar & PP).area()
        hv = not (ar & TG).is_empty()
        sd = (ar - PO)
        pieces = sorted([p.bbox() for p in sd.each()], key=lambda b: (b.left, b.bottom) if vert else (b.bottom, b.left))
        drains = []; sources = []
        for b in pieces:
            pr = db.Region(b) & ar
            has_esd = not (pr & ESD).is_empty()
            sabfrac = (pr & SAB).area() / max(1, pr.area())
            (drains if (has_esd or sabfrac > 0.25) else sources).append((b, pr, has_esd, sabfrac))
        kind = ('N' if isn else 'P') + ('hv' if hv else 'lv')
        bb = aa.bbox()
        print(' MOS %s AA %s: fingers %d, W %s um, L %s um, totW %.1f um, drains %d sources %d, edge diffusions: %s / %s' % (
            kind, bb.to_dtype(u), len(gl), sorted(set(um(w) for w in Ws)), sorted(set(um(l) for l in Ls)),
            sum(Ws) * u, len(drains), len(sources),
            'D' if pieces and any(pieces[0] == d[0] for d in drains) else 'S',
            'D' if pieces and any(pieces[-1] == d[0] for d in drains) else 'S'))
        tot[kind] += sum(Ws) * u
        def along(b):  # (lo, hi) along L direction
            return (b.left, b.right) if vert else (b.bottom, b.top)
        def across(b):
            return (b.bottom, b.top) if vert else (b.left, b.right)
        stats = collections.defaultdict(set)
        for b, pr, has_esd, sabfrac in drains:
            lo, hi = along(b)
            stats['drain_len'].add(um(hi - lo))
            win = (pr - SAB)  # silicided window(s) in the drain
            for w in win.each():
                wl, wh = along(w.bbox()); stats['SAB_gate_to_window(ballast)'].add(um(min(wl - lo, hi - wh)))
                stats['window_len'].add(um(wh - wl))
            # SAB overlap of the gate: SAB beyond the drain edge into the gate
            sab_here = SAB.interacting(pr)
            for s in sab_here.each():
                sl, sh = along(s.bbox())
                stats['SAB_over_gate'].add(um(max(lo - sl, sh - hi)))
            cts = CT & pr
            if not cts.is_empty():
                stats['drain_CT_to_gate'].add(um(min(min(along(x.bbox())[0] - lo, hi - along(x.bbox())[1]) for x in cts.each())))
                stats['drain_CT_count'].add(cts.count())
            e = ESD & pr
            if not e.is_empty():
                for x in e.each():
                    el, eh = along(x.bbox()); stats['ESD1_to_gate'].add(um(min(el - lo, hi - eh)))
                    stats['ESD1_width_L'].add(um(eh - el))
                    al, ah = across(x.bbox()); bl, bh = across(b); stats['ESD1_inset_from_AA_end'].add(um(min(al - bl, bh - ah)))
            ESDf = ESD.interacting(pr)
            for x in ESDf.each():
                xl, xh = across(x.bbox()); bl, bh = across(bb)
                stats['ESD1_vs_AA_end(+inside)'].add(um(min(xl - bl, bh - xh)))
        for b, pr, *_ in sources:
            lo, hi = along(b)
            stats['source_len'].add(um(hi - lo))
            cts = CT & pr
            if not cts.is_empty():
                stats['source_CT_to_gate'].add(um(min(min(along(x.bbox())[0] - lo, hi - along(x.bbox())[1]) for x in cts.each())))
                al, ah = across(bb)
                stats['source_CT_to_AA_end'].add(um(min(min(across(x.bbox())[0] - al, ah - across(x.bbox())[1]) for x in cts.each())))
                stats['source_CT_count'].add(cts.count())
            if not (pr & SAB).is_empty(): stats['source_has_SAB'].add(True)
        for k in sorted(stats):
            v = sorted(stats[k]); print('    %-28s %s' % (k, v if len(v) < 8 else '%s .. %s (%d values)' % (v[0], v[-1], len(v))))
        # guard rings: nearest tap of bulk type and of the other type
        for nm, tp in (('p-tap', ptap), ('n-tap', ntap)):
            near = tp.interacting(db.Region(bb.enlarged(40000, 40000)))
            if near.is_empty(): print('    %s: none within 40 um' % nm); continue
            d = min(max(max(t.bbox().left - bb.right, bb.left - t.bbox().right), max(t.bbox().bottom - bb.top, bb.bottom - t.bbox().top)) if not t.bbox().overlaps(bb) else
                    min(abs(t.bbox().left - bb.left), abs(bb.right - t.bbox().right), abs(t.bbox().bottom - bb.bottom), abs(bb.top - t.bbox().top), 10**9)
                    for t in near.each())
            ring = any(t.holes() > 0 and t.bbox().contains(bb.center()) for t in near.each())
            # inner distance AA edge to ring hole edge
            inner = None
            for t in near.each():
                for hi_ in range(t.holes()):
                    h = db.Polygon(list(t.each_point_hole(hi_))).bbox()
                    if h.contains(bb.center()):
                        inner = um(min(bb.left - h.left, h.right - bb.right, bb.bottom - h.bottom, h.top - bb.top))
            print('    %s: ring around=%s, AA to ring-hole edge %s um, ring widths %s' % (nm, ring, inner,
                  sorted(set(um(min(t.bbox().width(), t.bbox().height())) for t in near.each() if t.holes() == 0))[:6]))
    for k, v in tot.items(): print(' total W %s (W >= %g um blocks): %.1f um' % (k, minw, v))
    if not DIO.is_empty():
        da = collections.Counter()
        for dm in DIO.each():
            a = AA & db.Region(dm)
            t = 'p+/nw' if not (a & PP & NW).is_empty() else 'n+/pw'
            for p in a.each():
                da[(t, um(p.bbox().width()), um(p.bbox().height()), round(p.area()*u*u,3), round(p.perimeter()*u,3))] += 1
        for k, n in sorted(da.items()): print(' DIODE %s %sx%s um area %s um2 perim %s um  x%d' % (k[0], k[1], k[2], k[3], k[4], n))
