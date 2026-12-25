#!/usr/bin/env python3
"""Filaments with their own extruder variants (1.5.3 P7, Fable code review items 1, 2, 3, 4, 7). From 1.5.3 a filament may have
fewer variants than the printer (P1), so the count check no longer stops a wrong filament. Checked:
(2) a one-variant filament made for another printer is refused on the P1S, X1 Carbon and A1, as in 1.5.2 (job.py: compatible_printers);
    a filament without the variant the printer prints with (extruder_type + nozzle_volume_type, "Direct Drive Standard") is refused
    by the builder (P1S and X1 Carbon with a High Flow only filament; from 2.2.1 the TPU 2.85 mm presets build on the H3C 0.4) and is an R7
    error in the validator;
(3) a filament with the printer's variants in another order is refused by the builder, as the validator's R7;
(4) a two-nozzle printer without default_nozzle_volume_type gets one "Standard#1" per nozzle in extruder_nozzle_stats;
(1) R3 maps a variant list by filament_self_index: on the X1 Carbon 0.4 (one nozzle; the two-nozzle printers skip R3) with
    Bambu PLA Basic (2 variants) and Generic PLA (1), a changed flow ratio in filament 1 gives no R3, one in filament 2 that is not
    listed gives R3 naming filament 2;
(7) flush.min_flush_volumes reads each filament's own block (3 + 2 variants).
Run: python3 -I tests/test_variants_p7.py"""
import json, os, shutil, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job, JobError
from bambu3mf import package, flush
from bambu3mf.profiles import ProfileSet
from bambu3mf.validate import validate

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp(prefix="variantsp7.")
ps = ProfileSet("2.9.2.62", os.path.join(ROOT, "studio"))
STD, HF = "Direct Drive Standard", "Direct Drive High Flow"
_n = [0]


def lst(v):
    return v if isinstance(v, list) else [v]


def job_file(printer, fils, settings=None):
    """A one-cube job; fils = [(preset, {setting: value})]."""
    procs = ps.compatible("process", printer)
    proc = ([p for p in procs if "Standard" in p] or procs)[0]
    _n[0] += 1
    p = os.path.join(tmp, "j%d.toml" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n' % (printer, proc))
        for f, st in fils:
            fh.write('[[filament]]\npreset = "%s"\ncolor = "#808080"\n' % f)
            if st:
                fh.write("[filament.settings]\n" + "".join("%s = %s\n" % kv for kv in st.items()))
        fh.write('[[object]]\nname = "Cube"\n[[object.part]]\nmesh = "%s"\n' % CUBE)
    return p


def build(job):
    out = os.path.join(tmp, "o%d.3mf" % _n[0])
    try:
        package.build(job, out)
    except JobError as e:
        return "JobError: " + " | ".join(e.problems), None, None
    except Exception as e:                                       # config.ConfigError
        return "%s: %s" % (type(e).__name__, e), None, None
    with zipfile.ZipFile(out) as z:
        return "", json.loads(z.read("Metadata/project_settings.config").decode()), out


def patched(job, kind, change):
    """The job with one preset kind resolved through change(dict) (a filament or a machine the vendored set does not have)."""
    real = job.profiles.resolve

    def resolve(k, name, *a, **kw):
        c, m = real(k, name, *a, **kw)
        if k == kind:
            c = dict(c)
            change(c)
        return c, m
    job.profiles.resolve = resolve
    return job


def rewrite(src, dst, change):
    """Copy a 3MF with project_settings.config passed through change(dict)."""
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "Metadata/project_settings.config":
                c = json.loads(d.decode())
                change(c)
                d = json.dumps(c, indent=4).encode()
            zo.writestr(i, d)
    return dst


def pla(printer):
    return [f for f in ps.compatible("filament", printer) if f.startswith("Bambu PLA Basic")][0]


# ---- (2) the wrong-printer guard --------------------------------------------------------------------------------------------
for printer in ("Bambu Lab P1S 0.4 nozzle", "Bambu Lab X1 Carbon 0.4 nozzle", "Bambu Lab A1 0.4 nozzle"):
    other = [f for f in ps.names("filament") if f.startswith("Bambu PLA Basic @BBL")
             and printer not in lst(ps.resolve("filament", f)[0].get("compatible_printers") or [])
             and len(lst(ps.resolve("filament", f)[0].get("filament_extruder_variant") or [])) == 1][0]
    try:
        load_job(job_file(printer, [(other, None)]))
        e = ""
    except JobError as x:
        e = " | ".join(x.problems)
    check("(2) %s with %r (one variant, made for another printer): refused, as 1.5.2" % (printer, other),
          "is not made for" in e and other in e, e)
for printer in ("Bambu Lab P1S 0.4 nozzle", "Bambu Lab X1 Carbon 0.4 nozzle"):
    job = patched(load_job(job_file(printer, [(pla(printer), None)])), "filament",
                  lambda c: c.__setitem__("filament_extruder_variant", [HF]))
    e, cfg, _o = build(job)
    check("(2) %s with a filament that has only %r: refused, naming %r" % (printer, HF, STD), cfg is None and HF in e and STD in e, e)
# A filament made only for a tool of its own that the printer has (H3C: the 2.85 mm TPU tool) builds as Studio saves it: the nozzle is
# "Hybrid" and filament_volume_map names the tool kind of each slot (a Studio 02.09.02.65 save of an H3C project: "0 0 0 4").
H3C = "Bambu Lab H3C 0.4 nozzle"
for f in ("Bambu TPU 75A(2.85mm) @BBL H3C", "Generic TPU(2.85mm) @BBL H3C"):
    e, cfg, out = build(load_job(job_file(H3C, [(pla(H3C), None), (f, None)])))
    check("(2) H3C 0.4 with PLA and %r (only Direct Drive TPU285): builds, nozzle Hybrid, slot 2 on the TPU285 tool" % f,
          cfg is not None and cfg["nozzle_volume_type"] == ["Hybrid"] and cfg["filament_volume_map"] == ["0", "4"]
          and cfg["extruder_nozzle_stats_new"] == ["Standard#1|TPU285#1"] and cfg["filament_self_index"] == ["1", "1", "2"], e or cfg and
          (cfg["nozzle_volume_type"], cfg["filament_volume_map"], cfg["extruder_nozzle_stats_new"], cfg["filament_self_index"]))
    if out:
        with zipfile.ZipFile(out) as z:
            ms = z.read("Metadata/model_settings.config").decode()
        check("(2)   the plate has the same map (filament_volume_maps 0 4)", 'key="filament_volume_maps" value="0 4"' in ms)
        check("(2)   the validator gives 0 errors", not validate(out).errors, [f2.msg[:160] for f2 in validate(out).errors])
        # teeth: the same file with slot 2 back on the standard tool lacks that variant
        r7 = [f2.msg for f2 in validate(rewrite(out, os.path.join(tmp, "hyb.3mf"), lambda c: c.__setitem__("filament_volume_map", ["0", "0"]))).errors if f2.rule == "R7"]
        check("(2)   validator: Hybrid nozzle, slot 2 mapped to the standard tool: R7 names filament 2 and Direct Drive Standard",
              any("filament 2" in m and STD in m for m in r7), r7)
    # alone on the plate there is no soft TPU warning (R42), so the builder has its own (2.2.1)
    w = package.build(load_job(job_file(H3C, [(f, None)])), os.path.join(tmp, "alone.3mf")).warnings
    check("(2)   alone on the plate: the build says to check the 2.85 mm tool", any(x.startswith("filament 1 (%s)" % f) and "2.85 mm tool before you print" in x for x in w), w)
w = package.build(load_job(job_file(H3C, [(pla(H3C), None)])), os.path.join(tmp, "plain.3mf")).warnings
check("(2) H3C with PLA only: no such line", not any("2.85 mm" in x for x in w), w)
for printer in ("Bambu Lab P1S 0.4 nozzle",):
    job = patched(load_job(job_file(printer, [(pla(printer), None)])), "filament",
                  lambda c: c.__setitem__("filament_extruder_variant", ["Direct Drive TPU285"]))
    e, cfg, _o = build(job)
    check("(2) %s (no TPU285 tool) with a filament that has only Direct Drive TPU285: still refused" % printer, cfg is None and "Direct Drive TPU285" in e and STD in e, e)
e, cfg, out = build(load_job(job_file("Bambu Lab H3C 0.4 nozzle", [(pla("Bambu Lab H3C 0.4 nozzle"), None)])))
if out:
    def tpu_only(c):
        w = len(lst(c["filament_extruder_variant"]))
        for k, v in list(c.items()):
            if isinstance(v, list) and len(v) == w and k not in ("filament_extruder_variant", "filament_self_index"):
                c[k] = v[:1]
        c["filament_extruder_variant"], c["filament_self_index"] = ["Direct Drive TPU285"], ["1"]
    r7 = [f.msg for f in validate(rewrite(out, os.path.join(tmp, "tpu.3mf"), tpu_only)).errors if f.rule == "R7"]
    check("(2) validator H3C 0.4, filament 1 with only Direct Drive TPU285: R7 says it lacks the variant the printer prints with",
          any("do not include the one the printer prints with" in m for m in r7), r7)
else:
    check("(2) H3C 0.4 PLA builds", False, e)

# ---- (3) the printer's variants in another order -----------------------------------------------------------------------------
job = patched(load_job(job_file("Bambu Lab P1S 0.4 nozzle", [(pla("Bambu Lab P1S 0.4 nozzle"), None)])), "filament",
              lambda c: c.__setitem__("filament_extruder_variant", [HF, STD]))
e, cfg, _o = build(job)
check("(3) P1S 0.4 with a filament listing High Flow, Standard (the printer: Standard, High Flow): refused, as the validator's R7",
      cfg is None and "another order" not in e and "the printer lists them as" in e, e)

# ---- (4) no default_nozzle_volume_type on a two-nozzle printer ----------------------------------------------------------------
job = patched(load_job(job_file("Bambu Lab H2D 0.4 nozzle", [(pla("Bambu Lab H2D 0.4 nozzle"), None)])), "machine",
              lambda c: c.pop("default_nozzle_volume_type", None))
e, cfg, _o = build(job)
check("(4) H2D 0.4 without default_nozzle_volume_type: extruder_nozzle_stats has one Standard#1 per nozzle",
      e == "" and cfg.get("extruder_nozzle_stats") == ["Standard#1", "Standard#1"], e or cfg.get("extruder_nozzle_stats"))

# ---- (1) R3 with 2 + 1 variants (a one-nozzle printer: the two-nozzle printers skip R3) ---------------------------------------
X1C = "Bambu Lab X1 Carbon 0.4 nozzle"
GEN = "Generic PLA"                                              # one variant, made for the X1 Carbon
e, cfg, out = build(load_job(job_file(X1C, [(pla(X1C), {"filament_flow_ratio": "0.95"}), (GEN, None)])))
rep = validate(out) if out else None
r3 = [f.msg for f in rep.problems if f.rule == "R3"] if out else [e]
check("(1) X1 Carbon 0.4, PLA Basic (2 variants) with flow ratio 0.95 + %s (1): self index 1,1,2, no R3, R3 checked" % GEN,
      out and cfg["filament_self_index"] == ["1", "1", "2"] and not r3 and not [w for w in rep.warnings if "R3" in w.msg], r3)
e, cfg, out = build(load_job(job_file(X1C, [(pla(X1C), None), (GEN, {"filament_flow_ratio": "0.95"})])))
if out:
    def unlist(c):
        dl = c["different_settings_to_system"]
        dl[2] = ";".join(k for k in dl[2].split(";") if k and k != "filament_flow_ratio")
    rep = validate(rewrite(out, os.path.join(tmp, "r3.3mf"), unlist))
    r3 = [f.msg for f in rep.problems if f.rule == "R3"]
    check("(1) X1 Carbon 0.4, filament 2's flow ratio 0.95 not in its different_settings_to_system entry: R3 names filament 2",
          any("filament_flow_ratio (filament 2)" in m for m in r3), (r3, ["%s %s" % (f.rule, f.msg[:150]) for f in rep.problems]))
else:
    check("(1) X1 Carbon 0.4 PLA Basic + Generic PLA builds", False, e)

# ---- (7) flush reads each filament's own block ------------------------------------------------------------------------------
cfg = {"filament_colour": ["#FF0000", "#00FF00"], "extruder_type": ["Direct Drive", "Direct Drive"], "nozzle_volume_type": ["Standard", "Standard"],
       "printer_extruder_variant": [STD, HF, STD, HF], "nozzle_volume": ["100", "100"], "enable_long_retraction_when_cut": "2",
       "long_retractions_when_cut": ["1", "1"], "retraction_distances_when_cut": ["18", "18"],
       "filament_extruder_variant": [STD, HF, "Direct Drive E3D High Flow", STD, HF], "filament_self_index": ["1", "1", "1", "2", "2"],
       "filament_long_retractions_when_cut": ["0", "0", "0", "1", "1"], "filament_retraction_distances_when_cut": ["18", "18", "18", "10", "10"]}
got = flush.min_flush_volumes(cfg)
check("(7) flush, 3 + 2 variants: filament 1 no long retraction (100), filament 2 its own 10 mm (75)", got == [100, 75], got)

shutil.rmtree(tmp, ignore_errors=True)
for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
