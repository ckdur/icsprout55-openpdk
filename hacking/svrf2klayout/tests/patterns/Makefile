# Minimal patterns where Calibre and the KLayout DRC deck still differ (see README.md).
#   make            build patterns.gds, run both tools, print the per pattern table
#   make klayout    KLayout only (DRC=<deck> to use another deck)
#   make calibre    Calibre only (needs ". 616cad", done by calibre_run.py)
#   make table      table of the last runs
#   make clean
PY  ?= python3
DRC ?= ../../../../icsprout55/libs.tech/klayout/tech/ics55.drc

all: patterns.gds klayout calibre table

patterns.gds: patterns.json patterns.py
	$(PY) patterns.py gds

klayout: patterns.gds
	$(PY) patterns.py klayout --drc $(DRC)

calibre: patterns.gds
	$(PY) patterns.py calibre

table:
	$(PY) patterns.py table

clean:
	rm -rf work

.PHONY: all klayout calibre table clean
