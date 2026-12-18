#!/usr/bin/env python3
"""Summary lines of a turned object (2.0.0-alpha.3, design 6.1, 6.2; test t16): the "turned ... was" line in the console and in
summary.md, the height sentence once, and in summary.md the FEA handoff block of each turned object (file names only).
Run: python3 -I tests/test_orient_summary.py"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import check, done, run, obj, fil, EX, PLA, summary
import bambu3mf

BEVEL = os.path.join(EX, "bevel20.stl")
CUBE = os.path.join(EX, "cube20.stl")
TURNED = "turned X 45, Y 0, Z 0 deg (X, then Y, then Z); was 20 x 20 x 20 mm"
HEIGHT = "Height ranges and layer G-code z values count from the plate after the turn."
FEA = """[orientation."holder"]
mesh = ["bevel20.stl"]
units = "mm"
rotate_deg = [45, 0, 0]
order = "X, then Y, then Z, about the fixed plate axes (R = Rz Ry Rx)"
matrix = [1, 0, 0,  0, 0.707106781, -0.707106781,  0, 0.707106781, 0.707106781]
build_dir_in_mesh = [0, 0.707106781, 0.707106781]
size_on_plate_mm = [20, 28.284, 24.042]
layer_height = 0.2
filament = { slot = 1, type = "PLA" }
builder = "%s"
""" % bambu3mf.__version__

def under(text, name):
    """The turned line is there once, on the line right after the one that names the object."""
    ls = text.splitlines()
    at = [k for k, l in enumerate(ls) if TURNED in l]
    return len(at) == 1 and name in ls[at[0] - 1]


r = run(fil(PLA) + obj(BEVEL, "[45, 0, 0]", name="holder") + obj(CUBE, None, name="flat"))
check("t16 builds", r["ok"], r["text"])
if r["ok"]:
    con = summary.format_summary(r["job"], r["s"])
    md = summary.format_summary_md(r["job"], r["s"])
    check("t16 console: the turned line once, right under the holder's plate line", under(con, "plate 1: holder x1"), con)
    check("t16 console: the height sentence once", con.count(HEIGHT) == 1, con)
    obj_md = md.split("## Objects and parts", 1)[-1].split("\n## ", 1)[0]
    check("t16 summary.md: the turned line under the holder in ## Objects and parts", under(obj_md, "- holder: plate 1"), obj_md)
    check("t16 summary.md: the height sentence once", md.count(HEIGHT) == 1, md)
    ori = md.split("## Orientation", 1)[-1] if "## Orientation" in md else ""
    check("t16 summary.md: ## Orientation after ## Support or before ## Layer G-code",
          bool(ori) and md.index("## Orientation") < md.index("## Layer G-code"), md)
    check("t16 summary.md: the FEA block of 6.2 for bevel20 [45, 0, 0]", FEA in ori, ori[:1200])
    check("t16 the flat object gets no block and no turned line", '[orientation."flat"]' not in md and con.count("turned X") == 1)
    check("t16 file names only, never full paths", os.path.dirname(BEVEL) not in md)
SHELF = os.path.join(EX, "shelf.stl")
r = run('recipe = "support-tree"\n' + fil(PLA) + obj(SHELF, "[0, 0, 90]", name="shelf"))
check("t16 support job builds", r["ok"], r["text"])
if r["ok"]:
    md = summary.format_summary_md(r["job"], r["s"])
    check("t16 summary.md with support lines: ## Support, then ## Orientation",
          "## Support" in md and "## Orientation" in md and md.index("## Support") < md.index("## Orientation"), md)
r = run(fil(PLA) + obj(CUBE, None, name="flat"))
if r["ok"]:
    con = summary.format_summary(r["job"], r["s"])
    md = summary.format_summary_md(r["job"], r["s"])
    check("t16 a job without rotate: no turned line, no height sentence, no FEA block",
          "turned X" not in con + md and HEIGHT not in con + md and "[orientation." not in md)
done()
