#!/usr/bin/env python3
"""Tables from sim/run_sim.py results: python3 sim/summarize.py OUTDIR/sim/results.txt"""
import re
import sys
from collections import defaultdict

rows = {}
for line in open(sys.argv[1]):
    t = line.split()
    rows[t[0]] = dict(x.split("=", 1) for x in t[1:] if "=" in x)


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


errors = [k for k, v in rows.items() if "error" in v or not v]
print(f"{len(rows)} simulations, {len(errors)} without result: {errors[:8]}")

# drive: per cell, per corner
print("\n## Output drive (IOL at pad 0.4 V output low, IOH at pad 2.4 V output high; mA)")
print("| cell | " + " | ".join(["tt 25C", "tt -40C", "tt 125C", "ss 125C (1.08/2.97 V)",
                                  "ff -40C (1.32/3.63 V)", "fnsp", "snfp"]) + " |")
print("|---" * 8 + "|")
order = ["tt_25", "tt_-40", "tt_125", "ss_125", "ff_-40", "fnsp_25", "snfp_25"]
cells = sorted({k.split("_")[1] for k in rows if k.startswith("drive_")},
               key=lambda c: (c.rstrip("mA0123456789"), int(re.sub(r"\D", "", c) or 0)))
for c in cells:
    cols = []
    for k in order:
        r = rows.get(f"drive_{c}_{k}", {})
        iol, ioh = f(r.get("iol_0v4")), f(r.get("ioh_2v4"))
        cols.append("-" if iol is None else f"{iol*1e3:.1f} / {ioh*1e3:.1f}")
    print(f"| {c} | " + " | ".join(cols) + " |")

print("\n## Transient into 10 pF (tr / tf 10-90 %, tpd rise / fall; ns), VOH / VOL reached")
print("| cell | tt 25C | ss 125C | ff -40C | worst VOH / VOL over all corners |")
print("|---|---|---|---|---|")
for c in cells:
    cols = []
    for k in ("tt_25", "ss_125", "ff_-40"):
        r = rows.get(f"tran_{c}_{k}", {})
        v = [f(r.get(x)) for x in ("tr", "tf", "tplh", "tphl")]
        cols.append("-" if None in v else "{:.2f} / {:.2f}, {:.2f} / {:.2f}".format(*(x*1e9 for x in v)))
    vh, vl = [], []
    for k, r in rows.items():
        if k.startswith(f"tran_{c}_"):
            vio = 2.97 if "_ss_" in k else 3.63 if "_ff_" in k else 3.3
            if f(r.get("vhigh")) is not None:
                vh.append(f(r["vhigh"]) - vio)
                vl.append(f(r["vlow"]))
    cols.append(f"VIO{min(vh):+.3f} / {max(vl):.3f} V" if vh else "-")
    print(f"| {c} | " + " | ".join(cols) + " |")

print("\n## Disabled output leakage (pad at 0 V / at IOVDD; worst over corners)")
leak = defaultdict(float)
for k, r in rows.items():
    if k.startswith("hiz_"):
        c = k.split("_")[1]
        for x in ("ileak_pad0", "ileak_padvio", "ileak_padvio_c2p1"):
            if f(r.get(x)) is not None:
                leak[c] = max(leak[c], abs(f(r[x])))
for c in sorted(leak):
    print(f"- {c}: {leak[c]*1e9:.3g} nA")


def u(v, scale=1e6, fmt="{:.3g}"):
    v = f(v)
    return "-" if v is None else fmt.format(v*scale)


print("\n## Input threshold (DC sweep; V): VT = pad voltage where p2c crosses VDD/2 (up / down);"
      " VIL / VIH = pad voltage where p2c reaches 10 % / 90 % of VDD (rising pad)")
print("| cell | corner | VT up | VT down | VIL (10 %) | VIH (90 %) |")
print("|---|---|---|---|---|---|")
for k in sorted(rows):
    if k.startswith("vin_"):
        r = rows[k]
        _, c, *corner = k.split("_")
        print(f"| {c} | {'_'.join(corner)} | {r.get('vth_up','-')} | {r.get('vth_down','-')} | "
              f"{r.get('vil_p2c10','-')} | {r.get('vih_p2c90','-')} |")

print("\n## Input static currents (uA) at pad 0 / 0.8 / 2.0 V / IOVDD: I(IOVDD), I(VDD), I(pad)")
print("| cell | corner | I(IOVDD) | I(VDD) | I(pad) |")
print("|---|---|---|---|---|")
for k in sorted(rows):
    if k.startswith("vin_"):
        r = rows[k]
        _, c, *corner = k.split("_")
        tags = ("0v0", "0v8", "2v0", "vio")
        print(f"| {c} | {'_'.join(corner)} | " + " / ".join(u(r.get(f'iio_at_{t}')) for t in tags)
              + " | " + " / ".join(u(r.get(f'ivdd_at_{t}')) for t in tags)
              + " | " + " / ".join(u(r.get(f'ipad_at_{t}')) for t in tags) + " |")

print("\n## Input delay pad -> p2c (pad edges 1 ns, 10 fF on p2c; ns, rise / fall)")
print("| cell | corner | tpd rise | tpd fall |")
print("|---|---|---|---|")
for k in sorted(rows):
    if k.startswith("vdel_"):
        r = rows[k]
        _, c, *corner = k.split("_")
        print(f"| {c} | {'_'.join(corner)} | {u(r.get('in_tplh'), 1e9, '{:.3f}')} | "
              f"{u(r.get('in_tphl'), 1e9, '{:.3f}')} |")

print("\n## Power sequencing (tt 25C, DC operating point; one supply at 0 V; currents in uA "
      "(I(pad) > 0: into the pad from the source), pad at 0 / 0.8 / 2.0 / 3.3 V)")
print("| cell | off | I(vdd) | I(iovdd) | I(pad) | p2c (V) |")
print("|---|---|---|---|---|---|")
for k in sorted(rows):
    if k.startswith("seq_"):
        r = rows[k]
        _, c, off = k.split("_")
        tags = ("pad0", "pad0v8", "pad2v0", "padhigh")
        p2c = " / ".join(u(r.get(f"p2c_{t}"), 1, "{:.2f}") for t in tags) if "p2c_pad0" in r else "-"
        print(f"| {c} | {off} | " + " | ".join(" / ".join(u(r.get(f"{q}_{t}")) for t in tags)
                                            for q in ("ivdd", "iio", "ipad")) + f" | {p2c} |")

print("\n## LevelUp latches with VDD = 0, IOVDD = 3.3 V (tt 25C)")
print("DC operating point (no initial condition): node voltages of the cross coupled pair")
print("| cell | ngate LU lvld / lvld_n | pgate LU lvld / lvld_n | ngate / pgate | pad open | I(IOVDD) uA |")
print("|---|---|---|---|---|---|")
for k in sorted(rows):
    if k.startswith("latchop_"):
        r = rows[k]
        c = k.split("_", 1)[1]
        print(f"| {c} | {u(r.get('ngate_lvld'),1,'{:.2f}')} / {u(r.get('ngate_lvld_n'),1,'{:.2f}')} | "
              f"{u(r.get('pgate_lvld'),1,'{:.2f}')} / {u(r.get('pgate_lvld_n'),1,'{:.2f}')} | "
              f"{u(r.get('ngate'),1,'{:.2f}')} / {u(r.get('pgate'),1,'{:.2f}')} | "
              f"{u(r.get('vpad_open'),1,'{:.2f}')} | {u(r.get('iio'))} |")
print("\nForced latch states (.ic, 10 us transient; I(IOVDD) averaged over 9 .. 10 us): I(IOVDD) in uA for pad open / pad at 0 V /"
      " pad at 3.3 V; pad voltage when open")
print("(held: the forced state is still there at the end (no power-on control); with the power-on"
      " control every state must end in Hi-Z: end ngate / pgate, worst over the three pad cases;"
      " peak: largest I(IOVDD) while the forced state decays)")
print("| cell | state (ngate, pgate) | I(IOVDD) open / 0 V / 3.3 V | I into pad 0 V / 3.3 V | pad open (V) | held | end ngate / pgate (V) | peak I(IOVDD) mA |")
print("|---|---|---|---|---|---|---|---|")
for k in sorted(rows):
    if k.startswith("latchic_") and k.endswith("_open"):
        base = k[:-len("_open")]
        _, c, *st = base.split("_")
        st = "_".join(st)
        ro, r0, rh = rows[k], rows.get(base + "_pad0", {}), rows.get(base + "_padhigh", {})
        exp = {"hiz": (0, 1), "drive_low": (1, 1), "drive_high": (0, 0), "crowbar": (1, 0)}[st]
        held = all(abs((f(r.get("ngate")) or 0) - 3.3*exp[0]) < 0.3 and
                   abs((f(r.get("pgate")) or 0) - 3.3*exp[1]) < 0.3 for r in (ro, r0, rh))
        print(f"| {c} | {st} ({'H' if exp[0] else 'L'}, {'H' if exp[1] else 'L'}) | "
              f"{u(ro.get('iio'))} / {u(r0.get('iio'))} / {u(rh.get('iio'))} | "
              f"{u(r0.get('ipad_into_pad'))} / {u(rh.get('ipad_into_pad'))} | "
              f"{u(ro.get('vpad'),1,'{:.2f}')} | {'yes' if held else 'NO'} | "
              f"{max(abs(f(r.get('ngate')) or 0) for r in (ro, r0, rh)):.2f} / "
              f"{min(f(r.get('pgate')) or 0 for r in (ro, r0, rh)):.2f} | "
              f"{u(max((f(r.get('iio_peak')) or 0) for r in (ro, r0, rh)), 1e3, '{:.2f}')} |")
print("\nSupply ramps (1 us ramps, 1 us apart; pad 10 pF + 100 kohm to IOVSS, c2p = c2p_en = 0):"
      " gates / pad / I(IOVDD) at 2.9 us (only the first supply on, or only the second left),"
      " peak I(IOVDD), gates at the end")
print("| cell | order | ngate / pgate (V) | pad (V) | I(IOVDD) uA | peak I(IOVDD) uA | end ngate / pgate |")
print("|---|---|---|---|---|---|---|")
for k in sorted(rows):
    if k.startswith("ramp_"):
        r = rows[k]
        _, c, *o = k.split("_")
        print(f"| {c} | {'_'.join(o)} | {u(r.get('window_ngate'),1,'{:.2f}')} / {u(r.get('window_pgate'),1,'{:.2f}')} | "
              f"{u(r.get('window_vpad'),1,'{:.2f}')} | {u(r.get('window_iio'))} | {u(r.get('peak_iio'))} | "
              f"{u(r.get('end_ngate'),1,'{:.2f}')} / {u(r.get('end_pgate'),1,'{:.2f}')} |")

if any(k.startswith("poc") for k in rows):
    print("\n## Power-on control (patch 0016)")
    print("\nVDD ramp up from each forced latch state (tt 25C; IOVDD 3.3 V, VDD = 0 until 3 us,"
          " ramp 3 .. 4 us, c2p = 0 then VDD at 6 us): gates before the ramp (worst of pad open /"
          " 0 V / 3.3 V), I(IOVDD) before the ramp, gates with c2p = 0 / c2p = 1 after it, VDD where"
          " the forcing is released (ngate rises), peak I(IOVDD) during the ramp")
    print("| cell | state | before: ngate / pgate (V) | I(IOVDD) uA open / 0 V / 3.3 V | after, c2p 0: ngate / pgate | c2p 1: ngate / pgate | release VDD (V) | peak I(IOVDD) uA |")
    print("|---|---|---|---|---|---|---|---|")
    for k in sorted(rows):
        if k.startswith("pocup_") and k.endswith("_open"):
            base = k[:-len("_open")]
            _, c, *st = base.split("_")
            rs = [rows.get(base + x, {}) for x in ("_open", "_pad0", "_padhigh")]
            r = rs[0]
            print(f"| {c} | {'_'.join(st)} | {max(abs(f(x.get('off_ngate')) or 0) for x in rs):.2f} / "
                  f"{min(f(x.get('off_pgate')) or 0 for x in rs):.2f} | "
                  + " / ".join(u(x.get('off_iio'), 1e6, '{:.2g}') for x in rs)
                  + f" | {u(r.get('low_ngate'),1,'{:.2f}')} / {u(r.get('low_pgate'),1,'{:.2f}')} | "
                  f"{u(r.get('high_ngate'),1,'{:.2f}')} / {u(r.get('high_pgate'),1,'{:.2f}')} | "
                  f"{u(r.get('vdd_release'),1,'{:.2f}')} | "
                  f"{max(f(x.get('ramp_peak_iio')) or 0 for x in rs)*1e6:.0f} |")
    print("\nVDD ramp down with the output driving (tt 25C; VDD 2 -> 3 us, IOVDD on; pad 10 pF +"
          " 100 kohm): gates driving, gates at the end, pad at the end, I(IOVDD) at the end, VDD"
          " where the driving gate is released")
    print("| cell | drive | on: ngate / pgate | end: ngate / pgate | pad end (V) | I(IOVDD) end uA | release VDD (V) | peak I(IOVDD) uA |")
    print("|---|---|---|---|---|---|---|---|")
    for k in sorted(rows):
        if k.startswith("pocdown_"):
            r = rows[k]
            _, c, drv = k.split("_")
            print(f"| {c} | {drv} | {u(r.get('on_ngate'),1,'{:.2f}')} / {u(r.get('on_pgate'),1,'{:.2f}')} | "
                  f"{u(r.get('off_ngate'),1,'{:.2f}')} / {u(r.get('off_pgate'),1,'{:.2f}')} | "
                  f"{u(r.get('off_vpad'),1,'{:.2f}')} | {u(r.get('off_iio'), 1e6, '{:.2g}')} | "
                  f"{u(r.get('vdd_release'),1,'{:.2f}')} | {u(r.get('ramp_peak_iio'), 1e6, '{:.0f}')} |")
    print("\nDC per corner (pad open): static I(IOVDD) with VDD on, output driving low / high (includes"
          " the VDD detector; the cell without power-on control: < 0.01 uA); VDD threshold where the"
          " output is forced off when VDD is swept down (drive low / drive high)")
    print("| cell | corner | I(IOVDD) uA low / high | I(VDD) uA low / high | VDD threshold low / high (V) |")
    print("|---|---|---|---|---|")
    keys = sorted({k.rsplit("_", 1)[0] for k in rows if k.startswith("pocthr_")})
    for k in keys:
        lo, hi = rows.get(k + "_low", {}), rows.get(k + "_high", {})
        _, c, *corner = k.split("_")
        print(f"| {c} | {'_'.join(corner)} | {u(lo.get('on_iio'))} / {u(hi.get('on_iio'))} | "
              f"{u(lo.get('on_ivdd'))} / {u(hi.get('on_ivdd'))} | "
              f"{u(lo.get('vdd_thr'),1,'{:.2f}')} / {u(hi.get('vdd_thr'),1,'{:.2f}')} |")
