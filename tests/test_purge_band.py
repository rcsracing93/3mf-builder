#!/usr/bin/env python3
"""R41 (1.5.0): the nozzle load line of the P1S. Before the first layer, the P1S start G-code draws a load line along the front of
the bed: X 18 to 240 at Y 1.0 and Y 1.5, with a turn up to Y 11 at X 240 (vendored machine_start_gcode, "nozzle load line"). A
part that reaches into the band X 18..240, Y 1..11 is printed over that line. Checked: the band comes from the vendored start
G-code of every P1S nozzle in every supported Studio version, and only for the P1S; the builder refuses a part at Y 7.6 and
takes one at Y 11; automatic placement moves a crowded plate behind the band (and only when it has to); the calibration grid
starts behind it; the validator reports R41 on a file with a part at Y 7.6, and not for another printer.
1.5.1: the brim and skirt count (per object and round the plate, object settings win, auto_brim warns only, builder and
validator); the automatic move does not land on a positioned part or the prime tower; the calibration grids clear the
band with their brim.
1.5.2: the X1 Carbon, P1P and A1 have bands too (test_load_bands.py covers every printer); the checks here that said "no band"
for them now expect the band (X1 Carbon 0.4: X 18..240, Y 1..12).
Run: python3 -I tests/test_purge_band.py"""
import os, re, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job, JobError
from bambu3mf import package, validate, purgeline

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp()
BAND = (18.0, 1.0, 240.0, 11.0)                                   # written out from the start G-code, not taken from the module


def job(printer, objects, version="2.9.2", name="j", filament="Bambu PLA Basic @BBL P1S 0.4 nozzle", process="0.20mm Standard @BBL X1C"):
    p = os.path.join(tmp, name + ".toml")
    with open(p, "w") as fh:
        fh.write('studio = "%s"\nprinter = "%s"\nprocess = "%s"\n[[filament]]\npreset = "%s"\ncolor = "#808080"\n%s'
                 % (version, printer, process, filament, objects))
    return p


def cube(position=None, copies=1):
    s = "[[object]]\nname = \"Cube\"\n"
    if position:
        s += "position = [%g, %g]\n" % position
    if copies != 1:
        s += "copies = %d\n" % copies
    return s + "[[object.part]]\nmesh = \"%s\"\n" % CUBE


def build_errors(path, out="o.3mf"):
    try:
        s = package.build(load_job(path), os.path.join(tmp, out))
        return "", s
    except JobError as e:
        return " | ".join(e.problems), None


# ---- 1. the band comes from the vendored start G-code, P1S only ---------------------------------------------
for version in ("2.8.2", "2.9.1", "2.9.2"):
    j = load_job(job("Bambu Lab P1S 0.4 nozzle", cube(), version))
    for nozzle in ("0.2", "0.4", "0.6"):
        mcfg = j.profiles.resolve("machine", "Bambu Lab P1S %s nozzle" % nozzle)[0]
        start = mcfg["machine_start_gcode"]
        if nozzle == "0.6":                                         # a longer line, up to Y 15 at X 240
            moves, want = ["G1 X18.0 Y1.0 Z0.8", "G0 X240 E25", "G0 Y15 E1.166", "G0 Y1.5 E1.166", "G0 X18 E25"], (18.0, 1.0, 240.0, 15.0)
        else:
            moves, want = ["G1 X18.0 Y1.0 Z0.8", "G0 X240 E15", "G0 Y11 E0.700", "G0 Y1.5 E0.700", "G0 X18 E15"], BAND
        pos = [start.find(m) for m in moves]
        check("%s P1S %s: the start G-code draws the load line X 18-240, Y 1.0-%g (moves in order)" % (version, nozzle, want[3]),
              all(p >= 0 for p in pos) and pos == sorted(pos), pos)
        check("%s P1S %s: band x 18..240, y 1..%g" % (version, nozzle, want[3]), purgeline.band(mcfg) == want, purgeline.band(mcfg))
    for other, want in (("Bambu Lab X1 Carbon 0.4 nozzle", (18.0, 1.0, 240.0, 12.0)), ("Bambu Lab P1P 0.4 nozzle", BAND),
                        ("Bambu Lab A1 0.4 nozzle", (108.0, 0.0, 158.0, 3.0))):     # with the wipe to X 158 (NOTE-P6 item 1)
        mcfg = j.profiles.resolve("machine", other)[0]
        check("%s %s: band %r (1.5.2; 1.5.1 had none)" % (version, other, want), purgeline.band(mcfg) == want, purgeline.band(mcfg))
    mcfg = dict(j.profiles.resolve("machine", "Bambu Lab P1S 0.4 nozzle")[0])
    mcfg["machine_start_gcode"] = "G28\n"
    check("%s P1S with a start G-code that has no load line: no band" % version, purgeline.band(mcfg) is None)

check("band overlap: a box right of x 240 does not touch it", not purgeline.hits((241.0, 2.0, 250.0, 9.0), BAND))
check("band overlap: a box left of x 18 does not touch it", not purgeline.hits((5.0, 2.0, 17.9, 9.0), BAND))
check("band overlap: a box from y 11 does not touch it", not purgeline.hits((100.0, 11.0, 120.0, 31.0), BAND))
check("band overlap: a box from y 7.6 does", purgeline.hits((100.0, 7.6, 120.0, 27.6), BAND))

# ---- 2. the builder: a part at Y 7.6 is refused on the P1S ----------------------------------------------------
e, _s = build_errors(job("Bambu Lab P1S 0.4 nozzle", cube((128, 17.6)), name="y76"))
check("P1S, a part at Y 7.6 (front edge): R41 error naming the band and the fix",
      "R41" in e and "load line" in e and "y 11" in e and "position" in e, e)
e, s = build_errors(job("Bambu Lab P1S 0.4 nozzle", cube((128, 21.0)), name="y11"))
check("P1S, a part with its front edge at Y 11: builds", e == "", e)
e, _s = build_errors(job("Bambu Lab X1 Carbon 0.4 nozzle", cube((128, 17.6)), name="x1c76",
                         filament="Bambu PLA Basic @BBL X1C"))
check("X1 Carbon, the same part at Y 7.6: R41 naming the X1 Carbon and y 12 (1.5.2; 1.5.1: no R41)",
      "R41" in e and "X1 Carbon start G-code" in e and "y 12 or more" in e, e)

# ---- 3. automatic placement: a full plate moves behind the band ----------------------------------------------
e, s = build_errors(job("Bambu Lab P1S 0.4 nozzle", cube(copies=100), name="full"), "full.3mf")
fronts = [y - s.objects[0].d / 2 for _x, y in s.objects[0].inst] if s else []
check("P1S, 100 cubes (10 rows, 245 mm deep): built, every front edge at Y 11 or more (lowest %.2f)" % (min(fronts) if fronts else -1),
      e == "" and fronts and min(fronts) >= 11.0 - 1e-9, e)
check("P1S, 100 cubes: the back row still on the bed", s is not None and max(y + s.objects[0].d / 2 for _x, y in s.objects[0].inst) <= 256 + 1e-9)
e2, s2 = build_errors(job("Bambu Lab X1 Carbon 0.4 nozzle", cube(copies=100), name="fullx", filament="Bambu PLA Basic @BBL X1C"), "fullx.3mf")
fronts2 = [y - s2.objects[0].d / 2 for _x, y in s2.objects[0].inst] if s2 else []
check("X1 Carbon, 100 cubes (245 mm deep): no room behind Y 12 (12 + 245 > 256), R41, not moved off the bed (1.5.2; 1.5.1: centred, front 5.5)",
      "R41" in e2 and "does not fit" not in e2 and s2 is None, e2)
e, s = build_errors(job("Bambu Lab P1S 0.4 nozzle", cube(copies=4), name="few"), "few.3mf")
check("P1S, 4 cubes: centred as before (nothing to move)", s is not None and abs(sum(y for _x, y in s.objects[0].inst) / 4 - 128) < 1e-9)

# ---- 4. the calibration grid starts behind the band ---------------------------------------------------------
p = os.path.join(tmp, "flow.toml")
with open(p, "w") as fh:
    fh.write('studio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n[[filament]]\n'
             'preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#808080"\n[calibration]\ntype = "flow"\n')
s = package.build(load_job(p), os.path.join(tmp, "flow.3mf"))
fronts = [y - ob.d / 2 for ob in s.objects for _x, y in ob.inst]
check("calibration grid (flow, P1S): every object behind the band (lowest front edge %.2f)" % min(fronts), min(fronts) >= 11.0)

# ---- 5. the validator ------------------------------------------------------------------------------------
GOOD = os.path.join(tmp, "good.3mf")
package.build(load_job(job("Bambu Lab P1S 0.4 nozzle", cube(), name="good")), GOOD)


def moved(src, y, name):
    out = os.path.join(tmp, name)
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "3D/3dmodel.model":
                t = d.decode()
                t2 = re.sub(r'(<item [^>]*transform="1 0 0 0 1 0 0 0 1 [^ ]+ )[^ ]+ ', r"\g<1>%g " % y, t, count=1)
                assert t2 != t
                d = t2.encode()
            zo.writestr(i, d)
    return out


rep = validate.validate(GOOD, mode="strict")
check("validator: the good P1S file has no R41", not [f for f in rep.errors if f.rule == "R41"])
rep = validate.validate(moved(GOOD, 17.6, "bad.3mf"), mode="strict")
r41 = [str(f) for f in rep.errors if f.rule == "R41"]
check("validator: a part at Y 7.6 on the P1S is an R41 error", len(r41) == 1 and "load line" in r41[0], r41 or [str(f) for f in rep.errors][:3])
rep = validate.validate(moved(GOOD, 21.0, "ok11.3mf"), mode="strict")
check("validator: a part at Y 11 is fine", not [f for f in rep.errors if f.rule == "R41"])
GOODX = os.path.join(tmp, "goodx.3mf")
package.build(load_job(job("Bambu Lab X1 Carbon 0.4 nozzle", cube(), name="goodx", filament="Bambu PLA Basic @BBL X1C")), GOODX)
rep = validate.validate(moved(GOODX, 17.6, "badx.3mf"), mode="strict")
r41x = [str(f) for f in rep.errors if f.rule == "R41"]
check("validator: the same move on an X1 Carbon file is R41 naming the X1 Carbon (1.5.2; 1.5.1: none)",
      len(r41x) == 1 and "X1 Carbon" in r41x[0], r41x)

# ---- 6. review PRE-1.5: rounding, later plates, the 0.6 mm band, a group too deep to move, mixed placement ----------
def box_stl(w, d, h, name):
    """A closed w x d x h box (ASCII STL), centred at x/y 0, z from 0."""
    p = os.path.join(tmp, name)
    v = [(x, y, z) for z in (0.0, h) for y in (-d / 2, d / 2) for x in (-w / 2, w / 2)]
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    with open(p, "w") as fh:
        fh.write("solid b\n")
        for a, b, c, dd in quads:
            for t in ((a, b, c), (a, c, dd)):
                fh.write(" facet normal 0 0 0\n  outer loop\n" + "".join("   vertex %r %r %r\n" % v[i] for i in t)
                         + "  endloop\n endfacet\n")
        fh.write("endsolid b\n")
    return p


def obj(mesh, position=None, copies=1, plate=1):
    s = "[[object]]\nname = \"Box\"\n"
    if plate != 1:
        s += "plate = %d\n" % plate
    if position:
        s += "position = [%r, %r]\n" % position
    if copies != 1:
        s += "copies = %d\n" % copies
    return s + "[[object.part]]\nmesh = \"%s\"\n" % mesh


check("band overlap: a box whose front edge is at y 11 up to rounding (11 - 1e-14) does not touch it",
      not purgeline.hits((100.0, 11.0 - 1e-14, 120.0, 30.0), BAND))
check("band overlap: a box that ends at x 18 up to rounding does not touch it", not purgeline.hits((5.0, 2.0, 18.0 + 1e-14, 9.0), BAND))

B173 = box_stl(17.3, 17.3, 5.0, "b173.stl")
e, s = build_errors(job("Bambu Lab P1S 0.4 nozzle", obj(B173, copies=121), name="r173"), "r173.3mf")
fr = [y - s.objects[0].d / 2 for _x, y in s.objects[0].inst] if s else []
check("P1S, 121 boxes of 17.3 mm (11 rows of 11, 240.3 mm deep): the builder moves them behind the band and builds (lowest front %r)"
      % (min(fr) if fr else None), e == "" and fr and min(fr) >= 11.0 - 1e-6, e)
e, _s = build_errors(job("Bambu Lab P1S 0.4 nozzle", obj(B173, position=(128.0, 11.0 + 17.3 / 2)), name="adv"), "adv.3mf")
check("P1S, a 17.3 mm box placed as the error advises (front edge at y 11): builds", e == "", e)

B21 = box_stl(20.0, 21.0, 5.0, "b21.stl")
e, _s = build_errors(job("Bambu Lab P1S 0.4 nozzle", obj(B21, copies=100), name="deep"), "deep.3mf")
check("P1S, 100 boxes 20 x 21 mm (255 mm deep, no room behind the band): R41, not moved off the bed", "R41" in e and "does not fit" not in e, e)

e, _s = build_errors(job("Bambu Lab P1S 0.4 nozzle", cube((128, 128)) + obj(CUBE, (128, 128), plate=2) + obj(CUBE, (128, 17.6), plate=3),
                         name="pl3"), "pl3.3mf")
check("P1S, plate 3 with a part at Y 7.6: R41 names plate 3 (and only it)", "R41 plate 3" in e and "R41 plate 1" not in e and "R41 plate 2" not in e, e)

PL3 = os.path.join(tmp, "pl3good.3mf")
package.build(load_job(job("Bambu Lab P1S 0.4 nozzle", cube((128, 128)) + obj(CUBE, (128, 128), plate=2) + obj(CUBE, (128, 128), plate=3),
                           name="pl3good")), PL3)


def moved_item(src, k, dy, name):
    """Move the k-th build item (1-based) by dy in y, so its plate offset stays as it was."""
    out = os.path.join(tmp, name)
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "3D/3dmodel.model":
                t = d.decode()
                ms = list(re.finditer(r'(<item [^>]*transform="1 0 0 0 1 0 0 0 1 [^ ]+ )([^ ]+) ', t))
                m = ms[k - 1]
                t = t[:m.start(2)] + "%r" % (float(m.group(2)) + dy) + t[m.end(2):]
                d = t.encode()
            zo.writestr(i, d)
    return out


rep = validate.validate(PL3, mode="strict")
check("validator: three P1S plates, every part at Y 118 (plate 3 sits in the second row of plates): no R41",
      not [f for f in rep.errors if f.rule == "R41"], [str(f) for f in rep.errors][:3])
rep = validate.validate(moved_item(PL3, 3, 17.6 - 128, "pl3bad.3mf"), mode="strict")
r41 = [str(f) for f in rep.errors if f.rule == "R41"]
check("validator: the part on plate 3 moved to Y 7.6: one R41, on plate 3", len(r41) == 1 and "plate 3" in r41[0], r41 or [str(f) for f in rep.errors][:3])
rep = validate.validate(moved_item(PL3, 2, 17.6 - 128, "pl2bad.3mf"), mode="strict")
r41 = [str(f) for f in rep.errors if f.rule == "R41"]
check("validator: the part on plate 2 moved to Y 7.6: one R41, on plate 2", len(r41) == 1 and "plate 2" in r41[0], r41 or [str(f) for f in rep.errors][:3])

G173 = os.path.join(tmp, "g173.3mf")
package.build(load_job(job("Bambu Lab P1S 0.4 nozzle", obj(B173, (128.0, 128.0)), name="g173")), G173)
for dy in (11.0 + 17.3 / 2 - 128.0, 11.0 + 17.3 / 2 - 128.0 + 1e-13):
    rep = validate.validate(moved_item(G173, 1, dy, "v173.3mf"), mode="strict")
    check("validator: a 17.3 mm box with its front edge at y 11 (item y %r): no R41" % (128.0 + dy),
          not [f for f in rep.errors if f.rule == "R41"], [str(f) for f in rep.errors][:2])

N06 = dict(filament="Bambu PLA Basic @BBL P1S 0.6 nozzle", process="0.24mm Standard @BBL X1C 0.6 nozzle")
e, _s = build_errors(job("Bambu Lab P1S 0.6 nozzle", cube((128, 23.0)), name="n06", **N06), "n06.3mf")
check("P1S 0.6 nozzle, a part with its front edge at Y 13: R41 (the band reaches Y 15)", "R41" in e and "y 15" in e, e)
e, _s = build_errors(job("Bambu Lab P1S 0.6 nozzle", cube((128, 25.0)), name="n06ok", **N06), "n06ok.3mf")
check("P1S 0.6 nozzle, front edge at Y 15: builds", e == "", e)
G06 = os.path.join(tmp, "g06.3mf")
package.build(load_job(job("Bambu Lab P1S 0.6 nozzle", cube((128, 128)), name="g06", **N06)), G06)
rep = validate.validate(moved_item(G06, 1, 23.0 - 128, "g06bad.3mf"), mode="strict")
check("validator: P1S 0.6 nozzle, a part at Y 13: R41", [f for f in rep.errors if f.rule == "R41"], [str(f) for f in rep.errors][:3])
rep = validate.validate(moved_item(G06, 1, 25.0 - 128, "g06ok.3mf"), mode="strict")
check("validator: P1S 0.6 nozzle, a part at Y 15: no R41", not [f for f in rep.errors if f.rule == "R41"], [str(f) for f in rep.errors][:3])

e, s = build_errors(job("Bambu Lab P1S 0.4 nozzle", cube((30, 200)) + cube(copies=4), name="mixed"), "mixed.3mf")
check("P1S, one positioned part and 4 automatic ones: builds, the positioned part where it was",
      e == "" and s.objects[0].inst == [[30, 200]], e)

# ---- 7. 1.5.1: the brim and the skirt count (R41) ------------------------------------------------------------------
# The band is X 18..240, Y 1..11 (0.4 nozzle). A part with a 5 mm outer brim and the 0.1 mm gap prints from 5.1 mm in front of
# its edge, so its front edge must be at y 16.1 or more. Touching is fine. Front edges below are written as the front edge; the
# position is the centre of the 20 mm cube, so y = front + 10.
def jobs(printer, objects, settings=None, **kw):
    """Like job(), with a [settings] table (a dict of key -> toml text)."""
    p = os.path.join(tmp, kw.pop("name", "j") + ".toml")
    version, filament = kw.get("version", "2.9.2"), kw.get("filament", "Bambu PLA Basic @BBL P1S 0.4 nozzle")
    process = kw.get("process", "0.20mm Standard @BBL X1C")
    with open(p, "w") as fh:
        fh.write('studio = "%s"\nprinter = "%s"\nprocess = "%s"\n' % (version, printer, process))
        if settings:
            fh.write("[settings]\n" + "".join("%s = %s\n" % kv for kv in sorted(settings.items())))
        fh.write('[[filament]]\npreset = "%s"\ncolor = "#808080"\n%s' % (filament, objects))
    return p


def cubeo(front, settings=None, mesh=CUBE, name="Cube", plate=1):
    """A 20 mm part with its front edge at y `front`, centred on x 128, with optional [object.settings]."""
    s = '[[object]]\nname = "%s"\nposition = [128.0, %r]\n' % (name, front + 10.0)
    if plate != 1:
        s += "plate = %d\n" % plate
    if settings:
        s += "[object.settings]\n" + "".join("%s = %s\n" % kv for kv in sorted(settings.items()))
    return s + '[[object.part]]\nmesh = "%s"\n' % mesh


P = "Bambu Lab P1S 0.4 nozzle"
OUTER = {"brim_type": '"outer_only"', "brim_width": "5", "brim_object_gap": "0.1"}
_n = [0]


def run(printer, objects, settings=None, **kw):
    _n[0] += 1
    kw["name"] = "br%d" % _n[0]
    return build_errors(jobs(printer, objects, settings, **kw), "br%d.3mf" % _n[0])


e, s = run(P, cubeo(11.0), OUTER)
check("(a) P1S, a 5 mm outer brim, front edge at y 11: R41 names the brim and says y 16.1",
      "R41" in e and "load line" in e and "brim" in e and "y 16.1 or more" in e and "position" in e, e)
e, s = run(P, cubeo(16.1), OUTER)
check("(b) the same part with its front edge at y 16.1 (11 + 5 + 0.1): builds, touching is clear", e == "", e)
e, s = run(P, cubeo(16.1 - 0.05), OUTER)
check("(b) front edge at y 16.05: R41", "R41" in e and "y 16.1 or more" in e, e)
e, s = run(P, cubeo(16.1 - 1e-12), OUTER)
check("(float) a grown front edge at 16.1 - 1e-12: no R41", e == "", e)
e, s = run("Bambu Lab X1 Carbon 0.4 nozzle", cubeo(11.0), OUTER, filament="Bambu PLA Basic @BBL X1C")
check("(g) X1 Carbon, the same brim at y 11: R41 naming the brim and y 17.1 (12 + 5.1; 1.5.2, 1.5.1: none)",
      "R41" in e and "brim" in e and "y 17.1 or more" in e, e)
e, s = run("Bambu Lab X1 Carbon 0.4 nozzle", cubeo(17.1), OUTER, filament="Bambu PLA Basic @BBL X1C")
check("(g) X1 Carbon, the brim with the front edge at y 17.1: builds", e == "", e)

# each brim type
for kind, margin5 in (("outer_only", True), ("outer_and_inner", True), ("brim_ears", True), ("inner_only", False), ("no_brim", False)):
    e, s = run(P, cubeo(11.0), dict(OUTER, brim_type='"%s"' % kind))
    check("brim_type %s, front edge at y 11: %s" % (kind, "R41 naming the brim" if margin5 else "builds (no brim outside the part)"),
          ("R41" in e and "brim" in e and "y 16.1 or more" in e) if margin5 else e == "", e)
e, s = run(P, cubeo(11.0), dict(OUTER, brim_width="0"))
check("outer_only with brim_width 0: no margin, builds", e == "", e)

# automatic placement with a brim
B19 = box_stl(20.0, 19.0, 5.0, "b19.stl")
e, s = run(P, obj(B19, copies=100), OUTER)
fr = [y - s.objects[0].d / 2 for _x, y in s.objects[0].inst] if s else []
check("(c) P1S, 100 boxes 20 x 19 mm (235 mm deep) with an outer brim: moved behind y 16.1 (lowest front %r)" % (min(fr) if fr else None),
      e == "" and fr and min(fr) >= 16.1 - 1e-6 and min(fr) < 16.1 + 1e-6, e)
check("(c) ... and the back row is on the bed", s is not None and max(y + s.objects[0].d / 2 for _x, y in s.objects[0].inst) <= 256 + 1e-9)
e, s = run(P, obj(B19, copies=100), {"brim_type": '"no_brim"'})
fr = [y - s.objects[0].d / 2 for _x, y in s.objects[0].inst] if s else []
check("(c) the same grid without a brim: front edge at y 11 as before", e == "" and fr and abs(min(fr) - 11.0) < 1e-6, (e, fr[:1]))
e, s = run(P, obj(CUBE, copies=100), OUTER)
check("(c) P1S, 100 cubes (245 mm deep) with an outer brim: no room behind the band, R41 (not moved off the bed)",
      "R41" in e and "does not fit" not in e and "brim" in e, e)
e, s = run(P, obj(CUBE, copies=100), {"brim_type": '"no_brim"'})
check("(c) the same 100 cubes without a brim: still builds (front edge 11)", e == "", e)

# skirt
SK = {"skirt_loops": "2", "skirt_distance": "3", "skirt_per_object": "1"}
e, s = run(P, cubeo(11.0), SK)
check("skirt, per object (2 loops, 3 mm, 0.5 mm line = 4 mm), front edge 11: R41 naming the skirt and y 15",
      "R41" in e and "skirt" in e and "y 15 or more" in e, e)
e, s = run(P, cubeo(15.0), SK)
check("skirt, per object, front edge at y 15: builds", e == "", e)
e, s = run(P, cubeo(11.0), dict(SK, skirt_loops="0"))
check("skirt_loops 0: no margin", e == "", e)
SKC = dict(SK, skirt_per_object="0")
e, s = run(P, cubeo(50.0, name="Back") + cubeo(12.0, name="Front"), SKC)
check("skirt, combined: the front part decides (R41, names Front and y 15)", "R41" in e and "skirt" in e and "Front" in e and "y 15 or more" in e, e)
e, s = run(P, cubeo(50.0, name="Back") + cubeo(15.0, name="Front"), SKC)
check("skirt, combined: the front part at y 15: builds", e == "", e)
e, s = run(P, obj(B19, copies=100), SKC)
fr = [y - s.objects[0].d / 2 for _x, y in s.objects[0].inst] if s else []
check("skirt, combined, automatic grid 235 mm deep: moved behind y 15 (lowest front %r)" % (min(fr) if fr else None),
      e == "" and fr and abs(min(fr) - 15.0) < 1e-6, e)

# an object's own setting wins
e, s = run(P, cubeo(11.0, {"brim_type": '"outer_only"', "brim_width": "5"}), {"brim_type": '"no_brim"'})
check("override: process no_brim, object outer_only: R41", "R41" in e and "brim" in e, e)
e, s = run(P, cubeo(11.0, {"brim_type": '"no_brim"'}), OUTER)
check("override: process outer_only, object no_brim: builds", e == "", e)

# an object that says skirt_per_object = 0 under a per-object process keeps its skirt in R41 (PRE-1.5.1 finding 1)
e, s = run(P, cubeo(11.0, {"skirt_per_object": "0"}), SK)
check("skirt, process per object, object skirt_per_object 0, front edge 11: R41 still counts the skirt (y 15)",
      "R41" in e and "skirt" in e and "y 15 or more" in e, e)
# an object cannot lower its own skirt below the process skirt (NOTE-P5 item 1)
e, s = run(P, cubeo(11.0, {"skirt_loops": "0"}), SK)
check("skirt, object skirt_loops 0 under a process skirt, front edge 11: R41 keeps the process skirt (y 15)",
      "R41" in e and "skirt" in e and "y 15 or more" in e, e)
e, s = run(P, cubeo(11.0, {"skirt_distance": "0"}), SK)
check("skirt, object skirt_distance 0 under a process skirt of 3 mm: R41 keeps the process distance (y 15)",
      "R41" in e and "y 15 or more" in e, e)
e, s = run(P, cubeo(11.0, {"skirt_loops": "4"}), SK)
check("skirt, object skirt_loops 4 over a process 2: the larger margin (y 16)", "R41" in e and "y 16 or more" in e, e)

# coverage (Fable finding 6): the 0.6 nozzle line width, and both skirts when only the object says per object
e, s = run("Bambu Lab P1S 0.6 nozzle", cubeo(19.2), SK, **N06)
check("P1S 0.6 nozzle, per-object skirt (0.62 mm line = 4.24 mm), front edge 19.2: R41, y 19.24", "R41" in e and "y 19.24 or more" in e, e)
e, s = run("Bambu Lab P1S 0.6 nozzle", cubeo(19.24), SK, **N06)
check("P1S 0.6 nozzle, per-object skirt, front edge 19.24: builds", e == "", e)
e, s = run(P, cubeo(18.0, {"skirt_per_object": "1"}), dict(SK, skirt_per_object="0"))
check("process skirt_per_object 0, object 1, front edge 18: both skirts count (y 19)", "R41" in e and "y 19 or more" in e, e)
e, s = run(P, cubeo(19.0, {"skirt_per_object": "1"}), dict(SK, skirt_per_object="0"))
check("process skirt_per_object 0, object 1, front edge 19: builds", e == "", e)

# 0.6 nozzle: the band reaches y 15
e, s = run("Bambu Lab P1S 0.6 nozzle", cubeo(20.1), OUTER, **N06)
check("P1S 0.6 nozzle with a brim, front edge 20.1 (15 + 5.1): builds", e == "", e)
e, s = run("Bambu Lab P1S 0.6 nozzle", cubeo(20.0), OUTER, **N06)
check("P1S 0.6 nozzle with a brim, front edge 20.0: R41, y 20.1", "R41" in e and "y 20.1 or more" in e, e)

# auto_brim (the Studio default): a warning, never an error
e, s = run(P, cubeo(11.0))
ws = [w for w in (s.warnings if s else []) if "load line" in w]
check("(h) auto_brim (default), front edge at y 11: builds with one warning naming 5.1 mm and the plate",
      e == "" and len(ws) == 1 and "5.1" in ws[0] and "plate 1" in ws[0] and "auto_brim" in ws[0] and "no_brim" in ws[0], (e, ws))
e, s = run(P, cubeo(16.1))
ws = [w for w in (s.warnings if s else []) if "load line" in w]
check("(h) auto_brim, front edge at y 16.1: no warning", e == "" and not ws, (e, ws))
e, s = run(P, cubeo(11.0), {"brim_type": '"no_brim"'})
ws = [w for w in (s.warnings if s else []) if "load line" in w]
check("(h) no_brim, front edge at y 11: no warning", e == "" and not ws, (e, ws))
e, s = run(P, cubeo(11.0, {"brim_type": '"auto_brim"'}) + cubeo(60.0, name="Far"), {"brim_type": '"no_brim"'})
ws = [w for w in (s.warnings if s else []) if "load line" in w]
check("(h) object auto_brim at y 11 over a no_brim process: one warning, for that object only", e == "" and len(ws) == 1 and "Cube" in ws[0], (e, ws))
e, s = run("Bambu Lab X1 Carbon 0.4 nozzle", cubeo(11.0), filament="Bambu PLA Basic @BBL X1C")
check("(h) X1 Carbon, auto_brim, front edge at y 11: R41 (inside Y 1..12; 1.5.2, 1.5.1: builds without a warning)", "R41" in e, e)
e, s = run("Bambu Lab X1 Carbon 0.4 nozzle", cubeo(12.0), filament="Bambu PLA Basic @BBL X1C")
ws = [w for w in (s.warnings if s else []) if "load line" in w]
check("(h) X1 Carbon, auto_brim, front edge at y 12: builds with one warning naming the X1 Carbon and y 17.1",
      e == "" and len(ws) == 1 and "X1 Carbon" in ws[0] and "y 17.1 or more" in ws[0], (e, ws))

# the validator
def r41(rep):
    return [str(f) for f in rep.errors if f.rule == "R41"]


def r41w(rep):
    return [str(f) for f in rep.warnings if f.rule == "R41"]


def built(name, objects, settings=None, **kw):
    out = os.path.join(tmp, name + ".3mf")
    package.build(load_job(jobs(P, objects, settings, name=name, **kw)), out)
    return out


GB = built("vbrim", cubeo(40.0), OUTER)
rep = validate.validate(moved(GB, 23.0, "vb13.3mf"), mode="strict")
check("(d) validator: outer brim, part with its front edge at y 13: R41 naming the brim", len(r41(rep)) == 1 and "brim" in r41(rep)[0], r41(rep) or [str(f) for f in rep.findings][:3])
rep = validate.validate(moved(GB, 26.1, "vb161.3mf"), mode="strict")
check("(d) validator: the same part at y 16.1: no R41", not r41(rep) and not r41w(rep), r41(rep) + r41w(rep))
rep = validate.validate(moved(GB, 26.05, "vb1605.3mf"), mode="strict")
check("(d) validator: the same part at y 16.05: R41", len(r41(rep)) == 1, r41(rep))
GBX = os.path.join(tmp, "vbrimx.3mf")
package.build(load_job(jobs("Bambu Lab X1 Carbon 0.4 nozzle", cubeo(40.0), OUTER, name="vbrimx", filament="Bambu PLA Basic @BBL X1C")), GBX)
rep = validate.validate(moved(GBX, 21.0, "vbx.3mf"), mode="strict")
check("(g) validator: X1 Carbon with a brim at y 11: R41 naming the brim (1.5.2; 1.5.1: none)",
      len(r41(rep)) == 1 and "brim" in r41(rep)[0] and "X1 Carbon" in r41(rep)[0], r41(rep))
rep = validate.validate(moved(GBX, 27.1, "vbx171.3mf"), mode="strict")
check("(g) validator: X1 Carbon with a brim at y 17.1: no R41", not r41(rep) and not r41w(rep), r41(rep))
GO = built("vover1", cubeo(40.0, {"brim_type": '"outer_only"', "brim_width": "5"}), {"brim_type": '"no_brim"'})
rep = validate.validate(moved(GO, 21.0, "vo1.3mf"), mode="strict")
check("validator override: project no_brim, object outer_only: R41 naming the brim", len(r41(rep)) == 1 and "brim" in r41(rep)[0], r41(rep))
GO2 = built("vover2", cubeo(40.0, {"brim_type": '"no_brim"'}), OUTER)
rep = validate.validate(moved(GO2, 21.0, "vo2.3mf"), mode="strict")
check("validator override: project outer_only, object no_brim: no R41", not r41(rep) and not r41w(rep), r41(rep))
GS = built("vskirt", cubeo(40.0), SK)
rep = validate.validate(moved(GS, 21.0, "vs11.3mf"), mode="strict")
check("validator: a skirt (4 mm), front edge at y 11: R41 naming the skirt", len(r41(rep)) == 1 and "skirt" in r41(rep)[0], r41(rep))
rep = validate.validate(moved(GS, 25.0, "vs15.3mf"), mode="strict")
check("validator: a skirt, front edge at y 15: no R41", not r41(rep), r41(rep))
GA = built("vauto", cubeo(40.0))
rep = validate.validate(moved(GA, 21.0, "va11.3mf"), mode="strict")
check("validator, strict: auto_brim (default), front edge at y 11: no R41 finding at all (the builder warns, the validator does not)",
      not [f for f in rep.findings if f.rule == "R41"], [str(f) for f in rep.findings if f.rule == "R41"])
rep = validate.validate(moved(GA, 26.1, "va161.3mf"), mode="strict")
check("validator, strict: auto_brim, front edge at y 16.1: no R41 finding", not [f for f in rep.findings if f.rule == "R41"])

# ---- 8. review round 2: a skirt round the plate lies outside each object's brim -----------------------------------
# brim 5 + gap 0.1 and a skirt of 1 loop at 2 mm (2 + 0.5 = 2.5): the skirt prints 7.6 mm in front of the part, so the front edge is
# at y 18.6 or more.
BRSK = dict(OUTER, skirt_loops="1", skirt_distance="2", skirt_per_object="0")
e, s = run(P, cubeo(16.2), BRSK)
check("combined skirt + brim, front edge 16.2 (skirt at about 8.6): R41 naming the skirt and y 18.6",
      "R41" in e and "skirt" in e and "y 18.6 or more" in e and "Move the front-most part" in e, e)
e, s = run(P, cubeo(18.6), BRSK)
check("combined skirt + brim, front edge 18.6 (11 + 5.1 + 2.5): builds", e == "", e)
GBS = built("vbrimsk", cubeo(40.0), BRSK)
rep = validate.validate(moved(GBS, 26.2, "vbs162.3mf"), mode="strict")
check("validator: combined skirt + brim, front edge 16.2: R41 naming the skirt and y 18.6",
      len(r41(rep)) == 1 and "skirt" in r41(rep)[0] and "y 18.6 or more" in r41(rep)[0], r41(rep))
rep = validate.validate(moved(GBS, 28.6, "vbs186.3mf"), mode="strict")
check("validator: combined skirt + brim, front edge 18.6: no R41", not r41(rep), r41(rep))
e, s = run(P, cubeo(16.0), SKC)
ws = [w for w in (s.warnings if s else []) if "load line" in w]
check("auto_brim warning counts the plate skirt: front edge 16 clears the 4 mm skirt, but skirt + 5.1 mm possible brim warns, suggesting y 20.1",
      e == "" and len(ws) == 1 and "y 20.1 or more" in ws[0], (e, ws))

# validator, skirt_per_object = 0 (two parts: the front one decides)
GC = built("vskc", cubeo(40.0, name="Front") + cubeo(70.0, name="Back"), SKC)
rep = validate.validate(moved(GC, 22.0, "vc12.3mf"), mode="strict")
check("validator: combined skirt (4 mm), front part at y 12: R41 naming the skirt", len(r41(rep)) == 1 and "skirt" in r41(rep)[0], r41(rep))
rep = validate.validate(moved(GC, 25.0, "vc15.3mf"), mode="strict")
check("validator: combined skirt (4 mm), front part at y 15: no R41", not r41(rep), r41(rep))

GOS = built("vskobj", cubeo(40.0, {"skirt_per_object": "0"}), SK)
rep = validate.validate(moved(GOS, 21.0, "vso11.3mf"), mode="strict")
check("validator: process per object, object skirt_per_object 0, front edge 11: R41 still counts the skirt", len(r41(rep)) == 1 and "skirt" in r41(rep)[0], r41(rep))

GOL = built("vskobj0", cubeo(40.0, {"skirt_loops": "0"}), SK)
rep = validate.validate(moved(GOL, 21.0, "vsl11.3mf"), mode="strict")
check("validator: object skirt_loops 0 under a process skirt, front edge 11: R41 keeps the process skirt (y 15)",
      len(r41(rep)) == 1 and "skirt" in r41(rep)[0] and "y 15 or more" in r41(rep)[0], r41(rep))

# a two-row automatic grid: row 1 has a big brim of its own, row 0 none; the group moves until row 1's grown front edge is at y 11
BIGA, BIGB = box_stl(250.0, 20.0, 5.0, "bigA.stl"), box_stl(250.0, 200.0, 5.0, "bigB.stl")


def rowobj(mesh, name, settings):
    return '[[object]]\nname = "%s"\n[object.settings]\n%s[[object.part]]\nmesh = "%s"\n' % (
        name, "".join("%s = %s\n" % kv for kv in sorted(settings.items())), mesh)


e, s = run(P, rowobj(BIGA, "RowA", {"brim_type": '"no_brim"'}) + rowobj(BIGB, "RowB", dict(OUTER, brim_width="40")))
if s:
    fa = s.objects[0].inst[0][1] - s.objects[0].d / 2
    fb = s.objects[1].inst[0][1] - s.objects[1].d / 2
else:
    fa = fb = None
check("two rows, row 1 with a 40 mm brim: row 1's grown front edge lands on y 11 (row 1 front %r, row 0 front %r)" % (fb, fa),
      e == "" and s is not None and abs(fb - 40.1 - 11.0) < 1e-6 and abs(fa - (11.0 + 40.1 - 25.0)) < 1e-6, e)

# the validator on a file without model_settings.config: the project brim still counts, no extra R25
def without(src, member, name):
    out = os.path.join(tmp, name)
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            if i.filename != member:
                zo.writestr(i, zi.read(i.filename))
    return out


MS = "Metadata/model_settings.config"
rep = validate.validate(without(moved(GB, 23.0, "nm13.3mf"), MS, "nm13b.3mf"), mode="strict")
# the same file with the load-line check switched off (the validator reads purgeline.lines from 1.5.2, purgeline.band before)
_entry, _off = ("lines", lambda mcfg, skipped=None: []) if hasattr(purgeline, "lines") else ("band", lambda mcfg: None)
_saved = getattr(purgeline, _entry)
setattr(purgeline, _entry, _off)
try:
    rep0 = validate.validate(os.path.join(tmp, "nm13b.3mf"), mode="strict")
finally:
    setattr(purgeline, _entry, _saved)
check("validator, no model_settings.config: the project brim (outer_only) still gives R41", len(r41(rep)) == 1 and "brim" in r41(rep)[0], r41(rep))
check("validator, no model_settings.config: check_load_line adds no R25 of its own",
      not r41(rep0) and len([f for f in rep.errors if f.rule == "R25"]) == len([f for f in rep0.errors if f.rule == "R25"]),
      ([str(f) for f in rep.errors if f.rule == "R25"], [str(f) for f in rep0.errors if f.rule == "R25"]))

# a job without brim or skirt keeps today's placement
e, s = run(P, obj(CUBE, copies=4), {"brim_type": '"no_brim"'})
check("no_brim, 4 cubes: centred as before", s is not None and abs(sum(y for _x, y in s.objects[0].inst) / 4 - 128) < 1e-9, e)

# the purgeline helpers (after the behaviour checks, so a base run prints those first)
_margin = getattr(purgeline, "margin", None)
if _margin is None:
    check("purgeline.margin exists", False)
else:
    def lookup(d):
        return lambda k: d.get(k)
    m, label = _margin(lookup({"brim_type": ["outer_only"], "brim_width": ["5"], "brim_object_gap": 0.1}))
    check("purgeline.margin: list and string values (outer_only, 5, 0.1) give 5.1 and a label", abs(m - 5.1) < 1e-9 and "brim" in label, (m, label))
    m, label = _margin(lookup({"skirt_loops": "2", "skirt_distance": "3", "initial_layer_line_width": "0.5"}))
    check("purgeline.margin: a skirt of 2 loops at 3 mm and 0.5 mm gives 4", abs(m - 4.0) < 1e-9 and "skirt" in label, (m, label))
    m, label = _margin(lookup({"skirt_loops": "2", "skirt_distance": "3", "nozzle_diameter": ["0.4"]}))
    check("purgeline.margin: no line width: 2 x nozzle (0.8) per loop, 3 + 1.6", abs(m - 4.6) < 1e-9, (m, label))
    m, label = _margin(lookup({"brim_type": "auto_brim", "brim_width": "5", "brim_object_gap": "0.1"}))
    check("purgeline.margin: auto_brim gives 0 (and auto_width gives 5.1)",
          m == 0 and label is None and abs(purgeline.auto_width(lookup({"brim_type": "auto_brim", "brim_width": "5", "brim_object_gap": "0.1"})) - 5.1) < 1e-9, (m, label))
    m, label = _margin(lookup({"brim_type": "outer_only", "brim_width": "5", "brim_object_gap": "0.1", "skirt_loops": "1", "skirt_distance": "2",
                               "initial_layer_line_width": "0.5"}))
    check("purgeline.margin: brim and skirt add up (5.1 + 2.5)", abs(m - 7.6) < 1e-9, (m, label))

# ---- 9. 1.5.1 P2: the move behind the load line does not run into a positioned part or the prime tower ---------------------------
# 100 cubes of 20 mm: centred they fill y 5.5..250.5 (10 rows, 5 mm apart) and reach into the band; moved back they fill y 11..256.
# A small part positioned in the strip y 251.5..255.5 is clear of the centred grid, but the moved grid would lie on it. The builder
# then keeps the grid centred and says why R41 stays; it must not report an overlap that its own move caused.
PIN = box_stl(4.0, 4.0, 5.0, "pin4.stl")
PINJOB = lambda pos, name: job(P, obj(PIN, position=pos) + cube(copies=100), name=name)
e, s = build_errors(PINJOB((15.5, 253.5), "pin1"), "pin1.3mf")
check("(f) positioned part in the strip the move would cover: R41 that names it (the move is not made)",
      "R41 plate 1" in e and "moving the grid behind the load line would put it on [[object]] #1 (Box)" in e and "load line" in e, e)
check("(f) ... and no overlap message for the builder's own move", "overlap" not in e and "R37" not in e, e)
_j = load_job(PINJOB((15.5, 253.5), "pin1b"))
_m = _j.profiles.resolve("machine", P)[0]
_bed = package.bed_rect(_m)
_objs, _errs, _w = package.load_geometry(_j, _bed, 250.0)
_lay = []
package.layout(_objs, _bed, _lay, purgeline.band(_m))
check("(f) layout leaves the positioned part where it is and the grid centred (front edge 5.5), without an overlap error",
      _objs[0].inst == [[15.5, 253.5]] and abs(min(y - 10.0 for _x, y in _objs[1].inst) - 5.5) < 1e-9 and not _lay,
      (_objs[0].inst, min(y - 10.0 for _x, y in _objs[1].inst), _lay))
# a positioned part on the same plate but clear of the moved grid (right of the last column, x 251.5..255.5): the grid still moves
e, s = build_errors(PINJOB((253.5, 253.5), "pinside"), "pinside.3mf")
cf = [y - 10.0 for _x, y in s.objects[1].inst] if s else []
check("(f) a positioned part clear of the moved grid: builds, the grid moves as before (front edge 11), the part stays",
      e == "" and cf and abs(min(cf) - 11.0) < 1e-9 and s.objects[0].inst == [[253.5, 253.5]], (e, cf[:1]))
# a positioned part inside the grid overlaps it where it is centred and where it is moved: the old overlap error, not blamed on the move
e, s = build_errors(PINJOB((115.5, 40.0), "pinmid"), "pinmid.3mf")
check("(f) a positioned part inside the grid area: the overlap error stays", "overlap" in e and "would put it on" not in e, e)

# prime tower: 2 filaments, the tower sits at the back right (165, 241 - depth). Two rows, left-aligned in the grid: a wide box
# (200 mm, reaches over the tower's x) whose back edge is 1 mm in front of the tower when centred, then a narrow box (100 mm) that
# is clear of the tower in x. The grid is 240 mm deep, so centred it starts at y 8 (in the band) and moves back 3 mm, which would
# put the wide box 2 mm into the tower.
def job2(objects, name):
    p = os.path.join(tmp, name + ".toml")
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "0.20mm Standard @BBL X1C"\n' % P)
        for col in ("#808080", "#FF0000"):
            fh.write('[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "%s"\n' % col)
        fh.write(objects)
    return p


def tower_of(name):
    """The tower box on plate 1 of a two-filament job with 5 mm high parts, from a build that does not touch it."""
    _e, _s = build_errors(job2(obj(box_stl(10.0, 10.0, 5.0, "probe.stl"), position=(60.0, 128.0)), name), name + ".3mf")
    assert _e == "" and _s is not None, _e
    from bambu3mf import wipetower
    return wipetower.tower_boxes(_s.config, 2, 5.0, (0.0, 0.0, 256.0, 256.0), 1)[0][:4]


TX0, TY0, TX1, TY1 = tower_of("towerprobe")
check("(f) tower probe: the prime tower is at the back right, clear of x 128 and with its front edge behind y 150",
      TX0 > 140.0 and TY0 > 150.0 and TY1 <= 256.0, (TX0, TY0, TX1, TY1))
TH = 240.0


def towerjob(gap, name):
    """The wide box's back edge, centred, is `gap` mm in front of the tower."""
    wd = TY0 - gap - (128.0 - TH / 2)
    return job2(obj(box_stl(200.0, wd, 5.0, "wide%s.stl" % name), position=None).replace('"Box"', '"Wide"')
                + obj(box_stl(100.0, TH - wd - 5.0, 5.0, "narrow%s.stl" % name)).replace('"Box"', '"Narrow"'), name)


e, s = build_errors(towerjob(1.0, "tw1"), "tw1.3mf")
check("(f) prime tower the move would hit: R41 naming the tower, the group stays centred",
      "R41 plate 1" in e and "moving the grid behind the load line would put it on the prime tower (x " in e, e)
check("(f) ... and no R37 overlap for the builder's own move", "R37" not in e and "overlap" not in e, e)
e, s = build_errors(towerjob(10.0, "tw10"), "tw10.3mf")
fr = [y - ob.d / 2 for ob in s.objects for _x, y in ob.inst] if s else []
check("(f) the same grid with the tower 10 mm away (more than the 3 mm move): moved as before, front edge 11, builds",
      e == "" and fr and abs(min(fr) - 11.0) < 1e-6, (e, fr[:2]))

# ---- 10. 1.5.1 P3: the calibration grid keeps its brim off the load line ---------------------------------------------------------
def calib(printer, ctype, settings=None, **kw):
    _n[0] += 1
    nm = "cal%d" % _n[0]
    p = os.path.join(tmp, nm + ".toml")
    if ctype == "mvs" and "0.6" in printer:                      # mvs needs the first layer as thick as the others
        settings = dict(settings or {}, initial_layer_print_height="0.24")
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n' % (printer, kw.get("process", "0.20mm Standard @BBL X1C")))
        if settings:
            fh.write("[settings]\n" + "".join("%s = %s\n" % kv for kv in sorted(settings.items())))
        fh.write('[[filament]]\npreset = "%s"\ncolor = "#808080"\n[calibration]\ntype = "%s"\n'
                 % (kw.get("filament", "Bambu PLA Basic @BBL P1S 0.4 nozzle"), ctype))
        if ctype == "mvs" and "0.6" in printer:
            fh.write("band_height = 4.8\n")                      # a whole number of 0.24 mm layers
    e, s = build_errors(p, nm + ".3mf")
    return e, (min(y - ob.d / 2 for ob in s.objects for _x, y in ob.inst) if s else None)


P06 = "Bambu Lab P1S 0.6 nozzle"
for ct in ("flow", "pa", "mvs", "tolerance"):
    e, f = calib(P06, ct, OUTER, **N06)
    check("(e) calibration %s, P1S 0.6 nozzle, 5 mm outer brim: builds, front edge - 5.1 on or behind y 15 (front %r)" % (ct, f),
          e == "" and f is not None and f - 5.1 >= 15.0 - 1e-6, e)
e, f = calib(P, "flow", OUTER)
check("(e) calibration flow, P1S 0.4 nozzle, outer brim: front edge - 5.1 on or behind y 11 (front %r)" % f,
      e == "" and f is not None and f - 5.1 >= 11.0 - 1e-6, e)
e, f = calib(P06, "flow", **N06)
check("calibration flow, P1S 0.6 nozzle, no brim: front edge 16 as before (%r)" % f, e == "" and f is not None and abs(f - 16.0) < 1e-6, e)
e, f = calib(P, "flow")
check("calibration flow, P1S 0.4 nozzle, no brim: front edge 16 as before (%r)" % f, e == "" and f is not None and abs(f - 16.0) < 1e-6, e)
e, f = calib(P06, "flow", {"brim_type": '"outer_only"', "brim_width": "5", "brim_object_gap": "0.1", "skirt_loops": "0"}, **N06)
check("calibration flow, 0.6 nozzle, brim: the front margin is 20.1 (+1 clearance): front %r" % f, e == "" and f is not None and abs(f - 21.1) < 1e-6, e)
e, f = calib("Bambu Lab X1 Carbon 0.4 nozzle", "flow", OUTER, filament="Bambu PLA Basic @BBL X1C")
check("calibration flow, X1 Carbon, outer brim: front margin 12 + 5.1 = 17.1 (+1 clearance): front %r (1.5.2; 1.5.1: 16)" % f,
      e == "" and f is not None and abs(f - 18.1) < 1e-6, e)
e, f = calib("Bambu Lab X1 Carbon 0.4 nozzle", "flow", filament="Bambu PLA Basic @BBL X1C")
check("calibration flow, X1 Carbon, no brim: front margin stays 15 (front 16; the band ends at 12): %r" % f,
      e == "" and f is not None and abs(f - 16.0) < 1e-6, e)

# ---- 11. 1.5.2 P2 (g): the skirt's first layer line width is the larger of the object and the process value -------------------------
# Process skirt (per object): 2 loops, 3 mm, process initial_layer_line_width 0.5 -> 4 mm, front edge 15 or more. An object that sets a
# thinner first layer line (0.3) must not shrink that margin (1.5.1 used the object's 0.3: 3.6 mm, front 14.6).
SKW = dict(SK, initial_layer_line_width="0.5")
e, s = run(P, cubeo(14.8, {"initial_layer_line_width": "0.3"}), SKW)
check("(g) object initial_layer_line_width 0.3 under a process skirt with 0.5, front edge 14.8: R41 keeps the process width (y 15)",
      "R41" in e and "skirt" in e and "y 15 or more" in e and "line width 0.5" in e, e)
e, s = run(P, cubeo(15.0, {"initial_layer_line_width": "0.3"}), SKW)
check("(g) the same object with its front edge at y 15: builds", e == "", e)
e, s = run(P, cubeo(15.2, {"initial_layer_line_width": "0.6"}), SKW)
check("(g) object initial_layer_line_width 0.6 over a process 0.5 (3 + 2 x 0.6 = 4.2 mm), front edge 15.2 (touching): builds", e == "", e)
e, s = run(P, cubeo(15.1, {"initial_layer_line_width": "0.6"}), SKW)
check("(g) object 0.6 over a process 0.5, front edge 15.1: R41, y 15.2", "R41" in e and "y 15.2 or more" in e, e)
e, s = run(P, cubeo(15.5, {"initial_layer_line_width": "0.3"}), dict(SK, initial_layer_line_width="0"))
check("(g) process line width 0 (automatic: 2 x 0.4 nozzle = 0.8 bound) and object 0.3, front edge 15.5: R41, y 15.6",
      "R41" in e and "y 15.6 or more" in e, e)
GW = built("vskw", cubeo(40.0, {"initial_layer_line_width": "0.3"}), SKW)
rep = validate.validate(moved(GW, 24.8, "vskw148.3mf"), mode="strict")
check("(g) validator: object line width 0.3 under a process skirt with 0.5, front edge 14.8: R41, y 15",
      len(r41(rep)) == 1 and "y 15 or more" in r41(rep)[0], r41(rep))
rep = validate.validate(moved(GW, 25.0, "vskw15.3mf"), mode="strict")
check("(g) validator: the same part at y 15: no R41", not r41(rep), r41(rep))

for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
