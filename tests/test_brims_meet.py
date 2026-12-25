#!/usr/bin/env python3
"""Brims of parts next to each other: Studio 2.9.2 cuts a brim where it meets another one (Brim.cpp), so the parts come off the plate as one piece.
The builder leaves room for the brims when there is room, else it warns with the distance; never an error (2.2.0).
Run: python3 -I tests/stub_run.py tests/test_brims_meet.py"""
import os, re, struct, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails, count, tmp = [], [0], tempfile.mkdtemp(prefix="brims.")
BRIM = 'brim_type = "outer_only"\nbrim_width = 5\nbrim_object_gap = 0.1\n'


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:500]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def box(w, d, h):
    v = [(x, y, z) for z in (0, h) for y in (0, d) for x in (0, w)]
    q = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    t = [(v[i], v[j], v[k]) for a, b, c, e in q for i, j, k in ((a, b, c), (a, c, e))]
    p = os.path.join(tmp, "b%g_%g_%g.stl" % (w, d, h))
    with open(p, "wb") as f:
        f.write(b" " * 80 + struct.pack("<I", len(t)))
        for tri in t:
            f.write(struct.pack("<12fH", 0, 0, 0, *[c for pt in tri for c in pt], 0))
    return p


def obj(name, size=(40, 40, 10), more="", f=1):
    return "[[object]]\nname = '%s'\n%s\n[[object.part]]\nmesh = '%s'\nfilament = %d\n" % (name, more, box(*size), f)


def run(sets, body, fil=1):
    """(path or None, the warnings or reasons, [(x, y)] of the instances)."""
    count[0] += 1
    p = os.path.join(tmp, "j%d.toml" % count[0])
    with open(p, "w", encoding="utf-8") as f:
        f.write('studio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n[settings]\n%s\n' % sets + "".join(
            '[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "%s"\n' % c for c in ("#111111", "#FFFFFF")[:fil]) + body)
    try:
        s = package.build(load_job(p))
    except JobError as e:
        return None, " | ".join(e.problems), []
    with zipfile.ZipFile(s.path) as z:
        root = z.read("3D/3dmodel.model").decode()
    at = [tuple(float(v) for v in t.split()[9:11]) for t in re.findall(r'<item [^>]*transform="([^"]+)"', root)]
    return s.path, " | ".join(s.warnings), at


def found(p, rule, word):
    return [f.msg for f in validate.validate(p).findings if f.rule == rule and word in f.msg]


def apart(at, w=40.0):
    return max(abs(at[0][0] - at[1][0]), abs(at[0][1] - at[1][1])) - w


TWO = obj("A") + obj("B")
# ---- automatic places
p, w, at = run(BRIM, TWO)
check("two parts with a 5 mm brim: 10.2 mm apart", p and abs(apart(at) - 10.2) < 0.01, at or w)
check("... no warning", p and "brim" not in w, w)
p, w, at = run(BRIM, obj("A", more="copies = 2"))
check("two copies: the same room", p and abs(apart(at) - 10.2) < 0.01, at or w)
p, w, at = run("", obj("A", more="settings = { brim_type = \"outer_only\", brim_width = 8, brim_object_gap = 0.1 }") + obj("B"))
check("only one part has a brim: room for that one", p and abs(apart(at) - 8.1) < 0.01, at or w)
for name, sets in (("auto_brim (Studio decides)", 'brim_type = "auto_brim"\nbrim_width = 5'), ("no brim", 'brim_type = "no_brim"'),
                   ("brim_ears without a point", 'brim_type = "brim_ears"\nbrim_width = 5'), ("a raft, which has no brim", BRIM + "raft_layers = 2")):
    p, w, at = run(sets, TWO)
    check("%s: 5 mm apart as before, no warning" % name, p and abs(apart(at) - 5.0) < 0.01 and "run into" not in w, (at, w))

# ---- no room: the small gap as before, and a warning
p, w, at = run(BRIM, obj("A", (78, 78, 10), "copies = 6"))
check("a full plate builds with the small gap", p and abs(at[1][0] - at[0][0] - 83.0) < 0.01, at or w)
check("... with one warning that names the distance", p and w.count("run into") == 1 and "5.2 mm further apart" in w, w)
check("... and the validator says it too", p and len(found(p, "R23", "brim")) == 1, p and found(p, "R23", ""))
# room on the plate, but not beside the prime tower: the small gap keeps both parts clear of the tower
p, w, at = run(BRIM, obj("A", (230, 93, 10)) + obj("B", (230, 93, 10), f=2), 2)
check("no room beside the prime tower: the small gap", p and abs(apart(at, 93.0) - 5.0) < 0.01, at or w)
check("... clear of the tower, and the warning", p and "R37" not in w and "run into" in w, w)

# ---- positions of the user
AT = "position = [%s, %s]"
p, w, at = run(BRIM, obj("A", more=AT % (80, 100)) + obj("B", more=AT % (125, 100)))
check("positions 5 mm apart: builds, with the distance to move", p and "5.0 mm apart" in w and "5.2 mm further apart" in w, w)
p, w, at = run(BRIM, obj("A", more=AT % (80, 100)) + obj("B", more=AT % (130.2, 100)))
check("positions 10.2 mm apart: no warning", p and "run into" not in w and not found(p, "R23", "brim"), w)
p, w, at = run(BRIM, obj("A", more=AT % (80, 100)) + obj("B", more=AT % (128, 148)))
check("corner to corner 11.3 mm: no warning", p and "run into" not in w, w)

# ---- the validator counts a part's own brim at the prime tower, as the builder does
p, w, at = run('prime_tower_brim_width = 3\n' + BRIM, obj("A", more=AT % (175, 195)) + obj("B", more=AT % (60, 100), f=2), 2)
check("a part whose brim reaches the tower's brim: the builder warns", p and "with its own brim" in w, w)
check("... and the validator too", p and len(found(p, "R37", "own brim")) == 1, p and found(p, "R37", ""))
print("%d failed" % len(fails))
sys.exit(1 if fails else 0)
