#!/usr/bin/env python3
"""2.2.0, printers with two nozzles (H2D, X2D), and settings on the wrong level. Facts from Studio 2.9.2 (PrintConfig.cpp, PresetBundle.cpp, PrintObject.cpp):
the purge matrix has one block per nozzle; a setting with one value per nozzle keeps the print's value for a nozzle that an object does not name;
a filament may list nozzle kinds that the printer does not have; a filament prints only with a nozzle that reaches all its parts.
Run: python3 -I tests/stub_run.py tests/test_two_nozzles.py"""
import json, os, re, struct, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import config, package, summary, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:500]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


tmp = tempfile.mkdtemp(prefix="two.")
CUBE = os.path.join(H, "..", "examples", "data", "cube20.stl")
H2D, P1S = ("Bambu Lab H2D 0.4 nozzle", "0.20mm Standard @BBL H2D", "Bambu PLA Basic @BBL H2D"), (
    "Bambu Lab P1S 0.4 nozzle", "0.20mm Standard @BBL X1C", "Bambu PLA Basic @BBL P1S 0.4 nozzle")


def bar(w, d=20, h=10):
    p = os.path.join(tmp, "bar%g.stl" % w)
    v = [(x, y, z) for z in (0, h) for y in (0, d) for x in (0, w)]
    f = [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4), (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)]
    with open(p, "wb") as fh:
        fh.write(b"\0" * 80 + struct.pack("<I", 12) + b"".join(struct.pack("<12fH", 0, 0, 0, *[float(c) for i in t for c in v[i]], 0) for t in f))
    return p


def build(machine, objects, colors=("#FF0000", "#FFFFFF"), top="", fil=None):
    p = os.path.join(tmp, "j.toml")
    with open(p, "w") as fh:
        fh.write('printer = "%s"\nprocess = "%s"\n%s\n' % (machine[0], machine[1], top) + "".join('[[filament]]\npreset = "%s"\ncolor = "%s"\n' % (fil or machine[2], c) for c in colors) + objects)
    try:
        job = load_job(p)
        return job, package.build(job, os.path.join(tmp, "o.3mf")), ""
    except JobError as e:
        return None, None, " | ".join(e.problems)
    except config.ConfigError as e:
        return None, None, "ConfigError: %s" % e


def obj(name, filament, mesh=CUBE, more="", part=""):
    return '[[object]]\nname = "%s"\n%s[[object.part]]\nmesh = "%s"\nfilament = %d\n%s' % (name, more, mesh, filament, part)


def read(s, name):
    with zipfile.ZipFile(s.path) as z:
        return z.read(name).decode()


TWO = obj("A", 1) + obj("B", 2)
job, s, why = build(H2D, TWO)
check("H2D, two colors: builds", s, why)
m = s.config["flush_volumes_matrix"] if s else []
check("the purge matrix has a block of 2 x 2 for each of the two nozzles", len(m) == 8 and m[0] == m[3] == m[4] == m[7] == "0", m)
check("both blocks hold real volumes", len(m) == 8 and all(int(m[i]) > 50 for i in (1, 2, 5, 6)), m)
check("one purge multiplier for each nozzle", s and len(s.config["flush_multiplier"]) == len(s.config["flush_multiplier_fast"]) == 2, s and (s.config["flush_multiplier"], s.config["flush_multiplier_fast"]))
check("the summary still has the purge table", s and summary.purge_table(s.config, 2), m)
check("the validator has nothing to say about it", s and not [f for f in validate.validate(s.path).findings if f.rule == "R14"])
if s:
    old = os.path.join(tmp, "old.3mf")
    with zipfile.ZipFile(s.path) as a, zipfile.ZipFile(old, "w") as b:
        for i in a.infolist():
            d = a.read(i.filename)
            if i.filename.endswith("project_settings.config"):
                c = json.loads(d.decode())
                c["flush_volumes_matrix"], c["flush_multiplier"] = c["flush_volumes_matrix"][:4], ["1"]
                d = json.dumps(c).encode()
            b.writestr(i, d)
    r14 = [f for f in validate.validate(old).findings if f.rule == "R14"]
    check("a file of 2.1.0 with one block: the validator warns", r14 and all(f.level == "warning" for f in r14) and any("flush_volumes_matrix" in f.msg for f in r14), [str(f) for f in r14])
job, s, why = build(H2D, TWO, top='purge = { "1>2" = 333 }')
m = s.config["flush_volumes_matrix"] if s else []
check("the file names the type of both nozzles, so Studio's command line keeps that volume", s and s.config["nozzle_volume_type"] == ["Standard"] * 2, why)
check("... and does not call it a change of the user", s and "nozzle_volume_type" not in json.dumps(s.config["different_settings_to_system"]), s and s.config["different_settings_to_system"])
check("a purge volume by hand counts for both nozzles", len(m) == 8 and m[1] == m[5] == "333", why or m)
job, s, why = build(H2D, obj("A", 1), colors=("#FF0000",))
check("H2D, one color: one 0 for each nozzle", s and s.config["flush_volumes_matrix"] == ["0", "0"], why or s.config["flush_volumes_matrix"])
job, s, why = build(P1S, TWO)
check("P1S: one block, as before", s and len(s.config["flush_volumes_matrix"]) == 4 and len(s.config["flush_multiplier"]) == 1, why)

# ---- a setting with one value per nozzle, on an object, a part and a height range
SET = obj("A", 1, more="[object.settings]\nouter_wall_speed = 77\nwall_loops = 4\n[[object.height_range]]\nmin_z = 5\nmax_z = 10\nlayer_height = 0.2\n[object.height_range.settings]\nouter_wall_speed = 66\n",
          part="[object.part.settings]\ninner_wall_speed = 88\n")
job, s, why = build(H2D, SET, colors=("#FF0000",))
n = len(s.config["outer_wall_speed"]) if s else 0
ms = read(s, "Metadata/model_settings.config") if s else ""
check("H2D: the object's speed is written for every nozzle", 'key="outer_wall_speed" value="%s"' % ",".join(["77"] * n) in ms and n > 2, why or re.findall(r'key="\w+_speed" value="[^"]*"', ms))
check("H2D: the part's speed too", 'key="inner_wall_speed" value="%s"' % ",".join(["88"] * n) in ms, why)
check("H2D: the height range's speed too", s and ">%s<" % ",".join(["66"] * n) in read(s, "Metadata/layer_config_ranges.xml"), why)
check("H2D: a setting without a value per nozzle stays one value", 'key="wall_loops" value="4"' in ms)
check("H2D: the validator finds no error", s and not validate.validate(s.path).errors, s and [str(f) for f in validate.validate(s.path).errors])
job, s, why = build(P1S, SET, colors=("#FF0000",))
check("P1S: one value, as before", s and 'key="outer_wall_speed" value="77"' in read(s, "Metadata/model_settings.config"), why)

# ---- a filament that also lists nozzle kinds the printer does not have
from bambu3mf.profiles import ProfileSet  # noqa: E402
ps = ProfileSet("2.9.2.62")
for printer in ("Bambu Lab P2S 0.8 nozzle", "Bambu Lab H2S 0.8 nozzle", "Bambu Lab H2D 0.8 nozzle", "Bambu Lab X2D 0.8 nozzle", "Bambu Lab H2C 0.8 nozzle"):
    pv = ps.resolve("machine", printer)[0]["printer_extruder_variant"]
    extra = [f for f in ps.compatible("filament", printer) if any(v not in pv for v in ps.resolve("filament", f)[0].get("filament_extruder_variant") or [])]
    bad = []
    for f in extra[::8]:
        job, s, why = build((printer, ps.compatible("process", printer)[0], f), obj("A", 1), colors=("#FF0000",))
        e = [] if s is None else [str(x) for x in validate.validate(s.path).errors]
        if s is None or e:
            bad.append((f, why or e[0]))
    check("%s: the %d filaments that also list another nozzle kind build, no validator error" % (printer, len(extra)), extra and not bad, bad[:2])

# ---- wider than one nozzle reaches (H2D: 0 to 325 mm and 25 to 350 mm)
job, s, why = build(H2D, obj("Long", 1, bar(340)), colors=("#FF0000",))
w = [x for x in s.warnings if "nozzle" in x and "reach" in x] if s else []
check("H2D, a part of 340 mm: one warning that no nozzle reaches all of it", len(w) == 1, why or s.warnings)
job, s, why = build(H2D, obj("L", 1, more="position = [15, 160]\n") + obj("R", 1, more="position = [335, 160]\n"), colors=("#FF0000",))
check("H2D, two small parts of one filament at both ends: the same warning", s and len([x for x in s.warnings if "nozzle" in x and "reach" in x]) == 1, why or s.warnings)
job, s, why = build(H2D, obj("L", 1, more="position = [15, 160]\n") + obj("R", 2, more="position = [335, 160]\n"))
check("... two filaments: no warning", s and not [x for x in s.warnings if "nozzle" in x and "reach" in x], why or s.warnings)
job, s, why = build(H2D, obj("L", 1, bar(300)), colors=("#FF0000",))
check("... 300 mm: no warning", s and not [x for x in s.warnings if "nozzle" in x and "reach" in x], why or s.warnings)

# ---- what an H2D owner reads (W8)
job, s, why = build(H2D, obj("L", 1, bar(340)), colors=("#FF0000",))
check("a part wider than each nozzle reaches: the largest width is named", s and any("at most 325 mm wide" in x for x in s.warnings), why or s.warnings)
job, s, why = build(H2D, obj("L", 1, bar(325)), colors=("#FF0000",))
spot = re.search(r"position = \[[^\]]*\]", " ".join(s.warnings)) if s else None
check("a part of 325 mm: the warning names a position", spot, why or s.warnings)
job, s, why = build(H2D, obj("L", 1, bar(325), more=(spot.group(0) if spot else "") + "\n"), colors=("#FF0000",))
check("... and with that position there is no such warning", spot and s and not [x for x in s.warnings if "reach all of that" in x], why or s.warnings)

def advice(objects, **kw):
    """(the reach warning, whether the same job with the position it names builds without a new warning about reach or the edge)."""
    _j, s, why = build(H2D, objects(""), **kw)
    text = next((x for x in s.warnings if "reach all of that" in x), "") if s else why
    spot = re.search(r"position = \[[^\]]*\]", text)
    _j, s, why = build(H2D, objects((spot.group(0) if spot else "") + "\n"), **kw)
    return text, bool(spot and s and not [x for x in s.warnings if "reach all of that" in x or "over the edge" in x])


L270 = '[[object.part]]\nmesh = "%s"\nfilament = 1\n' % bar(270)
for name, more, part, want in (("one part", "", "", True), ("two parts", "", L270, False), ("two copies", "copies = 2\n", "", False)):
    _j, _s, why = build(P1S, obj("L", 1, bar(270), more=more, part=part), colors=("#FF0000",))
    check("P1S, 270 mm, %s: %s advice to turn it" % (name, "the" if want else "no"), "does not fit" in why and ("rotate = [0, 0, 45]" in why) == want, why)


bad = [w for w in (300.4, 307.77, 310.33, 318.01, 324.99) if not advice(lambda at, w=w: obj("L", 1, bar(w), more=at), colors=("#FF0000",))[1]]
check("parts of 300 to 325 mm, also with parts of a mm: the position works", not bad, bad)
text, ok = advice(lambda at: obj("Sign", 1, bar(340), more=at, part='[[object.part]]\nmesh = "%s"\nfilament = 2\n' % bar(315)))
check("a base of 340 mm with letters of 315 mm: no position, none works", "position" not in text and "at most 325 mm" in text, text)
_j, s, why = build(H2D, obj("Sign", 1, bar(340), part='[[object.part]]\nmesh = "%s"\nfilament = 2\n' % bar(315)))
check("... and no other warning names a position", s and not [x for x in s.warnings if "reach all of that" in x and "position" in x], why or s.warnings)
text, ok = advice(lambda at: obj("L", 1, bar(325), more=at), colors=("#FF0000",), top='[settings]\nbrim_type = "outer_only"\nbrim_width = 5')
check("325 mm with a brim: no position, the brim would go over the edge", "position" not in text and "less brim" in text, text)
two = os.path.join(tmp, "two.stl")
with open(bar(10, 10), "rb") as fh:
    raw = fh.read()[84:]
far = b"".join(struct.pack("<12fH", *[v + (320 if i in (3, 6, 9) else 0) for i, v in enumerate(struct.unpack("<12fH", raw[j:j + 50])[:12])], 0) for j in range(0, len(raw), 50))
with open(two, "wb") as fh:
    fh.write(b"\0" * 80 + struct.pack("<I", 12) + far)
text, ok = advice(lambda at: obj("Pair", 1, bar(10, 10), more=at, part='[[object.part]]\nmesh = "%s"\nfilament = 1\n' % two), colors=("#FF0000",))
check("one object of two small parts far apart: closer together, not smaller than 325 mm", "closer together" in text and "at most" not in text, text)
job, s, why = build(H2D, obj("A", 1), colors=("#FF0000",), fil=P1S[2])
check("a P1S filament on an H2D: the same filament for the H2D comes first", "nearest presets for this printer: %s;" % H2D[2] in why, why)
job, s, why = build(H2D, '[[object]]\nmesh = "%s"\n' % CUBE, colors=("#FF0000",))
check("no filament of that material for the printer: names that are near, not the first of the alphabet",
      any("PLA" in x for x in ProfileSet("2.9.2.62").compatible("filament", "Bambu Lab P3C 0.4 nozzle", like="SUNLU PLA+ 2.0 @BBL P1S 0.4 nozzle")[:8]))
check("mesh on the object: the message says where it belongs", "[[object]] #1.mesh: belongs in an [[object.part]] table" in why, why)
for name, extra in (("nozzle", 'nozzle = "left"\n'), ("filament_map", "[filament.settings]\nfilament_map = 1\n")):
    job, s, why = build(H2D, extra + obj("A", 1), colors=("#FF0000",))
    check("%s in a job: the message says that Studio chooses the nozzle" % name, "Studio chooses the nozzle for each filament" in why, why)

# ---- settings on the wrong level
job, s, why = build(P1S, obj("A", 1, more="[object.settings]\nenable_prime_tower = false\nspiral_mode = true\nwall_loops = 4\nseam_position = \"back\"\n",
                            part="[object.part.settings]\nseam_position = \"back\"\ntravel_speed = 200\nwall_loops = 3\n"), colors=("#FF0000",))
w = [x for x in s.warnings if "changes nothing here" in x] if s else []
check("whole-print settings on an object: a warning that names them", any("enable_prime_tower, spiral_mode" in x and "whole print" in x for x in w), why or w)
check("on a part: a whole-print setting and an object setting, each named", any("travel_speed" in x and "whole print" in x for x in w) and any("seam_position" in x and "per object" in x for x in w), w)
check("settings that count there are not named", not any("wall_loops" in x for x in w), w)

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
