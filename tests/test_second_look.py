#!/usr/bin/env python3
"""False stops, false findings and missed faults that the second look found (2.1.0, review of G4 to G8 and bug hunt G9).
Run: python3 -I tests/stub_run.py tests/test_second_look.py"""
import json, math, os, re, shutil, struct, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, patch, patch_job, validate, wipetower  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="second.")
count = [0]
PS, MS, M3 = "Metadata/project_settings.config", "Metadata/model_settings.config", "3D/3dmodel.model"
OBJ, GC = "3D/Objects/object_1.model", "Metadata/custom_gcode_per_layer.xml"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def stl(name, tris):
    p = os.path.join(tmp, name + ".stl")
    with open(p, "wb") as f:
        f.write(b" " * 80 + struct.pack("<I", len(tris)))
        for t in tris:
            f.write(struct.pack("<12fH", 0, 0, 0, *[c for q in t for c in q], 0))
    return p


def box(w, d, h, x0=0, y0=0):
    v = [(x0 + x, y0 + y, z) for z in (0, h) for y in (0, d) for x in (0, w)]
    q = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return stl("b%g_%g_%g_%g_%g" % (w, d, h, x0, y0), [(v[i], v[j], v[k]) for a, b, c, e in q for i, j, k in ((a, b, c), (a, c, e))])


def disk(r, h, n=90):
    p = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    t = []
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        t += [((0, 0, 0), b + (0,), a + (0,)), ((0, 0, h), a + (h,), b + (h,)), (a + (0,), b + (0,), b + (h,)), (a + (0,), b + (h,), a + (h,))]
    return stl("d%g_%g" % (r, h), t)


def head(printer, process, sets=""):
    return 'studio = "2.9.2"\nprinter = "%s"\nprocess = "%s"\n[settings]\n%s\n' % (printer, process, sets)


def fil(*cols, preset="Bambu PLA Basic @BBL P1S 0.4 nozzle"):
    return "".join('[[filament]]\npreset = "%s"\ncolor = "%s"\n' % (preset, c) for c in cols)


def obj(mesh, f=1, more="", part="", name="Part"):
    return '[[object]]\nname = "%s"\n%s\n[[object.part]]\nmesh = "%s"\nfilament = %d\n%s' % (name, more, mesh, f, part)


def at(x, y):
    return "position = [%s, %s]" % (x, y)


P1S = ("Bambu Lab P1S 0.4 nozzle", "0.20mm Standard @BBL X1C")
CUBE = box(20, 20, 20)
A, B = "#111111", "#FFFFFF"
BYOBJ = 'print_sequence = "by object"\n'
PAUSE = "[[layer_gcode]]\nz = %s\npause = %s\n"


def run(body):
    """(path, warnings as one text) or (None, the reasons)."""
    count[0] += 1
    jp = os.path.join(tmp, "j%d.toml" % count[0])
    with open(jp, "w", encoding="utf-8") as f:
        f.write('output = "j%d.3mf"\n' % count[0] + body)
    try:
        s = package.build(load_job(jp))
        return s.path, " | ".join(s.warnings)
    except JobError as e:
        return None, " | ".join(e.problems)


def patched(inp, body):
    count[0] += 1
    jp = os.path.join(tmp, "p%d.toml" % count[0])
    with open(jp, "w", encoding="utf-8") as f:
        f.write('patch = "%s"\noutput = "p%d.3mf"\n' % (inp, count[0]) + body)
    try:
        r = patch.run(patch_job.load_patch_job(jp))
        return r.path, " | ".join(r.warnings + r.changes)
    except JobError as e:
        return None, " | ".join(e.problems)


def edit(src, more=None, cfg=None, extra=()):
    count[0] += 1
    p = os.path.join(tmp, "e%d.3mf" % count[0])
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == PS and cfg:
                c = json.loads(d)
                cfg(c)
                d = json.dumps(c, indent=4, ensure_ascii=False).encode()
            for fn in (more or {}).get(i.filename, ()):
                new = fn(d.decode())
                assert new != d.decode(), "an edit of %s changed nothing" % i.filename
                d = new.encode()
            zo.writestr(i.filename, d)
        for n, t in extra:
            zo.writestr(n, t)
    return p


def found(p, level=None):
    return " | ".join(str(f) for f in validate.validate(p).findings if level is None or f.level == level)


def settings_of(p):
    with zipfile.ZipFile(p) as z:
        return json.loads(z.read(PS))


def place(k, x, y, z=10.0, turn=0.0):
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))

    def go(t):
        it = list(re.finditer(r'(<item [^>]*transform=")[^"]*', t))[k - 1]
        return t[:it.start()] + it.group(1) + "%.9g %.9g 0 %.9g %.9g 0 0 0 1 %g %g %g" % (c, s, -s, c, x, y, z) + t[it.end():]
    return go


def hide(k):
    def go(t):
        it = list(re.finditer(r'<item [^>]*?printable="1"', t))[k - 1]
        return t[:it.start()] + it.group(0)[:-2] + '0"' + t[it.end():]
    return go


def top(z):
    return {GC: [lambda t: re.sub(r'top_z="[^"]*"', 'top_z="%s"' % z, t)]}


# ---- by object: the wide gap only where it fits
X1E = ("Bambu Lab X1E 0.6 nozzle", "0.30mm Standard @BBL X1C 0.6 nozzle")
p, w = run(head(*X1E, BYOBJ) + fil(A, preset="Bambu PLA Basic @BBL X1C") + obj(box(93, 20, 20), more="copies = 2"))
check("X1E, by object: the wide gap does not push a part on the back-right line; the old gap and a warning", p and "by object" in w, w)
p, w = run(head(*P1S, BYOBJ + 'brim_type = "outer_only"\nbrim_width = 5') + fil(A) + obj(box(92, 20, 20), more="copies = 2"))
check("by object: the wide gap does not push a brim over the edge", p and "over the edge" not in w and "by object" in w, w)
p, w = run(head(*P1S, BYOBJ) + fil(A) + obj(box(85, 85, 20), more="copies = 4"))
check("by object: the wide gap does not push a part into the free corner", p and "bed_exclude_area" not in w and "by object" in w, w)

# ---- by object: round and turned parts are measured by their outline, not by their box
p, w = run(head(*P1S, BYOBJ) + fil(A) + obj(disk(20, 20), more=at(60, 60)) + obj(disk(20, 20), more=at(140, 140)))
check("two disks with 73 mm between them: no by-object warning", p and "by object" not in w, w)
check("... nor from the validator", p and "by object" not in found(p), p and found(p))
p, w = run(head(*P1S, BYOBJ) + fil(A) + obj(disk(20, 20), more=at(60, 60)) + obj(disk(20, 20), more=at(130, 130)))
check("... with 59 mm: a warning with the real distance", p and "59.0 mm" in w and "59.0 mm" in found(p), (w, p and found(p)))
bars, w = run(head(*P1S) + fil(A) + obj(box(150, 10, 10)) + obj(box(150, 10, 10)))
for turn in (15, 45):
    s, c = math.sin(math.radians(turn)), math.cos(math.radians(turn))
    p = edit(bars, {M3: [place(1, 128 - 10 * s, 128 + 10 * c, 5, turn), place(2, 128 + 10 * s, 128 - 10 * c, 5, turn)]})
    check("two bars turned %d degrees, 10 mm between them: not in the same place" % turn, "same place" not in found(p), found(p))
p = edit(bars, {M3: [place(1, 128, 128, 5, 45), place(2, 130, 130, 5, 45)]})
check("... two turned bars in one place are still found", "same place" in found(p), found(p))
sq = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
got = [round(wipetower.apart(wipetower.hull(sq), wipetower.hull([(x + dx, y + dy) for x, y in sq])), 3) for dx, dy in ((13, 0), (13, 14), (5, 0), (10, 0))]
check("the distance of two outlines: beside, across the corner, overlapping, touching", got == [3.0, 5.0, -5.0, 0.0], got)

# ---- wrapping detection and the tower
P2S = ("Bambu Lab P2S 0.4 nozzle", "0.20mm Standard @BBL P2S")
for d in (218, 240):
    p, w = run(head(*P2S, "enable_wrapping_detection = true") + fil(A, preset="Bambu PLA Basic @BBL P2S") + obj(box(110, d, 20)))
    check("P2S with wrapping detection: a part of 110 x %d mm moves off the tower" % d, p is not None and "R37" not in found(p, "error"), w)

# ---- a raft has no brim under it
RAFT = 'raft_layers = 2\nraft_first_layer_expansion = %d\nbrim_type = "outer_only"\nbrim_width = 5'
p, w = run(head(*P1S, RAFT % 1) + fil(A) + obj(CUBE, more=at(128, 28.5)))
check("raft 1 mm and brim 5 mm: the wider one counts, not the sum", p is not None, w)
p, w = run(head(*P1S, RAFT % 7) + fil(A) + obj(CUBE, more=at(128, 28.5)))
check("... a raft of 7 mm is still refused there", p is None and "raft" in w and "brim" not in w, w)

# ---- patch mode
own, w = run(head(*P1S) + fil(A) + obj(CUBE, more="settings = { layer_height = 0.12 }"))
p, w = patched(own, PAUSE % (10.04, "true"))
check("patch: a pause on a layer top of an object with its own layer height", p is not None and "not the top" not in w, w)
p, w = patched(own, PAUSE % (10, "true"))
check("... off its layer tops: a warning", p is not None and "0.12" in w, w)
p, w = patched(own, '[[object]]\nname = "Part"\nsettings = { layer_height = 0.2 }\n' + PAUSE % (10, "true"))
check("... the layer height that the same patch sets counts", p is not None and "own layer" not in w, w)
sup, w = run(head(*P1S, "enable_support = true\nsupport_interface_filament = 2") + fil(A, B) + obj(CUBE))
p, w = patched(sup, 'plate_type = "Cool Plate"\n[[plate]]\nid = 1\nplate_type = "High Temp Plate"\n[[filament]]\nslot = 2\nsettings = { bed_temp = 57 }\n')
check("patch: bed_temp of a slot that prints only supports is for the plate it prints on", p and settings_of(p)["hot_plate_temp"][1] == "57", (w, p and settings_of(p)["hot_plate_temp"]))
two, w = run(head(*P1S) + fil(A, B) + obj(CUBE, name="A") + obj(CUBE, 2, name="B"))
p, w = patched(two, '[[object]]\nname = "A"\nsettings = { layer_height = 0.12 }\n')
check("patch: the refusal of two layer heights says what to do", p is None and "separate plates" in w, w)

# ---- values
FAN = "settings = { %s = %s }\n"
p, w = run(head(*P1S) + fil(A) + FAN % ("fan_max_speed", '"80%"') + obj(CUBE))
check('fan_max_speed = "80%": the message says without %', p is None and "without %" in w, w)
p, w = run(head(*P1S) + fil(A) + FAN % ("fan_max_speed", "80") + obj(CUBE))
check("... 80 is fine", p is not None, w)
for v, good in (("2", True), ("0", False), ("false", False)):
    p, w = run(head(*P1S) + fil(A) + obj(CUBE) + PAUSE % (10, v))
    check("pause = %s: %s" % (v, "a pause, as before" if good else "refused"), (p is not None) == good, w)
p = edit(own, {OBJ: [lambda t: re.sub(r'<vertex x="[^"]*"', '<vertex x="1_0"', t)], M3: [place(1, 128, 128, 10, 45)]})
check("a turned part with broken vertices: no 'malformed' finding on top", "R24" in found(p, "error") and "malformed" not in found(p), found(p))

# ---- the validator: objects that are not printed
def zero2(c):
    c["cool_plate_temp"][1] = "0"
    c["curr_bed_type"] = "Cool Plate"


def tpu2(c):
    c["filament_type"][1] = "TPU"


check("bed temperature 0 for a filament that prints: an error", "R39" in found(edit(two, cfg=zero2), "error"))
p = edit(two, {M3: [hide(2)]}, zero2)
check("... none when its object is not printed", "R39" not in found(p), found(p))
check("soft TPU beside another filament: R42", "R42" in found(edit(two, cfg=tpu2)))
p = edit(two, {M3: [hide(2)]}, tpu2)
check("... none when the TPU object is not printed", "R42" not in found(p), found(p))


# ---- more warnings than the list shows are no error
def newer(k):
    def go(c):
        c["version"] = "02.10.00.50"
        c.update({"brand_new_setting_%d" % i: "1" for i in range(k)})
    return go


APP = {M3: [lambda t: re.sub("BambuStudio-[0-9.]+", "BambuStudio-02.10.00.50", t)]}
one, w = run(head(*P1S) + fil(A) + obj(CUBE))
p = edit(one, APP, newer(40))
check("a file from a newer Studio with 40 new settings: warnings, no error", not found(p, "error") and "15 more" in found(p, "warning"), found(p, "error"))
p = edit(one, APP, lambda c: (newer(40)(c), c.__setitem__("wall_loops", c.pop("wall_loops") + "x")))
check("... a wrong value after them is still named", "wall_loops" in found(p, "error"), found(p, "error"))

# ---- height ranges
RANGE = "[[object.height_range]]\nmin_z = %g\nmax_z = %g\nlayer_height = %g\n%s"
SUP = "settings = { enable_support = true, support_interface_filament = 2 }"
p, w = run(head(*P1S, "enable_prime_tower = false") + fil(A, B) + obj(CUBE, part=RANGE % (5, 10, 0.2, "filament = 2\n"), name="Ranged") + obj(CUBE, more=SUP, name="Supported"))
check("a height range's filament counts for its own object only", p and "also prints the part" not in w, w)
p, w = run(head(*P1S, "enable_prime_tower = false") + fil(A, B) + obj(CUBE, more=SUP, part=RANGE % (5, 10, 0.2, "filament = 2\n")))
check("... and for that one it does", p and "also prints the part" in w, w)
WALLS = "[object.height_range.settings]\nwall_loops = 5\n"
p, w = run(head(*P1S) + fil(A, B) + obj(CUBE, part=RANGE % (5, 10, 0.2, WALLS)) + obj(CUBE, 2))
check("tower: a range with the normal layer height is no other layer series", p is not None and "R40" not in found(p), w)
p, w = run(head(*P1S) + fil(A, B) + obj(CUBE, part=RANGE % (5, 10, 0.12, "")) + obj(CUBE, 2, part=RANGE % (5, 8, 0.12, "") + RANGE % (8, 10, 0.12, "")))
check("... nor is one range cut in two", p is not None, w)
p, w = run(head(*P1S) + fil(A, B) + obj(CUBE, part=RANGE % (5, 10, 0.12, "")) + obj(CUBE, 2, part=RANGE % (5, 8, 0.12, "") + RANGE % (9, 10, 0.12, "")))
check("... a gap between the two is", p is None and "height ranges" in w, w)

# ---- the tower of a printer with two nozzles
H2D = ("Bambu Lab H2D 0.4 nozzle", "0.20mm Standard @BBL H2D")
h, w = run(head(*H2D) + fil(A, B, preset="Bambu PLA Basic @BBL H2D") + obj(CUBE) + obj(CUBE, 2))
c = settings_of(h)
wide = wipetower.estimate_size(c, 2, 20.0, extruders=2, conservative=True)[0]
p = edit(h, {M3: [place(1, float(c["wipe_tower_x"][0]) + wide - 2 + 10, float(c["wipe_tower_y"][0]) + 12)]})
check("H2D: a part on the last 2 mm of the two-nozzle tower is an error", "R37" in found(p, "error"), found(p))
check("... the builder's own file is clean", "R37" not in found(h), found(h))
c1 = settings_of(two)
check("P1S: the tower size is as before", wipetower.estimate_size(c1, 2, 20.0) == wipetower.estimate_size(c1, 2, 20.0, extruders=1))

# ---- pauses that cannot be checked
z10, w = run(head(*P1S) + fil(A) + obj(CUBE) + PAUSE % (10, "true"))
PROFILE = [("Metadata/layer_heights_profile.txt", "object_id=1|0;0.2;0.2;0.2;0.2;0.12;20;0.12\n")]
p = edit(z10, top("10.04"), extra=PROFILE)
check("a pause on an object with variable layer heights: a warning, no error", "R32" in found(p, "warning") and "R32" not in found(p, "error"), found(p))
check("... without them an error as before", "R32" in found(edit(z10, top("10.04")), "error"))
g, w = run(head(*P1S) + fil(A) + obj(CUBE, more="settings = { raft_layers = 3 }") + PAUSE % (10, "true"))
check("a pause on an object with a raft: the builder says that it is not checked", g and "raft" in w and "z=10" in w, w)
for z in ("10.1", "20.4"):
    p = edit(g, top(z))
    check("... the validator warns at %s and gives no error" % z, "R32" in found(p, "warning") and "R32" not in found(p, "error"), found(p))

# ---- patch mode and job values (G9)
def slot(n, more="", st=""):
    return "[[filament]]\nslot = %d\n%s\n" % (n, more) + ("[filament.settings]\n%s\n" % st if st else "")


def layers(p):
    with zipfile.ZipFile(p) as z:
        return re.findall(r'top_z="([^"]*)"', z.read(GC).decode())


TALL = box(20, 20, 24)
TT = "[temperature_tower]\nstart = 225\nstep = -5\nstep_height = 4\nfirst_z = 4.2\nsteps = 4\n"
for z in ("18", "16.2"):
    t, w = run(head(*P1S) + fil(A) + obj(TALL) + PAUSE % (z, "true"))
    p, w = patched(t, TT)
    if z == "18":
        check("patch: several layer changes beside an old one stay in order", p and layers(p) == ["4.2", "8.2", "12.2", "16.2", "18"], p and layers(p) or w)
    else:
        check("... one at the height of the old one is refused", p is None and "16.2" in w, p and layers(p) or w)

GYROID = "0.16mm High Quality @BBL X1C"
p, w = run(head(P1S[0], GYROID) + fil(A) + obj(CUBE))
check("a preset with gyroid infill keeps it", p and settings_of(p)["sparse_infill_pattern"] == "gyroid", p and settings_of(p)["sparse_infill_pattern"] or w)
check("... a preset with grid still gets rectilinear", settings_of(one)["sparse_infill_pattern"] == "zig-zag")

p, w = run(head(*P1S) + fil(A) + obj(CUBE) + PAUSE % (10, "true") + "[[layer_gcode]]\nz = 10\ntemperature = 205\n")
check("a pause and a temperature change at one height: a warning", p and "z=10" in w and "one" in w, w)
p, w = run(head(*P1S) + fil(A) + obj(CUBE) + PAUSE % (10, "true") * 2)
check("... none for the same pause twice", p and "z=10" not in w, w)

PART = '[object.part.settings]\n%s\n'
p, w = run(head(*P1S) + fil(A) + obj(CUBE, part=PART % "layer_height = 0.12\nenable_support = true"))
check("object settings on a part: a warning names them", p and "layer_height" in w and "enable_support" in w and "[object.settings]" in w, w)
p, w = run(head(*P1S) + fil(A) + obj(CUBE, part=PART % "wall_loops = 5\nsparse_infill_density = 40"))
check("... none for the settings that a part can have", p and "[object.settings]" not in w, w)
p, w = patched(two, '[[object]]\nname = "A"\n[[object.part]]\nname = "Part 1"\n' + PART % "brim_type = \"outer_only\"")
check("... patch mode warns too", p and "brim_type" in w and "[object.settings]" in w, w)

TPU = '[[filament]]\npreset = "Generic TPU"\ncolor = "#00FF00"\n'
for typ in ("support_blocker", "negative_part"):
    more = '[[object.part]]\nmesh = "%s"\ntype = "%s"\n' % (box(10, 10, 10), typ)
    p, w = run('recipe = "support-tpu"\n' + head(*P1S) + fil(A) + TPU + obj(CUBE, 2, part=more))
    check("support-tpu, body in slot 2 and a %s without a filament: it builds" % typ, p is not None, w)

four, w = run(head(*P1S) + fil(A, B) + obj(CUBE) + obj(CUBE, 2))


def scratch(c):
    c["filament_settings_id"][1], c["filament_type"][1] = "My Scratch PETG", "PETG"
    c["different_settings_to_system"] = [c["different_settings_to_system"][0], "", "filament_type;nozzle_temperature", ""]
    c["nozzle_temperature"][-1] = "251"


p, w = patched(edit(four, cfg=scratch), "reset_to_preset = true\n" + slot(2, st="filament_max_volumetric_speed = 7"))
got = p and settings_of(p)["different_settings_to_system"][2]
check("patch: a slot that is not reset keeps its list of changed settings", got and set(got.split(";")) == {"filament_type", "nozzle_temperature", "filament_max_volumetric_speed"}, got or w)

t, w = run(head(*P1S, "wall_loops = 5\ntop_shell_layers = 7") + fil(A) + "[filament.settings]\nnozzle_temperature = 211\n" + obj(CUBE))
count[0] += 1
jp = os.path.join(tmp, "keep.toml")
with open(jp, "w", encoding="utf-8") as f:
    f.write('patch = "%s"\noutput = "keep.3mf"\nprocess = "0.16mm Optimal @BBL X1C"\nkeep_changes = true\n[settings]\nwall_loops = 2\n' % t
            + slot(1, 'preset = "Bambu PLA Matte @BBL P1S 0.4 nozzle"\nkeep_changes = true', "nozzle_temperature = 225"))
r = patch.run(patch_job.load_patch_job(jp))
kept = {k for _l, ks in r.kept for k, _v in ks}
check("patch: the summary does not call a setting kept that the job sets", "top_shell_layers" in kept and not kept & {"wall_loops", "nozzle_temperature"}, kept)

with open(os.path.join(tmp, "calibration.toml"), "w", encoding="utf-8") as f:
    f.write('[[spool]]\nname = "S"\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\nflow = 0.97\nnozzle_temp = 213\nnozzle_temp_first_layer = 218\n')
count[0] += 1
jp = os.path.join(tmp, "spool.toml")
with open(jp, "w", encoding="utf-8") as f:
    f.write(head(*P1S) + '[[filament]]\nspool = "S"\ncolor = "#111111"\n[temperature_tower]\nshape = "calibration"\n')
from bambu3mf import summary  # noqa: E402
j = load_job(jp)
t = summary.format_summary(j, package.build(j, jp[:-5] + ".3mf"))
line = " ".join(x for x in t.splitlines() if "spool S" in x)
check("calibration tower with a spool: the summary names no temperature that is not in the file", "0.97" in line and "213" not in line and "218" not in line, line)

p, w = run(head(*P1S) + fil(A) + obj(CUBE, more='settings = { process_notes = "a\\u0001b" }'))
check("a control character in a text setting is refused by name", p is None and "process_notes" in w and "control character" in w, w)
p, w = run(head(*P1S) + fil(A) + obj(CUBE, more='settings = { process_notes = "a\\nb" }'))
check("... a line break is fine", p and "R25" not in found(p), w)

# ---- the fixes themselves (review round 2)
pt = wipetower.hull([(5.0, 5.0), (5.01, 5.01)])
check("the outline of a very thin part is its point", pt == [(5.0, 5.0)], pt)
got = [round(wipetower.apart(pt, wipetower.hull([(x + 10, y) for x, y in sq])), 3), round(wipetower.apart(pt, [(9.0, 8.0)]), 3),
       round(wipetower.apart([(0.0, 0.0), (1.0, 0.0)], [(5.0, 0.0), (6.0, 0.0)]), 3)]
check("... and its distance is measured", got == [5.0, 5.0, 4.0], got)
p, w = run(head(*P1S, BYOBJ) + fil(A) + obj(CUBE, more=at(128, 128)) + obj(box(0.02, 0.02, 5), more=at(100, 128)))
check("by object, a very thin part: it builds, with the distance", p and "18.0 mm" in w, w)
p, w = run(head(*P1S, BYOBJ) + fil(A) + obj(box(14, 101, 3), more="copies = 3") + obj(box(74, 72, 20)))
check("by object: the wide gap does not put an automatic brim on the front line", p and "auto_brim" not in w and "by object" in w, w)

RAFT3 = obj(CUBE, more="settings = { raft_layers = 3 }")
p, w = run(head(*P1S) + fil(A) + RAFT3 + PAUSE % (200, "true"))
check("a raft: a pause far above the part builds, with a warning that Studio does not pause", p is not None and "does not pause there" in w, w)
p = edit(g, top("200"))
check("... a warning from the validator, no error", "R32" not in found(p, "error") and "does not pause there" in found(p, "warning"), found(p))
p, w = run(head(*P1S) + fil(A) + RAFT3 + PAUSE % (20.5, "true"))
check("... just above it, in the height that the raft adds, is not", p is not None, w)

HOT = '[[plate]]\nid = 1\nplate_type = "High Temp Plate"\n'
NEWSLOT = slot(3, 'preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#00FF00"', "bed_temp = 57")
p, w = patched(two, "[settings]\nsparse_infill_filament = 3\n" + HOT + NEWSLOT)
check("patch: bed_temp of a new slot that prints the infill is for the plate it prints on", p and settings_of(p)["hot_plate_temp"][2] == "57", p and settings_of(p)["hot_plate_temp"] or w)
one2, w = run(head(*P1S) + fil(A, B) + obj(CUBE) + PAUSE % (10, "true"))
p = edit(one2, {GC: [lambda t: re.sub(r'type="1" extruder="1"', 'type="2" extruder="2"', t)]})
p, w = patched(p, HOT + slot(2, st="bed_temp = 57"))
check("... and of a slot that prints after a tool change", p and settings_of(p)["hot_plate_temp"][1] == "57", p and settings_of(p)["hot_plate_temp"] or w)

ids, w = run(head(*P1S) + fil(A, B) + obj(CUBE, name="One") + obj(CUBE, name="Two", more="plate = 2"))
ids = edit(ids, {OBJ: [lambda t: re.sub(r"(<triangle [^>]*?)/>", r'\1 paint_color="8"/>', t)],
                 OBJ.replace("_1.", "_2."): [lambda t: t.replace('<object id="3"', '<object id="1"')],
                 M3: [lambda t: t.replace('objectid="3"', 'objectid="1"', 1)], MS: [lambda t: t.replace('<part id="3"', '<part id="1"')]})
check("a file whose two model files use the same mesh id: valid", not found(ids, "error"), found(ids, "error"))
p, w = patched(ids, HOT + slot(2, st="bed_temp = 57"))
check("... patch: bed_temp of a slot that is only painted is for the plate of the painted part", p and settings_of(p)["hot_plate_temp"][1] == "57", p and settings_of(p)["hot_plate_temp"] or w)

# ---- printers, colors, layout (second look)
from bambu3mf import ranges as rangesmod  # noqa: E402
NOBRIM = 'brim_type = "no_brim"\n'
for key in ("wall_filament", "sparse_infill_filament", "solid_infill_filament"):
    band = "[[object.height_range]]\nmin_z = 5\nmax_z = 10\nlayer_height = 0.2\n[object.height_range.settings]\n%s = 2\n" % key
    p, w = run(head(*P1S, NOBRIM) + fil(A, B) + obj(CUBE, more=at(177, 233), part=band))
    check("a height range with %s = 2: the plate has a tower, and a part on it is refused" % key, p is None and "R37" in w, w)
    check("... the validator counts it too", rangesmod.extruders([(5, 10, {key: "2"})]) == {2})
p, w = run(head(*P1S, NOBRIM) + fil(A, B) + obj(box(200, 200, 20), part=band))
q, _w = run(head(*P1S, NOBRIM) + fil(A, B) + obj(box(200, 200, 20), part=band.split("[object.height_range.settings]")[0] + "filament = 2\n"))
spot = []
for x in (p, q):
    with zipfile.ZipFile(x) as z:
        spot.append(re.search(r'<item [^>]*transform="([^"]*)"', z.read(M3).decode()).group(1))
check("... an automatic part goes where it goes with filament = 2 on the range, off the tower", spot[0] == spot[1], spot)

for deg in range(1, 13):
    p, w = run(head(*P1S, NOBRIM) + fil(A) + obj(box(30, 230, 10, -15, -115), more="rotate = [0, 0, %d]" % deg))
    if p is None or found(p, "error"):
        break
check("turned parts just behind the load line: the validator accepts the builder's own file", p and not found(p, "error"), (deg, w, p and found(p, "error")))


def texts(body):
    count[0] += 1
    jp = os.path.join(tmp, "t%d.toml" % count[0])
    with open(jp, "w", encoding="utf-8") as f:
        f.write(body)
    j = load_job(jp)
    s = package.build(j, jp[:-5] + ".3mf")
    return summary.format_summary(j, s), summary.format_summary_md(j, s)


TWOCOL = fil(A, B) + obj(CUBE) + obj(CUBE, 2)
t, _m = texts(head(*P1S) + TWOCOL)
check("summary: two colors on plate 1 have a tower", "Prime tower: x" in t and "(plate 1)" in t, t)
for name, sets, objs in (("enable_prime_tower = false", "enable_prime_tower = false\n", TWOCOL), ("by object", BYOBJ, TWOCOL),
                         ("one color on each plate", "", fil(A, B) + obj(CUBE) + obj(CUBE, 2, more="plate = 2"))):
    t, _m = texts(head(*P1S, sets) + objs)
    check("... %s: no tower is named" % name, "Prime tower: x" not in t, t)
t, _m = texts(head(*P1S) + fil(A, B) + obj(CUBE) + obj(CUBE, more="plate = 2") + obj(CUBE, 2, more="plate = 2"))
check("... only plate 2 has one: it is named", "(plate 2)" in t and "(plate 1)" not in t, t)

FINE = "[[object.height_range]]\nmin_z = 10.04\nmax_z = 12.08\nlayer_height = 0.12\n"
t, m = texts(head(P1S[0], "0.12mm Fine @BBL X1C") + fil(A) + obj(box(20.25, 20, 20), part=FINE) + PAUSE % (0.32, "true"))
check("summary: heights and sizes are not rounded to 0.1 mm", all("0.32" in x and "10.04-12.08" in x and "20.25 x 20 x 20" in x for x in (t, m)), t)

SMALL = '[[object.part]]\nmesh = "%s"\nfilament = 2\n' % box(5, 5, 3)
p, w = run(head(*P1S, NOBRIM) + fil(A, B) + obj(box(144, 214, 20), part=SMALL))
check("an automatic part that must move in x and in y to clear the tower: it builds", p and "R37" not in w and not found(p, "error"), w)

p, w = run(head(*P1S, NOBRIM) + fil(A, B) + obj(box(230, 230, 20), part=SMALL))
check("a part with no place beside the tower: the message names what works", p is None and "enable_prime_tower = false" in w and "another plate" not in w, w)
p, w = run(head(*P1S, NOBRIM + "enable_prime_tower = false\n") + fil(A, B) + obj(box(230, 230, 20), part=SMALL))
check("... and it does", p is not None, w)
p, w = run(head(*P1S, NOBRIM) + fil(A) + obj(box(200, 246, 20)))
check("a part with no place behind the load line: the message says to turn it", p is None and "rotate = [0, 0, 90]" in w and "fewer objects" not in w, w)
p, w = run(head(*P1S, NOBRIM) + fil(A) + obj(box(200, 246, 20), more="rotate = [0, 0, 90]"))
check("... and that works", p is not None, w)
p, w = run(head(*P1S, NOBRIM) + fil(A) + obj(box(246, 246, 20)))
check("... not when turning does not help", p is None and "rotate = " not in w and "smaller" in w, w)
p, w = run(head(*P1S) + fil(A) + obj(CUBE, more=at(250, 128)))
check("a position too near the edge: the message gives the range that fits", p is None and "10 to 246" in w and "position" in w, w)
p, w = run(head(*P1S) + fil(A) + obj(CUBE, more="copies = 200"))
check("... too many copies: as before", p is None and "smaller model" in w, w)

# ---- the fixes of the second look themselves (last review)
MOD = '[[object.part]]\nmesh = "%s"\ntype = "modifier_part"\n' % box(10, 10, 10)
for st in ('sparse_infill_pattern = "gyroid"', 'top_surface_pattern = "concentric"', 'ironing_type = "top"'):
    p, w = run(head(*P1S) + fil(A) + obj(CUBE, part=MOD + PART % st))
    check("a modifier with %s: no warning, Studio reads it" % st, p and "[object.settings]" not in w, w)

p, w = run(head(*P1S, 'process_notes = "a\\u0001b"') + fil(A) + "[filament.settings]\nfilament_notes = \"a\\fb\"\n" + obj(CUBE))
check("a control character in the project settings: they can store it, so it builds as before", p and settings_of(p)["process_notes"] == "a\x01b" and not found(p, "error"), w)
p, w = patched(two, slot(1, st='filament_start_gcode = "; a\\u001bb"'))
check("... in patch mode too", p and settings_of(p)["filament_start_gcode"][0] == "; a\x1bb", w)
p, w = patched(two, '[[object]]\nname = "A"\n[object.settings]\nprocess_notes = "a\\u0001b"\n')
check("... patch mode refuses it on an object", p is None and "control character" in w, w)

for size in ((20, 222), (40, 228)):
    p, w = run(head(*P1S, BYOBJ) + fil(A) + obj(box(*size, 20), more="copies = 2"))
    check("by object, two copies of %d x %d mm in one row: the wide gap stays" % size, p and "by object" not in w, w)

p, w = run(head(*P1S, NOBRIM) + fil(A, B) + obj(box(230, 210, 20), part=SMALL))
check("a part with no place between the load line and the tower: the message says so", p is None and "enable_prime_tower = false" in w and "Move it" not in w, w)
p, w = run(head(*P1S, NOBRIM) + fil(A, B) + obj(box(228, 228, 20)) + obj(CUBE, 2))
check("... with one color, another plate is named too", p is None and "another plate" in w and "Move it" not in w, w)
p, w = run(head(*P1S, NOBRIM) + fil(A, B) + obj(box(228, 228, 20)) + obj(CUBE, 2, more="plate = 2"))
check("... and that works", p is not None, w)

WIDE = box(20.25, 20.25, 20)
p, w = run(head(*P1S, NOBRIM) + fil(A) + obj(WIDE, more=at(255, 128)))
m = re.search(r"x ([\d.]+) to ([\d.]+) and y ([\d.]+) to ([\d.]+)", w)
bad = [xy for xy in ((m.group(1), m.group(3)), (m.group(2), m.group(4))) for q, w in [run(head(*P1S, NOBRIM) + fil(A) + obj(WIDE, more=at(*xy)))] if q is None] if m else w
check("the limits that the position message names do fit", m and not bad, bad)

p, w = run(head(*P1S, NOBRIM) + fil(A) + obj(box(200, 246, 24)) + TT)
check("a temperature tower with a mesh too large behind the line: no advice to use rotate, which it refuses", p is None and "R41" in w and "rotate" not in w, w)
p, w = run(head(*P1S, 'brim_type = "outer_only"\nbrim_width = 5') + fil(A) + obj(box(238, 238, 20)))
check("a part with a brim that is too large: less brim is named", p is None and "less brim, skirt or raft" in w, w)

got = wipetower.apart(wipetower.hull([(5, 2), (5, 8)]), wipetower.hull([(0, 0), (10, 0), (10, 10), (0, 10)]))
check("the distance of a thin wall inside a part is below 0", got < 0, got)
p, w = run(head(*P1S) + fil(A) + obj(CUBE) + PAUSE % (10, "true") + PAUSE % (10, '""'))
check("two plain pauses at one height: no warning", p and "z=10" not in w, w)

# ---- a model far from the origin (second look, meshes)
for far in ((0, 0), (500000, 4000000), (4000000, 500000)):
    fp = os.path.join(tmp, "far%d.obj" % far[0])
    with open(fp, "w", encoding="utf-8") as f:
        for i in range(10):
            f.write("".join("v %.3f %.3f %.3f\n" % (far[0] + i + x * 0.2, far[1] + y * 10, z * 10) for z in (0, 1) for y in (0, 1) for x in (0, 1)))
        for i in range(10):
            f.write("".join("f %d %d %d %d\n" % tuple(c + 8 * i for c in q) for q in ((1, 3, 4, 2), (5, 6, 8, 7), (1, 2, 6, 5), (3, 7, 8, 4), (1, 5, 7, 3), (2, 4, 8, 6))))
    p, w = run(head(*P1S) + fil(A) + obj(fp))
    with zipfile.ZipFile(p) as z:
        xs = [float(x) for x in re.findall(r'<vertex x="([^"]*)"', z.read(OBJ).decode())]
    wide = sorted({round(max(xs[k:k + 8]) - min(xs[k:k + 8]), 4) for k in range(0, 80, 8)})
    check("ribs of 0.2 mm at x %d, y %d keep their width" % far, wide == [0.2], wide)

# ---- one skirt round the plate, a place beside the line, the patch example of the docs (third look)
SKIRT = NOBRIM + "skirt_loops = 2\nskirt_distance = 3\nskirt_per_object = 0\n"
p, w = run(head(*X1E, SKIRT + BYOBJ) + fil(A, preset="Bambu PLA Basic @BBL X1C") + obj(box(88.5, 40, 20), more="copies = 3"))
check("X1E, by object, one skirt round the plate: the wide gap does not push the skirt on the back-right line", p is not None, w)
p, w = run(head(*P1S, SKIRT) + fil(A) + obj(box(240, 246, 20)))
check("one skirt round the plate, a part too large in both directions: no advice to turn it", p is None and "rotate = " not in w and "less brim, skirt or raft" in w, w)
p, w = run(head(*P1S, SKIRT) + fil(A) + obj(box(200, 240, 20)))
check("... a part that fits turned only: the advice is to turn it", p is None and "rotate = [0, 0, 90]" in w and "Move" not in w, w)
p, w = run(head(*P1S, SKIRT) + fil(A) + obj(box(200, 240, 20), more="rotate = [0, 0, 90]"))
check("... and that works", p is not None, w)
A1 = ("Bambu Lab A1 0.4 nozzle", "0.20mm Standard @BBL A1")
for prn, mesh, pre in ((A1, box(100, 254, 20), "Bambu PLA Basic @BBL A1"), (P1S, box(15, 250, 20), "Bambu PLA Basic @BBL P1S 0.4 nozzle")):
    p, w = run(head(*prn, NOBRIM) + fil(A, preset=pre) + obj(mesh))
    m = re.search(r"position = \[([\d.]+), ([\d.]+)\]", w)
    q, w2 = run(head(*prn, NOBRIM) + fil(A, preset=pre) + obj(mesh, more=at(*m.groups()))) if m else (None, "")
    check("%s, a part that fits beside the line only: the message names a position, and that builds" % prn[0], p is None and q is not None, (w, w2))

with open(os.path.join(H, "..", "references", "job-format.md"), encoding="utf-8") as f:
    doc = f.read()
doc = doc[doc.index("## Patch mode"):]
doc = doc[doc.index("```toml\n") + 8:]
doc = doc[:doc.index("```")]
p, w = run(head(*P1S) + fil(A, B, "#FF0000", "#00FF00") + obj(CUBE, name="Two") + obj(CUBE, 2, name="Three", more="plate = 2") + obj(CUBE, 3, name="Body", more="plate = 3").replace(
    "[[object.part]]\n", '[[object.part]]\nname = "Logo"\n') + obj(CUBE, 4, name="Four"))
doc = doc.replace('"in.3mf"', '"%s"' % p)
jp = os.path.join(tmp, "doc.toml")
with open(jp, "w", encoding="utf-8") as f:
    f.write(doc)
try:
    r, w = patch.run(patch_job.load_patch_job(jp)), ""
except JobError as e:
    r, w = None, " | ".join(e.problems)
check("the patch example in job-format.md runs as it is printed", r is not None, w)

p, w = run(head(*P1S, NOBRIM) + fil(A) + obj(box(15, 250, 20), more="copies = 2"))
check("a place beside the line is for one part alone: the message says so", p is None and "alone on its plate" in w and "copies = 1" in w, w)
p, w = run(head(*P1S, NOBRIM) + fil(A) + obj(box(17, 250, 20)))
check("... not named when it is in the corner that the printer keeps free", p is None and "position = " not in w and "too large" in w, w)

# ---- jobs that 2.0.0 built (comparison with the base)
PETG = "Bambu PETG HF @BBL P1S 0.4 nozzle"
TEX = ("Textured PEI Plate", "High Temp Plate")
two, w = run(head(*P1S, "enable_prime_tower = false\n") + fil(A, B) + obj(CUBE, name="A", more="[object.settings]\nlayer_height = 0.12") + obj(CUBE, 2, name="B"))
two = edit(two, cfg=lambda c: c.update(enable_prime_tower="1"))
check("the input: two layer heights on a tower plate, which the validator refuses", "R40" in found(two, "error"), found(two))
for name, body in (("turns the tower off", "[settings]\nenable_prime_tower = false\n"), ("prints by object", "[settings]\n" + BYOBJ),
                   ("gives both one height", '[[object]]\nname = "A"\n[object.settings]\nlayer_height = 0.2\n'), ("makes it one color", '[[object]]\nname = "B"\nfilament = 1\n')):
    p, w = patched(two, body)
    check("a patch that repairs the file is not refused: it %s" % name, p and not found(p, "error") and "before the patch" not in w, w)
p, w = patched(two, '[[filament]]\nslot = 1\ncolor = "#00AA00"\n')
check("a patch that leaves an old fault of the file: done, and a warning names the fault", p and "before the patch" in w and "R40" in w, w)
one, w = run(head(*P1S) + fil(A, B) + obj(CUBE, name="A", more="[object.settings]\nlayer_height = 0.2") + obj(CUBE, 2, name="B"))
p, w = patched(one, '[[object]]\nname = "A"\n[object.settings]\nlayer_height = 0.12\n')
check("a patch that makes the fault is refused", p is None and "R40" in w, w)

twin, w = run(head(*P1S, "enable_prime_tower = false\n") + fil(A, B) + "".join(
    obj(CUBE, f, name=n, more="plate = %d\n" % k + at(*xy)) for n, k, f, xy in (("P", 1, 1, (177, 233)), ("Q", 1, 2, (60, 60)), ("C", 2, 1, (177, 233)), ("D", 2, 1, (60, 60)))))
twin = edit(twin, cfg=lambda c: c.update(enable_prime_tower="1"))
check("the input: a part on the tower of plate 1, no tower on plate 2", "R37 [plate 1]" in found(twin, "error") and "plate 2" not in found(twin, "error"), found(twin, "error"))
p, w = patched(twin, '[[object]]\nname = "D"\nfilament = 2\n')
check("an old fault on plate 1 does not cover the same new one on plate 2: refused", p is None and "R37" in w, w)

slot9 = edit(one, more={MS: [lambda t: re.sub(r'(key="name" value="B"/>\s*<metadata key="extruder" value=")2', r"\g<1>9", t)]})
check("the input: object B in slot 9 of 2", "R27" in found(slot9, "error"), found(slot9))
p, w = patched(slot9, "[settings]\nwall_loops = 3\n")
check("a patch that leaves slot 9 of 2: refused, naming the slot", p is None and "'9' is not a filament slot 1..2" in w and "index" not in w, w)
bad = edit(one, extra=[("Metadata/layer_config_ranges.xml", '<?xml version="1.0" encoding="utf-8"?>\n<objects>\n <object id="1">\n  <range min_z="abc" max_z="5">\n   <option opt_key="layer_height">0.2</option>\n  </range>\n </object>\n</objects>\n')])
p, w = patched(bad, "[settings]\nwall_loops = 3\n")
check("a file with a damaged height range is refused before the patch", p is None and "does not validate" in w, w)

p, w = run(head(*P1S, "wall_filament = 2\n") + fil(A) + obj(CUBE))
check("one filament, wall_filament = 2: builds with a warning", p and "slot 2 does not exist" in w, w)
p, w = run(head(*P1S) + fil(A, B) + obj(CUBE, more="[object.settings]\nsupport_interface_filament = 3") + obj(CUBE, 2, name="B"))
check("a support slot that does not exist, supports off: builds with a warning", p and "slot 3 does not exist" in w, w)
p, w = run(head(*P1S, "enable_support = true\n") + fil(A, B) + obj(CUBE, more="[object.settings]\nsupport_interface_filament = 3") + obj(CUBE, 2, name="B"))
check("... supports on: refused", p is None and "slot 3 does not exist" in w, w)

inp, w = run(head(*P1S) + fil(A) + obj(CUBE, name="A") + obj(CUBE, name="B", more="plate = 2"))
p, w = patched(inp, 'plate_type = "%s"\n[[plate]]\nid = 2\nplate_type = "%s"\n[[filament]]\nslot = 1\n[filament.settings]\nbed_temp = 60\n' % TEX)
check("bed_temp with plate_type in the patch, slot on two plate types: the key of plate_type, and a warning", p and settings_of(p)["textured_plate_temp"] == ["60"]
      and settings_of(p)["hot_plate_temp"] != ["60"] and "hot_plate_temp" in w, w)

TT2 = "[temperature_tower]\nstart = 200\nstep = 5\nfirst_z = %s\nstep_height = %s\nsteps = %s\n"
p, w = run(head(*P1S) + fil(A) + obj(box(20, 20, 40)) + TT2 % (32.2, -8, 4))
check("a temperature tower written from the top down builds", p is not None, w)
p, w = run(head(*P1S) + fil(A) + obj(box(20, 20, 40)) + TT2 % (8.2, 0, 1))
check("... one step with step_height = 0 too", p is not None, w)

shutil.rmtree(tmp, ignore_errors=True)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
