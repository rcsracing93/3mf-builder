#!/usr/bin/env python3
"""One small job for each piece of the 2.2.0 code that no other test noticed when it was taken out (rafts, brims, towers, plates, pauses).
Run: python3 -I tests/stub_run.py tests/test_new_code.py"""
import json, os, re, struct, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, patch, patch_job, summary, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails, count = [], [0]
tmp = tempfile.mkdtemp(prefix="newcode.")
PS, MS, M3 = "Metadata/project_settings.config", "Metadata/model_settings.config", "3D/3dmodel.model"
P1S = ("P1S 0.4 nozzle", "X1C", "P1S 0.4 nozzle")            # printer, process, filament
P2S, A1, X1E, H2D = ("P2S 0.4 nozzle", "P2S", "P2S"), ("A1 0.4 nozzle", "A1", "A1"), ("X1E 0.4 nozzle", "X1C", "X1C"), ("H2D 0.4 nozzle", "H2D", "H2D")
RAFT, BRIM = "raft_layers = 2\nraft_expansion = %g\n", 'brim_type = "outer_only"\nbrim_width = %g\nbrim_object_gap = %g\n'
TOWER = "enable_wrapping_detection = true\n"                 # a prime tower with one filament too
NOBRIM, BYOBJ = 'brim_type = "no_brim"\n', 'print_sequence = "by object"\n'
THIN = "settings = { layer_height = 0.08 }\n"
PAUSE = "[[layer_gcode]]\nz = %s\npause = true\n"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:500]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def box(w, d, h):
    v = [(x, y, z) for z in (0, h) for y in (0, d) for x in (0, w)]
    q = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    t = [(v[i], v[j], v[k]) for a, b, c, e in q for i, j, k in ((a, b, c), (a, c, e))]
    p = os.path.join(tmp, "b%g_%g_%g.stl" % (w, d, h))
    with open(p, "wb") as f:
        f.write(b" " * 80 + struct.pack("<I", len(t)))
        for tri in t:
            f.write(struct.pack("<12fH", 0, 0, 0, *[c for pt in tri for c in pt], 0))
    return p


def part(size, f=1, more=""):
    return "[[object.part]]\nmesh = '%s'\nfilament = %d\n%s\n" % (box(*size), f, more)


def obj(name, size=(20, 20, 20), more="", f=1):
    return "[[object]]\nname = '%s'\n%s\n" % (name, more) + part(size, f)


def at(x, y):
    return "position = [%s, %s]\n" % (x, y)


def text(body, sets="", on=P1S, fils=1, slot2="", top=""):
    out = 'printer = "Bambu Lab %s"\nprocess = "0.20mm Standard @BBL %s"\n%s\n[settings]\n%s\n' % (on[0], on[1], top, sets)
    for i in range(fils):
        out += '[[filament]]\npreset = "Bambu PLA Basic @BBL %s"\ncolor = "#%06X"\n%s' % (on[2], 0x1F1F1F * (i + 1), slot2 if i else "")
    return out + body


def write(body, ext="toml"):
    count[0] += 1
    p = os.path.join(tmp, "j%d.%s" % (count[0], ext))
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    return p


class Result:
    def __init__(self, body):
        self.path, self.at, self.why, self.warn = None, [], "", ""
        try:
            self.job = load_job(write(body))
            self.s = package.build(self.job)
            self.path, self.warn = self.s.path, " | ".join(self.s.warnings)
            self.at = [(round(x, 2), round(y, 2)) for ob in self.s.objects for x, y in ob.inst]
        except JobError as e:
            self.why = " | ".join(e.problems)
        except Exception as e:  # noqa: BLE001 - a crash is a failed check, the other checks go on
            self.why = "CRASH %s %s" % (type(e).__name__, e)
        self.all = self.why + self.warn + " %s" % self.at


def build(*a, **k):
    return Result(text(*a, **k))


def edit(src, changes):
    count[0] += 1
    p = os.path.join(tmp, "e%d.3mf" % count[0])
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename in changes:
                new = changes[i.filename](d.decode()).encode()
                assert new != d, "the edit of %s changed nothing" % i.filename
                d = new
            zo.writestr(i.filename, d)
    return p


def config(**kw):
    return lambda t: json.dumps(dict(json.loads(t), **kw), indent=4)


def found(p, level=None):
    return " | ".join("%s %s" % (f.rule, f.msg) for f in validate.validate(p).findings if level is None or f.level == level) if p else "not built"


# ---- automatic places
r = build(obj("A", (170, 91, 30)) + obj("B", (239, 87, 30)), BRIM % (8, 0) + TOWER)
check("two rows with brims beside the tower: the small gap is not better, it builds", r.path, r.all)
r = build(obj("A", (162, 117, 10)) + obj("B", (151, 87, 30), f=2), RAFT % 6, P2S, 2)
check("two rafts beside the tower: the places with the wide gap are made clear of the tower again", r.path, r.all)
r = build(obj("A", (226, 200, 10)), RAFT % 20 + TOWER, P2S)
check("a raft that is wider than the bed beside the tower: the part moves, it builds", r.path, r.all)
r = build(obj("A", (199, 177, 3)), RAFT % 20 + TOWER)
check("only the raft reaches the tower's brim: no move that puts the raft over the edge", r.at == [(128, 128)], r.all)
r = build(obj("A", (159, 174, 3)), RAFT % 20 + TOWER, A1)
check("... and none onto the calibration line", r.at == [(128, 128)] and "R41" not in r.warn, r.all)
r = build(obj("A", (221, 170, 3), THIN), RAFT % 20 + TOWER, A1)
check("thin own layers: the part keeps clear of the larger tower", r.path and "R37" not in r.warn, r.all)
r = build(obj("A", (200, 174, 10)) + obj("B", (10, 10, 10), at(10, 60), 2), RAFT % 1.5, fils=2)
check("a raft in the tower's brim: the part moves off it", r.path and "R37" not in r.warn, r.all)
r = build(obj("A", (66, 207, 10), THIN) + obj("B", (69, 150, 30), THIN, 2) + obj("C", (68, 195, 3), THIN), BRIM % (12, 0), X1E, 2)
check("no place beside the tower of thin layers: the message is about that tower", "overlaps the prime tower" in r.why and "R41" not in r.why, r.all)
r = build(obj("A", (190, 97, 3)) + obj("B", (185, 114, 3)), RAFT % 3)
check("two deep rafts: they do not run into each other", r.path and "run into" not in r.warn, r.all)
r = build(obj("A", (217, 114, 3)) + obj("B", (203, 114, 3)), RAFT % 10, A1)
check("two rafts with too little depth for the wide gap: the small gap", r.at == [(128, 68.5), (121, 187.5)], r.all)
r = build(obj("A", (50, 40, 20)) + obj("B", (50, 40, 20)), BYOBJ + BRIM % (40, 0))
check("by object, the brims have no room: the room for the print head stays", r.at == [(69, 128), (187, 128)], r.all)
r = build(obj("A", (90, 200, 20)) + obj("B", (90, 200, 20)), BYOBJ + BRIM % (10, 0))
check("by object, no room for the print head: the room for the brims stays", r.at == [(73, 128), (183, 128)], r.all)
r = build(obj("A", (40, 40, 10)) + obj("B", (40, 40, 10)), BRIM % (1, 0.1))
check("small brims: never nearer than the usual 5 mm", r.at == [(105.5, 128), (150.5, 128)], r.all)
r = build(obj("A", (230, 85, 30)) + obj("B", (218, 116, 10)), RAFT % 6 + TOWER, P2S)
check("no room for the rafts when a part then reaches the area for the wrapping detection: no raft in the tower's brim", r.path and "R37" not in r.warn, r.all)
r = build(obj("A", (146, 91, 3)) + obj("B", (69, 95, 3)) + obj("C", (191, 115, 3)), BRIM % (5, 0))
check("... and with brims none in the front left corner of a P1S", r.at[:1] == [(91, 66)] and "R41" not in r.warn, r.all)
r = build(obj("A", (176, 89, 3)) + obj("B", (218, 113, 30), f=2), BRIM % (5, 0), P2S, 2)
check("the room for the brims puts no brim over the edge", r.path and "over the edge" not in r.warn, r.all)

# ---- warnings and messages of the builder
r = build(obj("A", more='settings = { brim_type = "outer_only", seam_position = "back" }'))
check("settings that an object may have: no warning", r.path and "changes nothing" not in r.warn, r.all)
r = build(obj("A", (20, 20, 10), at(128, 23.5)), RAFT % 1.5 + "raft_first_layer_expansion = 1")
check("a raft on the load line: the place that the message names is clear of the whole raft", "y 15.5 or more" in r.why and "reaches y 11.0" in r.why, r.all)
r = build(obj("A", (20, 20, 10), at(12, 128)), RAFT % 1.5)
check("only the raft goes over the edge: a warning", "1.5 mm over the edge" in r.warn, r.all)
r = build(obj("A", more=at(211.5, 215) + THIN) + obj("B", more=at(60, 60) + THIN, f=2), NOBRIM, fils=2)
check("a part in the brim of the larger tower of thin layers: a warning", "R37" in r.warn, r.all)
check("... from the validator too", "R37" in found(r.path, "warning"), found(r.path))
r = build(obj("A", (20, 20, 10), at(177, 205)) + obj("B", (10, 10, 10), at(30, 60), 2), RAFT % 1.5, fils=2)
check("only the raft is in the tower's brim: a warning that says raft", "R37" in r.warn and "with its own raft" in r.warn, r.all)
r = build(obj("A", (300, 20, 10)) + part((340, 20, 5), 1, 'type = "modifier_part"'), on=H2D)
check("H2D, a modifier wider than a nozzle reaches: no warning, it prints nothing outside the part", r.path and "no nozzle" not in r.warn, r.all)
r = build(obj("A", (325, 20, 10)), RAFT % 1.5, H2D)
check("H2D, a raft that no nozzle reaches: no place is named that puts it over the edge", "no nozzle" in r.warn and "position = " not in r.warn, r.all)
r = build(obj("A", (20, 20, 10), at(102, 100)) + obj("B", (20, 20, 10), "settings = { raft_layers = 2 }\n" + at(80, 100)), NOBRIM)
check("one raft beside a part without a brim: the text names the raft, its object and its settings",
      "the raft of [[object]] #2 (B) reaches [[object]] #1 (A)" in r.warn and "print over each other" in r.warn and "raft_expansion" in r.warn and "brim" not in r.warn, r.all)
r = build(obj("A") + obj("B", f=2), on=H2D, fils=2)
check("H2D, two filaments: the summary says that Studio chooses the nozzle", r.path and "Nozzles: Studio chooses one" in summary.format_summary(r.job, r.s), r.all)
s = build(obj("A"))
try:
    w = " | ".join(patch.run(patch_job.load_patch_job(write("patch = '%s'\n[[object]]\nname = 'A'\n[object.settings]\ntravel_speed = 400\n" % s.path))).warnings)
except JobError as e:
    w = " | ".join(e.problems)
check("patch mode, a whole-print setting on an object: a warning", "travel_speed for the whole print" in w, w)

# ---- pauses above and in a raft part
r = build(obj("A") + PAUSE % 23.1, "raft_layers = 3")
check("a pause above a raft part: one warning, not a second one that says the opposite", r.warn.count("layer_gcode") == 1 and "does not pause there" in r.warn, r.all)
r = build(obj("A") + PAUSE % 10, "raft_layers = 3")
check("a pause in a raft part: no doubt about the top layer", "nearest layer" in r.warn and "nothing at all" not in r.warn, r.all)
r = build(obj("A") + PAUSE % 21.1, "raft_layers = 3")
check("a pause at the last layers of a raft part: not called unreachable", "nearest layer" in r.warn and "does not pause there" not in r.warn, r.all)
r = build(obj("A", more="settings = { raft_layers = 5 }") + obj("B", more="settings = { raft_layers = 1 }") + PAUSE % 21.1)
check("... with two rafts the higher one counts", "nearest layer" in r.warn and "does not pause there" not in r.warn, r.all)
r = build(obj("A") + obj("B", more="plate = 2") + PAUSE % 10, BYOBJ)
check("by object, one object on each plate: the pause runs, no warning", r.path and "R32" not in found(r.path) and "layer_gcode" not in r.warn, r.all)

# ---- the plate and the slots
COLD = "[filament.settings]\ntextured_plate_temp = 0\ntextured_plate_temp_initial_layer = 0\n"
for what, body in (("a height range", obj("A", more="height_range = [{ min_z = 5, max_z = 10, layer_height = 0.2, filament = 2 }]")),
                   ("a modifier", obj("A") + part((10, 10, 10), 2, 'type = "modifier_part"'))):
    r = build(body, fils=2, slot2=COLD)
    check("a filament that prints only in %s counts for the default plate" % what, r.path and r.s.config["curr_bed_type"] == "Cool Plate" and not found(r.path, "error"), r.all)
r = Result(text(obj("A")).replace("[[object]]", "[filament.settings]\neng_plate_temp_initial_layer = 70\n[[object]]"))
check("only the first layer temperature of another plate: a warning", "eng_plate_temp_initial_layer is set" in r.warn, r.all)
r = build(obj("A", more="settings = { support_interface_filament = 7 }"), "support_interface_filament = 2", fils=2, top='recipe = "support-interface"')
check("recipe support-interface, an object with a slot that does not exist: the message", "slot 7 does not exist" in r.why, r.all)
r = build(obj("A"), "enable_support = true\nsupport_interface_filament = 5", fils=2)
check("supports with a slot that does not exist: the message", "slot 5 does not exist" in r.why, r.all)

# ---- the validator on files that were changed after the build
two = build(obj("A") + obj("B") + PAUSE % 10, BYOBJ)
f = found(edit(two.path, {M3: lambda t: re.sub(r'(.*)printable="1"', r'\1printable="0"', t, count=1, flags=re.S)}))
check("by object, the second object does not print: the pause runs, no R32", "R32" in found(two.path) and "R32" not in f, f)
two = build(obj("A") + obj("B") + PAUSE % 10)
NAME = '<metadata key="plater_name" value=""/>'
f = found(edit(two.path, {MS: lambda t: t.replace(NAME, NAME + '\n    <metadata key="print_sequence" value="by object"/>')}), "warning")
check("by object only on the plate itself: R32", "R32" not in found(two.path) and "R32" in f, f)
r = build(obj("A", (20, 20, 10), at(80, 100)) + obj("B", (20, 20, 10), 'settings = { brim_type = "outer_only", brim_width = 5, brim_object_gap = 0 }\n' + at(103, 100)), NOBRIM)
check("only one object has a brim, its own: R23 from the validator", "the brim of another part reaches one part" in found(r.path, "warning"), found(r.path))
r = build(obj("A", (20, 20, 10), at(128, 28)), RAFT % 1.5 + "skirt_loops = 2\nskirt_distance = 2\nskirt_per_object = 0")
check("a raft and one skirt round the plate on the load line: R41 from the validator", "R41" in found(r.path, "warning"), found(r.path))
r = build(obj("A", (20, 20, 10), at(128, 40)), RAFT % 1.5 + "raft_first_layer_expansion = 1")
f = found(edit(r.path, {M3: lambda t: re.sub(r'(<item [^>]*transform="[^"]*? )40( [^" ]+")', r"\g<1>23.5\2", t)}), "error")
check("a raft on the load line in a file: the place that the validator names is clear of the whole raft", "R41" in f and "y 15.5 or more" in f and "reaches y 11.0" in f, f)
both = obj("A", more=at("%s", "%s") + THIN) + obj("B", more=at(60, 60) + THIN, f=2)
good, near = build(both % (100, 100), NOBRIM, fils=2), build(both % (202.7, 235), NOBRIM + "enable_prime_tower = false", fils=2)
f = found(edit(near.path, {PS: config(enable_prime_tower="1", wipe_tower_x=good.s.config["wipe_tower_x"], wipe_tower_y=good.s.config["wipe_tower_y"])}), "error")
check("a part on the larger tower of thin layers in a file: an error", "R37" in f, f)
NEW = "02.10.00.10"
f = found(edit(s.path, {PS: config(version=NEW, extruder_type=["zz_new"]), M3: lambda t: t.replace("BambuStudio-02.09.02.62", "BambuStudio-" + NEW)}), "error")
check("a file of a newer Studio with a new kind of extruder: no error", not f, f)

print("%d failed" % len(fails))
sys.exit(1 if fails else 0)
