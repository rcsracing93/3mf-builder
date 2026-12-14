#!/usr/bin/env python3
"""R41 for a part in the X1E back-right corner (1.5.3 P4, PRE-1.5.2 finding 4). The X1E 0.2, 0.6 and 0.8 start G-codes draw an L at the
back right: a strip along X (X 128..253, Y 252.5..253) and a strip along Y (X 252.5..253, Y 128..253). 1.5.2 stopped at the first
strip a part reached, so a part over both was told only "back edge is at y 252.5 or less" and met the other strip in the next run.
Checked: (e) builder and validator: a part over both strips gets one R41 message that gives both conditions (back edge and right edge),
with and without a brim; a part over one strip still gets that strip's condition only.
Run: python3 -I tests/test_r41_corner.py"""
import os, re, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job, JobError
from bambu3mf import package, validate
from bambu3mf.profiles import ProfileSet

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

ps = ProfileSet("2.9.2.62", os.path.join(ROOT, "studio"))
CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp(prefix="r41corner.")
NOB = {"brim_type": '"no_brim"', "skirt_loops": "0"}
BRIM = {"brim_type": '"outer_only"', "brim_width": "5", "brim_object_gap": "0.1", "skirt_loops": "0"}
_n = [0]


def run(printer, cx, cy, settings):
    """(errors text, 3MF path or None): one 20 mm cube centred at (cx, cy) on the printer."""
    _n[0] += 1
    procs = ps.compatible("process", printer)
    proc = ([p for p in procs if "Standard" in p] or procs)[0]
    fil = [f for f in ps.compatible("filament", printer) if f.startswith("Bambu PLA Basic")][0]
    p = os.path.join(tmp, "j%d.toml" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n[settings]\n%s' % (
            printer, proc, "".join("%s = %s\n" % kv for kv in sorted(settings.items()))))
        fh.write('[[filament]]\npreset = "%s"\ncolor = "#808080"\n[[object]]\nname = "Cube"\nposition = [%r, %r]\n[[object.part]]\nmesh = "%s"\n'
                 % (fil, cx, cy, CUBE))
    out = os.path.join(tmp, "j%d.3mf" % _n[0])
    try:
        package.build(load_job(p), out)
        return "", out
    except JobError as e:
        return " | ".join(e.problems), None


def warned(printer, cx, cy):
    """The builder's R41 warnings for one cube with brim_type auto_brim, brim_width 5, brim_object_gap 0.1 (builds; R41 only warns)."""
    _n[0] += 1
    procs = ps.compatible("process", printer)
    proc = ([p for p in procs if "Standard" in p] or procs)[0]
    fil = [f for f in ps.compatible("filament", printer) if f.startswith("Bambu PLA Basic")][0]
    p = os.path.join(tmp, "w%d.toml" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n[settings]\nbrim_type = "auto_brim"\nbrim_width = 5\nbrim_object_gap = 0.1\n'
                 'skirt_loops = 0\n[[filament]]\npreset = "%s"\ncolor = "#808080"\n[[object]]\nname = "Cube"\nposition = [%r, %r]\n'
                 '[[object.part]]\nmesh = "%s"\n' % (printer, proc, fil, cx, cy, CUBE))
    try:
        s = package.build(load_job(p), os.path.join(tmp, "w%d.3mf" % _n[0]))
    except JobError as e:
        return ["JobError: " + " | ".join(e.problems)]
    return [x for x in (s.warnings or []) if x.startswith("R41")]


def r41s(e):
    return [x for x in e.split(" | ") if x.startswith("R41")]


BOTH = "back edge is at y %s or less and its right edge is at x %s or less"
for nz in ("0.2", "0.6", "0.8"):
    printer = "Bambu Lab X1E %s nozzle" % nz
    e, _o = run(printer, 245.0, 245.0, NOB)
    m = r41s(e)
    check("(e) builder %s, a part at x 235..255, y 235..255 (over both strips): one R41 giving both conditions (y 252.5, x 252.5)" % printer,
          len(m) == 1 and (BOTH % ("252.5", "252.5")) in m[0] and "back-right line" in m[0], m)
    e, _o = run(printer, 240.0, 240.0, BRIM)
    m = r41s(e)
    check("(e) builder %s, a part at x 230..250, y 230..250 with a 5 mm brim (over both strips): one R41, y 247.4 and x 247.4" % printer,
          len(m) == 1 and (BOTH % ("247.4", "247.4")) in m[0], m)
    check("(e) builder %s, the corner message names both strips, not the square round them (PRE-1.5.3 finding 7)" % printer,
          len(m) == 1 and "(x 128..253, y 252.5..253 and x 252.5..253, y 128..253)" in m[0], m)
    w = warned(printer, 240.0, 240.0)
    check("(e) builder %s, auto_brim 5 mm, a part at x 230..250, y 230..250: one R41 warning giving both conditions (PRE-1.5.3 finding 8)" % printer,
          len(w) == 1 and (BOTH % ("247.4", "247.4")) in w[0], w)
    e, _o = run(printer, 200.0, 245.0, NOB)
    m = r41s(e)
    check("(e) builder %s, a part at x 190..210, y 235..255 (strip along X only): the back edge condition only" % printer,
          len(m) == 1 and "back edge is at y 252.5 or less" in m[0] and "right edge is at x" not in m[0], m)
    e, _o = run(printer, 245.0, 180.0, NOB)
    m = r41s(e)
    check("(e) builder %s, a part at x 235..255, y 170..190 (strip along Y only): the right edge condition only" % printer,
          len(m) == 1 and "so its right edge is at x 252.5 or less, or" in m[0] and "back edge is at y 252.5" not in m[0], m)


def moved(src, x, y):
    _n[0] += 1
    out = os.path.join(tmp, "v%d.3mf" % _n[0])
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "3D/3dmodel.model":
                d = re.sub(r'(<item [^>]*transform="1 0 0 0 1 0 0 0 1 )[^ ]+ [^ ]+ ', r"\g<1>%r %r " % (x, y), d.decode(), count=1).encode()
            zo.writestr(i, d)
    return out


for nz, settings, want in (("0.6", NOB, ("252.5", "252.5")), ("0.2", BRIM, ("247.4", "247.4"))):
    printer = "Bambu Lab X1E %s nozzle" % nz
    e, good = run(printer, 128.0, 128.0, settings)
    check("validator %s: the centred file builds" % printer, e == "" and good, e)
    if not good:
        continue
    at = (245.0, 245.0) if settings is NOB else (240.0, 240.0)
    f = [x.msg for x in validate.validate(moved(good, *at), mode="strict").errors if x.rule == "R41"]
    check("(e) validator %s, the part moved to the corner %r: one R41 giving both conditions (y %s, x %s)" % ((printer, at) + want),
          len(f) == 1 and (BOTH % want) in f[0], f)
    f = [x.msg for x in validate.validate(moved(good, 200.0, 245.0), mode="strict").errors if x.rule == "R41"]
    check("(e) validator %s, the part on the strip along X only: the back edge condition only" % printer,
          len(f) == 1 and "back edge is at y" in f[0] and "right edge is at x" not in f[0], f)

for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
