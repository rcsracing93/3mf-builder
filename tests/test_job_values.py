#!/usr/bin/env python3
"""Values and command lines that were taken for something else, dropped or answered with a Python error (2.1.0, bug hunt G8).
Run: python3 -I tests/stub_run.py tests/test_job_values.py"""
import json, os, re, subprocess, sys, tempfile, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "scripts"))
import harness  # noqa: E402,F401 - the bundled presets, never those of an installed Studio
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
tmp = tempfile.mkdtemp()
os.environ["BAMBU_STUDIO_USER_DIR"] = os.path.join(tmp, "no-user-presets")
os.makedirs(os.environ["BAMBU_STUDIO_USER_DIR"])
from bambu3mf import package, studio_detect, summary, validate  # noqa: E402
studio_detect.detect = lambda: None
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []
CUBE = os.path.join(HERE, "data", "cube20.stl")
P1S = "Bambu Lab P1S 0.4 nozzle"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def job(settings="", fil="", obj="", tail="", top="", mesh='"%s"' % CUBE, body=True):
    return ('studio = "2.9.2"\nprinter = "%s"\nprocess = "0.20mm Standard @BBL X1C"\n%s\n[settings]\n%s\n[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\n'
            'color = "#111111"\n%s\n' % (P1S, top, settings, fil)
            + ('[[object]]\nname = "Box"\n%s\n[[object.part]]\nmesh = %s\n' % (obj, mesh) if body else "") + tail)


def write(name, text):
    p = os.path.join(tmp, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def build(text, out="x.3mf"):
    """(summary or None, error text). An error that is not a JobError shows as RAW."""
    try:
        j = load_job(write("x.toml", text))
        s = package.build(j, os.path.join(tmp, out))
        summary.format_summary(j, s)
        return s, ""
    except JobError as e:
        return None, "\n".join(e.problems)
    except Exception as e:                                      # noqa: BLE001
        return None, "RAW %s: %s" % (type(e).__name__, e)


def refused(name, text, *words):
    s, e = build(text)
    check(name, s is None and "RAW" not in e and all(w in e for w in words), e or "built")


def layers(s):
    n = "Metadata/custom_gcode_per_layer.xml"
    with zipfile.ZipFile(s.path) as z:
        return re.findall(r'top_z="([^"]*)" type="\d"[^>]*?extra="([^"]*)"', z.read(n).decode()) if n in z.namelist() else []


# ---- the job's own files are not overwritten ------------------------------------------------------------------------------
j = write("own.toml", job())
for what, text in (("the job file", job(top='output = "own.toml"')),):
    write("own.toml", text)
    try:
        package.build(load_job(j))
        e = "built"
    except JobError as x:
        e = "\n".join(x.problems)
    check("output = %s: refused, the file stays" % what, "own.toml" in e and open(j, encoding="utf-8").read() == text, e)
led = write("led/calibration.toml", '[[spool]]\nname = "A"\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\nflow = 0.98\n')
j = write("led/j.toml", job().replace('preset = "Bambu', 'spool = "A"\npreset = "Bambu'))
before = open(led, encoding="utf-8").read()
try:
    package.build(load_job(j), led)
    e = "built"
except JobError as x:
    e = "\n".join(x.problems)
check("--out on the ledger: refused, the file stays", "calibration.toml" in e and open(led, "rb").read() == before.encode(), e)

# ---- numbers ---------------------------------------------------------------------------------------------------------------
refused('a percent sign on a setting in mm (outer_wall_speed = "50%")', job(settings='outer_wall_speed = "50%"'), "outer_wall_speed", "%")
refused('layer_height = "50%"', job(settings='layer_height = "50%"'), "layer_height", "%")
s, e = build(job(settings='sparse_infill_density = "31%"\nseam_gap = "15%"\nwall_loops = "4"'))
check("a percent sign where it belongs, and a number as text: as before", s and s.config["sparse_infill_density"] == "31%" and s.config["seam_gap"] == "15%", e)
s, e = build(job(fil='[filament.settings]\nfirst_x_layer_fan_speed = "50%"'))
check("a percent sign on a fan speed, whose unit is percent", s and float(s.config["first_x_layer_fan_speed"][0]) == 50, e)
for t in ("wall_loops = inf", "brim_width = nan", "wall_loops = true", "layer_height = true", 'wall_loops = "four"'):
    refused("%s: refused by name" % t, job(settings=t), t.split(" ")[0], "number")
for k in ("layer_height", "initial_layer_print_height"):
    refused("%s = 0" % k, job(settings=k + " = 0"), k, "more than 0")
refused("layer_height = 0 on an object", job(obj="[object.settings]\nlayer_height = 0"), "layer_height", "more than 0")
for t, where in (("layer_height = 0.5", {"settings": "layer_height = 0.5"}), ("layer_height = 0.05", {"settings": "layer_height = 0.05"}),
                 ("[object.settings] layer_height = 0.5", {"obj": "[object.settings]\nlayer_height = 0.5"}), ("initial_layer_print_height = 1", {"settings": "initial_layer_print_height = 1"})):
    s, e = build(job(**where))
    check("%s on a 0.4 nozzle: builds, with a warning that names the limit" % t, s and any("layer_height" in w or "initial_layer_print_height" in w for w in s.warnings if w.startswith("lint")), (e, s and s.warnings))
s, e = build(job(settings="layer_height = 0.24\ninitial_layer_print_height = 0.3"))
check("... 0.24 and a first layer of 0.3: no such warning", s and not any(w.startswith("lint") and "layer" in w for w in s.warnings), (e, s and s.warnings))
for v in ("[nan, 100]", "[true, true]", "[inf, 5]"):
    refused("position = %s" % v, job(obj="position = " + v), "position")
for t in ("min_z = 0\nmax_z = inf", "min_z = true\nmax_z = 5", "min_z = 0\nmax_z = nan"):
    refused("height range %s" % t.replace("\n", ", "), job(obj="[[object.height_range]]\n%s\nlayer_height = 0.12" % t), "height_range", "number")
for t in ("plate = 99999999999", "copies = 99999999999"):
    r = subprocess.run([sys.executable, "-B", os.path.join(HERE, "stub_run.py"), os.path.join(REPO, "scripts", "build_bambu_3mf.py"), write("huge.toml", job(obj=t))],
                       capture_output=True, text=True, timeout=60)
    check("%s: an answer, not a wait without end" % t, r.returncode == 1 and t.split(" ")[0] in r.stderr.lower() and "Traceback" not in r.stderr, r.stderr[-300:])

# ---- tables and texts of the wrong kind -----------------------------------------------------------------------------------------
refused("filament = []", job().replace("[[filament]]", "[[xfil]]").replace("\n[settings]", "filament = []\n[settings]", 1), "at least one [[filament]]")
refused("mesh = 5", job(mesh="5"), "mesh", "text")
refused("output = 5", job(top="output = 5"), "output", "text")
refused("layer_gcode = 5", job(top="layer_gcode = 5"), "[[layer_gcode]]")
refused("[layer_gcode] with single brackets", job(tail="[layer_gcode]\nz = 10\npause = true\n"), "[[layer_gcode]]")
refused("[object] with single brackets", job(body=False, tail='[object]\nname = "Box"\n[[object.part]]\nmesh = "%s"\n' % CUBE), "[[object]] tables")

# ---- layer G-code ---------------------------------------------------------------------------------------------------------------------
LG = "[[layer_gcode]]\nz = 10\n%s\n"
for t in ("pause = false", "pause = 0.5", "pause = [1]", "gcode = [1]", "gcode = true", 'gcode = ""', "temperature = 215.7", "temperature = nan", "temperature = true"):
    refused("[[layer_gcode]] %s: refused by name" % t, job(tail=LG % t), "[[layer_gcode]] #1." + t.split(" ")[0])
refused("two temperatures at one height", job(tail=LG % "temperature = 210" + LG % "temperature = 220"), "z=10", "twice")
s, e = build(job(tail=LG % "temperature = 210" + LG % "temperature = 210"))
check("the same temperature twice at one height: harmless, builds", s, e)
for t in ("pause = 1", "pause = 5"):
    s, e = build(job(tail=LG % t))
    check("%s is a pause, as before" % t, s and layers(s) == [("10", "")], e or layers(s))
s, e = build(job(tail=LG % "temperature = 215.7"))
check("a temperature that is not whole: one message, no second one about a value nobody wrote", s is None and "outside" not in e, e)
for line, hint in (('mesh = "C:\\\\parts\\\\cube.stl"', False), ('mesh = "C:\\parts\\cube.stl"', True)):
    s, e = build("%s\nx = = 1\n" % line)
    check("a syntax error next to %s: %s hint about backslashes" % (line, "a" if hint else "no"), s is None and ("backslash" in e) == hint, e)
s, e = build(job(tail=LG % 'pause = "Insert the nut"' + LG.replace("10", "12") % "pause = true" + LG.replace("10", "14") % 'temperature = "215"' + LG.replace("10", "16") % 'gcode = "M117 hi"'))
check("... the right forms: written", s and layers(s) == [("10", "Insert the nut"), ("12", ""), ("14", "M104 S215"), ("16", "M117 hi")], e or layers(s))

# ---- temperature towers ----------------------------------------------------------------------------------------------------------------------
TT = "[temperature_tower]\nstart = 225\nstep = -5\nstep_height = 4.0\nfirst_z = 4.2\nsteps = 4\n"
for a, b in (("steps = 4", "steps = 0"), ("steps = 4", "steps = -3"), ("step_height = 4.0", "step_height = 0"), ("steps = 4", "steps = 99999999999")):
    refused("temperature tower with %s" % b, job(tail=TT.replace(a, b)), b.split(" ")[0])
CAL = '[temperature_tower]\nshape = "calibration"\n'
for t in ("start = 400\nend = 400", "start = 365\nend = 360", "center = 100\nplus_minus = 0", "center = 0", "center = 10"):
    refused("calibration tower with %s: outside what a nozzle can do" % t.replace("\n", ", "), job(body=False, tail=CAL + t + "\n"), "outside")
for k in ("center", "step", "start", "plus_minus"):
    refused("calibration tower with %s = nan" % k, job(body=False, tail=CAL + k + " = nan\n" + ("end = 200\n" if k == "start" else "")), "." + k, "number")
ex = os.path.join(REPO, "examples", "temperature_tower.toml")
s = package.build(load_job(ex), os.path.join(tmp, "ex.3mf"))
check("the example tower: the block on the plate has its own temperature, each later block changes on its first layer",
      s.config["nozzle_temperature"][0] == s.config["nozzle_temperature_initial_layer"][0] == "230"
      and layers(s) == [("4.2", "M104 S225"), ("8.2", "M104 S220"), ("12.2", "M104 S215"), ("16.2", "M104 S210")], (s.config["nozzle_temperature"], layers(s)))
check("... without an error of the validator", not validate.validate(s.path).errors)


# ---- command lines ---------------------------------------------------------------------------------------------------------------------------------
def cli(script, *a):
    r = subprocess.run([sys.executable, "-B", os.path.join(HERE, "stub_run.py"), os.path.join(REPO, "scripts", script)] + list(a), capture_output=True, text=True, cwd=tmp)
    return r.returncode, r.stdout, r.stderr


B = "build_bambu_3mf.py"
rc, o, e = cli(B, "--list", "filament", "--printer", "P1S")
check("--list with a printer name that does not exist: said so, with the right name", rc == 1 and P1S in e and not o, (rc, e[-200:]))
rc, o, e = cli(B, "--list", "filament", "--mach", "PETG")
check("--list with an option that does not exist: refused by name", rc == 2 and "--mach" in e, (rc, e[-200:]))
rc, o, e = cli(B, "--printer", P1S, "--list", "filament", "--match", "PLA Basic")
check("--list after the other options", rc == 0 and "Bambu PLA Basic @BBL P1S 0.4 nozzle" in o.splitlines(), (rc, e[-200:]))
write("cli/a.toml", job())
write("cli/b.toml", job())
rc, o, e = cli(B, "cli/a.toml", "cli/b.toml")
check("two job files: refused, nothing built", rc == 2 and "b.toml" in e and not os.path.exists(os.path.join(tmp, "cli", "a.3mf")), (rc, e[-200:]))
rc, o, e = cli(B, "cli/a.toml", "out.3mf")
check("an output name without --out: refused, naming --out", rc == 2 and "--out" in e and "out.3mf" in e, (rc, e[-200:]))
rc, o, e = cli(B, "cli/a.toml")
rc, o, e = cli("sanitize_3mf.py", "cli/a.3mf", "--report")
check("sanitize_3mf.py without an output name: the usage, no file '--report'", rc == 2 and not os.path.exists(os.path.join(tmp, "--report")), (rc, o[-100:]))
write("cli/p.toml", 'patch = "a.3mf"\noutput = "p.3mf"\n[settings]\nwall_loops = 5\n')
rc, o, e = cli(B, "cli/p.toml", "--strict-version", "--user-presets", "nofolder")
check("options without an effect in patch mode: named", rc == 0 and "--strict-version" in e and "--user-presets" in e, (rc, e[-200:]))
rc, o, e = cli(B, "cli/p.toml", "--out", "cli/p.toml")
check("patch mode with --out on its own job file: refused, the file stays", rc == 1 and "p.toml" in e and open(os.path.join(tmp, "cli", "p.toml"), "rb").read(5) == b"patch", (rc, e[-200:]))
write("cli/t.toml", 'patch = "a.3mf"\noutput = "t.3mf"\n' + TT.replace("[temperature_tower]\n", '[temperature_tower]\nshape = "custom"\n'))
rc, o, e = cli(B, "cli/t.toml")
check('patch mode takes shape = "custom", the default', rc == 0, (rc, e[-200:]))

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
