#!/usr/bin/env python3
"""R41 with one start G-code line that cannot be read (1.5.3 P2, Fable Low 3, DECISIONS 95). 1.5.2 dropped every box when one
line's moves were not in the form purgeline.py reads. Now the lines that are read keep their boxes and are checked, and the
builder and the validator give the same warning naming the line that was not read and the printer.
Checked: (c) lines(cfg, skipped) per changed line (X1E 0.2 back-right, X1 Carbon 0.4 calibration block and final purge line,
X1E 0.2 load line); the builder: a part in the front box is still R41 and the stopped job still carries the warning (Fable
1.5.3 item 6), a part on the unread back-right line builds with the warning; the validator on the built file: the same, with the
same warning text.
Run: python3 -I tests/test_r41_unread.py"""
import json, os, re, sys, tempfile, zipfile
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

ps = ProfileSet("2.9.2.62", os.path.join(ROOT, "studio"))
X1_04 = (18.0, 1.0, 240.0, 12.0)
X1E_02 = (18.0, 1.0, 240.0, 12.0)
L = [(128.0, 252.5, 253.0, 253.0), (252.5, 128.0, 253.0, 253.0)]
BACK_GOES_ON = ("\nG0 X128 E6.4", "\nG0 X128 E6.4\nG0 Y200 E3")             # the back-right line goes on after its last move
CALI_G91 = ("G0 F1200.0 X210 Y1.5  Z0.2 E0.357", "G0 F1200.0 X210 Y1.5  Z0.2 E0.357\n    G91\n    G0 X-5 Y-3 E0.2\n    G90")


def lines(cfg, skipped):
    """purgeline.lines(cfg, skipped); 1.5.2 had no `skipped` (so a run on the base reports each check instead of stopping)."""
    try:
        return purgeline.lines(cfg, skipped)
    except TypeError:
        return purgeline.lines(cfg)


def start(printer):
    s = ps.resolve("machine", printer)[0]["machine_start_gcode"]
    return s[0] if isinstance(s, list) else s


def changed(printer, old, new):
    """(boxes, skipped) for the printer's start G-code with `old` replaced by `new` once."""
    cfg = dict(ps.resolve("machine", printer)[0])
    s = start(printer)
    check("(c) %s: the start G-code holds %r" % (printer, old), old in s)
    cfg["machine_start_gcode"] = s.replace(old, new, 1)
    skipped = []
    got = [b for b, _w, _t in lines(cfg, skipped)]
    return got, skipped


# ---- (c) the lines that are read keep their boxes ------------------------------------------------------------------------
got, sk = changed("Bambu Lab X1E 0.2 nozzle", *BACK_GOES_ON)
check("(c) X1E 0.2, the back-right line goes on after its last move: the front box stays, the back-right line is named",
      got == [X1E_02] and sk == ["back-right line"], (got, sk))
got, sk = changed("Bambu Lab X1 Carbon 0.4 nozzle", *CALI_G91)
check("(c) X1 Carbon 0.4, a relative (G91) move in the calibration block: the load and purge lines stay (y 1..12), the calibration lines are named",
      got == [X1_04] and sk == ["calibration lines"], (got, sk))
got, sk = changed("Bambu Lab X1 Carbon 0.4 nozzle", "M109 S{nozzle_temperature_initial_layer[initial_no_support_extruder]}\nG1 Z0.2\nG0 X239",
                  "M109 S{nozzle_temperature_initial_layer[initial_no_support_extruder]}\nG1 Z0.3\nG0 X239")
check("(c) X1 Carbon 0.4, the final purge line's moves changed: the load line and calibration lines stay, the purge line is named",
      got == [X1_04] and sk == ["final purge line"], (got, sk))
got, sk = changed("Bambu Lab X1E 0.2 nozzle", "\nG0 Y11 E0.700", "\n")
check("(c) X1E 0.2, the load line's turn removed: the calibration lines and the back-right L stay, the load line is named",
      len(got) == 3 and got[1:] == L and got[0][1] >= 1.0 and got[0][3] == 12.0 and sk == ["nozzle load line"], (got, sk))
cfg = dict(ps.resolve("machine", "Bambu Lab X1E 0.2 nozzle")[0])
sk = []
check("(c) X1E 0.2 as vendored: every line read, none named", [b for b, _w, _t in lines(cfg, sk)] == [X1E_02] + L and sk == [], sk)
# PRE-1.5.3 finding 1: the A1 line's anchor is there, a leg is not as read (G1, not G0): no box, and the line is named
A1_LEG = ("E10  F{outer_wall_volumetric_speed/(24/20)    * 60}\n    G0 X133", "E10  F{outer_wall_volumetric_speed/(24/20)    * 60}\n    G1 X133")
got, sk = changed("Bambu Lab A1 0.4 nozzle", *A1_LEG)
check("(c) A1 0.4, the second flow-calibration leg written as G1: no box, the flow-calibration line is named",
      got == [] and sk == ["flow-calibration line"], (got, sk))
# no vendored machine preset (180, three Studio versions) has a line that is not read
named = []
for ver in ("2.8.2.61", "2.9.1.70", "2.9.2.62"):
    pv = ProfileSet(ver, os.path.join(ROOT, "studio"))
    for nm in pv.names("machine"):
        sk = []
        lines(pv.resolve("machine", nm)[0], sk)
        if sk:
            named.append((ver, nm, sk))
check("(c) every vendored machine preset: no line named as not read", not named, named[:4])

# ---- the builder and the validator --------------------------------------------------------------------------------------
CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp(prefix="r41unread.")
WARN = purgeline.unread_message("back-right line", "X1E") if hasattr(purgeline, "unread_message") else "not checked for the back-right line on the X1E"
_n = [0]


def run(printer, cx, cy, swap):
    """Build one 20 mm cube centred at (cx, cy) on the printer, with its start G-code changed by swap = (old, new).
    Returns (errors text, warnings, 3MF path or None)."""
    _n[0] += 1
    procs = ps.compatible("process", printer)
    proc = ([p for p in procs if "Standard" in p] or procs)[0]
    fil = [f for f in ps.compatible("filament", printer) if f.startswith("Bambu PLA Basic")][0]
    p = os.path.join(tmp, "j%d.toml" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n[settings]\nbrim_type = "no_brim"\nskirt_loops = 0\n'
                 '[[filament]]\npreset = "%s"\ncolor = "#808080"\n[[object]]\nname = "Cube"\nposition = [%r, %r]\n[[object.part]]\nmesh = "%s"\n'
                 % (printer, proc, fil, cx, cy, CUBE))
    job = load_job(p)
    orig = job.profiles.resolve

    def resolve(kind, name, *a, **k):                   # the machine preset with the changed start G-code (builder R41 reads it)
        r = orig(kind, name, *a, **k)
        if kind != "machine":
            return r
        c = dict(r[0])
        s = c["machine_start_gcode"]
        c["machine_start_gcode"] = (s[0] if isinstance(s, list) else s).replace(swap[0], swap[1], 1)
        return (c,) + tuple(r[1:])
    job.profiles.resolve = resolve
    out = os.path.join(tmp, "j%d.3mf" % _n[0])
    try:
        s = package.build(job, out)
        return "", list(getattr(s, "warnings", None) or job.warnings or []), out
    except JobError as e:
        return " | ".join(e.problems), list(job.warnings or []), None


e, w, _o = run("Bambu Lab X1E 0.2 nozzle", 128.0, 15.0, BACK_GOES_ON)
check("(c) builder X1E 0.2, back-right line unread: a part with its front edge at y 5 is still R41 (the load line, y 12)",
      "R41" in e and "nozzle load line" in e and "y 12 or more" in e, e)
check("(c) builder X1E 0.2, the job stops: its error still carries the warning that the back-right line was not read (Fable 1.5.3 item 6)",
      ("warning: R41 " + WARN) in e, e)
e, w, good = run("Bambu Lab X1E 0.2 nozzle", 200.0, 245.0, BACK_GOES_ON)
check("(c) builder X1E 0.2, back-right line unread: a part on it (x 190..210, y 235..255) builds", e == "" and good, e)
check("(c) builder X1E 0.2: the warning names the back-right line and the X1E: %r" % ("R41 " + WARN),
      ("R41 " + WARN) in w, w)
e, w, _o = run("Bambu Lab X1 Carbon 0.4 nozzle", 128.0, 21.5, CALI_G91)
check("(c) builder X1 Carbon 0.4, calibration block unread: a part with its front edge at y 11.5 is still R41 (the purge line, y 12)",
      "R41" in e and "y 12 or more" in e, e)
e, w, _o = run("Bambu Lab X1 Carbon 0.4 nozzle", 128.0, 60.0, CALI_G91)
check("(c) builder X1 Carbon 0.4, calibration block unread: a clear part builds with the warning naming the calibration lines",
      e == "" and any(x.startswith("R41 not checked for the calibration lines on the X1 Carbon") for x in w), (e, w))
e, w, _o = run("Bambu Lab A1 0.4 nozzle", 128.0, 11.0, A1_LEG)
check("(c) builder A1 0.4, a flow-calibration leg unread: a part over the line builds with the warning naming it",
      e == "" and any(x.startswith("R41 not checked for the flow-calibration line on the A1") for x in w), (e, w))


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


if good:
    with zipfile.ZipFile(good) as zi:
        sg = json.loads(zi.read("Metadata/project_settings.config").decode())["machine_start_gcode"]
    sg = sg[0] if isinstance(sg, list) else sg
    check("(c) validator: the built file carries the changed start G-code", BACK_GOES_ON[1] in sg)
    rep = validate.validate(good, mode="strict")
    f41 = [x for x in rep.findings if x.rule == "R41"]
    check("(c) validator X1E 0.2, back-right line unread, the part on it: no R41 error, one R41 warning with the builder's text",
          not [x for x in f41 if x.level == "error"] and [x.msg for x in f41 if x.level == "warning"] == [WARN], [str(x) for x in f41])
    rep = validate.validate(moved(good, 128.0, 15.0), mode="strict")
    f41 = [x for x in rep.findings if x.rule == "R41"]
    check("(c) validator X1E 0.2, back-right line unread, the part moved to y 5..25: R41 error on the load line, and the warning",
          len([x for x in f41 if x.level == "error" and "nozzle load line" in x.msg]) == 1 and WARN in [x.msg for x in f41 if x.level == "warning"],
          [str(x) for x in f41])

for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
