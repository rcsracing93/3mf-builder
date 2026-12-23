#!/usr/bin/env python3
"""Step 4. The wider alias table (generated from Studio's option labels by tests/gen_aliases.py).
Every alias maps to a real key; none equals a real key; the hand table still works; a generated alias works in a job; an alias
with its real key is an error; the docs are current.
Run: python3 -I tests/test_aliases.py"""
import json, os, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, H)
from bambu3mf.job import load_job, JobError, PRINT_ALIASES, FILAMENT_ALIASES, PLATE_BED_ALIASES, generated_aliases  # noqa: E402
from bambu3mf.profiles import ProfileSet, STUDIO_VERSIONS  # noqa: E402
import gen_aliases  # noqa: E402

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

OPT = ProfileSet(STUDIO_VERSIONS[-1]).options


def short(v):
    return ".".join(v.split(".")[:3])
DATA = json.load(open(gen_aliases.DATA, encoding="utf-8"))
HAND = {"print": set(PRINT_ALIASES), "filament": set(FILAMENT_ALIASES) | set(PLATE_BED_ALIASES)}

# ---- the data file ----------------------------------------------------------------------------------------------------
pairs = [(kind, a, k) for kind, t in DATA["aliases"].items() for a, k in t.items()]
bad_form = [a for _t, a, _k in pairs if a != a.lower() or not a.replace("_", "").isalnum() or a.isdigit()]
bad_key = [p for p in pairs if (OPT.get(p[2]) or {}).get("preset") != p[0]]
bad_real = [p for p in pairs if p[1] in OPT]
bad_hand = [p for p in pairs if p[1] in HAND[p[0]]]
check("data file has aliases (%d)" % len(pairs), len(pairs) > 150)
check("every alias maps to a real key of the right kind", not bad_key, bad_key)
check("no alias equals a real key name (either kind)", not bad_real, bad_real)
check("no generated alias repeats a hand-table name", not bad_hand, bad_hand)
check("aliases are lowercase names, never digits only", not bad_form, bad_form)
check("both kinds have generated aliases", all(generated_aliases(k) for k in ("print", "filament")))
check("dropped list present with reasons", DATA["dropped"] and all(d["reason"] and d["keys"] for d in DATA["dropped"]))
check("conflicting aliases were dropped, not guessed", any(d["reason"] == "two keys" for d in DATA["dropped"]))
leak = [d["alias"] for d in DATA["dropped"] if d["alias"] in generated_aliases(d["kind"])]
check("dropped aliases do not apply", not leak, leak)
hand_bad = [(a, k) for kind, t in (("print", PRINT_ALIASES), ("filament", FILAMENT_ALIASES)) for a, k in t.items() if OPT.get(k, {}).get("preset") != kind]
check("hand table targets are real keys", not hand_bad, hand_bad)

# ---- jobs --------------------------------------------------------------------------------------------------------------
def job_text(studio, process="", filament="", plate=""):
    return ('studio = "%s"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n%s\n%s\n'
            '[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#111111"\n[filament.settings]\n%s\n'
            '[[object]]\nname = "Cube"\n[[object.part]]\nmesh = "%s"\nfilament = 1\n') % (
        studio, plate, ("[settings]\n" + process) if process else "", filament, os.path.join(ROOT, "examples", "data", "slab1.stl").replace("\\", "/"))

TMP = tempfile.mkdtemp()
def load(text):
    p = os.path.join(TMP, "j.toml")
    open(p, "w", encoding="utf-8").write(text)
    try:
        return load_job(p), []
    except JobError as e:
        return None, e.problems

for v in STUDIO_VERSIONS:
    sv = short(v)
    j, err = load(job_text(sv, process="walls = 3\ninfill = \"20%\"\ninfill_pattern = \"gyroid\"\ntop_layers = 5\nsupports = true\n",
                           filament="nozzle_temp = 225\nflow = 0.97\nbed_temp = 60\n", plate='plate_type = "Textured PEI Plate"'))
    s = j.settings if j else {}
    fs = j.filaments[0]["settings"] if j else {}
    check("%s: hand table still works" % v, j and s.get("wall_loops") == "3" and s.get("sparse_infill_density") == "20%" and
          s.get("sparse_infill_pattern") == "gyroid" and s.get("top_shell_layers") == "5" and s.get("enable_support") == "1" and
          fs.get("nozzle_temperature") == "225" and fs.get("filament_flow_ratio") == "0.97" and fs.get("textured_plate_temp") == "60", err or (s, fs))
    j, err = load(job_text(sv,process="arc_fitting = true\nelephant_foot_compensation = 0.2\nbridge_direction = 45\n",
                           filament="max_volumetric_speed = 12\ndensity = 1.27\n"))
    s = j.settings if j else {}
    fs = j.filaments[0]["settings"] if j else {}
    check("%s: generated aliases work (print and filament)" % v, j and s.get("enable_arc_fitting") == "1" and s.get("elefant_foot_compensation") == "0.2"
          and s.get("bridge_angle") == "45" and fs.get("filament_max_volumetric_speed") == "12" and fs.get("filament_density") == "1.27", err or (s, fs))
    j, err = load(job_text(sv,process="arc_fitting = true\nenable_arc_fitting = false\n"))
    check("%s: alias with its real key together is an error" % v, j is None and any("another spelling of enable_arc_fitting" in e for e in err), err)
    j, err = load(job_text(sv,filament="max_volumetric_speed = 12\nfilament_max_volumetric_speed = 10\n"))
    check("%s: filament alias with its real key together is an error" % v, j is None and any("another spelling" in e for e in err), err)
    j, err = load(job_text(sv,process="flow_ratio = 0.9\n"))
    check("%s: a filament alias in [settings] is refused" % v, j is None, err)

# ---- docs --------------------------------------------------------------------------------------------------------------
stale = gen_aliases.stale_docs()
check("docs are current (references/aliases.md, references/job-format.md): rebuild with python3 tests/gen_aliases.py --docs", not stale, stale)
jf = open(gen_aliases.JOB_FORMAT, encoding="utf-8").read()
check("job-format.md lists every hand alias", all("`%s`" % a in jf for a in list(PRINT_ALIASES) + list(FILAMENT_ALIASES) + list(PLATE_BED_ALIASES)))

sys.exit(1 if fails else 0)
