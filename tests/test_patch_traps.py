#!/usr/bin/env python3
"""Patch jobs that wrote a wrong file without a word, or stopped with a Python error (2.1.0, bug hunt G5).
Run: python3 -I tests/stub_run.py tests/test_patch_traps.py"""
import json, os, shutil, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, patch, patch_job, profiles, studio_detect  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="ptraps.")
PS, MS, M3 = "Metadata/project_settings.config", "Metadata/model_settings.config", "3D/3dmodel.model"
GC = "Metadata/custom_gcode_per_layer.xml"
CUBE = os.path.join(H, "data", "cube20.stl")
MATTE = "Bambu PLA Matte @BBL P1S 0.4 nozzle"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def cfg(p):
    with zipfile.ZipFile(p) as z:
        return json.loads(z.read(PS))


def text(p, name):
    with zipfile.ZipFile(p) as z:
        return z.read(name).decode() if name in z.namelist() else ""


def edit(src, name, fn=None, more=None, extra=()):
    p = os.path.join(tmp, name + ".3mf")
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == PS and fn:
                c = json.loads(d)
                fn(c)
                d = (json.dumps(c, indent=4, ensure_ascii=False) + "\n").encode()
            zo.writestr(i.filename, (more or {}).get(i.filename, lambda x: x)(d))
        for n, d in extra:
            zo.writestr(n, d)
    return p


count = [0]


def run(base, body, out=None):
    """(PatchResult, "") or (None, the reasons); RAW marks a Python error that is not a message for the user."""
    count[0] += 1
    jp = os.path.join(tmp, "p%d.toml" % count[0])
    with open(jp, "w") as fh:
        fh.write('patch = "%s"\n%s' % (base, body))
    try:
        return patch.run(patch_job.load_patch_job(jp), out), ""
    except JobError as e:
        return None, " | ".join(e.problems)
    except Exception as e:                                      # noqa: BLE001
        return None, "RAW %s: %s" % (type(e).__name__, e)


job = 'studio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.16mm Optimal @BBL X1C"\n'
for preset, color in (("Basic", "#111111"), ("Matte", "#FFFFFF"), ("Basic", "#C12E1F"), ("Basic", "#0A2989")):
    job += '[[filament]]\npreset = "Bambu PLA %s @BBL P1S 0.4 nozzle"\ncolor = "%s"\n' % (preset, color)
job += ('[[object]]\nname = "Cube"\n[[object.part]]\nname = "Lower"\nmesh = "%s"\nfilament = 1\n[[object.part]]\nname = "Mod"\nmesh = "%s"\ntype = "modifier_part"\n'
        '[[object]]\nname = "Cap"\nplate = 2\n[[object.part]]\nname = "Body"\nmesh = "%s"\nfilament = 3\n' % (CUBE, CUBE, CUBE))
with open(os.path.join(tmp, "base.toml"), "w") as f:
    f.write(job)
BASE = package.build(load_job(os.path.join(tmp, "base.toml")), os.path.join(tmp, "base.3mf")).path

# ---- somebody who has never seen a job file (2.2.0, W12)
for name, body, want in (
        ("only the patch line: the slots, colors and walls of the file", "", ("wall_loops 2", "2 #FFFFFF " + MATTE, "4 #0A2989", "P1S")),
        ("no quotes round a color", "[[filament]]\nslot = 2\ncolor = #1E6FD9\n", ("straight quotes",)),
        ("a word without quotes", "[[filament]]\nslot = 2\ncolor = red\n", ("straight quotes",)),
        ("curly quotes", "[[filament]]\nslot = 2\ncolor = \u201c#1E6FD9\u201d\n", ("curly quotes",)),
        ("a setting name with a space", "[settings]\nWall loops = 4\n", ("no spaces", "wall_loops")),
        ("curly quotes in a comment only", "# my \u201cred\u201d one\n[settings]\nwall_loops = 4\nwall_loops = 5\n", ("could not be read",)),
        ("a setting under [[filament]]", "[[filament]]\nslot = 2\ncolor = \"#1E6FD9\"\nwall_loops = 4\n", ("[filament.settings]", "a print setting under [settings]")),
        ("a setting under [[object]]", "[[object]]\nname = \"Cap\"\nfilament = 2\nwall_loops = 4\n", ("goes under a line [object.settings]",)),
        ("a setting under [[object.part]]", "[[object]]\nname = \"Cap\"\n[[object.part]]\nname = \"Body\"\nwall_loops = 4\n", ("goes under a line [object.part.settings]",)),
        ("a temperature tower above the model", "[temperature_tower]\nstart = 220\nstep = -5\nstep_height = 8\nfirst_z = 8.2\nsteps = 4\n", ("above the top of the model", "fewer or lower steps")),
        ("a setting at the top", "wall_loops = 4\n", ("goes under a line [settings]",)),
        ("a setting at the top whose name is near a job key", "layer_height = 0.16\n", ("goes under a line [settings]",)),
        ("a filament setting at the top", "nozzle_temperature = 230\n", ("[filament.settings] below its [[filament]]",)),
        ("a preset that does not exist: the first name is one for this printer", "[[filament]]\nslot = 2\npreset = \"Bambu PETG-CF @BBL P1S 0.4 nozzle\"\n", ("Closest: Bambu PETG-CF @BBL X1C 0.4 nozzle;", "nozzle. Patch mode knows")),
        ("a slot that does not exist", "[[filament]]\nslot = 9\ncolor = \"#1E6FD9\"\n", ("slot 9 does not exist: the file has 4 slot(s)",)),
        ("a pause above the model", "[[layer_gcode]]\nz = 49.96\npause = true\n", ("above the top of the model", "lower than the model; for another plate add plate"))):
    r, why = run(BASE, body)
    check("%s: %s" % (name, " and ".join(want)), r is None and not ("comment" in name and "curly" in why) and all(x in why for x in want) and "RAW" not in why and "0 errors" not in why, why)
fake = os.path.join(tmp, "fake.3mf")
shutil.copyfile(CUBE, fake)
r, why = run(fake, "[settings]\nwall_loops = 4\n")
check("an STL with another name: not a 3MF project", r is None and "fake.3mf is not a 3MF project" in why, why)
r, why = run(fake, "")
check("... also in a job with only the patch line", r is None and "fake.3mf is not a 3MF project" in why, why)
for data, want in ((open(BASE, "rb").read(), "Give the job file"), (b"{\\rtf1\\ansi patch = 1}", "Make Plain Text")):
    with open(os.path.join(tmp, "x.toml"), "wb") as f:
        f.write(data)
    try:
        why = str(load_job(os.path.join(tmp, "x.toml")))
    except JobError as e:
        why = " | ".join(e.problems)
    check("a file that is no job: " + want, want in why, why)

# ---- 1 reset_to_preset and a preset made from scratch -----------------------------------------------------------------------
def scratch(c):
    c["filament_settings_id"][2], c["filament_type"][2] = "My Scratch PETG", "PETG"
    c["nozzle_temperature"][4:6] = ["251", "251"]
    c["different_settings_to_system"] = ["wall_loops", "", "", "filament_type;nozzle_temperature", "", ""]
    c["wall_loops"] = "5"


r, why = run(edit(BASE, "scratch", scratch), "reset_to_preset = true\n")
c = cfg(r.path) if r else {}
check("reset_to_preset: a filament made from scratch keeps its own values, and a warning names it", r and c["filament_type"][2] == "PETG" and c["nozzle_temperature"][4:6] == ["251", "251"]
      and any("slot 3" in w and "scratch" in w for w in r.warnings), why or (c["filament_type"], r.warnings[:2]))
check("... and the process is reset", r and c["wall_loops"] != "5", why)


def scratch_process(c):
    c["print_settings_id"], c["layer_height"] = "My Scratch Process", "0.12"
    c["different_settings_to_system"] = ["layer_height", "nozzle_temperature", "", "", "", ""]
    c["nozzle_temperature"][:2] = ["211", "211"]


r, why = run(edit(BASE, "scratchp", scratch_process), "reset_to_preset = true\n")
check("the same for a process made from scratch", r and cfg(r.path)["layer_height"] == "0.12" and cfg(r.path)["nozzle_temperature"][0] != "211", why or cfg(r.path)["layer_height"])

# ---- 2 a sliced export without meshes ------------------------------------------------------------------------------------------
import re  # noqa: E402
bare = edit(BASE, "bare", None, {MS: lambda d: re.sub(rb"(?s)<object .*?</object>\s*|<model_instance>.*?</model_instance>\s*|<assemble>.*?</assemble>\s*", b"", d),
                                 M3: lambda d: re.sub(rb"(?s)<resources>.*</build>", b"<resources>\n </resources>\n <build/>", d)}, [("Metadata/plate_1.gcode", "; G-code\n")])
r, why = run(bare, "[settings]\nwall_loops = 5\n")
check("a sliced file without models: refused, asking for the project", not r and "RAW" not in why and "no model" in why and "project" in why, why or "written")

# ---- 3 the installed Studio is older than the file ---------------------------------------------------------------------------------
with zipfile.ZipFile(os.path.join(H, "data", "old-presets.zip")) as z:
    z.extractall(os.path.join(tmp, "zip"))
shutil.copytree(os.path.join(tmp, "zip", "2.9.1"), os.path.join(tmp, "studio", "system"))
with open(os.path.join(tmp, "studio", "BambuStudio.conf"), "w") as f:
    json.dump({"app": {"version": "02.09.01.70"}}, f)
old_env, old_roots = os.environ.pop("BAMBU_STUDIO_PROFILES"), studio_detect.profile_roots
studio_detect.profile_roots = lambda: iter([(os.path.join(tmp, "studio", "system"), "the Studio data folder")])
profiles.use()
r, why = run(BASE, "[[filament]]\nslot = 1\n[filament.settings]\neng_plate_temp = 0\n")
check("a 2.9.2 project with an installed Studio 2.9.1: the change is in the list of changed settings, and a warning says which presets were used",
      r and "eng_plate_temp" in (cfg(r.path).get("different_settings_to_system") or ["", ""])[1] and any("2.9.1" in w and "bundled" in w for w in r.warnings),
      why or (cfg(r.path).get("different_settings_to_system"), r.warnings[:2]))
os.environ["BAMBU_STUDIO_PROFILES"], studio_detect.profile_roots = old_env, old_roots
profiles.use()

# ---- 4, 7 what a part can have -------------------------------------------------------------------------------------------------------
def part(settings, name="Lower"):
    return '[[object]]\nname = "Cube"\n[[object.part]]\nname = "%s"\n[object.part.settings]\n%s\n' % (name, settings)


for k in ("wall_filament", "sparse_infill_filament", "solid_infill_filament"):
    r, why = run(BASE, part("%s = 9" % k))
    check("a part's %s = 9 in a file with 4 slots: refused" % k, not r and k in why and "4" in why, why or "written")
r, why = run(BASE, part("wall_filament = 2"))
check("... = 2: made", r, why)
r, why = run(BASE, part("seam_embedded_headroom = 5"))
check("an object setting on a part: refused, as in a build job", not r and "seam_embedded_headroom" in why and "[object.settings]" in why, why or "written")
r, why = run(BASE, part("cross_part_color_penetration = 1", "Mod"))
check("cross_part_color_penetration on a modifier: refused, as in a build job", not r and "cross_part_color_penetration" in why, why or "written")

# ---- 5 bed_temp means the plate that is printed on -------------------------------------------------------------------------------------
def plates(*types):
    n = [0]

    def one(m):
        t, n[0] = types[n[0]], n[0] + 1
        return m.group(0) + ('\n    <metadata key="bed_type" value="%s"/>' % t).encode() if t else m.group(0)
    return lambda d: re.sub(rb'<metadata key="plater_name" value="[^"]*"/>', one, d)


BT = "[[filament]]\nslot = 1\n[filament.settings]\nbed_temp = 63\n"
both = edit(BASE, "both", None, {MS: plates("High Temp Plate", "High Temp Plate")})
assert text(both, MS).count("bed_type") == 2
r, why = run(both, BT)
c, was = (cfg(r.path) if r else {}), cfg(BASE)
check("bed_temp: the type of the plates themselves counts", r and c["hot_plate_temp"][0] == "63" and c["textured_plate_temp"] == was["textured_plate_temp"], why)
mixed = edit(BASE, "mixed", None, {MS: plates("High Temp Plate", None)})
r, why = run(mixed, BT)
check("bed_temp, plates of two kinds, the slot only on plate 1: the type of plate 1", r and cfg(r.path)["hot_plate_temp"][0] == "63", why)
r, why = run(mixed, BT + '[[object]]\nname = "Cap"\nfilament = 1\n')
check("bed_temp for a slot on two kinds of plate: refused, asking for the real key", not r and "bed_temp" in why and "hot_plate_temp" in why and "Set plate_type" not in why, why or "written")
r, why = run(BASE, 'plate_type = "Textured PEI Plate"\n' + BT + '[[plate]]\nid = 2\nplate_type = "High Temp Plate"\n')
check("bed_temp with plate_type in the job and another type for plate 2: made", r and cfg(r.path)["textured_plate_temp"][0] == "63", why)
r, why = run(mixed, '[[filament]]\nslot = 5\npreset = "%s"\ncolor = "#00FF00"\n[filament.settings]\nbed_temp = 63\n' % MATTE)
check("bed_temp for a new slot that no plate uses yet: the project's plate type", r and cfg(r.path)["textured_plate_temp"][4] == "63", why)
r, why = run(BASE, BT)
check("bed_temp without own plate types: the project's plate type", r and cfg(r.path)["textured_plate_temp"][0] == "63", why)

# ---- 6 a stored copy of a preset ------------------------------------------------------------------------------------------------------------
def changed(c):
    c["nozzle_temperature"][:2] = ["211", "211"]
    c["different_settings_to_system"] = ["", "nozzle_temperature", "", "", "", ""]


r, why = run(edit(BASE, "stored", changed, None, [("Metadata/filament_settings_1.config", "{}")]), "reset_to_preset = true\n")
check("reset_to_preset with a preset stored in the file: refused, as other changes are", not r and "inside it" in why, why or "written")

def changed_process(c):
    c["wall_loops"], c["different_settings_to_system"] = "5", ["wall_loops", "", "", "", "", ""]


r, why = run(edit(BASE, "stored2", changed_process, None, [("Metadata/filament_settings_1.config", "{}")]), "reset_to_preset = true\n")
check("... only the process has a change, and only a filament preset is stored: made", r and cfg(r.path)["wall_loops"] != "5", why)

# ---- 8 layer G-code -------------------------------------------------------------------------------------------------------------------------------
for body, word in (("z = 5.0\npause = false", "pause"), ("z = 5.0\ntemperature = 205.7", "temperature"), ("z = 5.0\nplate = 1.7\npause = true", "plate"), ("z = nan\npause = true", "z")):
    r, why = run(BASE, "[[layer_gcode]]\n" + body + "\n")
    check("layer_gcode %s: refused by name" % body.replace("\n", ", "), not r and "RAW" not in why and "." + word in why, why or "written")
r, why = run(BASE, "[[layer_gcode]]\nplate = 1\nz = 5.0\ntemperature = 205\n")
check("layer_gcode with whole numbers: made", r and "M104 S205" in text(r.path, GC), why)
r, why = run(BASE, "layer_gcode = 5\n")
check("layer_gcode = 5: a message", not r and "RAW" not in why and "[[layer_gcode]]" in why, why)

# ---- 9 a new slot together with a change of an old one ------------------------------------------------------------------------------------------------
NEW = '[[filament]]\nslot = 5\npreset = "%s"\ncolor = "#00FF00"\n' % MATTE
r, why = run(BASE, NEW + "[[filament]]\nslot = 1\n[filament.settings]\nnozzle_temperature = 211\n")
check("a new slot and a setting of slot 1", r and cfg(r.path)["nozzle_temperature"][:2] == ["211", "211"] and len(cfg(r.path)["filament_colour"]) == 5, why)
r, why = run(BASE, NEW + '[[filament]]\nslot = 1\npreset = "%s"\n' % MATTE)
check("a new slot and another preset in slot 1", r and cfg(r.path)["filament_settings_id"] == [MATTE, MATTE] + was["filament_settings_id"][2:] + [MATTE], why)
r, why = run(BASE, NEW + '[[filament]]\nslot = 1\ncolor = "#ABCDEF"\n')
check("a new slot and another color in slot 1", r and cfg(r.path)["filament_colour"][0] == "#ABCDEF" and cfg(r.path)["flush_volumes_matrix"][1] != was["flush_volumes_matrix"][1], why)
r, why = run(edit(BASE, "changed", changed), "reset_to_preset = true\n" + NEW)
check("a new slot and reset_to_preset", r and cfg(r.path)["nozzle_temperature"][:8] == was["nozzle_temperature"], why)

# ---- 10, 11 messages, and no files left behind --------------------------------------------------------------------------------------------------------------
for body, key in (("outer_wall_speed = nan", "outer_wall_speed"), ("wall_loops = inf", "wall_loops")):
    r, why = run(BASE, "[settings]\n" + body + "\n")
    check("[settings] %s: refused by name" % body, not r and "RAW" not in why and key in why, why or "written")
for where, body in (("[settings]", "[settings]\n"), ("an object", '[[object]]\nname = "Cube"\n[object.settings]\n')):
    r, why = run(BASE, body + "layer_height = 0\n" + "[[layer_gcode]]\nz = 5\npause = true\n")
    check("layer_height = 0 on %s: refused by name" % where, not r and "RAW" not in why and "layer_height" in why and "more than 0" in why, why or "written")
r, why = run(BASE, 'output = "C:\\temp\\new.3mf"\n[settings]\nwall_loops = 5\n')
check("a Windows path with single backslashes as output: refused with the right form", not r and "output" in why and "backslash" in why, why or r.path)
r, why = run(BASE, "[settings]\nwall_loops = 5\n", os.path.join(tmp, "nofolder", "x.3mf"))
check("the output folder does not exist: said so", not r and "RAW" not in why and "does not exist" in why and ".part" not in why, why)
os.makedirs(os.path.join(tmp, "o", "adir.3mf"))
r, why = run(BASE, "[settings]\nwall_loops = 5\n", os.path.join(tmp, "o", "adir.3mf"))
check("the output is a folder: a message, no temporary file stays", not r and "RAW" not in why and os.listdir(os.path.join(tmp, "o")) == ["adir.3mf"], (why, os.listdir(os.path.join(tmp, "o"))))

shutil.rmtree(tmp, ignore_errors=True)
print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
