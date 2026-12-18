#!/usr/bin/env python3
"""O7 (contact) and O8 (overhang) warnings for a turned object (2.0.0-alpha.3, design 3.1-3.3; test t12). Warnings only: the build
never stops for them, and an object without rotate never gets one.
Run: python3 -I tests/test_orient_checks.py"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import check, done, run, obj, part, fil, strict_clean, EX, PLA

CUBE = os.path.join(EX, "cube20.stl")
ELL = os.path.join(EX, "ell.stl")
BEVEL = os.path.join(EX, "bevel20.stl")
O7 = ('object "cube": after the turn it stands on an edge or a point: about 0 mm2 lies on the plate (under 20 mm2). Studio refuses the '
      'slice (empty first layer), or the part can tip. Use support, a brim, or a flat face (a bevel) in the model.')
O8 = ('object "ell": after the turn about 400 mm2 of faces point down at less than 30 deg, and support is off. Add recipe = "support-tree" '
      'or turn on support. Not applied.')
OFF = "[settings]\nenable_support = false\n"


def lines(r, what):
    return [w for w in r["warnings"] if what in w]


cases = [
    ("cube20 [45, 0, 0] support off", OFF + fil(PLA) + obj(CUBE, "[45, 0, 0]"), 1, 0),
    ("ell [270, 0, 0] support off", OFF + fil(PLA) + obj(ELL, "[270, 0, 0]", name="ell"), 0, 1),
    ("ell [270, 0, 0] recipe support-tree", 'recipe = "support-tree"\n' + fil(PLA) + obj(ELL, "[270, 0, 0]", name="ell"), 0, 0),
    ("ell [270, 0, 0] support off, a support_enforcer part", OFF + fil(PLA) + obj(ELL, "[270, 0, 0]", name="ell",
                                                                               parts=part(CUBE, 1, "support_enforcer")), 0, 0),
    ("bevel20 [45, 0, 0] support off", OFF + fil(PLA) + obj(BEVEL, "[45, 0, 0]", name="bevel"), 0, 0),
    ("cube20 flat", OFF + fil(PLA) + obj(CUBE, None), 0, 0),
]
for name, text, n7, n8 in cases:
    r = run(text)
    check("t12 %s: builds (O7 and O8 never stop the build)" % name, r["ok"], r["text"])
    got7, got8 = lines(r, "after the turn it stands on"), lines(r, "of faces point down")
    check("t12 %s: %d O7 line(s)" % (name, n7), len(got7) == n7, got7)
    check("t12 %s: %d O8 line(s)" % (name, n8), len(got8) == n8, got8)
    if n7:
        check("t12 %s: the O7 text" % name, got7 == [O7], got7)
    if n8:
        check("t12 %s: the O8 text" % name, got8 == [O8], got8)
    if r["ok"]:
        good, bad = strict_clean(r["path"])
        check("t13 strict validator clean: t12 %s" % name, good, bad)
done()
