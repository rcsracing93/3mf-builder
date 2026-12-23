#!/usr/bin/env python3
"""R41 for every Bambu printer (1.5.2). The start G-codes of the P1S, P1P, X1, X1 Carbon, X1E and A1 draw lines on the plate
before the first layer; the others draw theirs off the plate or in a firmware macro. The expected boxes below are written out
from the P0 scan of every extruding move of every vendored start G-code (BF/eng/out/P0-LOADLINES.md, accepted in REVIEW-P0),
not taken from the module.
Checked: (coverage) every vendored Bambu machine preset has exactly its boxes, or is in the
no-band table with its reason; a preset in neither fails. (a)-(c), (j) per printer and nozzle: a part in the front band is an
R41 error naming the printer, a part touching its back edge builds; (d) the printers without a line on the plate: no R41;
(e) a line whose moves cannot be read gives no box and no error, the other lines keep theirs (1.5.3); (f) the conditional lines (X1 calibration, A1 flow
calibration line, Y 0..3); (i) the X1E back-right line: R41, no automatic move; the validator on P1P, X1 Carbon, A1, X1E.
Run: python3 -I tests/test_load_bands.py"""
import os, re, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job, JobError
from bambu3mf import package, validate, purgeline
from bambu3mf.profiles import ProfileSet

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

VERSIONS = ("2.9.2.62",)
NOZZLES = ("0.2", "0.4", "0.6", "0.8")
# plate coordinates: the G-code boxes plus the printer's extruder_offset (0x2 on the P1 and X1 printers, 0x0 on the A1)
P1 = {"0.2": (18.0, 3.0, 240.0, 13.0), "0.4": (18.0, 3.0, 240.0, 13.0), "0.6": (18.0, 3.0, 240.0, 17.0), "0.8": (18.0, 2.5, 240.0, 17.0)}
X1 = {"0.2": (18.0, 3.0, 240.0, 14.0), "0.4": (18.0, 3.0, 240.0, 14.0), "0.6": (18.0, 3.0, 240.0, 17.0), "0.8": (18.0, 2.5, 240.0, 14.0)}
L = [(128.0, 254.5, 253.0, 255.0), (252.5, 130.0, 253.0, 255.0)]        # X1E 0.2, 0.6, 0.8: the back-right L
A1 = (108.0, 0.0, 158.0, 3.0)                                            # centre Y 1, 4 mm wide (REVIEW-P0 D1), cut at y 0;
                                                                         # to X 158 with the wipe after the last leg (NOTE-P6 item 1)
TABLE = {
    "Bambu Lab P1S": {n: [P1[n]] for n in NOZZLES},
    "Bambu Lab P1P": {n: [P1[n]] for n in NOZZLES},
    "Bambu Lab X1": {n: [X1[n]] for n in NOZZLES},
    "Bambu Lab X1 Carbon": {n: [X1[n]] for n in NOZZLES},
    "Bambu Lab X1E": {"0.2": [X1["0.2"]] + L, "0.4": [X1["0.4"]], "0.6": [X1["0.6"]] + L, "0.8": [X1["0.8"]] + L},
    "Bambu Lab A1": {n: [A1] for n in NOZZLES},
}
NO_BAND = {
    "Bambu Lab A1 mini": "load line in front of the plate (Y -4 and -2.5)",
    "Bambu Lab A2L": "load line in a G130 firmware macro at Y -0.2",
    "Bambu Lab P2S": "load line in a G130 firmware macro at Y -0.2",
    "Bambu Lab X2D": "load line in a G130 firmware macro at Y -0.2",
    "Bambu Lab H2C": "load line off the plate at Y -0.5 (after G28.140)",
    "Bambu Lab H2D": "load line off the plate at Y -0.5",
    "Bambu Lab H2D Pro": "load line off the plate at Y -0.5",
    "Bambu Lab H2S": "load line off the plate at Y -0.5",
    "Bambu Lab H3C": "load line off the plate at Y -0.5 (after the record-data macros)",
    "Bambu Lab P3C": "load line off the plate at Y -0.5 (after the record-data macros)",
}
NAME = re.compile(r"^(.*) (0\.[2468]) nozzle$")
# 1.5.1 had only band() (one box or None); with that fallback a run on the base reports each wrong box instead of stopping
bands = getattr(purgeline, "bands", None) or (lambda c: [purgeline.band(c)] if purgeline.band(c) else [])

# ---- coverage: every vendored Bambu machine preset ---------------------------------------------------------------------
n_seen = 0
for ver in VERSIONS:
    ps = ProfileSet(ver, os.path.join(ROOT, "studio"))
    for name in ps.names("machine"):
        n_seen += 1
        cfg = ps.resolve("machine", name)[0]
        m = NAME.match(name)
        got = bands(cfg)
        if m and m.group(1) in TABLE:
            want = TABLE[m.group(1)][m.group(2)]
            check("coverage %s %s: %s" % (ver, name, want), got == want, got)
            check("coverage %s %s: band() is the front box" % (ver, name), purgeline.band(cfg) == want[0], purgeline.band(cfg))
        elif m and m.group(1) in NO_BAND:
            check("coverage %s %s: no band (%s)" % (ver, name, NO_BAND[m.group(1)]), got == [] and purgeline.band(cfg) is None, got)
        else:
            check("coverage %s %s: in the band table or the no-band table" % (ver, name), False, got)
check("coverage: 64 vendored machine presets seen", n_seen == 64, n_seen)

# ---- (e) a line whose moves cannot be read: no box for it, no error ------------------------------------------------------
ps = ProfileSet("2.9.2.62", os.path.join(ROOT, "studio"))


def changed(printer, old, new):
    cfg = dict(ps.resolve("machine", printer)[0])
    s = cfg["machine_start_gcode"]
    s = s[0] if isinstance(s, list) else s
    check("(e) %s: the start G-code holds %r" % (printer, old), old in s)
    cfg["machine_start_gcode"] = s.replace(old, new, 1)
    return bands(cfg)


check("(e) P1S 0.4, the load line's turn up to Y 11 removed: no band", changed("Bambu Lab P1S 0.4 nozzle", "\nG0 Y11 E0.700", "\n") == [])
# 1.5.3 P2 (Fable Low 3): a line that cannot be read gives no box, the lines that are read keep theirs (tests/test_r41_unread.py)
check("(e) X1 Carbon 0.4, the final purge line's moves changed: the load line and calibration box stay",
      changed("Bambu Lab X1 Carbon 0.4 nozzle", "M109 S{nozzle_temperature_initial_layer[initial_no_support_extruder]}\nG1 Z0.2\nG0 X239",
              "M109 S{nozzle_temperature_initial_layer[initial_no_support_extruder]}\nG1 Z0.3\nG0 X239") == [X1["0.4"]])
check("(e) X1E 0.2, the back-right line's moves changed: only the front box",
      changed("Bambu Lab X1E 0.2 nozzle", "\nG0 X253 E6.4", "\nG0 X253 E6.4\nG1 X200") == [X1["0.2"]])
check("(e) A1 0.4, the flow calibration line's start changed: no band",
      changed("Bambu Lab A1 0.4 nozzle", "G1 X108.000 Y1.000 F30000", "G1 X{first_x} Y1.000 F30000") == [])
# PRE-1.5.2 finding 2: a changed line gives no box, never a box that is too small
# the leg after "G0 X128 E10" (the block the pattern reads; the earlier "extrude cali test" block starts with E8)
leg = changed("Bambu Lab A1 0.4 nozzle", "E10  F{outer_wall_volumetric_speed/(24/20)    * 60}\n    G0 X133",
              "E10  F{outer_wall_volumetric_speed/(24/20)    * 60}\n    G1 X133")
check("(e) A1 0.4, the second flow calibration leg written as G1: no band (not a line cut short at X 128)", leg == [], leg)
check("(e) X1 Carbon 0.4, the final purge line goes on after its Y move: no purge box (the load line and calibration box stay)",
      changed("Bambu Lab X1 Carbon 0.4 nozzle", "\nG0 Y12 E0.7 F{outer_wall_volumetric_speed/(0.3*0.5)/4* 60}\n",
              "\nG0 Y12 E0.7 F{outer_wall_volumetric_speed/(0.3*0.5)/4* 60}\nG0 X100 Y30 E5\n") == [X1["0.4"]])
check("(e) X1E 0.2, the back-right line goes on after its last move: no back-right box (the front box stays)",
      changed("Bambu Lab X1E 0.2 nozzle", "\nG0 X128 E6.4", "\nG0 X128 E6.4\nG0 Y200 E3") == [X1["0.2"]])
check("(e) X1 Carbon 0.4, a relative (G91) X/Y move in the calibration block: no calibration box (load and purge lines stay)",
      changed("Bambu Lab X1 Carbon 0.4 nozzle", "G0 F1200.0 X210 Y1.5  Z0.2 E0.357",
              "G0 F1200.0 X210 Y1.5  Z0.2 E0.357\n    G91\n    G0 X-5 Y-3 E0.2\n    G90") == [X1["0.4"]])
check("(e) X1 Carbon 0.4, an arc (G2) in the calibration block: no calibration box (load and purge lines stay)",
      changed("Bambu Lab X1 Carbon 0.4 nozzle", "G0 F1200.0 X210 Y1.5  Z0.2 E0.357",
              "G0 F1200.0 X210 Y1.5  Z0.2 E0.357\n    G2 X200 Y30 I5 J5 E1") == [X1["0.4"]])
dot = changed("Bambu Lab X1 Carbon 0.4 nozzle", "G0 F1200.0 X220 Y8    Z0.2", "G0 F1200.0 X220 Y.5    Z0.2")
check("(e) X1 Carbon 0.4, a calibration move to Y.5 (no leading 0): the front box reaches G-code Y 0.5, plate y 2.5", dot[:1] == [(18.0, 2.5, 240.0, 14.0)], dot)
# NOTE-P6 item 2: the 1.5.1 forms of the P1S load line still give the band (an edited comment, no "G0 E.. F300" line)
check("(e) P1S 0.4, the start move's comment edited: the band as before",
      changed("Bambu Lab P1S 0.4 nozzle", "F18000;Move to start position\n", "F18000 ; start of the load line\n") == [P1["0.4"]])
check("(e) P1S 0.4, the start move without a comment: the band as before",
      changed("Bambu Lab P1S 0.4 nozzle", "F18000;Move to start position\n", "F18000\n") == [P1["0.4"]])
cfg = dict(ps.resolve("machine", "Bambu Lab P1S 0.4 nozzle")[0])
s = cfg["machine_start_gcode"]
s = s[0] if isinstance(s, list) else s
s2 = re.sub(r"(F18000;Move to start position\n(?:[^\n]*\n){0,4}?)G0 E[\d.]+ F300\n", r"\1", s, count=1)   # M109, G1 Z0.2 between
check("(e) P1S 0.4: the start G-code holds a G0 E.. F300 line after the start move", s2 != s)
cfg["machine_start_gcode"] = s2
check("(e) P1S 0.4, the G0 E.. F300 line removed: the band as before", bands(cfg) == [P1["0.4"]], bands(cfg))
check("(e) X1 Carbon 0.4, the start move's comment edited: the box as before",
      changed("Bambu Lab X1 Carbon 0.4 nozzle", "Y1.0 Z0.8 F18000;Move to start position\n", "Y1.0 Z0.8 F18000 ; edited\n")[:1] == [X1["0.4"]])
cfg = dict(ps.resolve("machine", "Bambu Lab X1 Carbon 0.4 nozzle")[0])
cfg["machine_start_gcode"] = "G28\nG1 X18 Y1 Z0.3 F3000\nG1 X200 E20\n"
check("(e) a start G-code with no anchor (a plain line): no band", bands(cfg) == [] and purgeline.band(cfg) is None)
check("(e) a config without a start G-code: no band", bands({"printer_model": "Bambu Lab X1 Carbon"}) == [])

# ---- the offset: the first nozzle's entry, "XxY"; a value that is not one counts as 0x0
p1s = ps.resolve("machine", "Bambu Lab P1S 0.4 nozzle")[0]
for off, want in ((["0x2"], (18.0, 3.0, 240.0, 13.0)), ("0X0", (18.0, 1.0, 240.0, 11.0)), (["-1.5x0.5", "9x9"], (16.5, 1.5, 238.5, 11.5)),
                  (["abc"], (18.0, 1.0, 240.0, 11.0)), ([], (18.0, 1.0, 240.0, 11.0)), (None, (18.0, 1.0, 240.0, 11.0)), ([5], (18.0, 1.0, 240.0, 11.0))):
    check("extruder_offset %r: the P1S line at %s" % (off, want), bands(dict(p1s, extruder_offset=off)) == [want], bands(dict(p1s, extruder_offset=off)))

# ---- (f) the conditional lines are inside the boxes ---------------------------------------------------------------------
x1 = ps.resolve("machine", "Bambu Lab X1 Carbon 0.4 nozzle")[0]["machine_start_gcode"]
x1 = x1[0] if isinstance(x1, list) else x1
cal = x1[x1.find("M1002 judge_flag extrude_cali_flag\nM622 J1"):]
cal = cal[:cal.find("M623")]
ys = [float(v) for v in re.findall(r"\bG[01] [^\n;]*\bY(\d+(?:\.\d+)?)", cal)]
check("(f) X1 Carbon: the calibration lines (M622 J1) reach Y %g, inside the band Y 1..12" % (max(ys) if ys else -1),
      ys and max(ys) <= 12.0 and min(ys) >= 1.0, ys[:5])
a1 = ps.resolve("machine", "Bambu Lab A1 0.4 nozzle")[0]["machine_start_gcode"]
a1 = a1[0] if isinstance(a1, list) else a1
i = a1.find("G1 X108.000 Y1.000 F30000")
check("(f) A1: the flow calibration line starts at X 108, Y 1 inside M622 J1", i > 0 and a1.rfind("M622 J1", 0, i) > a1.rfind("M623", 0, i))
check("(f) A1: purgeline.A1_HALF_WIDTH is 2.0 (4 mm line)", getattr(purgeline, "A1_HALF_WIDTH", None) == 2.0)

# ---- the builder: per printer and nozzle -------------------------------------------------------------------------------
CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp()
NOB = {"brim_type": '"no_brim"', "skirt_loops": "0"}
_pick = {}


def presets(printer):
    """A process and a PLA filament made for this printer (2.9.2)."""
    if printer not in _pick:
        procs = ps.compatible("process", printer)
        proc = ([p for p in procs if "Standard" in p] or procs)[0]
        fils = [f for f in ps.compatible("filament", printer) if f.startswith("Bambu PLA Basic")]
        _pick[printer] = (proc, fils[0])
    return _pick[printer]


_n = [0]


def run(printer, objects, settings=NOB):
    _n[0] += 1
    proc, fil = presets(printer)
    p = os.path.join(tmp, "j%d.toml" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n' % (printer, proc))
        if settings:
            fh.write("[settings]\n" + "".join("%s = %s\n" % kv for kv in sorted(settings.items())))
        fh.write('[[filament]]\npreset = "%s"\ncolor = "#808080"\n%s' % (fil, objects))
    out = os.path.join(tmp, "j%d.3mf" % _n[0])
    try:
        return "", package.build(load_job(p), out), out
    except JobError as e:
        return " | ".join(e.problems), None, None
    except Exception as e:                                       # a failure after the R41 step (config): named, never hidden
        print("note %s: %s: %s" % (printer, type(e).__name__, e))
        return "LATER: %s: %s" % (type(e).__name__, e), None, None


def cube(cx, front, name="Cube"):
    return '[[object]]\nname = "%s"\nposition = [%r, %r]\n[[object.part]]\nmesh = "%s"\n' % (name, cx, front + 10.0, CUBE)


def short(printer):
    return printer[len("Bambu Lab "):]


for model, by in sorted(TABLE.items()):
    for nz in NOZZLES:
        printer = "%s %s nozzle" % (model, nz)
        b = by[nz][0]
        cx = (b[0] + b[2]) / 2.0
        e, s, _o = run(printer, cube(cx, (b[1] + b[3]) / 2.0))
        check("(a-c,j) %s: a part with its front edge at y %g (in the band): R41 naming the %s start G-code and y %g"
              % (printer, (b[1] + b[3]) / 2.0, short(model), b[3]),
              "R41" in e and ("the %s start G-code" % short(model)) in e and ("y %g or more" % b[3]) in e, e)
        e, s, _o = run(printer, cube(cx, b[3]))
        check("(a-c,j) %s: front edge at y %g (touching the band): builds" % (printer, b[3]), e == "", e)

e, s, _o = run("Bambu Lab X1 Carbon 0.4 nozzle", cube(128.0, 13.5))
check("(j) X1 Carbon 0.4: front edge at y 13.5 (behind the load line, on the final purge line): R41", "R41" in e and "y 14 or more" in e, e)
e, s, _o = run("Bambu Lab P1S 0.4 nozzle", cube(128.0, 13.0))
check("(a) P1S 0.4: front edge at y 13 builds", e == "", e)
e, s, _o = run("Bambu Lab P1S 0.8 nozzle", cube(128.0, 13.0))
check("(c) P1S 0.8: front edge at y 13 is in the 0.8 band (y 2.5..17): R41, y 17", "R41" in e and "y 17 or more" in e, e)
e, s, _o = run("Bambu Lab A1 0.4 nozzle", cube(128.0, 2.0))
check("(f) A1 0.4: front edge at y 2 over the flow calibration line: R41 naming it", "R41" in e and "flow-calibration line" in e and "A1" in e, e)
e, s, _o = run("Bambu Lab A1 0.4 nozzle", cube(170.0, 0.0))
check("(f) A1 0.4: a part right of the line (x 160..180, front edge y 0): builds", e == "", e)
# NOTE-P6 item 1: the wipe after the last leg (G91, G1 X1, G1 X4) ends at X 158
e, s, _o = run("Bambu Lab A1 0.4 nozzle", cube(164.0, 0.0))
check("(f) A1 0.4: a part at x 154..174, front edge y 0 (over the wipe, X 153..158): R41 naming the flow-calibration line",
      "R41" in e and "flow-calibration line" in e and "A1" in e, e)
e, s, _o = run("Bambu Lab A1 0.4 nozzle", cube(168.0, 0.0))
check("(f) A1 0.4: a part at x 158..178, front edge y 0 (touching the wipe end): builds", e == "", e)

# (d) no line on the plate: no R41 for a part with its front edge at y 1
for model in sorted(NO_BAND):
    printer = "%s 0.4 nozzle" % model
    e, s, _o = run(printer, cube(128.0, 1.0))
    # R41 is checked before the config is built, so a failure in the config step ("LATER") comes after a pass of R41
    check("(d) %s: a part with its front edge at y 1: no R41 (%s)" % (printer, NO_BAND[model]),
          "R41" not in e and (e == "" or e.startswith("LATER: ")), e)

# (i) the X1E back-right line
for nz in ("0.2", "0.6", "0.8"):
    printer = "Bambu Lab X1E %s nozzle" % nz
    e, s, _o = run(printer, cube(200.0, 235.5))
    check("(i) %s: a part reaching y 255.5 at x 190..210: R41 naming the back-right line, back edge y 254.5 or less" % printer,
          "R41" in e and "back-right line" in e and "X1E" in e and "back edge is at y 254.5 or less" in e, e)
    e, s, _o = run(printer, cube(244.0, 128.0))
    check("(i) %s: a part at x 234..254, y 128..148: R41 on the right strip, right edge x 252.5 or less" % printer,
          "R41" in e and "back-right line" in e and "right edge is at x 252.5 or less" in e, e)
    e, s, _o = run(printer, cube(200.0, 234.5))
    check("(i) %s: back edge at y 254.5 (touching): builds" % printer, e == "", e)
e, s, _o = run("Bambu Lab X1E 0.4 nozzle", cube(200.0, 235.5))
check("(i) X1E 0.4 (no back-right line): the same part builds", e == "", e)
BIG = os.path.join(tmp, "big.stl")
with open(BIG, "w") as fh:                                     # a 100 x 200 mm box, 2 mm high
    w, d, h = 100.0, 200.0, 2.0
    v = [(x, y, z) for z in (0.0, h) for y in (-d / 2, d / 2) for x in (-w / 2, w / 2)]
    fh.write("solid b\n")
    for q in ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)):
        for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
            fh.write(" facet normal 0 0 0\n  outer loop\n" + "".join("   vertex %r %r %r\n" % v[k] for k in t) + "  endloop\n endfacet\n")
    fh.write("endsolid b\n")
e, s, _o = run("Bambu Lab X1E 0.2 nozzle", '[[object]]\nname = "Big"\nposition = [200.0, 155.0]\n[[object.part]]\nmesh = "%s"\n' % BIG)
check("(i) X1E 0.2: a 100 x 200 mm part at x 150..250, y 55..255 (on the bed, over the back-right line): R41, not moved",
      "R41" in e and "back-right" in e and "does not fit" not in e, e)
# PRE-1.5.2 finding 3: an automatic part 241 mm deep starts centred in the front band (y 7.5); the move behind y 14 would put
# its back edge at y 255, on the back-right line. The move is not made: R41 names the front line, not a line the user never touched.
DEEP = os.path.join(tmp, "deep.stl")
with open(DEEP, "w") as fh:                                    # a 100 x 241 mm box, 2 mm high
    w, d, h = 100.0, 241.0, 2.0
    v = [(x, y, z) for z in (0.0, h) for y in (-d / 2, d / 2) for x in (-w / 2, w / 2)]
    fh.write("solid d\n")
    for q in ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)):
        for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
            fh.write(" facet normal 0 0 0\n  outer loop\n" + "".join("   vertex %r %r %r\n" % v[k] for k in t) + "  endloop\n endfacet\n")
    fh.write("endsolid d\n")
e, s, _o = run("Bambu Lab X1E 0.2 nozzle", '[[object]]\nname = "Deep"\n[[object.part]]\nmesh = "%s"\n' % DEEP)
check("(i) X1E 0.2: an automatic part 241 mm deep is not moved onto the back-right line: R41 names the front line (y 14)",
      "R41" in e and "nozzle load line" in e and "y 14 or more" in e and "back-right" not in e, e)
AUTO4 = '[[object]]\nname = "Auto"\ncopies = 4\n[[object.part]]\nmesh = "%s"\n' % CUBE
e, s, _o = run("Bambu Lab X1E 0.2 nozzle", AUTO4)
e4, s4, _o = run("Bambu Lab X1E 0.4 nozzle", AUTO4)
check("(i) X1E 0.2: 4 automatic cubes away from both lines: placed as on the X1E 0.4",
      e == "" and e4 == "" and s.objects[0].inst == s4.objects[0].inst, (e, e4))

# a skirt round the plate on the back-right line names the back-most part
e, s, _o = run("Bambu Lab X1E 0.2 nozzle", cube(200.0, 232.0, "Back") + cube(100.0, 100.0, "Front"),
               {"brim_type": '"no_brim"', "skirt_loops": "2", "skirt_distance": "3", "skirt_per_object": "0", "initial_layer_line_width": "0.5"})
check("(i) X1E 0.2, a skirt round the plate (4 mm) reaching the back-right line: R41 naming the back-most part and y 250.5",
      "R41" in e and "back-most is [[object]] #1 (Back)" in e and "back edge is at y 250.5 or less" in e, e)
# F-P1-1 (REVIEW-P1): the skirt reaches the strip along Y (x 252.5..253): name the right-most part, not the back-most one.
# A: x 230..250, y 130..150 (clear itself; its skirt reaches x 254). B: x 90..110, y 220..240 (back-most; skirt to y 244, clear of y 254.5).
SKIRT4 = {"brim_type": '"no_brim"', "skirt_loops": "2", "skirt_distance": "3", "skirt_per_object": "0", "initial_layer_line_width": "0.5"}
e, s, _o = run("Bambu Lab X1E 0.2 nozzle", cube(240.0, 130.0, "A") + cube(100.0, 220.0, "B"), SKIRT4)
check("(i) F-P1-1 X1E 0.2, a skirt round the plate reaching the back-right strip along Y: R41 naming the right-most part (A), x 248.5",
      "R41" in e and "right-most is [[object]] #1 (A)" in e and "Move the right-most part" in e
      and "right edge is at x 248.5 or less" in e and "(B)" not in e, e)
e, s, good = run("Bambu Lab X1E 0.2 nozzle", cube(200.0, 130.0, "A") + cube(100.0, 190.0, "B"), SKIRT4)
check("(i) F-P1-1 validator: the file with A at x 200 and B at y 200 builds", e == "" and good, e)
if good:
    with zipfile.ZipFile(good) as zi:
        t = zi.read("3D/3dmodel.model").decode()
    pos = iter([(240.0, 140.0), (100.0, 230.0)])                 # the items in object order: A, then B
    t2 = re.sub(r'(<item [^>]*transform="1 0 0 0 1 0 0 0 1 )[^ ]+ [^ ]+ ', lambda m: m.group(1) + "%r %r " % next(pos), t)
    vf = os.path.join(tmp, "vskirt.3mf")
    with zipfile.ZipFile(good) as zi, zipfile.ZipFile(vf, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            zo.writestr(i, t2.encode() if i.filename == "3D/3dmodel.model" else zi.read(i.filename))
    f = [str(x) for x in validate.validate(vf).problems if x.rule == "R41"]
    check("(i) F-P1-1 validator: A moved to x 230..250, B to y 220..240: one R41 naming the right-most part at x 230.0..250.0, x 248.5",
          len(f) == 1 and "right-most part is at x 230.0..250.0" in f[0] and "Move the right-most part" in f[0]
          and "right edge is at x 248.5 or less" in f[0], f)

# messages name the printer, never "P1S" on another printer
e, s, _o = run("Bambu Lab P1P 0.4 nozzle", cube(128.0, 5.0))
check("P1P: the message names the P1P, not the P1S", "the P1P start G-code" in e and "P1S" not in e, e)

# ---- the validator ---------------------------------------------------------------------------------------------------
def moved(src, x, y, name):
    out = os.path.join(tmp, name)
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "3D/3dmodel.model":
                t = d.decode()
                t2 = re.sub(r'(<item [^>]*transform="1 0 0 0 1 0 0 0 1 )[^ ]+ [^ ]+ ', r"\g<1>%r %r " % (x, y), t, count=1)
                assert t2 != t
                d = t2.encode()
            zo.writestr(i, d)
    return out


def r41(path):
    return [str(f) for f in validate.validate(path).problems if f.rule == "R41"]


for printer, bad, okp, word in (("Bambu Lab P1P 0.4 nozzle", (128.0, 21.0), (128.0, 23.0), "P1P"),
                                ("Bambu Lab X1 Carbon 0.4 nozzle", (128.0, 23.5), (128.0, 24.0), "X1 Carbon"),
                                ("Bambu Lab A1 0.4 nozzle", (128.0, 12.0), (128.0, 13.0), "A1"),
                                ("Bambu Lab X1E 0.6 nozzle", (200.0, 246.0), (200.0, 244.5), "back-right line"),
                                ("Bambu Lab P1S 0.8 nozzle", (128.0, 26.5), (128.0, 27.0), "P1S")):
    e, s, good = run(printer, cube(128.0, 118.0))
    check("validator %s: the centred file builds" % printer, e == "" and good, e)
    if not good:
        continue
    check("validator %s: the centred file has no R41" % printer, not r41(good), r41(good))
    f = r41(moved(good, bad[0], bad[1], "vb%d.3mf" % _n[0]))
    check("validator %s: a part at %r: R41 naming %s" % (printer, bad, word), len(f) == 1 and word in f[0], f)
    f = r41(moved(good, okp[0], okp[1], "vo%d.3mf" % _n[0]))
    check("validator %s: a part at %r (touching): no R41" % (printer, okp), not f, f)
# NOTE-P6 item 1: builder and validator agree on the A1 wipe (X 153..158)
e, s, good = run("Bambu Lab A1 0.4 nozzle", cube(128.0, 118.0))
if good:
    f = r41(moved(good, 164.0, 10.0, "va1w.3mf"))
    check("validator A1 0.4: a part at x 154..174, y 0..20 (over the wipe): R41 naming the A1", len(f) == 1 and "A1" in f[0], f)
    f = r41(moved(good, 168.0, 10.0, "va1t.3mf"))
    check("validator A1 0.4: a part at x 158..178, y 0..20 (touching the wipe end): no R41", not f, f)
for model in ("Bambu Lab A1 mini", "Bambu Lab P2S"):
    e, s, good = run("%s 0.4 nozzle" % model, cube(90.0, 60.0))
    if good:
        f = r41(moved(good, 90.0, 11.0, "vn%d.3mf" % _n[0]))
        check("validator %s 0.4: a part at the front edge: no R41" % model, not f, f)
    else:
        check("validator %s 0.4: the file builds" % model, False, e)

for f in fails:                                                 # again at the end, so a long run shows them last
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
