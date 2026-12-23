#!/usr/bin/env python3
"""Builder and validator agree on every vendored filament of the H2C, H2D, H2D Pro, H3C and P3C (1.5.3 P7, Fable code review
item 3). For Studio 2.8.2, 2.9.1 and 2.9.2, every machine preset of those printers and every filament preset that names it
(compatible_printers): the builder builds a one-cube job or refuses it for the filament's extruder variants; a built file has no
R6 or R7 error in the validator (strict); for a refused filament the validator gets the file the builder would have written
(the printer's PLA file with that filament's variants, filament_self_index and per-variant lists) and finds R7.
Run: python3 -I tests/test_variant_sweep.py [MODEL]   without a MODEL, each printer model runs in its own process, at most 4 at a time."""
import json, os, re, shutil, subprocess, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job, JobError
from bambu3mf import package
from bambu3mf.profiles import ProfileSet
from bambu3mf.validate import validate

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

MODELS = ("H2C", "H2D", "H2D Pro", "H3C", "P3C")
if len(sys.argv) < 2:
    sys.path.insert(0, H)
    import pool
    def shard(m):
        return subprocess.run([sys.executable, "-I", os.path.join(H, "stub_run.py"), os.path.abspath(__file__), m], capture_output=True, text=True)
    total = 0
    for m, r in zip(MODELS, pool.run(shard, MODELS, min(4, os.cpu_count() or 1))):
        print(r.stdout, end="")
        n = re.search(r"(?m)^COUNT (\d+)$", r.stdout)
        check("%s: its process finished and passed" % m, r.returncode == 0 and n, r.stderr[-300:])
        total += int(n.group(1)) if n else 0
    check("every printer-tag pair has filaments (%d checked)" % total, total > 1000, total)
    print("%d failed" % len(fails) if fails else "all ok")
    sys.exit(1 if fails else 0)

CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp(prefix="variantsweep.")
TAGS = {"2.8.2": "2.8.2.61", "2.9.1": "2.9.1.70", "2.9.2": "2.9.2.62"}
MODEL = re.compile(r"^Bambu Lab %s \d\.\d nozzle$" % re.escape(sys.argv[1]))
_n = [0]


def lst(v):
    return v if isinstance(v, list) else ([] if v in (None, "") else [v])


def build(studio, printer, proc, fil):
    """("", 3MF path) or (the builder's refusal, None)."""
    _n[0] += 1
    p = os.path.join(tmp, "j%d.toml" % _n[0])
    out = os.path.join(tmp, "o%d.3mf" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "%s"\nprinter = "%s"\nprocess = "%s"\n[[filament]]\npreset = "%s"\ncolor = "#808080"\n'
                 '[[object]]\nname = "Cube"\n[[object.part]]\nmesh = "%s"\n' % (studio, printer, proc, fil, CUBE))
    try:
        package.build(load_job(p), out)
    except JobError as e:
        return "JobError: " + " | ".join(e.problems), None
    except Exception as e:                                       # config.ConfigError
        return "%s: %s" % (type(e).__name__, e), None
    return "", out


def as_if(src, fv):
    """The file src (one filament) with the filament's variants fv, as the builder would write it without its variant check."""
    _n[0] += 1
    dst = os.path.join(tmp, "r%d.3mf" % _n[0])
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "Metadata/project_settings.config":
                c = json.loads(d.decode())
                w = len(lst(c["filament_extruder_variant"]))
                for k, v in list(c.items()):
                    if isinstance(v, list) and len(v) == w and k not in ("filament_extruder_variant", "filament_self_index"):
                        c[k] = [v[0]] * len(fv)
                c["filament_extruder_variant"], c["filament_self_index"] = list(fv), ["1"] * len(fv)
                d = json.dumps(c, indent=4).encode()
            zo.writestr(i, d)
    return dst


total = 0
for studio, tag in sorted(TAGS.items()):
    ps = ProfileSet(tag, os.path.join(ROOT, "studio"))
    fils = {}
    for f in ps.names("filament"):
        c, m = ps.resolve("filament", f)
        if m.get("instantiation") == "true":
            fils[f] = c
    for printer in sorted(x for x in ps.names("machine") if MODEL.match(x)):
        procs = ps.compatible("process", printer)
        proc = ([p for p in procs if "Standard" in p] or procs)[0]
        names = sorted(f for f, c in fils.items() if printer in lst(c.get("compatible_printers")))
        ref = [f for f in names if f.startswith("Bambu PLA Basic")][0]
        e, ref_out = build(studio, printer, proc, ref)
        bad = []
        for f in names:
            total += 1
            e, out = (("", ref_out) if f == ref else build(studio, printer, proc, f))
            if out:
                errs = [x for x in validate(out, "strict").errors if x.rule in ("R6", "R7")]
                if errs:
                    bad.append("%s: built, validator %s %s" % (f, errs[0].rule, errs[0].msg[:100]))
            elif "extruder variant" not in e:
                bad.append("%s: refused for another reason: %s" % (f, e[:150]))
            else:
                fv = lst(fils[f].get("filament_extruder_variant"))
                if not ref_out or not [x for x in validate(as_if(ref_out, fv), "strict").errors if x.rule == "R7"]:
                    bad.append("%s: refused (%s), the validator finds no R7 in that file" % (f, e[:100]))
        check("Studio %s, %s: %d filaments, builder and validator agree" % (studio, printer, len(names)), not bad, bad[:3])
print("COUNT %d" % total)

shutil.rmtree(tmp, ignore_errors=True)
for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
