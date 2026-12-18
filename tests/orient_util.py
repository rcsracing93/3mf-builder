"""Shared helpers of the orientation tests (test_orient_*.py): a job text from a few lines, build it, collect the outcome.
Not a test file (run_all.py runs test_*.py only). Every build stubs studio_detect.detect (no test reads the real Studio)."""
import os
import sys
import tempfile
import zipfile

H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, H)
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import studio_detect, package, summary, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

studio_detect.detect = lambda: None
EX = os.path.join(ROOT, "examples", "data")
TD = os.path.join(ROOT, "tests", "data")
PLA = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
HEAD = 'studio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n'
TMP = tempfile.mkdtemp(prefix="orient_")
fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def done():
    print("%d failed" % len(fails) if fails else "all ok")
    sys.exit(1 if fails else 0)


def fil(*presets):
    return "".join('[[filament]]\npreset = "%s"\ncolor = "#%06X"\n' % (p, 0x808080 + 0x101010 * i) for i, p in enumerate(presets))


def obj(mesh, rotate=None, name="cube", extra="", parts=""):
    """One [[object]] with one normal part (slot 1); rotate as TOML text (e.g. "[45, 0, 0]"); parts: more [[object.part]] text."""
    t = '[[object]]\nname = "%s"\n%s%s[[object.part]]\nmesh = "%s"\nfilament = 1\n' % (
        name, ("rotate = %s\n" % rotate) if rotate is not None else "", extra, mesh)
    return t + parts


def part(mesh, filament=1, typ="normal_part"):
    return '[[object.part]]\nmesh = "%s"\nfilament = %d\ntype = "%s"\n' % (mesh, filament, typ)


_n = [0]


def run(text, name=None, head=HEAD):
    """Load and build. Returns dict: ok, problems (list), warnings, text (all problems and warnings), path, s (Summary), job."""
    _n[0] += 1
    name = name or "j%d" % _n[0]
    p = os.path.join(TMP, name + ".toml")
    with open(p, "w") as fh:
        fh.write(head + text)
    out = os.path.join(TMP, name + ".3mf")
    r = {"ok": False, "problems": [], "warnings": [], "path": out, "s": None, "job": None}
    try:
        j = load_job(p)
        r["job"] = j
        s = package.build(j, out)
        r["ok"], r["s"] = True, s
        r["warnings"] = list(s.warnings)
    except JobError as e:
        r["problems"] = list(e.problems)
    except Exception as e:                                   # noqa: BLE001
        r["problems"] = ["%s: %s" % (type(e).__name__, e)]
    r["text"] = " | ".join(r["problems"] + r["warnings"])
    return r


def content_sha(path):
    """sha256 over the member names and uncompressed bytes (zlib versions differ between the pythons; the content does not)."""
    import hashlib
    h = hashlib.sha256()
    with zipfile.ZipFile(path) as z:
        for n in sorted(z.namelist()):
            h.update(n.encode() + b"\0" + z.read(n) + b"\0")
    return h.hexdigest()


def strict_clean(path):
    """(True, "") when the strict validator has no error and no warning on the file."""
    rep = validate.validate(path, mode="strict")
    bad = [str(f) for f in rep.errors + rep.warnings]
    return not bad, bad[:3]


def size(r, i=0):
    ob = r["s"].objects[i]
    return ob.w, ob.d, ob.h
