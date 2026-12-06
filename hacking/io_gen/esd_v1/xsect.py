import klayout.db as db, sys
ly=db.Layout(); ly.read(sys.argv[1]); c=ly.cell(sys.argv[2])
x0,y0,x1,y1=[float(v) for v in sys.argv[3].split(',')]
win=db.Region(db.DBox(x0,y0,x1,y1).to_itype(ly.dbu))
for nm,(l,d) in dict(AA=(2,1),PO=(41,1),CT=(72,1),SAB=(71,1),ESD1=(55,1),NP=(52,1),PP=(53,1),NW=(9,1),M1=(61,1)).items():
    i=ly.find_layer(l,d)
    if i is None: continue
    r=(db.Region(c.begin_shapes_rec(i)).merged()&win)
    xs=sorted(set((round(p.bbox().left*ly.dbu,3),round(p.bbox().right*ly.dbu,3)) for p in r.each()))
    print(nm, r.count(), xs[:40])
