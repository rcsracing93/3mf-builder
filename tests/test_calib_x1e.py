#!/usr/bin/env python3
"""Calibration plates on the X1E 0.2, 0.6 and 0.8 keep clear of the back-right line (1.5.3 P3, Fable Low 4). These start G-codes
draw an L at the back right (X 128..253 at Y 252.5..253, X 252.5..253 at Y 128..253, purgeline.py). 1.5.2 placed the calibration
objects in rows from the front-left without knowing the L. With a 5 mm brim alone no plate of the four types reached it (the
brim-only checks below pass on 1.5.2 too and only guard the fix); with a brim and a skirt it did, and R41 refused the job.
Checked: (d) the largest job of every calibration type (flow, pa, mvs, tolerance; FULL) with a 5 mm outer brim on the X1E 0.2, 0.6
and 0.8 builds, no R41, and every object with its brim is clear of both strips; a tolerance job with a 5 mm brim and a skirt per
object that 1.5.2 put on the L (SKIRTED, red on 1.5.2) and one with a skirt round the whole plate (PLATE, red on aeb5a84: the
check is on the box round all objects) now build clear of it; the margin is kept plus 1 mm, not plus place()'s 5 mm gap (Fable 1.5.3
item 5, red on 92f6d58); the X1E 0.4 (no L) and the X1 Carbon 0.4 place each job alike.
Run: python3 -I tests/test_calib_x1e.py"""
import os, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job, JobError
from bambu3mf import package, purgeline
from bambu3mf.profiles import ProfileSet

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

ps = ProfileSet("2.9.2.62", os.path.join(ROOT, "studio"))
tmp = tempfile.mkdtemp(prefix="calibx1e.")
L = [(128.0, 252.5, 253.0, 253.0), (252.5, 128.0, 253.0, 253.0)]
OUTER = {"brim_type": '"outer_only"', "brim_width": "5", "brim_object_gap": "0.1"}
GROW = 5.1                                                       # brim_object_gap + brim_width
_n = [0]
# the largest job of each type (a full plate): tolerance 8 clearances of a 30 mm peg (16 objects, 44 to 50 mm each) reaches the back
FULL = {"flow": "ratios = [0.80, 0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15, 1.20]\n",
        "pa": "values = [0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.09, 0.1, 0.11]\n",
        "mvs": "flows = [2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6]\n",                  # inside the X1E 0.2's speed limit
        "tolerance": "clearances = [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4]\nsize = 30\n"}


def build(printer, ctype, settings=None, job=None):
    """(errors, warnings, [(x0, y0, x1, y1) of every object instance, bed coordinates]) for a calibration job (FULL[ctype], or job)."""
    _n[0] += 1
    procs = ps.compatible("process", printer)
    proc = ([p for p in procs if "Standard" in p] or procs)[0]
    fil = [f for f in ps.compatible("filament", printer) if f.startswith("Bambu PLA Basic")][0]
    settings = dict(settings or {})
    extra = job or FULL[ctype]
    if ctype == "mvs":                                           # mvs needs the first layer as thick as the others
        lh = float(ps.resolve("process", proc)[0].get("layer_height", "0.2"))
        settings["initial_layer_print_height"] = repr(lh)
        extra += "band_height = %r\n" % round(lh * int(4.0 / lh + 0.999), 4)   # a whole number of layers, 4 mm or a little more
    p = os.path.join(tmp, "c%d.toml" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n' % (printer, proc))
        if settings:
            fh.write("[settings]\n" + "".join("%s = %s\n" % kv for kv in sorted(settings.items())))
        fh.write('[[filament]]\npreset = "%s"\ncolor = "#808080"\n[calibration]\ntype = "%s"\n%s' % (fil, ctype, extra))
    try:
        s = package.build(load_job(p), os.path.join(tmp, "c%d.3mf" % _n[0]))
    except JobError as e:
        return " | ".join(e.problems), [], []
    boxes = [(x - ob.w / 2.0, y - ob.d / 2.0, x + ob.w / 2.0, y + ob.d / 2.0) for ob in s.objects for x, y in ob.inst]
    return "", list(s.warnings or []), boxes


TYPES = ("flow", "pa", "mvs", "tolerance")
# With a 5 mm brim alone no plate of these four types reaches the L (H/p3_scan.py: 0 of 424 tolerance jobs on the X1E 0.2 and 0.6).
# With a skirt per object as well the rows start further back: tolerance, 6 to 8 clearances of a 23 to 24 mm peg, put Hole 0.3 on
# the strip along Y in 1.5.2 (R41, the job stopped). SKIRTED: that job; grown by 5.1 + 6 + 2 x 0.5 = 12.1 mm.
SKIRT = dict(OUTER, skirt_loops="2", skirt_distance="6", skirt_per_object="1", initial_layer_line_width="0.5")
SKIRTED = "clearances = [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4]\nsize = 24\n"
# H/p6_scan_plateskirt.txt: with a skirt round the plate, 28 of 424 tolerance jobs on the X1E 0.6 stopped with R41 on aeb5a84
PLATE = dict(OUTER, skirt_loops="1", skirt_distance="2", skirt_per_object="0", initial_layer_line_width="0.5")
PLATED = "clearances = [0.05, 0.1, 0.15, 0.2]\nsize = 28.5\n"
for nz in ("0.2", "0.6", "0.8"):
    printer = "Bambu Lab X1E %s nozzle" % nz
    lines = [b for b, w, _t in purgeline.lines(ps.resolve("machine", printer)[0]) if w == purgeline.BACK_RIGHT]
    check("(d) %s: the start G-code draws the back-right L" % printer, lines == L, lines)
    for ct in TYPES:
        e, w, boxes = build(printer, ct, OUTER)
        check("(d) %s, calibration %s, 5 mm outer brim: builds, no R41" % (printer, ct), e == "" and boxes, e)
        near = [b for b in boxes for s in L if purgeline.hits(purgeline.grown(b, GROW), s)]
        check("(d) %s, calibration %s: every object with its 5.1 mm brim is clear of both strips" % (printer, ct), boxes and not near, near)
    e, w, boxes = build(printer, "tolerance", SKIRT, SKIRTED)
    check("(d) %s, tolerance 8 x 24 mm, 5 mm brim and a 2-loop skirt per object: builds, no R41" % printer, e == "" and boxes, e)
    near = [b for b in boxes for s in L if purgeline.hits(purgeline.grown(b, 12.1), s)]
    check("(d) %s, tolerance 8 x 24 mm: every object with its brim and skirt (12.1 mm) is clear of both strips" % printer,
          boxes and not near, near)
    # Fable 1.5.3 item 5: place() kept its 5 mm gap on top of the margin; now 1 mm (PLACE_CLEARANCE). Tolerance 7 x 29.5 mm with the
    # SKIRT settings puts an object 12.1 + 1 to 12.1 + 5 mm from the L (H/p7_scan5.py; 92f6d58 kept 12.1 + 5 mm)
    e, w, boxes = build(printer, "tolerance", SKIRT, "clearances = [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35]\nsize = 29.5\n")
    near = [b for b in boxes for s in L if purgeline.hits(purgeline.grown(b, 12.1 + 5.0), s)]
    clear = not [b for b in boxes for s in L if purgeline.hits(purgeline.grown(b, 12.1 + 0.999), s)]
    check("(d) %s, tolerance 7 x 29.5 mm, brim and skirt per object: builds, every object 12.1 + 1 mm clear of the L, one closer than 12.1 + 5 (no second gap)"
          % printer, e == "" and clear and near, (e, near))
    # PRE-1.5.3 finding 6: a skirt round the whole plate (1 loop, 2 mm, line 0.5: 2.5 mm outside the 5.1 mm brims)
    e, w, boxes = build(printer, "tolerance", PLATE, PLATED)
    check("(d) %s, tolerance 4 x 28.5 mm, 5 mm brim and a skirt round the plate: builds, no R41" % printer, e == "" and boxes, e)
    if boxes:
        u = purgeline.grown((min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)), 7.6)
        check("(d) %s, tolerance 4 x 28.5 mm: the box round all objects with brim and skirt (7.6 mm) is clear of both strips" % printer,
              not [s for s in L if purgeline.hits(u, s)], u)

# the printers without the L: the X1E 0.4 and the X1 Carbon 0.4 (same bed, same front box) place each job alike; the L is the only
# new input of place(), and the 54 examples stay byte-identical (compare_release)
for ct in TYPES:
    e4, _w, b4 = build("Bambu Lab X1E 0.4 nozzle", ct, OUTER)
    ec, _w, bc = build("Bambu Lab X1 Carbon 0.4 nozzle", ct, OUTER)
    check("(d) calibration %s, 5 mm brim: X1E 0.4 (no L) and X1 Carbon 0.4 build and place alike" % ct, e4 == "" and ec == "" and b4 == bc and b4, (e4, ec))

for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
