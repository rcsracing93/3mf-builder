#!/usr/bin/env python3
"""[temperature_tower] rotate = 0 | 90 | 180 | 270 (1.5.0): the calibration tower turned about Z, counter-clockwise seen from
above. The numbers face front (0), right (90), back (180) or left (270). Checked: rotate = 0 is the same file as no key; every
part is turned the same way (meshes closed, same volume, footprint swapped at 90 and 270); the numbers are on the named side;
band heights and M104 changes do not move; bad values and the custom tower are refused; a 15-band tower turned 90 fits the P1S
and validates strict.
Run: python3 -I tests/test_tower_rotate.py"""
import os, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job, JobError
from bambu3mf import package, validate, summary

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

HEAD = '''studio = "2.9.2"
printer = "Bambu Lab P1S 0.4 nozzle"
process = "0.20mm Standard @BBL X1C"
[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#FF8000"
'''
tmp = tempfile.mkdtemp()
def job_from(tower_text, head=HEAD, name="j"):
    p = os.path.join(tmp, name + ".toml")
    with open(p, "w") as fh:
        fh.write(head + "[temperature_tower]\nshape = \"calibration\"\n" + tower_text)
    return p

def errors(tower_text, head=HEAD):
    try:
        load_job(job_from(tower_text, head, "e"))
    except JobError as e:
        return " | ".join(e.problems)
    return ""

def parts(job):
    return {p["name"]: p["mesh_obj"] for p in job.objects[0]["parts"]}

def bbox(m):
    return m.bbox()

# ---- rotate = 0 is the same file as no key -----------------------------------------------------------
a = os.path.join(tmp, "none.3mf"); b = os.path.join(tmp, "zero.3mf")
package.build(load_job(job_from("", name="same")), a)                 # one job name: the name goes into the file
package.build(load_job(job_from("rotate = 0\n", name="same")), b)
check("rotate = 0 builds the same bytes as no rotate key", open(a, "rb").read() == open(b, "rb").read())

# ---- every turn ---------------------------------------------------------------------------------------
base = load_job(job_from("", name="base"))
bp = parts(base)
blo, bhi = bbox(bp["Tower body"])
bw, bd = bhi[0] - blo[0], bhi[1] - blo[1]
check("unturned: 44.49 wide (x), 10 deep (y)", abs(bw - 44.487) < 0.05 and abs(bd - 10.0) < 1e-9, (bw, bd))
# where the numbers are, as the side of the body their cut is on: the label boxes reach 0.6 mm into the body from that face
SIDE = {0: "front (min y)", 90: "right (max x)", 180: "back (max y)", 270: "left (min x)"}
for turn in (0, 90, 180, 270):
    j = load_job(job_from("rotate = %d\n" % turn, name="r%d" % turn))
    p = parts(j)
    body = p["Tower body"]
    lo, hi = bbox(body)
    w, d = hi[0] - lo[0], hi[1] - lo[1]
    want = (bw, bd) if turn in (0, 180) else (bd, bw)
    check("rotate %d: footprint %.3f x %.3f (want %.3f x %.3f)" % (turn, w, d, want[0], want[1]),
          abs(w - want[0]) < 1e-9 and abs(d - want[1]) < 1e-9 and abs(hi[2] - bhi[2]) < 1e-9 and abs(lo[2]) < 1e-9)
    for name, m in p.items():
        check("rotate %d: %s closed manifold, no degenerate triangle, same volume as unturned (%.4f)" % (turn, name, m.volume()),
              m.edge_report() == (0, 0, 0) and m.degenerate() == 0 and abs(m.volume() - bp[name].volume()) < 1e-6)
    labels = [m for n, m in p.items() if n.startswith("Label ")]
    check("rotate %d: five labels" % turn, len(labels) == 5)
    sides = set()
    for m in labels:
        llo, lhi = bbox(m)
        if abs(llo[1] - (lo[1] - 0.3)) < 1e-9 and abs(lhi[1] - (lo[1] + 0.6)) < 1e-9:
            sides.add("front (min y)")
        elif abs(lhi[0] - (hi[0] + 0.3)) < 1e-9 and abs(llo[0] - (hi[0] - 0.6)) < 1e-9:
            sides.add("right (max x)")
        elif abs(lhi[1] - (hi[1] + 0.3)) < 1e-9 and abs(llo[1] - (hi[1] - 0.6)) < 1e-9:
            sides.add("back (max y)")
        elif abs(llo[0] - (lo[0] - 0.3)) < 1e-9 and abs(lhi[0] - (lo[0] + 0.6)) < 1e-9:
            sides.add("left (min x)")
        else:
            sides.add("?")
    check("rotate %d: the numbers are cut into the %s face" % (turn, SIDE[turn]), sides == {SIDE[turn]}, sides)
    check("rotate %d: no coordinate is -0 (the 3MF would write \"-0\")" % turn,
          not any(str(v) == "-0.0" for m in p.values() for v in m.v))
    check("rotate %d: band changes do not move (z 10.2 20.2 30.2 40.2)" % turn,
          [g["z"] for g in j.layer_gcode] == [10.2, 20.2, 30.2, 40.2], [g["z"] for g in j.layer_gcode])
    check("rotate %d: recorded in the job's calibration info" % turn, j.calibration.get("rotate") == turn, j.calibration.get("rotate"))
    out = os.path.join(tmp, "r%d.3mf" % turn)
    s = package.build(j, out)
    text = summary.format_summary(j, s)
    check("rotate %d: the summary says so" % turn, ("Turned %d degrees" % turn in text) if turn else ("Turned" not in text), text[-300:])
    rep = validate.validate(out, mode="strict")
    check("rotate %d: validates clean (strict)" % turn, not rep.errors and not rep.warnings, [str(f) for f in rep.errors + rep.warnings][:3])

# ---- refused values -------------------------------------------------------------------------------------
for bad in ("45", "-90", "360", "\"90\"", "90.0", "true"):
    e = errors("rotate = %s\n" % bad)
    check("rotate = %s is refused with the allowed values" % bad, "0, 90, 180 or 270" in e, e)
e = errors("rotate = 45\nstart = 250\n")
check("a bad rotate and a start without end: both reported in one run", "0, 90, 180 or 270" in e and "start and end go together" in e, e)
p = os.path.join(tmp, "custom.toml")
with open(p, "w") as fh:
    fh.write(HEAD + '[[object]]\n[[object.part]]\nmesh = "%s"\n[temperature_tower]\nstart = 230\nstep = -5\nstep_height = 4\nfirst_z = 4\nsteps = 2\nrotate = 90\n'
             % os.path.join(ROOT, "examples", "data", "cube20.stl"))
try:
    load_job(p)
    e = ""
except JobError as ex:
    e = " | ".join(ex.problems)
check("rotate on the custom tower is refused (turn your own object)", "rotate" in e and "calibration" in e, e)

# ---- placement after the turn: 15 bands turned 90 on the P1S ---------------------------------------------
j = load_job(job_from("start = 300\nend = 230\nstep = 5\nrotate = 90\n", name="tall"))
out = os.path.join(tmp, "tall.3mf")
s = package.build(j, out)
ob = s.objects[0]
x, y = ob.inst[0]
bed = package.bed_rect(j.profiles.resolve("machine", j.printer)[0])
check("15 bands turned 90: 10 x 44.49 x 150 mm", abs(ob.w - 10.0) < 1e-9 and abs(ob.d - 44.487) < 0.05 and abs(ob.h - 150) < 1e-9, (ob.w, ob.d, ob.h))
check("15 bands turned 90: inside the bed", x - ob.w / 2 >= bed[0] and x + ob.w / 2 <= bed[2] and y - ob.d / 2 >= bed[1] and y + ob.d / 2 <= bed[3], (x, y))
rep = validate.validate(out, mode="strict")
check("15 bands turned 90: validates strict, no error", not rep.errors, [str(f) for f in rep.errors][:3])

print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
