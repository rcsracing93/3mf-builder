#!/usr/bin/env python3
"""Files that the validator called wrong without need, or OK with a fault in them (2.1.0, bug hunt G6).
Run: python3 -I tests/stub_run.py tests/test_validator_traps.py"""
import json, math, os, re, shutil, struct, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="vtraps.")
count = [0]
PS, MS, M3 = "Metadata/project_settings.config", "Metadata/model_settings.config", "3D/3dmodel.model"
OBJ, SREL, CT = "3D/Objects/object_1.model", "3D/_rels/3dmodel.model.rels", "[Content_Types].xml"
GC, SLICE = "Metadata/custom_gcode_per_layer.xml", "Metadata/slice_info.config"
CUBE = os.path.join(H, "data", "cube20.stl")


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


HEAD = 'studio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n'
FIL = '[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "%s"\n'


def obj(mesh=CUBE, fil=1, more="", part=""):
    return '[[object]]\nname = "Part"\n%s\n[[object.part]]\nmesh = "%s"\nfilament = %d\n%s' % (more, mesh, fil, part)


def make(body):
    """The path of the built file, or None and the reasons in make.why."""
    count[0] += 1
    jp = os.path.join(tmp, "j%d.toml" % count[0])
    with open(jp, "w", encoding="utf-8") as f:
        f.write('output = "j%d.3mf"\n' % count[0] + body)
    try:
        s = package.build(load_job(jp))
        make.why = " | ".join(s.warnings)
        return s.path
    except JobError as e:
        make.why = " | ".join(e.problems)
        return None


def edit(src, more=None, cfg=None, drop=(), rename=None):
    count[0] += 1
    p = os.path.join(tmp, "e%d.3mf" % count[0])
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            if i.filename in drop:
                continue
            d = zi.read(i.filename)
            if i.filename == PS and cfg:
                c = json.loads(d)
                cfg(c)
                d = json.dumps(c, indent=4, ensure_ascii=False).encode()
            if more and i.filename in more:
                new = more[i.filename](d.decode())
                assert new != d.decode(), "the edit of %s changed nothing" % i.filename
                d = new.encode()
            zo.writestr((rename or {}).get(i.filename, i.filename), d)
    return p


def found(p, level=None, privacy=False):
    return " | ".join(str(f) for f in validate.validate(p, privacy=privacy).findings if level is None or f.level == level)


def rx(pat, rep, n=1):
    return lambda s: re.sub(pat, rep, s, count=n, flags=re.S)


def place(m, k=1):
    """Sets the transform of build item k."""
    def go(s):
        it = list(re.finditer(r'(<item [^>]*transform=")[^"]*', s))[k - 1]
        return s[:it.start()] + it.group(1) + m + s[it.end():]
    return go


def disk(r, h, n=90):
    path = os.path.join(tmp, "disk%g_%g.stl" % (r, h))
    pts = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    tr = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        tr += [((0, 0, 0), b + (0,), a + (0,)), ((0, 0, h), a + (h,), b + (h,)), (a + (0,), b + (0,), b + (h,)), (a + (0,), b + (h,), a + (h,))]
    with open(path, "wb") as f:
        f.write(b" " * 80 + struct.pack("<I", len(tr)))
        for t in tr:
            f.write(struct.pack("<12fH", 0, 0, 0, *[c for p in t for c in p], 0))
    return path


ONE = make(HEAD + FIL % "#111111" + obj())
TWO = make(HEAD + FIL % "#111111" + FIL % "#FFFFFF" + obj() + obj(fil=2))
check("the two clean files are clean", ONE and TWO and not found(ONE, "error") and not found(TWO, "error"), make.why)
ID = "1 0 0 0 1 0 0 0 1 "

# ---- 1 turned parts: the real box
c = "%.9f" % math.sqrt(0.5)
TURN = "%s %s 0 -%s %s 0 0 0 1 " % (c, c, c, c)
D = make(HEAD + FIL % "#111111" + obj(disk(100, 10)))
p = edit(D, {M3: place(TURN + "128 128 5")})
check("a disk of 200 mm turned by 45 degrees lies on the plate", "R23" not in found(p) and "R41" not in found(p, "error"), found(p))
D = make(HEAD + FIL % "#111111" + obj(disk(40, 10)))
p = edit(D, {M3: place(TURN + "128 56 5")})
check("a turned disk clear of the load line gives no R41", "R41" not in found(p), found(p))
p = edit(ONE, {M3: place(TURN + "13 128 10")})
check("... a turned cube over the edge is still found", "R23" in found(p, "error"), found(p))

# ---- 2 layer heights on a plate with a prime tower
b = make(HEAD + FIL % "#111111" + FIL % "#FFFFFF" + obj() + obj(fil=2, more="settings = { layer_height = 0.12 }"))
check("two objects with different layer heights and a prime tower: the build stops", b is None and "layer height" in make.why, make.why)
HM = r'(<metadata face_count=)'
LH = r'<metadata key="layer_height" value="%s"/>\n    \1'
p = edit(TWO, {MS: rx(HM, LH % "0.12")})
check("... and the validator says so", "R40" in found(p, "error") and "layer height" in found(p, "error"), found(p))
p = edit(TWO, {MS: rx(HM, LH % "0.12", 2)})
check("... the same layer height for both is fine", "R40" not in found(p), found(p))
b = make(HEAD + FIL % "#111111" + obj() + obj(more="settings = { layer_height = 0.12 }"))
check("... one filament, no tower: it builds", b is not None, make.why)

# ---- 3 pauses and the object's own layer height
PAUSE = '[[layer_gcode]]\nz = %s\npause = true\n'
b = make(HEAD + FIL % "#111111" + obj(more="settings = { layer_height = 0.12 }") + PAUSE % "10.04")
check("a pause on a layer top of an object with its own layer height builds", b is not None, make.why)
check("... and validates", b and "R32" not in found(b), b and found(b))
b = make(HEAD + FIL % "#111111" + obj(more="settings = { layer_height = 0.12 }") + PAUSE % "10.0")
check("... off its layer tops: a warning", b and "z=10" in make.why, make.why)
check("... from the validator too", b and "R32" in found(b, "warning") and "R32" not in found(b, "error"), b and found(b))
RANGE = "[[object.height_range]]\nmin_z = 4\nmax_z = 8\nlayer_height = 0.12\n"
b = make(HEAD + FIL % "#111111" + obj(part=RANGE) + PAUSE % "10.0")
check("... a pause on a normal layer top above a height range: no warning", b and "layer_gcode" not in make.why and "R32" not in found(b), make.why)
b = make(HEAD + FIL % "#111111" + obj(part=RANGE) + PAUSE % "6.05")
check("... between the normal layer tops: a warning, not a stop", b and "z=6.05" in make.why and "R32" in found(b, "warning"), make.why)
b = make(HEAD + FIL % "#111111" + obj() + PAUSE % "10.05")
check("... without its own layer height it is refused as before", b is None and "10.05" in make.why, make.why)

# ---- 4 package
p = edit(ONE, {SREL: rx(r'Type="[^"]+"', 'Type="http://example.invalid/not-a-model"')})
check("a sub-model relationship of a wrong type is an error", "R20" in found(p, "error"), found(p))
p = edit(ONE, {M3: rx("/3D/Objects/object_1.model", "/3D/Parts/object_1.model")}, rename={OBJ: "3D/Parts/object_1.model"}, drop=(SREL,))
check("a sub-model in another folder without a relationship is an error", "R20" in found(p, "error"), found(p))
p = edit(ONE, {CT: lambda s: s.replace("\n", "\r\n")})
check("Windows line ends in [Content_Types].xml are fine", "R18" not in found(p), found(p))
BOMB = "<?xml version='1.0'?><!DOCTYPE c [<!ENTITY a 'aaaa'>]>"
p = edit(ONE, {SLICE: lambda s: BOMB + s.split("?>", 1)[1]})
check("a DOCTYPE in slice_info.config is an error", "G6" in found(p, "error"), found(p))
p = edit(ONE, {SLICE: lambda s: s[:len(s) // 2]})
check("broken XML in slice_info.config is an error", "R25" in found(p, "error"), found(p))

# ---- 5 parts
p = edit(ONE, {MS: rx(r'(<metadata key="source_offset_z")', r'<metadata key="source_in_inches" value="1"/>\n      \1')})
check("source_in_inches on a part is Studio's own key", "R28" not in found(p), found(p))
b = make(HEAD + FIL % "#111111" + obj(part='[[object.part]]\nmesh = "%s"\ntype = "modifier_part"\nfilament = 1\n' % CUBE))
p = edit(b, {MS: rx(r'(subtype="modifier_part".*?key="extruder" value=")1"', r'\g<1>9"')})
check("a modifier with filament 9 of 1 is an error", "R27" in found(p, "error"), found(p))
p = edit(ONE, {MS: rx(HM, r'<metadata key="wall_filament" value="9"/>\n    \1')})
check("wall_filament 9 of 1 on an object is named", "R27" in found(p) and "wall_filament" in found(p), found(p))
p = edit(ONE, {OBJ: rx(r'(<triangle v1="\d+" v2="\d+" v3="\d+")', r'\1 paint_color="4C"')})
check("a surface painted with filament 7 of 1 is named", "R27" in found(p) and "paint" in found(p), found(p))
for name, m in (("3 numbers", "5 5 5"), ("nan", "nan 0 0 0 1 0 0 0 1 0 0 0"), ("all zero", "0 0 0 0 0 0 0 0 0 0 0 0")):
    p = edit(ONE, {M3: rx(r'(<component [^>]*transform=")[^"]+', r'\g<1>' + m)})
    check("a component transform with %s is an error" % name, "R23" in found(p, "error"), found(p))
p = edit(ONE, {M3: place("0 0 0 0 0 0 0 0 0 128 128 10")})
check("a build transform of zeros is an error", "R23" in found(p, "error"), found(p))
p = edit(ONE, {M3: rx('unit="millimeter"', 'unit="inch"')})
check("a model in inches is named", "inch" in found(p), found(p))
p = edit(ONE, {OBJ: lambda s: s.replace("</resources>", re.search(r"  <object .*?</object>\n", s, re.S).group(0) + "</resources>")})
check("two meshes with one id are an error", "R22" in found(p, "error"), found(p))
p = edit(ONE, {MS: rx(r'(    </model_instance>\n)', r'\1    <model_instance>\n      <metadata key="object_id" value="99"/>\n      <metadata key="instance_id" value="0"/>\n'
                      r'      <metadata key="identify_id" value="555"/>\n    </model_instance>\n')})
check("a plate that names an object that is not there is an error", "R30" in found(p, "error"), found(p))

# ---- 6 places
p = edit(ONE, {M3: place(ID + "128 128 245")})
check("a part above the height of the printer is an error", "R23" in found(p, "error"), found(p))
b = make(HEAD + FIL % "#111111" + obj() + obj())
p = edit(b, {M3: lambda s: place(ID + "128 128 10", 2)(place(ID + "128 128 10", 1)(s))})
check("two parts in the same place: a warning", "same place" in found(p), found(p))
check("... none when they stand next to each other", "same place" not in found(b), found(b))
with zipfile.ZipFile(TWO) as z:
    t = json.loads(z.read(PS))
on = ID + "%g %g 10" % (float(t["wipe_tower_x"][0]) + 10, float(t["wipe_tower_y"][0]) + 10)
p = edit(TWO, {M3: place(on, 2)})
check("a part on the prime tower is an error", "R37" in found(p, "error"), found(p))
p = edit(TWO, {M3: lambda s: re.sub(r'(<item [^>]*)printable="1"(/>\s*</build>)', r'\1printable="0"\2', place(on, 2)(s))})
check("... not when that part is not printed", "R37" not in found(p), found(p))

# ---- 7 numbers and private data
for key, val in (("layer_height", "0.2_0"), ("sparse_infill_density", "15%%")):
    p = edit(ONE, cfg=lambda c, key=key, val=val: c.__setitem__(key, val))
    check("%s = %s is not a number" % (key, val), "R16" in found(p) and key in found(p), found(p))
p = edit(ONE, {M3: rx(r'(<metadata name="Title">)[^<]*', r'\1/Users/someone/x.stl by a@example.com')})
check("the privacy scan reads the title", "/Users/someone" in found(p, privacy=True), found(p, privacy=True))
p = edit(ONE, {M3: rx(r' <metadata name="DesignerUserId">', "\t<metadata name='DesignerUserId'>12345")})
check("the privacy scan reads a tab and single quotes", "DesignerUserId" in found(p, privacy=True), found(p, privacy=True))
check("a clean file has no privacy finding", "R33" not in found(ONE, privacy=True), found(ONE, privacy=True))

shutil.rmtree(tmp, ignore_errors=True)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
