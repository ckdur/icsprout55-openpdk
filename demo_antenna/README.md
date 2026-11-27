# demo_antenna

Antenna check and repair on purpose: 8 inputs on the west edge of a 4000 x 200 um die drive
minimum inverters (`INVX0P5_9TSVT` of the default 9-track library, instantiated) without port buffers or resizer repairs, the
outputs leave on the east edge. The long input wires (no diffusion on the net until a diode is
added) exceed the cumulative metal / gate area limit of the vendor antenna runset (AR_5_10, 5000).
The placer puts the inverters near the middle, so the nets are about half the die long: with the
`INVX0P5_9TSVT` gate (0.0318 um2) a 3000 um die gave ratio 4700, under the limit (no violation even
without repair).

```bash
bash run.sh            # repair on: OpenROAD repair_antennas inserts ANTENNAX1_9TSVT diodes
bash run.sh norepair   # RUN_ANTENNA_REPAIR=0, DRT_ANTENNA_REPAIR_ITERS=0: the violations stay
```

What it checks (tech LEF antenna rules from `hacking/svrf2klayout/ant2lef.py`, cell and diode pin
data from the vendor 9-track LEF and its liberty):
OpenROAD check_antennas and the KLayout antenna deck (`KLayout.Antenna`) must agree, before and
after repair, and the diodes must pass LVS (Netgen and KLayout).
