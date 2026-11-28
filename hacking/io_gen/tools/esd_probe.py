"""Experiment only (never used for the cells): copy of a cell with ESDIOE (232/12) over its
iovss part (y < 148.5 um), to see which ESD MOS rules (ESDN_* / ESDP_*) the clamps would
fail if they were declared ESD devices. klayout -b -r esd_probe.py -rd gds=IN -rd cell=C -rd out=OUT"""
import pya
ly = pya.Layout()
ly.read(gds)
c = ly.cell(cell)
b = c.dbbox()
c.shapes(ly.layer(232, 12)).insert(pya.DBox(b.left, 0, b.right, 148.5))
ly.write(out)
