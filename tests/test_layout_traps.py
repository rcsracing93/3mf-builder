#!/usr/bin/env python3
"""Places on the plate that gave a bad print without a word, or a stop without need (2.1.0, bug hunt G4).
Run: python3 -I tests/stub_run.py tests/test_layout_traps.py"""
import json, math, os, shutil, struct, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="ltraps.")
count = [0]


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def box(w, d, h):
    """A closed box as an STL file; returns its path."""
    p = os.path.join(tmp, "b%g_%g_%g.stl" % (w, d, h))
    if not os.path.exists(p):
        v = [(x, y, z) for z in (0, h) for y in (0, d) for x in (0, w)]
        quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
        tris = [t for a, b, c, e in quads for t in ((a, b, c), (a, c, e))]
        with open(p, "wb") as f:
            f.write(b" " * 80 + struct.pack("<I", len(tris)))
            for t in tris:
                f.write(struct.pack("<12fH", 0, 0, 0, *[c for i in t for c in v[i]], 0))
    return p


P1S = 'studio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n'
FIL = '[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "%s"\n'
ONE, TWO = FIL % "#111111", FIL % "#111111" + FIL % "#FFFFFF"


def obj(mesh, fil=1, more=""):
    return '[[object]]\nname = "Part"\n%s\n[[object.part]]\nmesh = "%s"\nfilament = %d\n' % (more, mesh, fil)


def at(x, y):
    return "position = [%s, %s]" % (x, y)


def run(body):
    """(Summary, warnings as one text) or (None, the reasons)."""
    count[0] += 1
    jp = os.path.join(tmp, "j%d.toml" % count[0])
    with open(jp, "w", encoding="utf-8") as f:
        f.write('output = "j%d.3mf"\n' % count[0] + body)
    try:
        s = package.build(load_job(jp))
        return s, " | ".join(s.warnings)
    except JobError as e:
        return None, " | ".join(e.problems)


def nearest(s):
    b = [(ob, x, y) for ob in s.objects for x, y in ob.inst]
    return min(math.hypot(max(0, abs(a[1] - c[1]) - (a[0].w + c[0].w) / 2), max(0, abs(a[2] - c[2]) - (a[0].d + c[0].d) / 2))
               for i, a in enumerate(b) for c in b[i + 1:])


def findings(s):
    return " | ".join(str(f) for f in validate.validate(s.path).findings)


CUBE = box(20, 20, 20)
BYOBJ = '[settings]\nprint_sequence = "by object"\n'

# ---- 1 by object: room for the print head
s, w = run(P1S + BYOBJ + ONE + obj(CUBE, more="copies = 4"))
check("by object: parts placed by the builder keep the print head's distance (68 mm)", s and nearest(s) >= 68 - 1e-6, w or (s and nearest(s)))
check("... and no warning", s and "by object" not in w, w)
s, w = run(P1S + BYOBJ + ONE + obj(CUBE, more="copies = 25"))
check("by object, too many parts for that distance: it still builds, with a warning", s and "by object" in w and "68" in w, w)
s, w = run(P1S + BYOBJ + ONE + obj(CUBE, more=at(80, 128)) + obj(CUBE, more=at(130, 128)))
check("by object, positions 30 mm apart: a warning", s and "by object" in w and "30.0 mm" in w, w)
check("... from the validator too", s and "by object" in findings(s), s and findings(s))
s, w = run(P1S + BYOBJ + ONE + obj(box(20, 20, 3), more="copies = 4"))
check("by object, parts lower than the nozzle: 5 mm apart as before, no warning", s and abs(nearest(s) - 5) < 1e-6 and "by object" not in w, w or (s and nearest(s)))
s, w = run(P1S + ONE + obj(CUBE, more="copies = 4"))
check("by layer: 5 mm apart as before", s and abs(nearest(s) - 5) < 1e-6, w)

# ---- 2 a raft reaches further than the part
RAFT = "[settings]\nraft_layers = 2\nraft_first_layer_expansion = 4\n"
s, w = run(P1S + RAFT + ONE + obj(CUBE, more=at(128, 25)))
check("a raft over the load line is refused", s is None and "R41" in w and "raft" in w, w)
s, w = run(P1S + RAFT + ONE + obj(CUBE, more=at(128, 28)))
check("... 3 mm further back it builds", s is not None, w)
s, w = run(P1S + "[settings]\nraft_first_layer_expansion = 4\n" + ONE + obj(CUBE, more=at(128, 25)))
check("... and without a raft the expansion does not count", s is not None, w)

# ---- 3 an outer brim over the edge
MINI = 'studio = "2.9.2"\nprinter = "Bambu Lab A1 mini 0.4 nozzle"\nprocess = "0.20mm Standard @BBL A1M"\n[settings]\nbrim_type = "outer_only"\nbrim_width = 5\n' \
       '[[filament]]\npreset = "Bambu PLA Basic @BBL A1M"\ncolor = "#111111"\n'
s, w = run(MINI + obj(box(175, 100, 5)))
check("a brim over the edge of the plate: a warning with the distance", s and "2.6 mm over the edge" in w or s and "2.5 mm over the edge" in w, w)
s, w = run(MINI + obj(box(100, 100, 5)))
check("... none when the brim fits", s and "over the edge" not in w, w)

# ---- 4 the area for the wrapping detection
P2S = 'studio = "2.9.2"\nprinter = "Bambu Lab P2S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL P2S"\n[settings]\nenable_prime_tower = false\nenable_wrapping_detection = %s\n' \
      '[[filament]]\npreset = "Bambu PLA Basic @BBL P2S"\ncolor = "#111111"\n'
s, w = run(P2S % "true" + obj(CUBE, more=at(185, 240)))
check("a part in the area for the wrapping detection: a warning", s and "wrapping" in w and "235" in w, w)
check("... from the validator too", s and "wrapping_exclude_area" in findings(s), s and findings(s))
s, w = run(P2S % "false" + obj(CUBE, more=at(185, 240)))
check("... none when the detection is off", s and "wrapping" not in w, w)

# ---- 5 the height of another plate
s, w = run(P1S + TWO + obj(CUBE, 1, at(204, 222)) + obj(CUBE, 2, at(60, 60)) + obj(box(20, 20, 240), 1, "plate = 2"))
check("a tall part on plate 2 does not make the tower of plate 1 bigger", s is not None, w)
if s:
    with zipfile.ZipFile(s.path) as z:
        c = json.loads(z.read("Metadata/project_settings.config"))
    check("... each plate has its own tower position", c["wipe_tower_y"][0] != c["wipe_tower_y"][1], c["wipe_tower_y"])

# ---- 6 an automatic brim does not stop a job that fits
s, w = run(P1S + '[settings]\nbrim_type = "auto_brim"\nbrim_width = 5\n' + TWO + obj(box(107, 202, 20), 1) + obj(box(107, 202, 20), 2))
check("auto_brim: the parts still move off the prime tower", s is not None, w)
check("... and the load line warning about the automatic brim stays", s and "auto_brim" in w, w)

# ---- 7 parts that touch
X = next(i / 10 for i in range(600, 1800) if float("%.1f" % (i / 10 + 20)) - i / 10 < 20)      # 20 mm apart, a hair less in the computer
s, w = run(P1S + ONE + obj(CUBE, more=at(X, 100.3)) + obj(CUBE, more=at("%.1f" % (X + 20), 100.3)))
check("parts that touch at decimal positions do not overlap", s is not None, w)
s, w = run(P1S + ONE + obj(CUBE, more=at(100.1, 100.3)) + obj(CUBE, more=at(120, 100.3)))
check("... 0.1 mm of overlap is refused", s is None and "overlap" in w, w)

# ---- 8 advice that works
s, w = run(P1S + TWO + obj(CUBE, 2) + obj(CUBE, 1, "copies = 79"))
check("copies on the tower: the message says fewer copies, not position", s is None and "R37" in w and "fewer copies" in w and "position = " not in w, w)

shutil.rmtree(tmp, ignore_errors=True)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
