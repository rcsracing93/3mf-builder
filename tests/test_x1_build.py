#!/usr/bin/env python3
"""The plain Bambu Lab X1 builds (1.5.2 P1c). Its machine preset writes the single-value option enable_long_retraction_when_cut
as a one-element list (["2"]); the X1 Carbon writes "2". Up to 1.5.1 every X1 job stopped with a Python ValueError in the config
step. Checked: (a) one cube on each X1 nozzle (0.2, 0.4, 0.6, 0.8) builds on Studio 2.8.2, 2.9.1 and 2.9.2, and the saved value is
"2", as on the X1 Carbon; (b) the X1 Carbon still builds; (c) a preset value that cannot be read (a longer list, a word for a
number) is a JobError naming the key and the preset, never a traceback.
Run: python3 -I tests/test_x1_build.py"""
import json, os, shutil, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job, JobError
from bambu3mf import package
from bambu3mf.profiles import ProfileSet

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp(prefix="x1build.")
_n = [0]
KEY = "enable_long_retraction_when_cut"


TAGS = {"2.8.2": "2.8.2.61", "2.9.1": "2.9.1.70", "2.9.2": "2.9.2.62"}
_sets = {}


def presets(studio, printer):
    """A process and a Bambu PLA Basic made for this printer in this tag."""
    if studio not in _sets:
        _sets[studio] = ProfileSet(TAGS[studio], os.path.join(ROOT, "studio"))
    ps = _sets[studio]
    procs = ps.compatible("process", printer)
    proc = ([p for p in procs if "Standard" in p] or procs)[0]
    fil = [f for f in ps.compatible("filament", printer) if f.startswith("Bambu PLA Basic")][0]
    return proc, fil


def job_file(studio, printer, nozzle):
    _n[0] += 1
    name = "%s %s nozzle" % (printer, nozzle)
    proc, fil = presets(studio, name)
    p = os.path.join(tmp, "j%d.toml" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "%s"\nprinter = "%s"\nprocess = "%s"\n' % (studio, name, proc))
        fh.write('[[filament]]\npreset = "%s"\ncolor = "#808080"\n'
                 '[[object]]\nname = "Cube"\n[[object.part]]\nmesh = "%s"\n' % (fil, CUBE))
    return p


def build(job):
    out = os.path.join(tmp, "o%d.3mf" % _n[0])
    try:
        package.build(job, out)
    except JobError as e:
        return "JobError: " + " | ".join(e.problems), None
    except Exception as e:                                    # a traceback in 1.5.1: named here, a FAIL below
        return "%s: %s" % (type(e).__name__, e), None
    with zipfile.ZipFile(out) as z:
        return "", json.loads(z.read("Metadata/project_settings.config").decode())


def run(studio, printer, nozzle):
    try:
        job = load_job(job_file(studio, printer, nozzle))
    except JobError as e:
        return "load: " + " | ".join(e.problems), None
    return build(job)


# (a) the X1 on every nozzle and tag; (b) the X1 Carbon
for studio in ("2.8.2", "2.9.1", "2.9.2"):
    for nz in ("0.2", "0.4", "0.6", "0.8"):
        e, cfg = run(studio, "Bambu Lab X1", nz)
        check("(a) Studio %s, Bambu Lab X1 %s nozzle: one cube builds, %s saved as \"2\"" % (studio, nz, KEY),
              e == "" and cfg is not None and cfg.get(KEY) == "2", e or (cfg or {}).get(KEY))
    e, cfg = run(studio, "Bambu Lab X1 Carbon", "0.4")
    check("(b) Studio %s, Bambu Lab X1 Carbon 0.4 nozzle: one cube builds, %s \"2\"" % (studio, KEY),
          e == "" and cfg is not None and cfg.get(KEY) == "2", e or (cfg or {}).get(KEY))

# (c) a value that cannot be read: a JobError naming the key and the preset
# PRE-1.5.2 finding 1: also a number too large (OverflowError), a list of two for a text or bool, a word for a bool
for key, bad in ((KEY, ["2", "3"]), (KEY, "two"), (KEY, "1e999"), (KEY, "inf"),
                 ("printer_notes", ["a", "b"]), ("scan_first_layer", ["1", "1"]), ("scan_first_layer", "yes"),
                 ("scan_first_layer", "nil")):                  # NOTE-P6 item 6: nil only for a nullable option
    job = load_job(job_file("2.9.2", "Bambu Lab X1 Carbon", "0.4"))
    real = job.profiles.resolve

    def resolve(kind, name, real=real, key=key, bad=bad):
        c, m = real(kind, name)
        if kind == "machine":
            c = dict(c)
            c[key] = bad
        return c, m

    job.profiles.resolve = resolve
    e, cfg = build(job)
    check("(c) the printer preset with %s = %s: a JobError naming the key and the preset, no traceback" % (key, json.dumps(bad)),
          e.startswith("JobError: ") and key in e and "Bambu Lab X1 Carbon 0.4 nozzle" in e, e)

# a one-element list for a text or bool option is its one value (as for the X1's number)
for key, val, want in (("printer_notes", ["note"], "note"), ("scan_first_layer", ["1"], "1"),
                       ("wipe", ["nil"], ["nil"])):             # wipe: a nullable yes/no option (NOTE-P6 item 6)
    job = load_job(job_file("2.9.2", "Bambu Lab X1 Carbon", "0.4"))
    real = job.profiles.resolve

    def resolve(kind, name, real=real, key=key, val=val):
        c, m = real(kind, name)
        if kind == "machine":
            c = dict(c)
            c[key] = val
        return c, m

    job.profiles.resolve = resolve
    e, cfg = build(job)
    check("(c) the printer preset with %s = %s: builds, saved as %s" % (key, json.dumps(val), json.dumps(want)),
          e == "" and cfg is not None and cfg.get(key) == want, e or (cfg or {}).get(key))

# NOTE-P6 item 5: a KeyError or IndexError while a value is read is a JobError too. No vendored or hand-written value is known
# to raise either in serialize.normalize, so the reader is replaced for one run (the nearest real case).
from bambu3mf import config as _config
for exc in (KeyError, IndexError):
    job = load_job(job_file("2.9.2", "Bambu Lab X1 Carbon", "0.4"))
    real_norm = _config.normalize

    def boom(o, v, real_norm=real_norm, exc=exc):
        if o.get("key") == "scan_first_layer":
            raise exc("raised by the test")
        return real_norm(o, v)

    _config.normalize = boom
    try:
        e, cfg = build(job)
    finally:
        _config.normalize = real_norm
    check("(c) normalize raises %s for scan_first_layer: a JobError naming the key and the preset, no traceback" % exc.__name__,
          e.startswith("JobError: ") and "scan_first_layer" in e and "Bambu Lab X1 Carbon 0.4 nozzle" in e, e)

shutil.rmtree(tmp, ignore_errors=True)
for f in fails:                                                 # again at the end, so a long run shows them last
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
