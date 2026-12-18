#!/usr/bin/env python3
"""The orientation hint (2.0.0-alpha.3, design 5.1, 5.3; test t14): one hint: line per job at most, for a tall thin part, in a job with
no rotate key. It names the lay-down turn and the strength across layers from scripts/bambu3mf/data/strength.json. Never 45 deg.
Run: python3 -I tests/test_orient_hint.py"""
import os
import struct
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import check, done, run, obj, fil, EX, TMP, PLA, summary

ARM = os.path.join(EX, "arm.stl")
TOWER = '[temperature_tower]\nshape = "calibration"\n'


def hints(r):
    if not r["ok"]:
        return ["(not built: %s)" % r["text"][:200]]
    return [l.strip() for l in summary.format_summary(r["job"], r["s"]).splitlines() if l.strip().startswith("hint: object")]


def arm(preset, rot=None, name="arm"):
    return fil(preset) + obj(ARM, rot, name=name)


r = run(arm(PLA))
h = hints(r)
check("t14 arm (PLA), no rotate: one line", len(h) == 1, h)
check("t14 arm (PLA): the text", h == ['hint: object "arm" stands 80 mm tall on a 10 x 12 mm base. A pull or bend along its length loads the '
                                      'layer bonds: across layers PLA keeps about 55 to 67 % of its in-plane strength in maker tests [C1, C2]. '
                                      'If it carries load, lay it down with rotate = [0, 90, 0]. Not applied.'], h)
check("t14 the hint never names 45 deg", not any("45" in x for x in h), h)
if r["ok"]:
    md = summary.format_summary_md(r["job"], r["s"])
    check("t14 summary.md: the hint under ## Orientation", "## Orientation" in md and "- " + h[0] in md.split("## Orientation", 1)[-1], md[-600:])
    check("t14 the hint is not a warning", not any("hint: object" in w for w in r["warnings"]), r["warnings"])

r = run(fil(PLA) + obj(ARM, None, name="arm1") + obj(ARM, None, name="arm2"))
check("t14 two arms: one line", len(hints(r)) == 1, hints(r))
r = run(arm(PLA, "[0, 0, 0]"))
check("t14 arm with rotate = [0, 0, 0]: no line", hints(r) == [], hints(r))

GENERIC = "across layers %s keeps about 29 to 67 %% of its in-plane strength in maker tests [C1, C2] (no maker data for %s)."
FIBRE = "Fibres do not help across layers."
for preset, typ in (("Bambu PETG-CF @BBL X1C 0.4 nozzle", "PETG-CF"), ("Bambu PA-CF @BBL X1C", "PA-CF"), ("Bambu PA6-CF @BBL X1C", "PA6-CF")):
    h = hints(run(arm(preset)))
    check("t14 %s arm: generic range, 'no maker data', fibre sentence" % typ,
          len(h) == 1 and (GENERIC % (typ, typ)) in h[0] and FIBRE in h[0], h)

# ASA: the C2 row only
h = hints(run(arm("Bambu ASA @BBL X1C 0.4 nozzle")))
check("t14 ASA arm: 29 to 35 %, [C2]", len(h) == 1 and "ASA keeps about 29 to 35 % of its in-plane strength in maker tests [C2]." in h[0], h)

r = run(fil(PLA) + TOWER)
check("t14 calibration tower job: no line", r["ok"] and hints(r) == [], hints(r))

# lay-down axis: w > d gives [90, 0, 0]
def bar(path, x, y, z):
    V = [(0, 0, 0), (x, 0, 0), (x, y, 0), (0, y, 0), (0, 0, z), (x, 0, z), (x, y, z), (0, y, z)]
    F = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    with open(path, "wb") as f:
        f.write(b"\0" * 80 + struct.pack("<I", len(F)))
        for t in F:
            f.write(struct.pack("<3f", 0, 0, 0) + b"".join(struct.pack("<3f", *V[i]) for i in t) + b"\0\0")
    return path


wide = bar(os.path.join(TMP, "wide.stl"), 12, 10, 60)
h = hints(run(fil(PLA) + obj(wide, None, name="post")))
check("t14 12 x 10 base (w > d): lay down with rotate = [90, 0, 0]", len(h) == 1 and "rotate = [90, 0, 0]" in h[0], h)
low = bar(os.path.join(TMP, "low.stl"), 10, 12, 19.9)
check("t14 under 20 mm tall: no line", hints(run(fil(PLA) + obj(low, None, name="low"))) == [])
stub = bar(os.path.join(TMP, "stub.stl"), 10, 12, 39.9)
check("t14 under 4 x the smaller base side: no line", hints(run(fil(PLA) + obj(stub, None, name="stub"))) == [])

# fit: a 240 mm arm on a bed whose first lay-down axis is too short (the P1S bed is square, so the bed is narrowed in the config)
from bambu3mf import orient                                  # noqa: E402
long_ = bar(os.path.join(TMP, "long.stl"), 10, 12, 240)
r = run(fil(PLA) + obj(long_, None, name="long"))
if r["ok"]:
    cfg = dict(r["s"].config)
    cfg["printable_area"] = ["0x0", "200x0", "200x256", "0x256"]           # X too short for 240: [0, 90, 0] does not fit
    h = orient.hint(r["job"], r["s"].objects, cfg)
    check("t14 first axis does not fit: the other axis", h is not None and "rotate = [90, 0, 0]" in h, h)
    cfg["printable_area"] = ["0x0", "200x0", "200x200", "0x200"]
    check("t14 no axis fits: no line", orient.hint(r["job"], r["s"].objects, cfg) is None)
else:
    check("t14 240 mm arm builds", False, r["text"])
done()
