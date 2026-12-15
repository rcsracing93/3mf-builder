#!/usr/bin/env python3
"""Two-nozzle variant guard (2.0.0-alpha.1 P2; Fable 1.5.3-p7 item a). The X2D has two nozzles with different active variants
(Direct Drive Standard on nozzle 1, Bowden Standard on nozzle 2). The builder puts every filament on nozzle 1 (filament_map 1), so a
filament must have nozzle 1's active variant; the validator checks each filament against the nozzle filament_map names: an error on
nozzle 1, a warning on another nozzle (no real Studio file with a filament there is checked yet).
Builder: a FAKE user filament preset (made here, as tests/test_user_presets.py) with only "Bowden Standard" is refused on the X2D 0.4;
one with only "Direct Drive Standard" builds. Validator: a built X2D 0.4 file with filament 1 cut to one variant and filament_map set.
Run: python3 -I tests/test_nozzle_variant.py"""
import json, os, shutil, sys, tempfile, zipfile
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

X2D = "Bambu Lab X2D 0.4 nozzle"
DD, BW = "Direct Drive Standard", "Bowden Standard"
ps = ProfileSet("2.9.2.62", os.path.join(ROOT, "studio"))
procs = ps.compatible("process", X2D)
PROC = ([p for p in procs if "Standard" in p] or procs)[0]
PARENT = [f for f in ps.compatible("filament", X2D) if f.startswith("Bambu PLA Basic")][0]
tmp = tempfile.mkdtemp(prefix="nozzlevar.")
DATA = os.path.join(tmp, "BambuStudio")
FDIR = os.path.join(DATA, "user", "1234567890", "filament")
os.makedirs(FDIR)


def job(fil):
    p = os.path.join(tmp, "j.toml")
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n[[filament]]\npreset = "%s"\ncolor = "#808080"\n'
                 '[[object]]\nname = "Cube"\n[[object.part]]\nmesh = "%s"\n' % (X2D, PROC, fil, os.path.join(ROOT, "examples", "data", "cube20.stl")))
    return p


def build_user(variant):
    name = "Test Only %s PLA" % variant
    with open(os.path.join(FDIR, name + ".json"), "w") as fh:
        json.dump({"type": "filament", "name": name, "from": "User", "inherits": PARENT, "version": "02.00.00.00", "setting_id": "",
                   "filament_extruder_variant": [variant]}, fh)
    try:
        package.build(load_job(job(name), user_presets=DATA), os.path.join(tmp, "u.3mf"))
        return ""
    except JobError as e:
        return "JobError: " + " | ".join(e.problems)
    except Exception as e:                                       # config.ConfigError
        return "%s: %s" % (type(e).__name__, e)


# ---- builder --------------------------------------------------------------------------------------------------------------
e = build_user(BW)
check("builder X2D 0.4, user filament with only %r: refused by the variant guard, naming nozzle 1's %r" % (BW, DD),
      e.startswith("ConfigError") and "on nozzle 1" in e and BW in e and DD in e, e or "built")
e = build_user(DD)
check("builder X2D 0.4, user filament with only %r: builds" % DD, e == "", e)

# ---- validator ------------------------------------------------------------------------------------------------------------
SRC = os.path.join(tmp, "s.3mf")
package.build(load_job(job(PARENT)), SRC)


def r7(variant, fmap):
    """R7 findings [(level, msg)] of SRC with filament 1 cut to the one variant and filament_map [fmap]."""
    dst = os.path.join(tmp, "v.3mf")
    with zipfile.ZipFile(SRC) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "Metadata/project_settings.config":
                c = json.loads(d.decode())
                fev = c["filament_extruder_variant"]
                w, at = len(fev), fev.index(variant)
                for k, v in list(c.items()):
                    if isinstance(v, list) and len(v) == w and (ps.options.get(k) or {}).get("variant") == "filament" \
                            and k not in ("filament_extruder_variant", "filament_self_index"):
                        c[k] = v[at:at + 1]
                c["filament_extruder_variant"], c["filament_self_index"], c["filament_map"] = [variant], ["1"], [fmap]
                d = json.dumps(c, indent=4).encode()
            zo.writestr(i, d)
    return [(f.level, f.msg) for f in validate(dst, "strict").findings if f.rule == "R7"]


got = r7(BW, "1")
check("validator X2D 0.4, filament 1 only %r on nozzle 1: R7 error naming %r" % (BW, DD),
      len(got) == 1 and got[0][0] == "error" and DD in got[0][1] and "do not include the one the printer prints with" in got[0][1], got)
got = r7(DD, "1")
check("validator X2D 0.4, filament 1 only %r on nozzle 1: no R7" % DD, not got, got)
got = r7(DD, "2")
check("validator X2D 0.4, filament 1 only %r on nozzle 2: R7 warning (not an error) naming %r" % (DD, BW),
      len(got) == 1 and got[0][0] == "warning" and BW in got[0][1] and "nozzle 2" in got[0][1], got)
got = r7(BW, "2")
check("validator X2D 0.4, filament 1 only %r on nozzle 2: no R7" % BW, not got, got)

# ---- no vendored filament that built before is refused now (CHANGELOG 2.0.0-alpha.1; PRE-2.0a1 finding 8) -------------------
from bambu3mf import config as cfgmod
lst = lambda v: v if isinstance(v, list) else ([] if v in (None, "") else [v])
newly = []
for tag in ("2.8.2.61", "2.9.1.70", "2.9.2.62"):
    pv = ProfileSet(tag, os.path.join(ROOT, "studio"))
    fil = {f: c for f, (c, m) in ((f, pv.resolve("filament", f)) for f in pv.names("filament")) if m.get("instantiation") == "true"}
    for mn in pv.names("machine"):
        mc, mm = pv.resolve("machine", mn)
        if mm.get("instantiation") != "true" or len(lst(mc.get("nozzle_diameter"))) < 2:
            continue
        act = cfgmod.active_variants(mc)
        for f, c in fil.items():
            fv = lst(c.get("filament_extruder_variant"))
            if mn in lst(c.get("compatible_printers")) and fv and set(fv) & set(act) and act[0] not in fv:
                newly.append((tag, mn, f))
check("every vendored two-nozzle printer x filament made for it (3 Studio versions): none passed the 1.5.3 guard and fails nozzle 1's",
      not newly, newly[:5])

shutil.rmtree(tmp, ignore_errors=True)
for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
