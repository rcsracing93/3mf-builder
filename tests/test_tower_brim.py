#!/usr/bin/env python3
"""R37, the prime tower's brim and its growth with supports (2.1.0). Real numbers: tests/data/support_sample.gcode (Studio 2.9.2, P1S,
support_t7): the body starts at the written x and y, is 27.5 mm wide (24.0 estimated), and its brim is 3.2 mm wider per side.
A brim on a part never stops a build: automatic parts move clear of it, else a warning says how far to move.
Run: python3 -I tests/test_tower_brim.py"""
import os, re, sys, tempfile, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import studio_detect  # noqa: E402
studio_detect.detect = lambda: None
from bambu3mf import package, validate, wipetower  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402
import harness as H  # noqa: E402
import studio_slice  # noqa: E402

fails = []
tmp = tempfile.mkdtemp()
BED = (0.0, 0.0, 256.0, 256.0)


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def box_stl(w, d, h):
    p = os.path.join(tmp, "box_%g_%g_%g.stl" % (w, d, h))
    v = [(x, y, z) for z in (0, h) for y in (0, d) for x in (0, w)]
    q = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    with open(p, "w") as f:
        f.write("solid b\n")
        for a, b, c, e in q:
            for t in ((a, b, c), (a, c, e)):
                f.write("facet normal 0 0 0\nouter loop\n" + "".join("vertex %g %g %g\n" % v[i] for i in t) + "endloop\nendfacet\n")
        f.write("endsolid b\n")
    return p


HEAD = """studio  = "2.9.2"
output  = "x.3mf"
printer = "Bambu Lab P1S 0.4 nozzle"
process = "0.20mm Standard @BBL X1C"
[settings]
brim_type = "no_brim"
%s
[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#111111"
[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#FFFFFF"
"""


def obj(name, size, fil=1, pos=None, extra=""):
    return '[[object]]\nname = "%s"\n%s%s\n[[object.part]]\nmesh = "%s"\nfilament = %d\n' % (
        name, "position = [%g, %g]\n" % pos if pos else "", extra, box_stl(*size), fil)


def build(name, objs, settings="", printer="P1S", one=False):
    """(summary or None, all error text). one: a job with one filament."""
    t = os.path.join(tmp, name + ".toml")
    head = HEAD % settings
    if one:
        head = head[:head.rindex("[[filament]]")]
    if printer == "A1":
        head = head.replace("Bambu Lab P1S", "Bambu Lab A1").replace("@BBL X1C", "@BBL A1").replace("@BBL P1S 0.4 nozzle", "@BBL A1")
    if printer == "X1E":
        head = head.replace("Bambu Lab P1S 0.4", "Bambu Lab X1E 0.6").replace("0.20mm Standard @BBL X1C", "0.30mm Standard @BBL X1C 0.6 nozzle").replace("@BBL P1S 0.4 nozzle", "@BBL X1C")
    with open(t, "w") as f:
        f.write(head + objs)
    try:
        return package.build(load_job(t), os.path.join(tmp, name + ".3mf")), ""
    except JobError as e:
        return None, "\n".join(e.problems)


def r37(s):
    return [w for w in s.warnings if w.startswith("R37")] if s else ["no build"]


def edges(s, i=0):
    ob = s.objects[i]
    x, y = ob.inst[0]
    return x - ob.w / 2, y - ob.d / 2, x + ob.w / 2, y + ob.d / 2


SECOND = obj("Second", (10, 10, 5), 2, (30, 40))
s, e = build("probe", obj("A", (10, 10, 5), 1, (60, 60)) + SECOND)
X0, Y0, X1, Y1 = wipetower.tower_boxes(s.config, 2, 5.0, BED, 1)[0][:4]

# ---- the brim width ----
if hasattr(wipetower, "brim_width"):
    for v, want in (("3", 3.5), ("0", 0.0), ("-1", 8.5), ("6", 6.5), ("x", 3.5)):
        check("brim_width %s reserves %g mm" % (v, want), wipetower.brim_width({"prime_tower_brim_width": v}) == want)
    for h, want in ((40.0, 3.7), (60.0, 5.3), (120.0, 8.5)):         # real slices on the H2D: 3.2, 4.7 and 8 mm
        check("automatic brim, a print of %g mm: %g mm" % (h, want), abs(wipetower.brim_width({"prime_tower_brim_width": "-1"}, h) - want) < 1e-9)
else:
    check("wipetower.brim_width exists", False)

# ---- a positioned part ----
s, e = build("near", obj("A", (20, 20, 5), 1, (X0 - 12, Y0 + 8)) + SECOND)
check("part 2 mm from the tower body: builds, with one R37 warning", s and len(r37(s)) == 1, (e, r37(s)))
m = re.search(r"position = \[([\d.]+), ([\d.]+)\]", " ".join(r37(s)))
check("... that names the brim, the distance and a new position", m and "brim" in r37(s)[0] and "1.5 mm" in r37(s)[0], r37(s))
if m:
    s2, e = build("moved", obj("A", (20, 20, 5), 1, (float(m.group(1)), float(m.group(2)))) + SECOND)
    check("... and that position is clear", s2 and r37(s2) == [], (e, r37(s2)))
rep = validate.validate(os.path.join(tmp, "near.3mf"))
got = [(f.level, "brim" in f.msg) for f in rep.findings if f.rule == "R37"]
check("validator: the same file gives one R37 warning about the brim, no error", got == [("warning", True)], [str(f) for f in rep.findings])
s, e = build("nobrim", obj("A", (20, 20, 5), 1, (X0 - 12, Y0 + 8)) + SECOND, "prime_tower_brim_width = 0")
check("prime_tower_brim_width 0: no warning", s and r37(s) == [], (e, r37(s)))
s, e = build("body", obj("A", (20, 20, 5), 1, (X0 - 9, Y0 + 8)) + SECOND)
check("part on the tower body: an error, as before", s is None and "overlaps the prime tower" in e, e)
check("... no word about thin layers when no object has its own layer_height", "Thin layers" not in e, e)
s, e = build("thin", obj("A", (20, 20, 5), 1, (X0 - 9, Y0 + 8), "settings = { layer_height = 0.08 }") + SECOND)
check("... an object with its own thin layers: the refusal says why the tower is larger", s is None and "Thin layers make the tower larger" in e, e)
s, e = build("one", obj("A", (20, 20, 5), 1, (X0 - 12, Y0 + 8)) + obj("B", (10, 10, 5), 1, (30, 40)))
check("no part uses the second filament, so there is no tower: no brim warning", s and r37(s) == [], (e, r37(s)))

# ---- automatic parts ----
D = 2 * (Y0 - 1 - 128)                                     # centred, its back edge is 1 mm in front of the tower body
s, e = build("auto", obj("A", (200, D, 5)) + SECOND.replace("position = [30, 40]", "position = [10, 40]"))
check("an automatic part whose place reaches the brim moves clear of it", s and r37(s) == [] and edges(s)[3] <= Y0 - 3.5 + 1e-6, (e, r37(s), s and edges(s)))
check("... by the smallest move, and only in Y", s and abs(edges(s)[3] - (Y0 - 3.5)) < 1e-6 and abs(edges(s)[0] - 28) < 1e-6, s and edges(s))
rep = validate.validate(os.path.join(tmp, "auto.3mf"))
check("... and the validator has no R37", not [f for f in rep.findings if f.rule == "R37"], [str(f) for f in rep.findings])
front = 128 - D / 2
s, e = build("noroom", obj("A", (200, D, 5)) + obj("Front", (200, 10, 5), 2, (128, front - 6)))
check("no room (a positioned part 1 mm in front): builds, the part stays, a warning", s and len(r37(s)) == 1 and abs(edges(s)[1] - front) < 1e-6, (e, r37(s)))

# ---- a real slice of this job has its tower at x 165..224.5, y 182.3..243.1 of 256: the larger box that keeps parts away must not stop it ----
FINE = HEAD.replace("0.20mm Standard", "0.08mm Extra Fine") % "enable_support = true" + "".join('[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#%06X"\n' % (c * 4000) for c in range(1, 5))
with open(os.path.join(tmp, "fine.toml"), "w") as f:
    f.write(FINE + "".join(obj("Cube %d" % c, (20, 20, 20), c) for c in range(1, 7)))
try:
    s6, e = package.build(load_job(os.path.join(tmp, "fine.toml")), os.path.join(tmp, "fine.3mf")), ""
except JobError as x:
    s6, e = None, x.problems
check("P1S, 6 colors, 0.08 mm layers, supports: builds, and no brim over the edge", s6 and r37(s6) == [], e or r37(s6))

# ---- supports: the body is 3.5 mm bigger ----
SUP = "enable_support = true"
bx = wipetower.tower_boxes(s.config, 2, 5.0, BED, 1, support=True)[0][:4] if hasattr(wipetower, "brim_width") else (0, 0, 0, 0)
check("with supports the tower box is 3.5 mm wider and deeper, from the same corner",
      bx[:2] == (X0, Y0) and abs(bx[2] - X1 - 3.5) < 1e-9 and abs(bx[3] - Y1 - 3.5) < 1e-9, bx)
PX = (X1 + 2 + 10, Y0 + 8)
s, e = build("sup", obj("A", (20, 20, 5), 1, PX) + SECOND, SUP)
check("supports on: a part 2 mm right of the box without supports builds, with a warning, as in the validator", s and len(r37(s)) == 1, (e, s and r37(s)))
s, e = build("sup_off", obj("A", (20, 20, 5), 1, PX) + SECOND)
rep = validate.validate(os.path.join(tmp, "sup_off.3mf")) if s else None
check("supports off: the same part gets the brim warning only", s and len(r37(s)) == 1 and not rep.errors, e)
src, dst = os.path.join(tmp, "sup_off.3mf"), os.path.join(tmp, "sup_on.3mf")
with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w") as zo:
    for i in zi.infolist():
        d = zi.read(i.filename)
        if i.filename.endswith("project_settings.config"):
            d = d.replace(b'"enable_support": "0"', b'"enable_support": "1"')
        zo.writestr(i.filename, d)
rep = validate.validate(dst)
check("validator: a file with supports and a part in the 3.5 mm: a warning, never a new error",
      [f.level for f in rep.findings if f.rule == "R37"] == ["warning"], [str(f) for f in rep.findings])

# ---- raft only: the 3.5 mm were measured with supports, so here they only give a warning ----
s, e = build("raft", obj("A", (20, 20, 5), 1, PX) + SECOND, "raft_layers = 2")
check("raft without supports: a part in the 3.5 mm builds, with a warning", s and len(r37(s)) == 1, (e, r37(s)))

# ---- a plate without a tower is not checked for one ----
ON = (X0 + 15, Y0 + 5)                                     # on the tower's place
MOD = '[[object.part]]\nmesh = "%s"\ntype = "modifier_part"\n' % box_stl(5, 5, 5)
s, e = build("modifier", obj("A", (20, 20, 5), 2, ON) + MOD, SUP)
check("one color and a modifier without a filament: no tower, no message", s and r37(s) == [], (e, r37(s)))
s, e = build("plate2", obj("A", (20, 20, 5), 1, (60, 60)) + SECOND + obj("C", (20, 20, 5), 1, ON, "plate = 2"))
check("two colors on plate 1, one on plate 2: a part on plate 2 may stand on the tower's place", s and r37(s) == [], (e, r37(s)))
for key in ('print_sequence = "by object"', "spiral_mode = true"):
    s, e = build("notower", obj("A", (20, 20, 5), 1, ON) + obj("B", (20, 20, 5), 2, (60, 120)), key)
    check("%s with two colors: no tower, so it builds" % key, s and r37(s) == [], (e, r37(s)))

# ---- one filament, but a tower: smooth timelapse, wrapping detection ----
for key in ('timelapse_type = "1"', "enable_wrapping_detection = true"):
    s, e = build("tl", obj("A", (20, 20, 5), 1, ON), key, one=True)
    check("%s with one filament: a part on the tower is an error" % key, s is None and "overlaps the prime tower" in e, r37(s))
    s, e = build("tl2", obj("A", (20, 20, 5), 1, (X0 - 12, Y0 + 8)), key, one=True)
    check("... and a part in its brim gets the warning", s and len(r37(s)) == 1, (e, r37(s)))

# ---- where the automatic move may go, and what the messages say ----
BRIM5 = '[object.settings]\nbrim_type = "outer_only"\nbrim_width = 5\n'
s, e = build("flush", obj("A", (100, 200.3, 5)) + obj("B", (10, 10, 5), 2, (240, 60)), "prime_tower_brim_width = 0")
rep = validate.validate(os.path.join(tmp, "flush.3mf")) if s else None
check("no tower brim: the validator accepts the place the builder chose", rep and not rep.errors, (e, [str(f) for f in rep.errors] if rep else ""))
s, e = build("ownbrim", obj("A", (100, 183, 5), 1, None, BRIM5) + obj("B", (10, 10, 5), 2, (240, 60)))
check("the part's own brim stays clear of the tower's brim too", s and edges(s)[3] + 5 <= Y0 - 3.5 + 1e-6, (e, s and edges(s)))
s, e = build("twobrims", obj("A", (80, 182, 5), 1, None, BRIM5) + obj("B", (80, 8, 5), 2, (128, 22.7), BRIM5))
check("the move does not push two brims into each other", s and edges(s)[1] - 5 >= edges(s, 1)[3] + 5 - 1e-6, (e, s and (edges(s), edges(s, 1))))
s, e = build("corner", obj("A", (230, 184, 5)) + obj("B", (5, 5, 5), 2, (250, 100)), "prime_tower_brim_width = 12")
check("the move does not go into the corner the printer keeps free (x 0..18, y 0..28)", s and (edges(s)[0] >= 18 or edges(s)[1] >= 28), (e, s and edges(s)))
s, e = build("r41", obj("Spacer", (35, 5, 5)) + obj("Long", (30, 242, 5), 2, None, '[object.settings]\nbrim_type = "auto_brim"\nbrim_width = 5\n'), "", "A1")
check("A1: no load-line warning about the place before the move", s and edges(s, 1)[0] > 185 and not [w for w in s.warnings if w.startswith("R41")],
      (e, s and edges(s, 1), s and s.warnings))
s, e = build("raftmove", obj("A", (100, 240, 5)) + obj("B", (45, 10, 5)) + obj("C", (30, 210, 5), 2), "raft_layers = 2")
check("raft: a group behind the load line and near the tower is not put back on the load line", bool(s), e)
SK = "skirt_loops = 1\nskirt_distance = 2\nskirt_per_object = 0"
s, e = build("skirt", obj("A", (100, 20, 5)) + obj("B", (70.5, 20, 5)) + obj("C", (20, 196, 5), 2) + obj("D", (37.5, 20, 5)), SK, "X1E")
rep = validate.validate(os.path.join(tmp, "skirt.3mf")) if s else None
check("X1E: the move keeps the skirt round the whole plate off the back-right line", rep and not rep.errors, (e, [str(f) for f in rep.errors] if rep else ""))
near = (X0 - 12, Y0 + 8)
for name, more in (("neighbour", obj("N", (20, 20, 5), 1, (near[0] - 21, near[1])) + SECOND), ("only", SECOND)):
    s, e = build("p1", obj("A", (20, 20, 5), 1, near) + more)
    m = re.search(r"position = \[([\d.]+), ([\d.]+)\]", " ".join(r37(s)))
    s2, e = build("p2", obj("A", (20, 20, 5), 1, (float(m.group(1)), float(m.group(2)))) + more) if m else (None, r37(s))
    check("the position in the warning builds without a warning (%s)" % name, s2 and r37(s2) == [], (e, r37(s2)))
s, e = build("two_auto", obj("A", (95, D, 5)) + obj("A2", (95, D, 5)) + obj("Front", (200, 10, 5), 2, (128, front - 6)))
check("two automatic parts: the warning gives no position, because a position for one moves the other",
      s and r37(s) and not any("position = [" in w for w in r37(s)), (e, r37(s)))

# ---- the real tower of the sample G-code is inside the box ----
ext = H.parse_body(os.path.join(HERE, "data", "support_sample.gcode"))["tower"]
check("parse_body reads the whole tower with its brim (arcs, moves along one axis)", ext and ext[0] < 163 and ext[1] < 216.5 and ext[2] > 194.5, ext)
box = (165.0, 220.697, 189.03, 244.73, "file")
try:
    big = wipetower.reach({"prime_tower_brim_width": "3"}, box[:2] + (box[2] + 3.5, box[3] + 3.5))
    ok, d = studio_slice.t14_result(ext, big, (0.0, 2.0))
    check("T14: the real tower is inside the box with supports and brim", ok, d)
    ok, d = studio_slice.t14_result(ext, box, (0.0, 2.0))
    check("T14: and not inside the old box", not ok, d)
    ok, d = studio_slice.t14_result(ext, wipetower.reach({"prime_tower_brim_width": "3"}, box), (0.0, 2.0))
    check("T14: nor inside the box with the brim but without the growth of supports", not ok, d)
except (AttributeError, TypeError) as err:
    check("T14 with the brim", False, err)

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
