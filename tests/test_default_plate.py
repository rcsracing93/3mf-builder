#!/usr/bin/env python3
"""2.2.0: a job without plate_type gets the Textured PEI Plate. When a used filament or the printer does not accept that plate, the first plate that
they all accept, with a warning; such a job never stops. Run: python3 -I tests/test_default_plate.py"""
import json, os, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets, never those of an installed Studio
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
tmp = tempfile.mkdtemp()
os.environ["BAMBU_STUDIO_USER_DIR"] = os.path.join(tmp, "no-user-presets")
os.makedirs(os.environ["BAMBU_STUDIO_USER_DIR"])
from bambu3mf import studio_detect  # noqa: E402
studio_detect.detect = lambda: None
from bambu3mf import package, profiles, summary, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []
PLA, PETG = "Bambu PLA Basic @BBL P1S 0.4 nozzle", "Bambu PETG Basic @BBL X1C"
TEX = "Textured PEI Plate"
CUBE = os.path.join(HERE, "..", "examples", "meshes", "cube.stl")
if not os.path.isfile(CUBE):
    CUBE = next(os.path.join(d, f) for d, _s, fs in sorted(os.walk(os.path.join(HERE, "..", "examples"))) for f in sorted(fs) if f.endswith(".stl"))


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def build(*fil, top="", printer="Bambu Lab P1S 0.4 nozzle", process="0.20mm Standard @BBL X1C", used=1, more=""):
    """fil: (preset, settings) per slot; the one part prints in slot `used`. Returns (config, warnings, console text, md text, validator errors, error)."""
    t, out = os.path.join(tmp, "x.toml"), os.path.join(tmp, "x.3mf")
    with open(t, "w", encoding="utf-8") as f:
        f.write('studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n%s\n' % (printer, process, top)
                + "".join('[[filament]]\npreset = "%s"\ncolor = "#11%02X11"\n[filament.settings]\n%s\n' % (p, 40 * i, s) for i, (p, s) in enumerate(fil))
                + '[[object]]\nname = "Box"\n[[object.part]]\nmesh = %s\nfilament = %d\n' % (json.dumps(CUBE), used) + more)
    try:
        job = load_job(t)
        s = package.build(job, out)
    except JobError as e:
        return {}, [], "", "", [], str(e)
    return s.config, s.warnings, summary.format_summary(job, s), summary.format_summary_md(job, s), validate.validate(out).errors, ""


def line(text):
    return [x.strip(" -") for x in text.splitlines() if re.match(r"[ -]*Plate:", x)]


def about(warnings):
    return [w for w in warnings if "plate_type" in w]


for name, fil in (("PLA", PLA), ("PETG", PETG)):
    cfg, w, con, md, errs, e = build((fil, ""))
    check("%s, no plate_type: Textured PEI, no warning, no validator error" % name, cfg.get("curr_bed_type") == TEX and not about(w) and not errs, e or (cfg.get("curr_bed_type"), w, errs))
    check("%s, no plate_type: the summaries say so in one line" % name, line(con) == line(md) == ["Plate: Textured PEI (default)"], (line(con), line(md)))
cfg, w, con, md, errs, e = build((PLA, ""), top='plate_type = "Cool Plate"')
check("plate_type in the job wins, and the line does not say default", cfg.get("curr_bed_type") == "Cool Plate" and line(con) == line(md) == ["Plate: Cool"], e or line(con))

ZERO = "textured_plate_temp = 0\ntextured_plate_temp_initial_layer = 0"
cfg, w, con, md, errs, e = build((PLA, ZERO))
check("a used filament with 0 there: the first plate that fits, and the build goes on", cfg.get("curr_bed_type") == "Cool Plate" and not errs, e or (cfg.get("curr_bed_type"), errs))
check("... one warning that names the plate, the filament and what to set", len(about(w)) == 1 and "Cool Plate" in w[0] and PLA in w[0] and "plate_type" in w[0], w)
check("... and the line in the summary", line(con) == line(md) == ["Plate: Cool (default)"], line(con))
cfg, w, con, md, errs, e = build((PLA, ZERO), (PETG, ""), used=2)
check("a filament that no part uses does not count", cfg.get("curr_bed_type") == TEX, e or cfg.get("curr_bed_type"))
cfg, w, con, md, errs, e = build((PLA, ZERO), (PETG, ""), top="[settings]\nwall_filament = 2")
check("PLA with 0 there and PETG in the walls: a plate that both accept", cfg.get("curr_bed_type") == "Engineering Plate" and not errs, e or (cfg.get("curr_bed_type"), errs))
cfg, w, con, md, errs, e = build((PETG, "\n".join("%s = 0\n%s_initial_layer = 0" % (k, k) for k in ("textured_plate_temp", "eng_plate_temp", "hot_plate_temp", "supertack_plate_temp"))))
check("no plate fits: it still builds, with a warning (as before 2.2.0)", cfg.get("curr_bed_type") == TEX and len(about(w)) == 1, e or (cfg.get("curr_bed_type"), w))
cfg, w, con, md, errs, e = build((PLA, "cool_plate_temp = 45"))
check("a bed temperature for another plate, without plate_type: a warning, because it is not used", cfg.get("curr_bed_type") == TEX and len(about(w)) == 1
      and "cool_plate_temp" in about(w)[0] and 'plate_type = "Cool Plate"' in about(w)[0], e or w)
cfg, w, con, md, errs, e = build((PLA, "cool_plate_temp = 45\ntextured_plate_temp = 60"))
check("... no warning when the job sets the temperature of the default plate too", not about(w), w)
cfg, w, con, md, errs, e = build((PLA, "bed_temp = 60"))
check("bed_temp still needs plate_type in the job", "needs plate_type" in e, e)

# ---- review of W2: the advice, the slots that do not print, a user preset, a printer whose plates are not known
cfg, w, con, md, errs, e = build((PLA, "cool_plate_temp = 45"), (PETG, ""), top="[settings]\nwall_filament = 2")
check("a temperature for the Cool Plate, PETG in the walls: a warning that does not send the user to the Cool Plate", len(about(w)) == 1 and '"Cool Plate"' not in about(w)[0], e or w)
for what, top in (("a support filament with supports off", "[settings]\nsupport_interface_filament = 2"), ("the filament of a negative part", "")):
    neg = '[[object.part]]\ntype = "negative_part"\nmesh = %s\nfilament = 2\n' % json.dumps(CUBE) if not top else ""
    cfg, w, con, md, errs, e = build((PETG, ""), (PLA, ZERO), top=top, more=neg)
    check("%s does not choose the plate" % what, cfg.get("curr_bed_type") == TEX and not about(w), e or (cfg.get("curr_bed_type"), w))
cfg, w, con, md, errs, e = build((PLA, "cool_plate_temp = 45"), (PETG, ""))
check("a temperature for the Cool Plate, and a slot with PETG that does not print: the advice is not a plate that stops the job", len(about(w)) == 1 and '"Cool Plate"' not in about(w)[0], e or w)
neg = '[[object.part]]\ntype = "negative_part"\nmesh = %s\n[object.part.settings]\nwall_filament = 2\n' % json.dumps(CUBE)
cfg, w, con, md, errs, e = build((PETG, ""), (PLA, ZERO), more=neg)
check("a slot in the settings of a negative part does not choose the plate", cfg.get("curr_bed_type") == TEX and not about(w), e or (cfg.get("curr_bed_type"), w))
was = profiles.ProfileSet.missing_plates
profiles.ProfileSet.missing_plates = lambda self, printer: None
cfg, w, con, md, errs, e = build((PLA, ZERO))
check("the printer's plates are not known: the warning says so", len(about(w)) == 1 and "that the printer has" not in w[0] and "could not read which plates" in w[0], e or w)
profiles.ProfileSet.missing_plates = was
udir = os.path.join(os.environ["BAMBU_STUDIO_USER_DIR"], "user", "default", "filament")
os.makedirs(udir)
with open(os.path.join(udir, "My PLA.json"), "w") as fh:
    json.dump({"name": "My PLA", "from": "User", "inherits": PLA, "filament_settings_id": ["My PLA"], "version": "2.9.2.62", "cool_plate_temp": ["45"]}, fh)
cfg, w, con, md, errs, e = build(("My PLA", ""))
check("a user preset with its own Cool Plate temperature: a warning", len(about(w)) == 1 and "cool_plate_temp" in about(w)[0], e or w)

# ---- the printer's own list ----------------------------------------------------------------------------------------
ps = profiles.ProfileSet("2.9.2.62")
check("A1 mini: its plates come from the printer's own file", ps.missing_plates("Bambu Lab A1 mini 0.4 nozzle") == {"Cool Plate", "Engineering Plate", "3D Effect Plate"},
      ps.missing_plates("Bambu Lab A1 mini 0.4 nozzle"))
check("H2C: the Smooth PEI / High Temp Plate is one of its missing plates", "High Temp Plate" in ps.missing_plates("Bambu Lab H2C 0.4 nozzle"), ps.missing_plates("Bambu Lab H2C 0.4 nozzle"))
check("every printer has the default plate", not [p for p in ps.names("machine") if TEX in ps.missing_plates(p)])
A1M = "Bambu PLA Basic @BBL A1M"
cfg, w, con, md, errs, e = build((A1M, ZERO), printer="Bambu Lab A1 mini 0.4 nozzle", process="0.20mm Standard @BBL A1M")
check("a plate that the printer does not have is not chosen", cfg.get("curr_bed_type") == "High Temp Plate" and not errs, e or (cfg.get("curr_bed_type"), errs))

print("\n%s" % ("all passed" if not fails else "%d failed" % len(fails)))
sys.exit(1 if fails else 0)
