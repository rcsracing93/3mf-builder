#!/usr/bin/env python3
"""R3 with a skipped slot whose stand-in has another variant count (2.0.0-alpha.1 P3; Fable 1.5.3-p7 item b). A slot with no system
preset and no parent is skipped; the system values rebuild it from a stand-in preset (another slot's), which may have another number of
variants. R3 must compare each filament's own block of a variant list with the same filament's block of the system values (both by their
own filament_self_index), not entry by entry. X1 Carbon 0.4, Studio 2.9.2 (one nozzle, 2 variants), two filaments, nothing changed:
case A Generic PLA (1 variant) + PLA Basic (2), case B PLA Basic (2) + Generic PLA (1); filament 1 then made a skipped slot.
Run: python3 -I tests/test_r3_skipped_slot.py"""
import json, os, shutil, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job
from bambu3mf import package
from bambu3mf.profiles import ProfileSet
from bambu3mf.validate import validate

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

X1C = "Bambu Lab X1 Carbon 0.4 nozzle"
ps = ProfileSet("2.9.2.62", os.path.join(ROOT, "studio"))
procs = ps.compatible("process", X1C)
PROC = ([p for p in procs if "Standard" in p] or procs)[0]
PLA = [f for f in ps.compatible("filament", X1C) if f.startswith("Bambu PLA Basic")][0]
GEN = "Generic PLA"
tmp = tempfile.mkdtemp(prefix="r3skip.")


def built(name, fils):
    p = os.path.join(tmp, name + ".toml")
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\nplate_type = "Textured PEI Plate"\n' % (X1C, PROC))
        for f in fils:
            fh.write('[[filament]]\npreset = "%s"\ncolor = "#808080"\n' % f)
        fh.write('[[object]]\nname = "Cube"\n[[object.part]]\nmesh = "%s"\n' % os.path.join(ROOT, "examples", "data", "cube20.stl"))
    out = os.path.join(tmp, name + ".3mf")
    package.build(load_job(p), out)
    return out


def skipped(src, change=None):
    """src with filament 1 made a preset with no parent (skipped slot); change(config) is applied after."""
    dst = src.replace(".3mf", "-skip.3mf")
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "Metadata/project_settings.config":
                c = json.loads(d.decode())
                c["filament_settings_id"][0] = "Made from scratch"
                ig = list(c.get("inherits_group") or [""] * (len(c["filament_colour"]) + 2))
                ig[1] = ""
                c["inherits_group"] = ig
                if change:
                    change(c)
                d = json.dumps(c, indent=4).encode()
            zo.writestr(i, d)
    return dst


def r3(path):
    rep = validate(path)
    return [f.msg for f in rep.findings if f.rule == "R3"], rep


for case, fils in (("A", (GEN, PLA)), ("B", (PLA, GEN))):
    src = built(case, fils)
    got, rep = r3(src)
    check("case %s (%s + %s) as built: no R3" % (case, fils[0], fils[1]), not got, got)
    got, rep = r3(skipped(src))
    check("case %s, filament 1 skipped (stand-in with another variant count): no R3" % case, not got, got)
    check("case %s, filament 1 skipped: the R10 note says slot 1 is not compared" % case,
          any(f.rule == "R10" and "no parent in inherits_group" in f.msg for f in rep.findings))

    def flow2(c):                                                # the last entry is filament 2's in both cases; not listed
        c["filament_flow_ratio"][-1] = "0.9"
    got, rep = r3(skipped(src, flow2))
    check("case %s, filament 1 skipped and filament 2's flow ratio changed but not listed: R3 names only that" % case,
          len(got) == 1 and "filament_flow_ratio (filament 2)" in got[0] and "(filament 1)" not in got[0]
          and "filament_extruder_variant" not in got[0], got)

# 2.1.0: the AMS drying lists have their own length per filament and no index in the file, so a stand-in of another length moved filament 2's
for fils in (("Bambu ABS @BBL X1C", "Bambu PETG Basic @BBL X1C"), ("Bambu PETG Basic @BBL X1C", "Bambu PA-CF @BBL X1C")):
    got, rep = r3(skipped(built("dry", fils)))
    check("%s (skipped) + %s, nothing changed: no R3 for the AMS drying lists" % fils, not got, got)


def dry47(c):
    c["filament_dev_ams_drying_temperature"][-1] = "47"
got, rep = r3(skipped(built("dry2", (PLA, PLA)), dry47))
check("... and a changed value that is not listed is still reported when the lists have the system length",
      len(got) == 1 and "filament_dev_ams_drying_temperature (filament 2)" in got[0], got)

shutil.rmtree(tmp, ignore_errors=True)
for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
