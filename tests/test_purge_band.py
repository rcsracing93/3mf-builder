#!/usr/bin/env python3
"""R41 (1.5.0): the nozzle load line of the P1S. Before the first layer, the P1S start G-code draws a load line along the front of
the bed: X 18 to 240 at Y 1.0 and Y 1.5, with a turn up to Y 11 at X 240 (vendored machine_start_gcode, "nozzle load line"). A
part that reaches into the band X 18..240, Y 1..11 is printed over that line. Checked: the band comes from the vendored start
G-code of every P1S nozzle in every supported Studio version, and only for the P1S; the builder refuses a part at Y 7.6 and
takes one at Y 11; automatic placement moves a crowded plate behind the band (and only when it has to); the calibration grid
starts behind it; the validator reports R41 on a file with a part at Y 7.6, and not for another printer.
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


def job(printer, objects, version="2.9.2", name="j", filament="Bambu PLA Basic @BBL P1S 0.4 nozzle"):
    p = os.path.join(tmp, name + ".toml")
    with open(p, "w") as fh:
        fh.write('studio = "%s"\nprinter = "%s"\nprocess = "0.20mm Standard @BBL X1C"\n[[filament]]\npreset = "%s"\ncolor = "#808080"\n%s'
                 % (version, printer, filament, objects))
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
    for other in ("Bambu Lab X1 Carbon 0.4 nozzle", "Bambu Lab P1P 0.4 nozzle", "Bambu Lab A1 0.4 nozzle"):
        mcfg = j.profiles.resolve("machine", other)[0]
        check("%s %s: no band (the rule is for the P1S in 1.5.0)" % (version, other), purgeline.band(mcfg) is None)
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
check("X1 Carbon, the same part at Y 7.6: no R41 (P1S only)", "R41" not in e, e)

# ---- 3. automatic placement: a full plate moves behind the band ----------------------------------------------
e, s = build_errors(job("Bambu Lab P1S 0.4 nozzle", cube(copies=100), name="full"), "full.3mf")
fronts = [y - s.objects[0].d / 2 for _x, y in s.objects[0].inst] if s else []
check("P1S, 100 cubes (10 rows, 245 mm deep): built, every front edge at Y 11 or more (lowest %.2f)" % (min(fronts) if fronts else -1),
      e == "" and fronts and min(fronts) >= 11.0 - 1e-9, e)
check("P1S, 100 cubes: the back row still on the bed", s is not None and max(y + s.objects[0].d / 2 for _x, y in s.objects[0].inst) <= 256 + 1e-9)
e2, s2 = build_errors(job("Bambu Lab X1 Carbon 0.4 nozzle", cube(copies=100), name="fullx", filament="Bambu PLA Basic @BBL X1C"), "fullx.3mf")
fronts2 = [y - s2.objects[0].d / 2 for _x, y in s2.objects[0].inst] if s2 else []
check("X1 Carbon, 100 cubes: placed as before (centred, front edge 5.5)", e2 == "" and fronts2 and abs(min(fronts2) - 5.5) < 1e-9, (e2, fronts2[:1]))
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
check("validator: the same move on an X1 Carbon file is not R41", not [f for f in rep.errors if f.rule == "R41"])

print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
