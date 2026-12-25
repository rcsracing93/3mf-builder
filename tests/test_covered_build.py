#!/usr/bin/env python3
"""Studio 2.9.2.65 has the option table and the presets of 2.9.2.62, so it is a supported build: no version warning for an installed Studio or a file
of it, and the checks are as strict (2.2.0). Run: python3 -I tests/stub_run.py tests/test_covered_build.py"""
import json, os, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, patch, patch_job, studio_detect, validate, versions  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402
from bambu3mf.profiles import STUDIO_VERSIONS  # noqa: E402

fails, tmp = [], tempfile.mkdtemp(prefix="covered.")
NEW, OLD = "2.9.2.65", "2.9.2.62"
CUBE = os.path.join(H, "data", "cube20.stl")
PS, M3 = "Metadata/project_settings.config", "3D/3dmodel.model"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def job(name, top=""):
    p = os.path.join(tmp, name + ".toml")
    with open(p, "w", encoding="utf-8") as f:
        f.write(top + "\nprinter = \"Bambu Lab P1S 0.4 nozzle\"\nprocess = \"0.20mm Standard @BBL X1C\"\n[[filament]]\npreset = "
                "\"Bambu PLA Basic @BBL P1S 0.4 nozzle\"\ncolor = \"#111111\"\n[[object]]\nname = \"Cube\"\n[[object.part]]\nmesh = '%s'\n" % CUBE)
    return p


def saved(src, name, build, **more):
    """The file as if another Studio build had saved it."""
    p, v = os.path.join(tmp, name + ".3mf"), ".".join("%02d" % int(x) for x in build.split("."))
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == PS:
                d = json.dumps(dict(json.loads(d), version=v, **more), indent=4).encode()
            elif i.filename == M3:
                d = d.replace(b"BambuStudio-02.09.02.62", b"BambuStudio-" + v.encode())
            zo.writestr(i.filename, d)
    return p


def r16(p, level=None):
    return [f.msg for f in validate.validate(p).findings if f.rule in ("R15", "R16") and level in (None, f.level)]


base = package.build(load_job(job("base", 'studio = "2.9.2"'))).path

# ---- the installed Studio
studio_detect.detect = lambda: NEW
j = load_job(job("inst"))
check("installed %s: no warning" % NEW, not j.warnings and j.studio == OLD, j.warnings)
check("... also with strict_version", load_job(job("strict", "strict_version = true")).studio == OLD)
for pin in (NEW, OLD):
    j = load_job(job("pin", 'studio = "%s"' % pin))
    check("studio = \"%s\": no warning" % pin, not j.warnings and j.studio == OLD, j.warnings)
studio_detect.detect = lambda: "2.9.2.66"
check("a build that nobody compared: the warning stays", any("2.9.2.66" in w for w in load_job(job("next")).warnings))

# ---- a file of that build
p = saved(base, "f65", NEW)
check("a file of %s: no version finding" % NEW, r16(p) == [], r16(p))
check("... a setting that is in no table is an error, as in a file of %s" % OLD,
      r16(saved(base, "k65", NEW, nope_setting="1"), "error") and r16(saved(base, "k62", OLD, nope_setting="1"), "error"))
check("a file of build 66: the warning stays", any("66" in m for m in r16(saved(base, "f66", "2.9.2.66"), "warning")))
pj = os.path.join(tmp, "p.toml")
with open(pj, "w", encoding="utf-8") as f:
    f.write("patch = '%s'\noutput = \"out.3mf\"\n[settings]\nwall_loops = 5\n" % p)
try:
    r = patch.run(patch_job.load_patch_job(pj))
    text = " | ".join(r.warnings)
    check("patch mode: no word about another build", "build" not in text, text)
    with zipfile.ZipFile(r.path) as z:
        c = json.loads(z.read(PS))
    check("... and the file keeps its version", c["version"] == "02.09.02.65" and c["wall_loops"] == "5", c["version"])
except JobError as e:
    check("patch mode takes the file", False, e.problems)

check("the map points to a bundled table", all(v in STUDIO_VERSIONS for v in getattr(versions, "SAME_TABLES", {None: None}).values()))
print("%d failed" % len(fails))
sys.exit(1 if fails else 0)
