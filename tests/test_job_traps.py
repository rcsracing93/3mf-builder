#!/usr/bin/env python3
"""Jobs that built a wrong file without a word, or stopped with a message that did not help (2.1.0, bug hunt G1 to G3): plate type, filament
slots, modifiers, height, names. Run: python3 -I tests/test_job_traps.py"""
import json, os, re, sys, tempfile, zipfile
import xml.etree.ElementTree as ET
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
from bambu3mf import package, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []
PLA, PETG = "Bambu PLA Basic @BBL P1S 0.4 nozzle", "Bambu PETG Basic @BBL X1C"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def box_stl(w, d, h, z=0.0):
    p = os.path.join(tmp, "box_%g_%g_%g_%g.stl" % (w, d, h, z))
    v = [(x, y, zz) for zz in (z, z + h) for y in (0, d) for x in (0, w)]
    q = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    with open(p, "w") as f:
        f.write("solid b\n" + "".join("facet normal 0 0 0\nouter loop\n%sendloop\nendfacet\n" % "".join("vertex %g %g %g\n" % v[i] for i in t)
                                      for a, b, c, e in q for t in ((a, b, c), (a, c, e))) + "endsolid b\n")
    return p


CUBE = box_stl(20, 20, 20)


def part(mesh=CUBE, **kw):
    return '[[object.part]]\nmesh = "%s"\n' % mesh + "".join("%s = %s\n" % (k, json.dumps(v)) for k, v in kw.items())


def job(*parts, fil=(PLA,), top="", settings="", obj="", printer="Bambu Lab P1S 0.4 nozzle", process="0.20mm Standard @BBL X1C", fset=""):
    return ('studio = "2.9.2"\noutput = "x.3mf"\nprinter = "%s"\nprocess = "%s"\n%s\n[settings]\nbrim_type = "no_brim"\n%s\n' % (printer, process, top, settings)
            + "".join('[[filament]]\npreset = "%s"\ncolor = "#%02X1111"\n%s' % (f, 16 * i + 17, fset if i == len(fil) - 1 else "") for i, f in enumerate(fil))
            + '[[object]]\nname = "Box"\n%s\n' % obj + "".join(parts))


def build(text):
    """(summary or None, error text). An error that is not a JobError shows as RAW."""
    t = os.path.join(tmp, "x.toml")
    with open(t, "w", encoding="utf-8") as f:
        f.write(text)
    try:
        return package.build(load_job(t), os.path.join(tmp, "x.3mf")), ""
    except JobError as e:
        return None, "\n".join(e.problems)
    except Exception as e:                                      # noqa: BLE001
        return None, "RAW %s: %s" % (type(e).__name__, e)


def errors(edit=None):
    p = os.path.join(tmp, "x.3mf")
    if edit:
        src, p = p, os.path.join(tmp, "y.3mf")
        with zipfile.ZipFile(src) as zi, zipfile.ZipFile(p, "w") as zo:
            for i in zi.infolist():
                zo.writestr(i.filename, edit(i.filename, zi.read(i.filename)))
    return validate.validate(p).errors


def r39(edit=None):
    return [f for f in errors(edit) if f.rule == "R39"]


# ---- the plate type when the job sets none -----------------------------------------------------------------------
s, e = build(job(part(), fil=(PETG,)))
w = [x for x in s.warnings if "plate_type" in x] if s else []
check("PETG without plate_type: builds with a warning (Studio does not slice PETG on its default, the Cool Plate) that says what to set",
      len(w) == 1 and "Textured PEI Plate" in w[0], (e, s and s.warnings))
s, e = build(job(part(), fil=(PETG,), top='plate_type = "Textured PEI Plate"'))
check("... and with that plate type it builds without a validator error", s and not errors(), e)
s, e = build(job(part()))
check("PLA without plate_type builds as before", s and s.config["curr_bed_type"] == "Cool Plate", e)

# ---- R39 in the validator: the plate's own type, the 3D Effect Plate ------------------------------------------------
build(job(part(), fil=(PETG,), top='plate_type = "Textured PEI Plate"'))


def plate_type(own, project=None):
    def edit(n, d):
        if n == "Metadata/model_settings.config" and own:
            d = d.replace(b'    <metadata key="locked"', b'    <metadata key="bed_type" value="%s"/>\n    <metadata key="locked"' % own.encode())
        if n == "Metadata/project_settings.config" and project:
            d = d.replace(b'"curr_bed_type": "Textured PEI Plate"', b'"curr_bed_type": "%s"' % project.encode())
        return d
    return edit


check("validator: the project's plate type is fine, the plate's own is not: R39", len(r39(plate_type("Cool Plate"))) == 1)
check("validator: the plate's own type is fine, the project's is not: no R39", r39(plate_type("Textured PEI Plate", "Cool Plate")) == [])
s, e = build(job(part(), fil=("Bambu ABS @BBL P1S 0.4 nozzle",), top='plate_type = "Textured PEI Plate"'))
check("validator: ABS on the 3D Effect Plate: R39", s and len(r39(plate_type(None, "3D Effect Plate"))) == 1, e)

# ---- filament slots -------------------------------------------------------------------------------------------------
TWO = (PLA, PLA)
for where, kw in (("[settings]", {"settings": "%s = 5"}), ("[object.settings]", {"obj": "[object.settings]\nenable_support = true\n%s = 5"})):
    for key in ("sparse_infill_filament", "wall_filament", "support_interface_filament"):
        s, e = build(job(part(filament=1), part(box_stl(5, 5, 5), filament=2), fil=TWO, **{k: v % key for k, v in kw.items()}))
        check("%s %s = 5 with two filaments: refused by name" % (where, key), s is None and key in e and "5" in e and "RAW" not in e, e)
s, e = build(job(part(filament=1) + "[object.part.settings]\nwall_filament = 3\n", fil=TWO))
check("[object.part.settings] wall_filament = 3 with two filaments: refused", s is None and "wall_filament" in e, e)
s, e = build(job(part(filament=1), fil=TWO, settings="sparse_infill_filament = 2"))
check("a slot that only the infill uses: no 'no part uses this slot' warning", s and not any("no part uses" in w for w in s.warnings), (e, s and s.warnings))
s, e = build(job(part(filament=1), fil=TWO, obj="[[object.height_range]]\nmin_z = 5\nmax_z = 10\nlayer_height = 0.2\nfilament = 2"))
check("a slot that only a height range uses: no such warning", s and not any("no part uses" in w for w in s.warnings), (e, s and s.warnings))
s, e = build(job(part(filament=1), fil=TWO))
check("a slot that nothing uses: the warning stays", s and any("no part uses" in w for w in s.warnings), e)
for v in (1.9, "two"):
    s, e = build(job(part(filament=v), fil=TWO))
    check("filament = %r: refused, naming the key" % (v,), s is None and "filament" in e and "RAW" not in e and "whole number" in e, e)
for key in ("plate", "copies"):
    s, e = build(job(part(), obj='%s = "many"' % key))
    check('%s = "many": refused, naming the key' % key, s is None and "." + key in e and "whole number" in e, e)
s, e = build(job(part(filament="2"), fil=TWO))
check('filament = "2" builds as before', bool(s), e)


def parts_ext(path):
    root = ET.fromstring(zipfile.ZipFile(path).read("Metadata/model_settings.config"))
    return [(p.get("subtype"), next((m.get("value") for m in p.findall("metadata") if m.get("key") == "extruder"), None)) for p in root.iter("part")]


MOD = box_stl(5, 5, 5)
s, e = build(job(part(filament=1), part(MOD, type="modifier_part", filament=2), fil=TWO))
check("a modifier with filament = 2: the file says so", s and parts_ext(s.path) == [("normal_part", "1"), ("modifier_part", "2")] and not errors(), (e, s and parts_ext(s.path)))
s, e = build(job(part(filament=2), part(MOD, type="modifier_part"), fil=TWO))
check("a modifier without a filament key keeps the object's filament", s and parts_ext(s.path) == [("normal_part", "2"), ("modifier_part", None)], (e, s and parts_ext(s.path)))

check("... and the summary and the unused-slot warning say the same", s and s.objects[0].parts[1].filament == 2 and any("#1" in w and "no part uses" in w for w in s.warnings),
      (e, s and (s.objects[0].parts[1].filament, s.warnings)))
mine = os.path.join(os.environ["BAMBU_STUDIO_USER_DIR"], "1", "process")
os.makedirs(mine)
with open(os.path.join(mine, "Mine.json"), "w") as f:
    json.dump({"name": "Mine", "inherits": "0.20mm Standard @BBL X1C", "wall_filament": "2", "from": "User"}, f)
s, e = build(job(part(filament=1), fil=TWO, process="Mine"))
check("a slot that only the walls of a user process preset use: no 'no part uses this slot' warning", s and not any("no part uses" in w for w in s.warnings), (e, s and s.warnings))
s, e = build(job(part(filament=1), process="Mine"))
check("... and with one filament in the job: a warning, naming the preset", s and any("wall_filament" in x and "Mine" in x for x in s.warnings), (e, s and s.warnings))

# ---- AMS drying keys keep the preset's length, and are listed as changed ---------------------------------------------------
K = "filament_dev_ams_drying_temperature"
s, e = build(job(part(filament=1), part(MOD, filament=2), fil=TWO, fset="[filament.settings]\n%s = 50\n" % K))
d = s.config if s else {}
n = len(d.get(K, [])) // 2
check("%s = 50 on slot 2: every value of slot 2, none of slot 1" % K, s and n > 1 and len(d[K]) == 2 * n and d[K][n:] == ["50"] * n and "50" not in d[K][:n], (e, d.get(K)))
check("... listed as changed for slot 2 only", s and K in (d.get("different_settings_to_system") or [""] * 4)[2] and K not in d["different_settings_to_system"][1],
      d.get("different_settings_to_system"))
check("... and the validator has nothing against it", s and not [f for f in validate.validate(s.path).findings if K in f.msg], s and [str(f) for f in validate.validate(s.path).findings])

# ---- height ------------------------------------------------------------------------------------------------------------------
LOW, HIGH, TALL = box_stl(10, 10, 200), box_stl(10, 10, 200, 200), box_stl(10, 10, 300)
s, e = build(job(part(LOW), part(HIGH)))
check("two parts on top of each other, 400 mm together: refused", s is None and "400" in e and "250" in e, e)
s, e = build(job(part(), part(TALL, type="modifier_part")) + '[[object]]\nname = "T"\n' + part(TALL))
check("a mesh used as a modifier first, then as a part: its size is still checked", s is None and "does not fit" in e, e)

# ---- the corner that the P1 and X1 keep free (bed_exclude_area) -----------------------------------------------------------------
s, e = build(job(part(box_stl(10, 10, 5)), obj="position = [7, 7]"))
w = [x for x in s.warnings if "x 0..18, y 0..28" in x] if s else []
check("a part in the corner the printer keeps free: builds, with a warning", len(w) == 1 and "position" in w[0], (e, s and s.warnings))
check("... and the validator warns too", s and [f.level for f in validate.validate(s.path).findings if "x 0..18, y 0..28" in f.msg] == ["warning"])
s, e = build(job(part(box_stl(10, 10, 5)), obj="position = [40, 40]"))
check("a part elsewhere: no such warning", s and not any("0..28" in x for x in s.warnings), s and s.warnings)

# ---- names ------------------------------------------------------------------------------------------------------------------------
for what, text in (("title", job(part(), top='title = "a\\u0001b"')), ("object name", job(part()).replace('name = "Box"', 'name = "a\\u0002b"')),
                   ("part name", job(part(name="a\x03b"))), ("layer G-code", job(part()) + '[[layer_gcode]]\nz = 1.0\ngcode = "M117 \\u0004"\n')):
    s, e = build(text)
    check("a control character in the %s: refused, not written" % what, s is None and "control character" in e, e)

j = os.path.join(tmp, "s.json")
with open(j, "w") as f:
    json.dump({"studio": "2.9.2", "printer": "Bambu Lab P1S 0.4 nozzle", "process": "0.20mm Standard @BBL X1C", "filament": [{"preset": PLA, "color": "#111111"}],
               "object": [{"name": "x\ud800", "part": [{"mesh": CUBE}]}]}, f)
try:
    package.build(load_job(j))
    e = "written"
except Exception as x:                                          # noqa: BLE001
    e = "\n".join(getattr(x, "problems", ["RAW %r" % x]))
check("half a character (JSON \\ud800) in a name: refused by name", "control character" in e and ".name" in e, e)

# ---- the names a message suggests -----------------------------------------------------------------------------------------------------
for name, want in (("P1S", "Bambu Lab P1S 0.4 nozzle"), ("Bambu Lab X1C 0.4 nozzle", "Bambu Lab X1 Carbon 0.4 nozzle"), ("A1 mini", "Bambu Lab A1 mini 0.4 nozzle"),
                   ("P2S 0.6", "Bambu Lab P2S 0.6 nozzle"), ("H2D", "Bambu Lab H2D 0.4 nozzle")):
    s, e = build(job(part(), printer=name))
    check("printer %r: the message starts with %r" % (name, want), s is None and "Closest: %s" % want in e, e)
s, e = build(job(part(), fil=("Bambu PETG Basic @BBL P1S 0.4 nozzle",)))
check("a filament name of another printer: the first suggestion is made for this one", s is None and "Closest: %s" % PETG in e, e)
s, e = build(job(part(), fil=("Bambu PLA Basic",), printer="Bambu Lab H2D 0.4 nozzle", process="0.20mm Standard @BBL H2D"))
check("... the same on the H2D", s is None and re.search(r"Closest: Bambu PLA Basic @BBL H2D\b", e), e)

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
