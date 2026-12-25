#!/usr/bin/env python3
"""2.2.0: a value that this builder does not know is a warning when the file, or the installed Studio whose presets hold it, is newer than the
newest supported version. In a file of a supported version it stays an error. Patch mode keeps such a value as it is.
Run: python3 -I tests/stub_run.py tests/test_newer_values.py"""
import json, os, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, patch, patch_job, profiles, studio_detect, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:500]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


tmp = tempfile.mkdtemp(prefix="newer.")
PS, MS, M3, RG = "Metadata/project_settings.config", "Metadata/model_settings.config", "3D/3dmodel.model", "Metadata/layer_config_ranges.xml"
JOB = '''printer = "Bambu Lab P1S 0.4 nozzle"
process = "0.20mm Standard @BBL X1C"
plate_type = "Textured PEI Plate"
[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#FF0000"
[[object]]
name = "Cube"
[object.settings]
seam_position = "back"
[[object.height_range]]
min_z = 5
max_z = 10
layer_height = 0.2
[object.height_range.settings]
wall_loops = 3
[[object.part]]
mesh = "%s"
[object.part.settings]
sparse_infill_pattern = "gyroid"
''' % os.path.join(H, "..", "examples", "data", "cube20.stl")


def write(name, text):
    p = os.path.join(tmp, name)
    with open(p, "w") as fh:
        fh.write(text)
    return p


GOOD = package.build(load_job(write("good.toml", JOB))).path


def saved_by(version, name, cfg_edit=None, ms=(), rg=(), src=GOOD, first=None):
    """GOOD (or src) as Studio `version` would have saved it, with changed values. first: settings that stand before all others."""
    out = os.path.join(tmp, name)
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in z.infolist():
            d = z.read(i.filename)
            if i.filename == PS:
                c = dict(first or {}, **json.loads(d.decode()))
                c["version"] = version
                c.update(cfg_edit or {})
                d = (json.dumps(c, indent=4, ensure_ascii=False) + "\n").encode()
            elif i.filename == M3:
                d = d.replace(b"BambuStudio-02.09.02.62", b"BambuStudio-" + version.encode())
            for entry, pairs in ((MS, ms), (RG, rg)):
                if i.filename == entry:
                    for a, b in pairs:
                        assert a in d, a
                        d = d.replace(a, b)
            zo.writestr(i, d)
    return out


def found(path, key):
    return [f for f in validate.validate(path).findings if key in f.msg and f.rule in ("R16", "R17", "R28", "R40")]


NEWER, SAME = "02.10.00.10", "02.09.02.62"
ENUM = {"sparse_infill_pattern": "zz_pattern"}
RANGE = {"wall_loops": "5000"}
LIST = {"nozzle_temperature": ["900", "900"]}
BED = {"curr_bed_type": "Zz Plate"}
OBJ = [(b'key="seam_position" value="back"', b'key="seam_position" value="zz_seam"')]
PART = [(b'key="sparse_infill_pattern" value="gyroid"', b'key="sparse_infill_pattern" value="zz_part"')]
BAND = [(b'"wall_loops">3<', b'"wall_loops">5000<')]
CASES = [("a project choice", "R16", "sparse_infill_pattern", "zz_pattern", dict(cfg_edit=ENUM)),
         ("a project number outside the range", "R16", "wall_loops", "5000", dict(cfg_edit=RANGE)),
         ("a filament list value outside the range", "R16", "nozzle_temperature", "900", dict(cfg_edit=LIST)),
         ("a plate type", "R16", "curr_bed_type", "Zz Plate", dict(cfg_edit=BED)),
         ("an object choice", "R28", "seam_position", "zz_seam", dict(ms=OBJ)),
         ("a part choice", "R28", "sparse_infill_pattern", "zz_part", dict(ms=PART)),
         ("a height range value", "R40", "wall_loops", "5000", dict(rg=BAND))]
for i, (what, rule, key, value, kw) in enumerate(CASES):
    f = found(saved_by(NEWER, "n%d.3mf" % i, **kw), value)
    check("newer Studio, %s: one warning, no error" % what, [x.level for x in f if x.rule == rule] == ["warning"] and all(x.level == "warning" for x in f), [str(x) for x in f])
    check("newer Studio, %s: it names the key, the value, the version of the file, and that the value is kept" % what,
          f and all(t in f[0].msg for t in (key, value, "2.10.0.10", "kept as it is")), [str(x) for x in f])
    check("newer Studio, %s: the whole file has no error" % what, not validate.validate(os.path.join(tmp, "n%d.3mf" % i)).errors,
          [str(x) for x in validate.validate(os.path.join(tmp, "n%d.3mf" % i)).errors])
    f = found(saved_by(SAME, "s%d.3mf" % i, **kw), value)
    check("supported Studio, %s: still an error" % what, any(x.level == "error" and x.rule == rule for x in f), [str(x) for x in f])
    f = found(saved_by("02.09.01.70", "o%d.3mf" % i, **kw), value)
    check("older Studio, %s: still an error" % what, i == 2 or any(x.level == "error" and x.rule == rule for x in f), [str(x) for x in f])

f = found(saved_by("02.09.02.70", "build.3mf", ENUM), "zz_pattern")
check("a newer build of the supported version: a warning", [x.level for x in f] == ["warning"], [str(x) for x in f])
f = found(saved_by("02.09.02.60", "oldbuild.3mf", ENUM), "zz_pattern")
check("an older build of the supported version: an error", [x.level for x in f] == ["error"], [str(x) for x in f])
for what, kw in (("text for a number", {"wall_loops": "many"}), ("nan", {"layer_height": "nan"}), ("a list for one value", {"wall_loops": ["2", "2"]})):
    f = found(saved_by(NEWER, "bad.3mf", kw), list(kw)[0])
    check("newer Studio, %s: not a new value, still an error" % what, any(x.level == "error" for x in f), [str(x) for x in f])

# ---- a new value does not hide a fault, and is not hidden (review of W1)
f = found(saved_by(NEWER, "mix.3mf", {"nozzle_temperature": ["900", "many"]}), "nozzle_temperature")
check("newer Studio, a new value and then a fault in one list: both are named", sorted(x.level for x in f) == ["error", "warning"], [str(x) for x in f])
f = found(saved_by(NEWER, "mixo.3mf", ms=[(OBJ[0][0], b'key="outer_wall_speed" value="-5,abc"')]), "outer_wall_speed")
check("... and in an object's list", sorted(x.level for x in f) == ["error", "warning"], [str(x) for x in f])
p = saved_by(NEWER, "many.3mf", ENUM, first={"a_new_key_%02d" % i: "1" for i in range(40)})
check("newer Studio, 40 unknown settings: the new value is still named", found(p, "zz_pattern"), [str(x) for x in found(p, "")][:3])
p = saved_by(NEWER, "nozzle.3mf", {"nozzle_volume_type": ["Zz Flow"]})
check("newer Studio, a new kind of nozzle: a warning", not validate.validate(p).errors, [str(x) for x in validate.validate(p).errors])
check("supported Studio, the same: an error", validate.validate(saved_by(SAME, "nozzle2.3mf", {"nozzle_volume_type": ["Zz Flow"]})).errors)
SLOT2 = '[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#FFFFFF"\n'
TWO = package.build(load_job(write("two.toml", JOB.replace("[[object]]", SLOT2 + "[[object]]", 1))), os.path.join(tmp, "two.3mf")).path
STD, HF = "Direct Drive Standard", "Direct Drive High Flow"
p = saved_by(NEWER, "nozzle3.3mf", {"nozzle_volume_type": ["Zz Flow"], "filament_extruder_variant": [STD, HF, HF, STD]}, src=TWO)
check("... and a fault of a later filament is still named", [x for x in validate.validate(p).errors if x.rule == "R7" and "filament 2" in x.msg], [str(x) for x in validate.validate(p).findings][:4])
H2D = JOB.replace("P1S 0.4 nozzle\"\nprocess = \"0.20mm Standard @BBL X1C", "H2D 0.4 nozzle\"\nprocess = \"0.20mm Standard @BBL H2D").replace("@BBL P1S 0.4 nozzle", "@BBL H2D")
H2D = package.build(load_job(write("h2d.toml", H2D)), os.path.join(tmp, "h2d.3mf")).path
p = saved_by(NEWER, "nozzle4.3mf", {"extruder_type": ["Bowden", "zz_new"]}, src=H2D)
check("a new kind on nozzle 2 does not hide a fault on nozzle 1", [x for x in validate.validate(p).errors if x.rule == "R7"], [str(x) for x in validate.validate(p).findings][:4])

# ---- the plate's own type from a newer Studio: its bed temperature is not known, so the project's plate must not be blamed
p = saved_by(NEWER, "own.3mf", {"textured_plate_temp": ["0"]}, ms=[(b'<metadata key="plater_name" value=""/>', b'<metadata key="plater_name" value=""/>\n    <metadata key="bed_type" value="Zz Plate"/>')])
r39 = [x for x in validate.validate(p).findings if x.rule == "R39"]
check("newer Studio, a plate with its own new plate type: no bed temperature error about another plate", not r39, [str(x) for x in r39])

# ---- patch mode
src = saved_by(NEWER, "src.3mf", dict(ENUM, wall_loops="5000", curr_bed_type="Zz Plate"), ms=OBJ + PART, rg=BAND)
pj = write("p.toml", 'patch = "%s"\noutput = "patched.3mf"\n[settings]\ntop_shell_layers = 7\n' % src)
try:
    r, why = patch.run(patch_job.load_patch_job(pj)), ""
except JobError as e:
    r, why = None, " | ".join(e.problems)
check("patch mode: a file with new values is patched", r is not None, why)
if r:
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(r.path) as b:
        old, new = a.read(PS), b.read(PS)
        c0, c1 = json.loads(old.decode()), json.loads(new.decode())
        check("patch mode: only the asked setting changed", {k for k in set(c0) | set(c1) if c0.get(k) != c1.get(k)} <= {"top_shell_layers", "different_settings_to_system"},
              [k for k in c1 if c0.get(k) != c1.get(k)])
        lines = [x for x in old.splitlines() if b"zz_pattern" in x or b"Zz Plate" in x or b'"wall_loops": "5000"' in x]
        check("patch mode: the lines with the new values are the same bytes", len(lines) == 3 and all(x in new.splitlines() for x in lines), lines)
        check("patch mode: the object, part and height range entries are the same bytes", a.read(MS) == b.read(MS) and a.read(RG) == b.read(RG))
    for v in ("zz_pattern", "5000", "Zz Plate", "zz_seam", "zz_part"):
        check("patch mode: the summary says that %s is kept" % v, any(v in w and "kept as it is" in w for w in r.warnings), r.warnings)
same = saved_by(SAME, "same.3mf", ENUM)
try:
    patch.run(patch_job.load_patch_job(write("p2.toml", 'patch = "%s"\noutput = "p2.3mf"\n[settings]\ntop_shell_layers = 7\n' % same)))
    why = ""
except JobError as e:
    why = " | ".join(e.problems)
check("patch mode: the same value in a file of a supported version is refused", "zz_pattern" in why, why or "patched")

# ---- the installed Studio is newer: its presets may hold new values
BUNDLED = os.path.join(H, "..", "studio", "2.9.2.62", "profiles.zip")
PROC = "0.20mm Standard @BBL X1C"


def installed(version):
    """A Studio data folder with the bundled presets, one process value changed. Only the names of a few presets are listed."""
    root = os.path.join(tmp, "data-" + version)
    with zipfile.ZipFile(BUNDLED) as z:
        idx = json.loads(z.read("BBL.json").decode())
        need = {"machine": ["Bambu Lab P1S 0.4 nozzle"], "process": [PROC], "filament": ["Bambu PLA Basic @BBL P1S 0.4 nozzle"]}
        keep = {}
        for kind, todo in need.items():
            sub, keep[kind] = {i["name"]: i["sub_path"] for i in idx[kind + "_list"]}, {}
            while todo:
                n = todo.pop()
                d = json.loads(z.read("BBL/" + sub[n]).decode())
                inc = d.get("include") or []
                todo += [x for x in [d.get("inherits")] + (inc if isinstance(inc, list) else [inc]) if x]
                keep[kind][n] = sub[n]
                if n == PROC:
                    d.update(top_surface_pattern="zz_top")
                f = os.path.join(root, "system", "BBL", *sub[n].split("/"))
                os.makedirs(os.path.dirname(f), exist_ok=True)
                with open(f, "w") as fh:
                    json.dump(d, fh)
    with open(os.path.join(root, "system", "BBL.json"), "w") as fh:
        json.dump(dict({"name": "Bambulab", "version": "02.10.00.05"}, **{k + "_list": [{"name": n, "sub_path": s} for n, s in v.items()] for k, v in keep.items()}), fh)
    with open(os.path.join(root, "BambuStudio.conf"), "w") as fh:
        json.dump({"app": {"version": version}}, fh)
    return os.path.join(root, "system")


for version, level in (("02.10.00.10", "warning"), ("02.09.02.62", "error")):
    folder = installed(version)
    check("the fake data folder names its version", studio_detect.version_of(folder), studio_detect.version_of(folder))
    profiles.use(folder)
    s = package.build(load_job(write("inst.toml", JOB)))
    f = found(s.path, "zz_top")
    check("installed Studio %s: a value of its presets is: %s" % (version, level), [x.level for x in f] == [level], [str(x) for x in f])
    f = found(saved_by(SAME, "typo.3mf", ENUM), "zz_pattern")
    check("installed Studio %s: a value that its presets do not hold stays an error in a file of a supported version" % version, [x.level for x in f] == ["error"], [str(x) for x in f])
profiles.use_bundled()

# ---- a new key in the user's job stays an error with the nearest known key
try:
    load_job(write("key.toml", JOB.replace("[[filament]]", "[settings]\nwall_loop = 3\n[[filament]]", 1)))
    why = ""
except JobError as e:
    why = " | ".join(e.problems)
check("an unknown key in a job stays an error with the nearest key", "wall_loop" in why and "wall_loops" in why, why)

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
