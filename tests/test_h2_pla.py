#!/usr/bin/env python3
"""Plain PLA builds on the H2C, H2D, H2D Pro, H3C and P3C (1.5.3 P1, REVIEW-P0 option b).
On these printers Bambu's filament presets list fewer extruder variants than the printer (H2D 0.4: 3 for the printer's 7); up to 1.5.2
the builder refused every such job ("has 3 extruder variants, the printer has 7"). Checked:
(a) one cube with the printer's own "Bambu PLA Basic" preset builds on every nozzle and tag that has the printer, the file keeps the
    filament's own variants (filament_extruder_variant, filament_self_index), a two-nozzle printer gets one extruder_nozzle_stats entry
    per nozzle from the printer's default_nozzle_volume_type, and the validator finds no error (strict mode); two filaments on the
    H3C 0.4 keep one block each (the load simulation S1 reads each filament's own block);
(b) the same job on the P1S, X1 Carbon and A1 still builds with no validator error (strict); that their files are byte-identical to
    1.5.2 is carried by compare_release (every example, 54 pairs), not by this test;
(c) a filament variant the printer does not have is refused, naming the variant (and the H2D TPU 95A on the H2D 0.8: 1.5.2 built it
    and its validator rejected the file);
(R6) the R6 message names each filament's own variant count.
Every vendored default_nozzle_volume_type is "Standard", so (a) cannot tell per-nozzle values from one value repeated.
Run: python3 -I tests/test_h2_pla.py"""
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

CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp(prefix="h2pla.")
TAGS = {"2.8.2": "2.8.2.61", "2.9.1": "2.9.1.70", "2.9.2": "2.9.2.62"}
_sets, _n = {}, [0]


def lst(v):
    return v if isinstance(v, list) else [v]


def job_file(studio, printer):
    if studio not in _sets:
        _sets[studio] = ProfileSet(TAGS[studio], os.path.join(ROOT, "studio"))
    ps = _sets[studio]
    procs = ps.compatible("process", printer)
    proc = ([p for p in procs if "Standard" in p] or procs)[0]
    fil = lst(ps.resolve("machine", printer)[0]["default_filament_profile"])[0]
    _n[0] += 1
    p = os.path.join(tmp, "j%d.toml" % _n[0])
    with open(p, "w") as fh:
        fh.write('studio = "%s"\nprinter = "%s"\nprocess = "%s"\n[[filament]]\npreset = "%s"\ncolor = "#808080"\n'
                 '[[object]]\nname = "Cube"\n[[object.part]]\nmesh = "%s"\n' % (studio, printer, proc, fil, CUBE))
    return p, ps, fil


def build(job):
    out = os.path.join(tmp, "o%d.3mf" % _n[0])
    try:
        package.build(job, out)
    except JobError as e:
        return "JobError: " + " | ".join(e.problems), None, None
    except Exception as e:                                       # 1.5.2: config.ConfigError
        return "%s: %s" % (type(e).__name__, e), None, None
    with zipfile.ZipFile(out) as z:
        return "", json.loads(z.read("Metadata/project_settings.config").decode()), out


n_a = 0
for studio, tag in sorted(TAGS.items()):
    machines = set(ProfileSet(tag, os.path.join(ROOT, "studio")).names("machine"))
    for model in ("H2C", "H2D", "H2D Pro", "H3C", "P3C"):
        for nz in ("0.2", "0.4", "0.6", "0.8"):
            printer = "Bambu Lab %s %s nozzle" % (model, nz)
            if printer not in machines:
                continue
            n_a += 1
            p, ps, fil = job_file(studio, printer)
            e, cfg, out = build(load_job(p))
            mc = ps.resolve("machine", printer)[0]
            fv = lst(ps.resolve("filament", fil)[0]["filament_extruder_variant"])
            label = "(a) Studio %s, %s, %r" % (studio, printer, fil)
            check(label + ": one cube builds", e == "", e)
            if cfg is None:
                continue
            check(label + ": the file keeps the filament's own %d variants" % len(fv),
                  cfg.get("filament_extruder_variant") == fv and cfg.get("filament_self_index") == ["1"] * len(fv),
                  (cfg.get("filament_extruder_variant"), cfg.get("filament_self_index")))
            noz = len(lst(mc["nozzle_diameter"]))
            want = ["%s#1" % t for t in lst(mc["default_nozzle_volume_type"])] if noz > 1 else ["Standard#1"]
            check(label + ": extruder_nozzle_stats has one entry per nozzle (%d): %s" % (noz, want),
                  cfg.get("extruder_nozzle_stats") == want and cfg.get("extruder_nozzle_stats_new") == want,
                  (cfg.get("extruder_nozzle_stats"), cfg.get("extruder_nozzle_stats_new")))
            rep = validate(out, "strict")
            check(label + ": the validator finds no error", not rep.errors, ["%s %s" % (f.rule, f.msg[:120]) for f in rep.errors[:3]])
check("(a) 48 printer-tag pairs checked", n_a == 48, n_a)

# (b) printers whose filament has the printer's variant count: unchanged
for printer in ("Bambu Lab P1S 0.4 nozzle", "Bambu Lab X1 Carbon 0.4 nozzle", "Bambu Lab A1 0.4 nozzle"):
    p, ps, fil = job_file("2.9.2", printer)
    e, cfg, out = build(load_job(p))
    check("(b) Studio 2.9.2, %s, %r: one cube builds with no validator error" % (printer, fil),
          e == "" and not validate(out, "strict").errors, e or [f.rule for f in validate(out, "strict").errors])

# (a) two filaments on the H3C 0.4 (one nozzle, so the load simulation S1 runs), the second with its own flow ratio: each filament keeps its
# own 2 variants, the change stays in filament 2's block, and the validator (S1 included) finds no error
p, ps, fil = job_file("2.9.2", "Bambu Lab H3C 0.4 nozzle")
with open(p, "a") as fh:
    fh.write('[[filament]]\npreset = "%s"\ncolor = "#c0c0c0"\n[filament.settings]\nfilament_flow_ratio = 0.95\n' % fil)
e, cfg, out = build(load_job(p))
rep = validate(out, "strict") if out else None
fr = (cfg or {}).get("filament_flow_ratio") or []
check("(a) H3C 0.4, two PLA filaments, filament 2 flow ratio 0.95: builds, self index 1,1,2,2, flow ratio only in filament 2's block, no validator error",
      e == "" and cfg.get("filament_self_index") == ["1", "1", "2", "2"] and len(fr) == 4 and fr[2:] == ["0.95", "0.95"] and "0.95" not in fr[:2]
      and not rep.errors, e or (cfg.get("filament_self_index"), fr, ["%s %s" % (f.rule, f.msg[:120]) for f in rep.errors[:3]]))

# (c) a filament variant the printer does not have: still refused, naming it (the validator's system_config calls build_config the same way)
p, ps, fil = job_file("2.9.2", "Bambu Lab P3C 0.4 nozzle")
job = load_job(p)
real = job.profiles.resolve


def resolve(kind, name):
    c, m = real(kind, name)
    if kind == "filament":
        c = dict(c)
        c["filament_extruder_variant"] = ["Direct Drive Standard", "Direct Drive E3D High Flow"]
    return c, m


job.profiles.resolve = resolve
e, cfg, out = build(job)
check("(c) P3C 0.4 with a filament that lists 'Direct Drive E3D High Flow': refused, naming that variant and the filament",
      cfg is None and "Direct Drive E3D High Flow" in e and fil in e, e)

# (c) the H2D TPU presets that list variants the H2D 0.8 does not have (TPU High Flow, E3D High Flow) stop at build time
# (1.5.2 built the file and its validator rejected it with R7; PRE-1.5.3 finding 2)
p, ps, _fil = job_file("2.9.2", "Bambu Lab H2D 0.8 nozzle")
with open(p) as fh:
    t = fh.read()
with open(p, "w") as fh:
    fh.write(t.replace('preset = "%s"' % _fil, 'preset = "Bambu TPU 95A @BBL H2D"'))
e, cfg, out = build(load_job(p))
check("(c) H2D 0.8 with Bambu TPU 95A @BBL H2D: refused at build time, naming the variants the printer does not have",
      cfg is None and "Direct Drive TPU High Flow" in e and "Bambu TPU 95A @BBL H2D" in e, e)

# R6 names each filament's own variant count (PRE-1.5.3 finding 11): an H3C 0.4 file (one nozzle; the two-nozzle printers skip R6)
# with a 3-entry filament_flow_ratio (the filament has 2 variants, the printer 3)
p, ps, fil = job_file("2.9.2", "Bambu Lab H3C 0.4 nozzle")
e, cfg, out = build(load_job(p))
if out:
    bad = os.path.join(tmp, "r6.3mf")
    with zipfile.ZipFile(out) as zi, zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "Metadata/project_settings.config":
                c = json.loads(d.decode())
                c["filament_flow_ratio"] = (lst(c["filament_flow_ratio"]) * 2)[:3]
                d = json.dumps(c, indent=4).encode()
            zo.writestr(i, d)
    r6 = [f.msg for f in validate(bad, "strict").errors if f.rule == "R6"]
    check("(R6) H3C 0.4, filament_flow_ratio with 3 entries: R6 says needs 2 and the variants per filament (2), not the printer's 3",
          any("filament_flow_ratio has 3 entries, needs 2 (n=1, variants per filament=2)" in m for m in r6), r6)
else:
    check("(R6) H3C 0.4: the file builds", False, e)

shutil.rmtree(tmp, ignore_errors=True)
for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
