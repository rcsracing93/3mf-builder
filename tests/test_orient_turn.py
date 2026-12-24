#!/usr/bin/env python3
"""The turn (2.0.0-alpha.3, design 2; tests t2-t8, t10, t11, t13). The builder turns the mesh, X first, then Y, then Z, about the
fixed plate axes; the size check, the drop to the bed, the plate fit, R41 and R37 all read the turned mesh; the cache key holds the turn.
t13: the strict validator finds no error and no warning in every file built here.
Run: python3 -I tests/test_orient_turn.py"""
import math
import os
import re
import sys
import zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import (check, done, run, obj, part, fil, size, strict_clean, EX, TD, PLA, package)

CUBE = os.path.join(EX, "cube20.stl")
BEVEL = os.path.join(EX, "bevel20.stl")
ELL = os.path.join(EX, "ell.stl")
ARM = os.path.join(EX, "arm.stl")
built = []


def ok(r, name):
    check(name + ": builds", r["ok"], r["text"])
    if r["ok"]:
        built.append((name, r["path"]))
    return r["ok"]


def near(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def item_z(path):
    root = zipfile.ZipFile(path).read("3D/3dmodel.model").decode()
    return [float(m.group(1).split()[11]) for m in re.finditer(r'<item [^>]*transform="([^"]+)"', root)]


R2 = 20 * math.sqrt(2)
# ---- t2: cube20 [45, 0, 0] ----------------------------------------------------------------------------------------------
r = run(fil(PLA) + obj(CUBE, "[45, 0, 0]"))
if ok(r, "t2 cube20 [45, 0, 0]"):
    check("t2 size 20 x 28.2843 x 28.2843 (1e-4)", near(size(r), (20, R2, R2), 1e-4), size(r))
    check("t2 item Z 14.1421", near(item_z(r["path"]), [R2 / 2], 1e-4), item_z(r["path"]))
    from bambu3mf import validate
    rep = validate.Report()
    lows = [i["bbox"][0][2] for i in validate.instances(validate.Pkg(r["path"], rep), rep)[0]]
    check("t2 validator instance box: lowest point 0 (1e-5)", lows and all(isinstance(z, float) and abs(z) < 1e-5 for z in lows), lows)

# ---- t3: ell [90, 0, 0] and [270, 0, 0] -----------------------------------------------------------------------------------
for rot in ("[90, 0, 0]", "[270, 0, 0]"):
    r = run(fil(PLA) + obj(ELL, rot, name="ell"))
    if not ok(r, "t3 ell %s" % rot):
        continue
    check("t3 ell %s: size exactly 20 x 25 x 40" % rot, size(r) == (20.0, 25.0, 40.0), size(r))
    z = zipfile.ZipFile(r["path"])
    neg0 = [n for n in z.namelist() if n.startswith("3D/Objects/") and re.search(r'="-0"', z.read(n).decode())]
    check("t3 ell %s: no -0 in any 3D/Objects/*.model vertex" % rot, not neg0, neg0)
    if rot == "[270, 0, 0]":
        ob = r["s"].objects[0]
        m = ob.parts[0].mesh
        lo = ob.lo
        arm = [(m.v[i + 1] - lo[1], m.v[i + 2] - lo[2]) for i in range(0, len(m.v), 3) if m.v[i + 1] - lo[1] > 5 + 1e-9]
        check("t3 ell [270, 0, 0]: the arm (y 5 to 25) is at z 35 to 40",
              arm and all(35 - 1e-9 <= zz <= 40 + 1e-9 for _y, zz in arm) and max(y for y, _z in arm) == 25.0, arm[:4])

# ---- t4: cube20 [45, 35.2643897, 0]: X first, then Y ------------------------------------------------------------------------
r = run(fil(PLA) + obj(CUBE, "[45, 35.2643897, 0]"))
if ok(r, "t4 cube20 [45, 35.2643897, 0]"):
    w, d, h = size(r)
    check("t4 height 34.641 (1e-3), size 32.660 x 28.284 (X then Y; Y then X gives 27.877 x 33.854 x 33.854)",
          near((w, d, h), (32.660, 28.284, 34.641), 1e-3), (w, d, h))

# ---- t5: bevel20 + inlay10 (filament 2) + a modifier, [0, 45, 0] ------------------------------------------------------------
INLAY = os.path.join(TD, "inlay10.stl")
MOD = os.path.join(TD, "cube20.stl")
r = run(fil(PLA, PLA) + obj(BEVEL, "[0, 45, 0]", name="bevel", parts=part(INLAY, 2) + part(MOD, 1, "modifier_part")))
if ok(r, "t5 bevel20 + inlay10 + modifier [0, 45, 0]"):
    from bambu3mf.mesh import read_mesh
    c, s_ = math.cos(math.radians(45)), math.sin(math.radians(45))

    def turn_y(p):                                      # the design's Y step, written out here (not the code under test)
        x, y, z = p
        return (x * c + z * s_, y, -x * s_ + z * c)
    ob = r["s"].objects[0]
    src = [read_mesh(p) for p in (BEVEL, INLAY, MOD)]
    first = [tuple(m.v[0:3]) for m in src]
    got = [tuple(p.mesh.v[0:3]) for p in ob.parts]
    check("t5 each part's first vertex = the source vertex turned about Y 45 (1e-6)",
          all(near(g, turn_y(f), 1e-6) for g, f in zip(got, first)), (got, [turn_y(f) for f in first]))
    dist = lambda a, b: math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))   # noqa: E731
    pts_src = [[tuple(m.v[k:k + 3]) for k in range(0, min(len(m.v), 24), 3)] for m in src]           # up to 8 vertices per part
    pts_got = [[tuple(p.mesh.v[k:k + 3]) for k in range(0, min(len(p.mesh.v), 24), 3)] for p in ob.parts]
    bad = [(i, j, a, b) for i in range(3) for j in range(i + 1, 3) for a in range(len(pts_src[i])) for b in range(len(pts_src[j]))
           if abs(dist(pts_got[i][a], pts_got[j][b]) - dist(pts_src[i][a], pts_src[j][b])) >= 1e-6]
    check("t5 distances between vertices of different parts stay the same (1e-6; up to 8 vertices per part, every pair)",
          not bad and all(len(x) >= 3 for x in pts_got), bad[:4])
    root = zipfile.ZipFile(r["path"]).read("3D/3dmodel.model").decode()
    comps = [tuple(float(v) for v in t.split()[9:12]) for t in re.findall(r'<component [^>]*transform="([^"]+)"', root)]
    want = []
    for p in ob.parts:
        lo, hi = p.mesh.bbox()
        want.append(tuple((lo[i] + hi[i]) / 2 - ob.shift[i] for i in range(3)))
    check("t5 component offsets = turned part centers - object center", len(comps) == 3 and all(near(a, b, 1e-5) for a, b in zip(comps, want)),
          (comps, want))

# ---- t6: two objects share cube20 ------------------------------------------------------------------------------------------
r = run(fil(PLA) + obj(CUBE, "[45, 0, 0]", name="turned") + obj(CUBE, None, name="flat"))
if ok(r, "t6 two objects share cube20"):
    check("t6 object 1 is 20 x 28.28 x 28.28", near(size(r, 0), (20, R2, R2), 1e-4), size(r, 0))
    check("t6 object 2 is 20 x 20 x 20 (the cache key holds the turn)", near(size(r, 1), (20, 20, 20), 1e-9), size(r, 1))

# ---- t7: bar270 [0, 0, 45] on the P1S ---------------------------------------------------------------------------------------
BAR270 = os.path.join(TD, "bar270.stl")
r = run(fil(PLA) + obj(BAR270, "[0, 0, 45]", name="bar"))
if ok(r, "t7 bar270 [0, 0, 45]"):
    check("t7 size 197.99 x 197.99 x 10", near(size(r), (197.99, 197.99, 10), 0.01), size(r))
r = run(fil(PLA) + obj(BAR270, None, name="bar"))
check("t7 bar270 flat: refused, does not fit (the size check runs after the turn)", not r["ok"] and "does not fit" in r["text"], r["text"])

# ---- t8: bar255 flat, and [0, 90, 0] ----------------------------------------------------------------------------------------
BAR255 = os.path.join(TD, "bar255.stl")
r = run(fil(PLA) + obj(BAR255, None, name="bar"))
check("t8 bar255 flat: no 'does not fit the printable volume' error", "does not fit the printable volume" not in r["text"], r["text"])
print("info t8 bar255 flat: %s" % ("builds" if r["ok"] else "refused: " + r["text"][:300]))
flat255 = r
if r["ok"]:
    built.append(("t8 bar255 flat", r["path"]))
r = run(fil(PLA) + obj(BAR255, "[0, 90, 0]", name="bar"))
check("t8 bar255 [0, 90, 0]: O4 with the turned size and the suffix",
      not r["ok"] and any("10.0 x 10.0 x 255.0 mm does not fit the printable volume 256 x 256 x 250 mm after rotate = [0, 90, 0]." in p
                          for p in r["problems"]), r["text"])

# ---- t10: bevel20 [45, 0, 0] with a height range and a layer G-code (turned height 24.042) ---------------------------------
RNG = "[[object.height_range]]\nmin_z = %s\nmax_z = %s\nlayer_height = 0.12\n"
LG = "[[layer_gcode]]\nz = %s\npause = true\n"
r = run(fil(PLA) + obj(BEVEL, "[45, 0, 0]", name="bevel", extra=RNG % (21, 23)) + LG % "23.0")
ok(r, "t10 bevel20 [45, 0, 0], range 21-23, layer G-code z 23.0")
r = run(fil(PLA) + obj(BEVEL, None, name="bevel", extra=RNG % (21, 23)) + LG % "23.0")
check("t10 the same flat (20 mm): refused", not r["ok"], r["text"])
r = run(fil(PLA) + obj(BEVEL, "[45, 0, 0]", name="bevel", extra=RNG % (25, 26)))
check("t10 bevel20 [45, 0, 0], range 25-26: refused by R40", not r["ok"] and "height range" in r["text"], r["text"])
r = run(fil(PLA) + obj(BEVEL, "[45, 0, 0]", name="bevel") + LG % "25.0")
check("t10 bevel20 [45, 0, 0], layer G-code z 25.0: refused (above the top of the model)",
      not r["ok"] and "above the top of the model" in r["text"], r["text"])

# ---- t11: R41 and R37 read the turned box ------------------------------------------------------------------------------------
check("t11 bar255 flat (255 x 10 mm): no load-line stop, so the stop below comes from the turned box",
      "load line" not in flat255["text"] and "R41" not in flat255["text"], flat255["text"])
r = run(fil(PLA) + obj(BAR255, "[0, 0, 90]", name="bar"))
check("t11 bar255 [0, 0, 90] (10 x 255 mm, reaches the front load line, no room to move): R41 stops",
      not r["ok"] and "load line" in r["text"], r["text"])
# R37: a turned cube placed so that the flat cube clears the tower box by 2 mm in y, and the turned one (28.28 deep) does not
TWO = fil(PLA, PLA)
tall = '[[object]]\nname = "tall"\n[[object.part]]\nmesh = "%s"\nfilament = 2\n' % ARM       # max height 80 in every build
r = run(TWO + tall + obj(CUBE, None, name="cube", extra="position = [60, 60]\n"))
if ok(r, "t11 probe build (2 filaments, arm + cube)"):
    from bambu3mf import wipetower
    cfg = r["s"].config
    bed = package.bed_rect(r["job"].profiles.resolve("machine", r["job"].printer)[0])
    boxes = wipetower.tower_boxes(cfg, 2, 80.0, bed, 1)
    y0 = min(b[1] for b in boxes)
    x0, x1 = max(b[0] for b in boxes), min(b[2] for b in boxes)
    pos = "position = [%.3f, %.3f]\n" % ((x0 + x1) / 2, y0 - 13.6)         # 3.5 mm of it is the tower's brim
    r = run(TWO + tall + obj(CUBE, None, name="cube", extra=pos))
    ok(r, "t11 flat cube 3.6 mm in front of the tower box")
    r = run(TWO + tall + obj(CUBE, "[45, 0, 0]", name="cube", extra=pos))
    check("t11 the same cube turned [45, 0, 0] (28.28 deep): R37 stops", not r["ok"] and "R37" in r["text"] and "prime tower" in r["text"], r["text"])

# ---- t13: strict validator on every file built here --------------------------------------------------------------------------
check("t13 files to validate: %d (0 is NOT CHECKED)" % len(built), len(built) >= 8, [n for n, _p in built])
for name, p in built:
    good, bad = strict_clean(p)
    check("t13 strict validator clean: %s" % name, good, bad)
done()
