#!/usr/bin/env python3
"""Patch mode on a project saved by an older Studio (2.1.0). The inputs are the real 2.8.2 and 2.9.1 saves in tests/data.
Full support: the presets in use belong to an installed Studio of the same x.y.z (here fake data folders made from tests/data/old-presets.zip).
Run: python3 -I tests/stub_run.py tests/test_patch_older.py"""
import json, os, plistlib, shutil, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "scripts"))
from bambu3mf import patch, patch_job, profiles, studio_detect, validate  # noqa: E402
from bambu3mf.job import JobError  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


tmp = tempfile.mkdtemp(prefix="older.")
PS = "Metadata/project_settings.config"
FULL = {"2.8.2": "02.08.02.61", "2.9.1": "02.09.01.70"}
SAVE = {v: os.path.join(H, "data", "four-color-autocalc-%s.3mf" % v.replace(".", "")) for v in FULL}
with zipfile.ZipFile(os.path.join(H, "data", "old-presets.zip")) as z:
    z.extractall(os.path.join(tmp, "zip"))


def data_folder(name, presets, version):
    """A fake Studio data folder: system/ with the presets of one version, and BambuStudio.conf with the version of the Studio that owns it."""
    d = os.path.join(tmp, name)
    shutil.copytree(os.path.join(tmp, "zip", presets), os.path.join(d, "system"))
    with open(os.path.join(d, "BambuStudio.conf"), "w") as fh:
        json.dump({"app": {"version": version}}, fh)
        if version == "02.08.02.61":                         # Studio can write a checksum line after the JSON
            fh.write("\n# MD5 checksum 0123456789ABCDEF0123456789ABCDEF\n")
    return os.path.join(d, "system")


STUDIO = {v: data_folder("studio" + v, v, FULL[v]) for v in FULL}


def use(folder):
    """The presets of this run: the fake installed Studio, or (None) the bundled copy."""
    studio_detect.profile_roots = lambda: iter([(folder, "the Studio data folder")] if folder else [])
    os.environ.pop("BAMBU_STUDIO_PROFILES", None)
    profiles.use()


def cfg_of(path):
    with zipfile.ZipFile(path) as z_:
        return json.loads(z_.read(PS).decode())


def run(base, body):
    """(PatchResult, None) or (None, the reasons)."""
    jp, out = os.path.join(tmp, "p.toml"), os.path.join(tmp, "p.3mf")
    if os.path.exists(out):
        os.remove(out)
    with open(jp, "w") as fh:
        fh.write('patch = "%s"\noutput = "p.3mf"\n%s' % (base, body))
    try:
        return patch.run(patch_job.load_patch_job(jp)), None
    except JobError as e:
        return None, " | ".join(e.problems)


def changed(base, r):
    """{setting: (before, after)} of project_settings.config."""
    a, b = cfg_of(base), cfg_of(r.path)
    return {k: (a.get(k), b.get(k)) for k in set(a) | set(b) if a.get(k) != b.get(k)}


def other_members_same(base, r):
    with zipfile.ZipFile(base) as a, zipfile.ZipFile(r.path) as b:
        return a.namelist() == b.namelist() and all(a.read(n) == b.read(n) for n in a.namelist() if n != PS)


# ---- which Studio a presets folder belongs to ------------------------------------------------------------------------------------
owner = getattr(studio_detect, "version_of", lambda p: "no version_of")
app = os.path.join(tmp, "BambuStudio.app", "Contents")
os.makedirs(os.path.join(app, "Resources", "profiles"))
with open(os.path.join(app, "Info.plist"), "wb") as fh:
    plistlib.dump({"CFBundleShortVersionString": "02.09.01.70"}, fh)
check("a data folder's presets belong to the Studio in BambuStudio.conf", owner(STUDIO["2.8.2"]) == "2.8.2.61", owner(STUDIO["2.8.2"]))
check("a Mac app's presets belong to that app", owner(os.path.join(app, "Resources", "profiles")) == "2.9.1.70", owner(os.path.join(app, "Resources", "profiles")))
check("any other folder, and the bundled copy: not known", owner(os.path.join(tmp, "zip", "2.8.2")) is None and owner(profiles.studio_root()) is None)

# ---- full support ------------------------------------------------------------------------------------------------------------------
for v, base in SAVE.items():
    use(STUDIO[v])
    # the first fault of the N3 review: a normal change was refused
    r, why = run(base, '[settings]\nwall_loops = 4\n[[filament]]\nslot = 2\n[filament.settings]\nnozzle_temperature = 215\n')
    check("[%s] a normal change is made with that Studio's presets" % v, r, why)
    if r:
        ch = changed(base, r)
        check("[%s] only the asked settings and the changed-settings list differ" % v, set(ch) == {"wall_loops", "nozzle_temperature", "different_settings_to_system"}, ch)
        check("[%s] the list names the two settings, each in its own entry" % v, cfg_of(r.path)["different_settings_to_system"] == ["wall_loops", "", "nozzle_temperature", "", "", ""], ch)
        check("[%s] slot 2 only" % v, ch["nozzle_temperature"][1][2:4] == ["215", "215"] and ch["nozzle_temperature"][1][:2] + ch["nozzle_temperature"][1][4:] == ch["nozzle_temperature"][0][:2] + ch["nozzle_temperature"][0][4:], ch["nozzle_temperature"])
        check("[%s] every other entry of the 3MF has the same bytes" % v, other_members_same(base, r))
        check("[%s] Studio resets nothing (no R3, no S1)" % v, not [f for f in validate.validate(r.path).findings if f.rule in ("R3", "S1")])
        check("[%s] the version of the file stays" % v, cfg_of(r.path)["version"] == FULL[v])
    # the second fault: a value equal to the 2.9.2 preset's, but not to the older preset's, was missing from the list
    r, why = run(base, '[[filament]]\nslot = 1\n[filament.settings]\neng_plate_temp = 55\n')
    check("[%s] a value that only the 2.9.2 preset has is in the list" % v, r and cfg_of(r.path)["different_settings_to_system"][1] == "eng_plate_temp", why or changed(base, r))
    was = cfg_of(base)["wall_loops"]
    if r:
        r2, why = run(shutil.copy(run(base, "[settings]\nwall_loops = 4\n")[0].path, os.path.join(tmp, "four.3mf")), "[settings]\nwall_loops = %s\n" % was)
        check("[%s] set back to that Studio's preset value: not in the list" % v, r2 and "different_settings_to_system" not in cfg_of(r2.path), why)
    r, why = run(base, 'process = "0.20mm Standard @BBL X1C"\n')
    check("[%s] a process preset of that Studio" % v, r and cfg_of(r.path)["layer_height"] == "0.2" and "different_settings_to_system" not in cfg_of(r.path), why)
    MATTE = "Bambu PLA Matte @BBL P1S 0.4 nozzle"
    for what, body, want in (("a filament preset swap", '[[filament]]\nslot = 1\npreset = "%s"\n' % MATTE, lambda c: c["filament_settings_id"][0] == MATTE),
                             ("a new slot", '[[filament]]\nslot = 5\npreset = "%s"\ncolor = "#00FF00"\n' % MATTE, lambda c: len(c["filament_colour"]) == 5 and c["filament_settings_id"][4] == MATTE)):
        r, why = run(base, body)
        check("[%s] %s: made, and Studio resets nothing" % (v, what), r and want(cfg_of(r.path)) and "different_settings_to_system" not in cfg_of(r.path)
              and not [f for f in validate.validate(r.path).findings if f.rule in ("R3", "S1")], why)
    r, why = run(base, "[settings]\nwall_loops = 5\n")
    if r:
        r, why = run(shutil.copy(r.path, os.path.join(tmp, "five.3mf")), "reset_to_preset = true\n")
    check("[%s] reset_to_preset gives that Studio's values back" % v, r and cfg_of(r.path) == cfg_of(base), why)
    # what the older version does not have
    for what, body, name in (("a setting", "[settings]\nenable_support = true\nseam_embedded_headroom = 5\n", "seam_embedded_headroom"),
                             ("a setting of an object", "[[object]]\nplate = 1\n[object.settings]\nseam_embedded_headroom = 5\n", "seam_embedded_headroom"),
                             ("a filament setting", "[[filament]]\nslot = 1\n[filament.settings]\neffect_plate_temp = 50\n", "effect_plate_temp"),
                             ("a plate", 'plate_type = "3D Effect Plate"\n', "3D Effect Plate"),
                             ("a plate of one plate", '[[plate]]\nid = 1\nplate_type = "3D Effect Plate"\n', "3D Effect Plate")):
        r, why = run(base, body)
        check("[%s] %s the older Studio does not have: refused by name, with the version" % (v, what), why and name in why and "Studio %s does not" % v in why, why or "written")
    # the presets of another version
    use(None)
    r, why = run(base, 'process = "0.20mm Standard @BBL X1C"\n')
    check("[%s] the bundled presets: a preset change is refused, and the reason names the version that would work" % v, why and "installed Bambu Studio %s" % v in why and "save it" in why, why or "written")
    use(STUDIO["2.9.1" if v == "2.8.2" else "2.8.2"])
    r, why = run(base, 'process = "0.20mm Standard @BBL X1C"\n')
    check("[%s] the presets of another older version: the same" % v, why and "installed Bambu Studio %s" % v in why, why or "written")

# ---- 2.8.2 lacks more than 2.9.1 -----------------------------------------------------------------------------------------------------
for body, name in (("[settings]\ninitial_layer_infill_line_width = 0.55\n", "initial_layer_infill_line_width"), ('[settings]\ntop_surface_pattern = "globalmonotonicline"\n', "globalmonotonicline"),
                   ("[settings]\nline_width = 12\n", "line_width")):
    use(STUDIO["2.8.2"])
    r, why = run(SAVE["2.8.2"], body)
    check("[2.8.2] %s is refused by name" % name, why and name in why and "Studio 2.8.2 does not" in why, why or "written")
    use(STUDIO["2.9.1"])
    r, why = run(SAVE["2.9.1"], body)
    check("[2.9.1] %s is known there" % name, r, why)

shutil.rmtree(tmp, ignore_errors=True)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
