#!/usr/bin/env python3
"""2.2.0: the builder sizes and places the prime tower of a plate for the filaments that plate prints with, as the validator and Studio do, not for
every slot of the job. Run: python3 -I tests/stub_run.py tests/test_tower_used.py"""
import os, struct, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, validate, wipetower  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:500]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


tmp = tempfile.mkdtemp(prefix="used.")
CUBE = os.path.join(H, "..", "examples", "data", "cube20.stl")
BED = (0.0, 0.0, 256.0, 256.0)


def job(plates, slots=8):
    """plates: for each plate a list of (filament, position or None)."""
    t = 'printer = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\nplate_type = "Textured PEI Plate"\n'
    t += "".join('[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#%06X"\n' % (i * 0x1F1F1F) for i in range(1, slots + 1))
    for k, parts in enumerate(plates, 1):
        for f, pos in parts:
            t += '[[object]]\nname = "C%d"\nplate = %d\n%s[[object.part]]\nmesh = "%s"\nfilament = %d\n' % (f, k, "position = [%g, %g]\n" % pos if pos else "", CUBE, f)
    p = os.path.join(tmp, "j.toml")
    with open(p, "w") as fh:
        fh.write(t)
    try:
        return package.build(load_job(p)), ""
    except JobError as e:
        return None, " | ".join(e.problems)


def r37(s):
    return [str(f) for f in validate.validate(s.path).findings if f.rule == "R37"]


ALL = [(i, None) for i in range(1, 9)]
s, why = job([[(1, None), (2, None)], ALL])
check("two plates build", s, why)
if s:
    at = [(float(x), float(y)) for x, y in zip(s.config["wipe_tower_x"], s.config["wipe_tower_y"])]
    want = [wipetower.position(s.config, n, 20.0, BED) for n in (2, 8)]
    check("the test sees a difference between 2 and 8 filaments", want[0] != want[1], want)
    check("each plate has its tower where Studio puts it for the filaments of that plate", all(abs(a - b) < 0.01 for p, q in zip(at, want) for a, b in zip(p, q)), (at, want))
    check("no tower finding of the validator", not r37(s), r37(s))

    # a place that only the tower for 8 filaments covers
    b2, b8 = ([f(v[i] for v in wipetower.tower_boxes(dict(s.config, wipe_tower_x=[], wipe_tower_y=[]), n, 20.0, BED, 1)) for i, f in enumerate((min, min, max, max))] for n in (2, 8))
    front = wipetower.reach(s.config, b2, 20.0)[1]
    y = (front + b8[1]) / 2 - 10
    check("the tower for 2 filaments with its brim leaves room there", b8[1] < y + 10 < front, (b2, b8))
    pos = (round((b2[0] + b2[2]) / 2, 2), round(y, 2))
    s2, why = job([[(1, pos), (2, (60, 60))]])
    check("8 slots, 2 used: a part beside the tower for 2 filaments builds", s2, why)
    check("... with no tower warning from the builder or the validator", s2 and not [w for w in s2.warnings if "R37" in w] and not r37(s2), s2 and (s2.warnings, r37(s2)))
    s8, why = job([[(1, pos)] + [(i, (30 + 30 * (i % 4), 40 + 30 * (i // 4))) for i in range(2, 9)]])
    check("8 slots, 8 used: the same place is on the tower, refused", not s8 and "prime tower" in why, why or "built")

# ---- review of W3: a smaller tower must not stop a job that 2.1.0 built; an object's own layer height counts
def box(w, d, h):
    p = os.path.join(tmp, "b%d-%d-%d.stl" % (w, d, h))
    v = [(x, y, z) for z in (0, h) for y in (0, d) for x in (0, w)]
    t = [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4), (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)]
    with open(p, "wb") as fh:
        fh.write(b"\0" * 80 + struct.pack("<I", 12) + b"".join(struct.pack("<12fH", 0, 0, 0, *[float(c) for i in f for c in v[i]], 0) for f in t))
    return p


def job2(machine, settings, objects):
    """objects: (name, size, filaments, position or None, object settings)."""
    t = 'printer = "%s"\nprocess = "%s"\nplate_type = "Textured PEI Plate"\n[settings]\n%s\n' % (machine[0], machine[1], settings)
    t += "".join('[[filament]]\npreset = "%s"\ncolor = "#%06X"\n' % (machine[2], i * 0x1F1F1F) for i in range(1, 9))
    for name, size, fils, pos, own in objects:
        t += '[[object]]\nname = "%s"\n%s[object.settings]\n%s\n' % (name, "position = [%g, %g]\n" % pos if pos else "", own)
        t += "".join('[[object.part]]\nmesh = "%s"\nfilament = %d\n' % (box(*size), f) for f in fils)
    p = os.path.join(tmp, "j2.toml")
    with open(p, "w") as fh:
        fh.write(t)
    try:
        return package.build(load_job(p)), ""
    except JobError as e:
        return None, " | ".join(e.problems)


P1S = ("Bambu Lab P1S 0.4 nozzle", "0.20mm Standard @BBL X1C", "Bambu PLA Basic @BBL P1S 0.4 nozzle")
H2D = ("Bambu Lab H2D 0.4 nozzle", "0.20mm Standard @BBL H2D", "Bambu PLA Basic @BBL H2D")
for what, st in (("brim", 'brim_type = "outer_only"\nbrim_object_gap = 0\nbrim_width = 30'), ("skirt", 'brim_type = "no_brim"\nskirt_loops = 1\nskirt_distance = 30\nskirt_per_object = 0')):
    s, why = job2(P1S, st, [("O", (80, 180, 20), (1, 2), None, "")])
    check("a wide %s: the part moves beside the tower, not back on the load line" % what, s and not r37(s), why or r37(s))
s, why = job2(H2D, 'brim_type = "no_brim"', [("AUTO", (28, 206, 20), (1, 2), None, "")] + [("P%d" % i, z, (1,), p, "") for i, (z, p) in enumerate(
    (((20, 10, 20), (144, 199)), ((7, 10, 20), (219, 94)), ((10, 5, 20), (175, 51))))])
check("positioned parts round the group: it finds the free place", s and not r37(s), why or r37(s))
FINE = "layer_height = 0.08"
s, why = job2(P1S, 'brim_type = "no_brim"', [("A", (20, 20, 20), (1,), (202.7, 235), FINE), ("B", (20, 20, 20), (2,), (60, 60), FINE)])
check("objects with thin layers of their own: the tower is larger there, and a part on it is refused", not s and "prime tower" in why, why or "built")
s, why = job2(P1S, 'brim_type = "no_brim"', [("A", (20, 20, 20), (1,), (100, 100), FINE), ("B", (20, 20, 20), (2,), (60, 60), FINE)])
want = wipetower.position(dict(s.config, layer_height="0.08"), 2, 20.0, BED) if s else None
check("... and the file has the tower where Studio puts that size", s and (float(s.config["wipe_tower_x"][0]), float(s.config["wipe_tower_y"][0])) == want and not r37(s), why or (want, s.config["wipe_tower_y"]))

THICK = "layer_height = 0.28"
s, why = job2(P1S, 'brim_type = "no_brim"\nlayer_height = 0.08', [("A", (20, 20, 20), (1,), (175, 205), THICK), ("B", (20, 20, 20), (2,), (60, 60), THICK)])
check("objects with thicker layers than the project: Studio can place the tower with the project's layers, so a part there is refused", not s and "prime tower" in why, why or "built")

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
