#!/usr/bin/env python3
"""The test graders read the source meshes and turn them as the builder does (2.0.0-alpha.3, design 7; test t18):
harness.part_ranges and support_check.faces on an ell turned [270, 0, 0] give the turned z ranges and the arm overhang at z 35.
Run: python3 -I tests/test_orient_graders.py"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import check, done, run, obj, fil, EX, PLA, H
import harness
import support_check
from bambu3mf.job import read_raw
from bambu3mf.mesh import read_mesh

ELL = os.path.join(EX, "ell.stl")
CUBE = os.path.join(EX, "cube20.stl")
r = run(fil(PLA, PLA) + obj(ELL, "[270, 0, 0]", name="ell") + obj(CUBE, None, name="flat").replace("filament = 1", "filament = 2"),
        name="graders")
check("t18 the ell [270, 0, 0] job builds", r["ok"], r["text"])
raw = read_raw(r["job"].path) if r["ok"] else {}
rng = harness.part_ranges(raw, H, read_mesh, 1) if r["ok"] else []
check("t18 part_ranges: the ell 0 to 40 mm, the flat cube 0 to 20 mm",
      sorted((s, round(a, 6), round(b, 6)) for s, a, b in rng) == [(1, 0.0, 40.0), (2, 0.0, 20.0)], rng)
if r["ok"]:
    f = support_check.faces(raw, H, r["path"], 0.2)
    ell = [x for x in f if x[0] == "ell"]
    down = ell[0][1] if ell else []
    check("t18 faces: the ell's one overhang is the arm at z 35, 20 x 20 mm",
          len(down) == 1 and abs(down[0][0] - 35.0) < 1e-6 and abs((down[0][1][2] - down[0][1][0]) - 20) < 1e-6
          and abs((down[0][1][3] - down[0][1][1]) - 20) < 1e-6, down)
    flat = [x for x in f if x[0] == "flat"]
    check("t18 faces: the flat cube has no overhang and its top at z 20", flat and not flat[0][1] and [z for z, _b in flat[0][2]] == [20.0], flat)
done()
