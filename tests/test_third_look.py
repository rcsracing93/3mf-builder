#!/usr/bin/env python3
"""Rules that were written from memory and are now checked against the source of Studio 2.9.2 (rafts, layer G-code), and messages for small
mistakes (2.2.0). Run: python3 -I tests/stub_run.py tests/test_third_look.py"""
import os, re, struct, subprocess, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "scripts"))
import harness  # noqa: E402,F401 - the bundled presets
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, patch, patch_job, summary, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails, count = [], [0]
tmp = tempfile.mkdtemp(prefix="third.")
GC, M3 = "Metadata/custom_gcode_per_layer.xml", "3D/3dmodel.model"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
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


CUBE = box(20, 20, 20)
PLA = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
PAUSE = "[[layer_gcode]]\nz = %s\npause = true\n"


def head(sets="", fil=1):
    return 'studio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n[settings]\n%s\n' % sets + "".join(
        '[[filament]]\npreset = "%s"\ncolor = "%s"\n' % (PLA, c) for c in ("#111111", "#FFFFFF")[:fil])


def obj(more="", name="Part", f=1, mesh=CUBE, part="Part 1"):
    return "[[object]]\nname = '%s'\n%s\n[[object.part]]\nname = '%s'\nmesh = '%s'\nfilament = %d\n" % (name, more, part, mesh, f)


def write(body, ext="toml"):
    count[0] += 1
    p = os.path.join(tmp, "j%d.%s" % (count[0], ext))
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    return p


def run(body):
    """(path, warnings) or (None, the reasons), as one text."""
    try:
        job = load_job(write(body))
        s = package.build(job)
        run.md = summary.format_summary_md(job, s)
        return s.path, " | ".join(s.warnings)
    except JobError as e:
        return None, " | ".join(e.problems)


def patched(inp, body):
    try:
        r = patch.run(patch_job.load_patch_job(write("patch = '%s'\n" % inp + body)))
        return r.path, " | ".join(r.warnings)
    except JobError as e:
        return None, " | ".join(e.problems)


def edit(src, name, fn):
    p = os.path.join(tmp, "e%d.3mf" % count[0])
    count[0] += 1
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == name:
                new = fn(d.decode()).encode()
                assert new != d, "the edit of %s changed nothing" % name
                d = new
            zo.writestr(i.filename, d)
    return p


def found(p, level=None):
    return " | ".join("%s %s" % (f.rule, f.msg) for f in validate.validate(p).findings if level is None or f.level == level)


# ---- first minutes of a new user (W8)
p, w = run(head().replace("[settings]", 'plate_type = "Smooth PEI"\n[settings]') + obj())
check("a wrong plate name: the message says which one is the smooth PEI plate", p is None and "High Temp Plate (the smooth PEI plate)" in w, w)
p, w = run(head() + obj().replace("mesh = '%s'" % CUBE, 'mesh = "C:\\temp\\base.stl"'))
check("a path with \\t: one message, not also 'file not found'", p is None and "single quotes" in w and "file not found" not in w, w)
udir = tempfile.mkdtemp(prefix="locked.")
real, os.listdir = os.listdir, lambda *a: (_ for _ in ()).throw(PermissionError(1, "Operation not permitted")) if a and str(a[0]).startswith(udir) else real(*a)
old, os.environ["BAMBU_STUDIO_USER_DIR"] = os.environ.get("BAMBU_STUDIO_USER_DIR", ""), udir
p, w = run(head().replace(PLA, "Bambu PLA Basic") + obj())
os.listdir, os.environ["BAMBU_STUDIO_USER_DIR"] = real, old
check("a preset folder that cannot be read: the nearest names are still there", p is None and "Closest: " + PLA in w and re.search(r"\w\. As a user preset", w) and "cannot be read" in w, w)
job = load_job(write(head() + obj()))
check("the console shows the bed temperature", "nozzle 220 C  bed 55 C" in summary.format_summary(job, package.build(job)), summary.format_summary(job, package.build(job)))

# ---- an object on a raft has no brim (Print.hpp, PrintObject::has_brim)
RAFT = "raft_layers = 2\nraft_first_layer_expansion = %d\nbrim_type = \"%s\"\nbrim_width = %d"
p, w = run(head(RAFT % (1, "outer_only", 8)) + obj("position = [128, 26]"))
check("a raft: a brim that Studio does not print does not stop the job", p and "brim" not in w, w)
check("... and the validator agrees", p and "R41" not in found(p), p and found(p))
p, w = run(head(RAFT % (1, "auto_brim", 8)) + obj("position = [128, 26]"))
check("... nor does auto_brim warn there", p and "auto_brim" not in w, w)
p, w = run(head((RAFT % (1, "outer_only", 8)).replace("raft_layers = 2", "raft_layers = 0")) + obj("position = [128, 26]"))
check("... without a raft that brim is refused, as before", p is None and "R41" in w, w)

# ---- how much a raft lifts the part (Slicing.cpp): 0.2 first layer, 2 x 0.3 mm, 0.1 mm gap
RAFT3 = obj("settings = { raft_layers = 3 }")
base, w = run(head() + RAFT3 + PAUSE % 20.8)
check("a raft of 3 layers: a pause at 20.8 mm on a 20 mm part is reached", base is not None, w)
# the last layer ends up to half a layer above the part (Slicing.cpp): 0.2 + 2 x 0.3 + 0.1 of raft and gap, then 73 layers of 0.28 mm on a 20.35 mm part
p, w = run(head("layer_height = 0.28") + obj("settings = { raft_layers = 3 }", mesh=box(20, 20, 20.35)) + PAUSE % 21.34)
check("... one at the last layer, a little above the part: builds", p is not None and "R32" not in found(p, "error"), w)
for bad in ("nan", "inf"):
    q = edit(base, "Metadata/project_settings.config", lambda t, bad=bad: re.sub(r'"raft_contact_distance": "[^"]*"', '"raft_contact_distance": "%s"' % bad, t))
    check("... raft_contact_distance %s in a file: named, and the other checks go on" % bad, "malformed in a way" not in found(q), found(q, "error"))
p, w = run(head() + RAFT3 + PAUSE % 23)
check("... one at 23 mm is not: it builds, and the warning says that Studio does not pause and which height works", p and "does not pause there" in w and "Give z = 20 or less" in w, w)
if base:
    q = edit(base, GC, lambda t: t.replace('top_z="20.8"', 'top_z="23"'))
    f = found(q, "warning")
    check("... a warning from the validator, no error", "R32" in f and "does not pause there" in f and "R32" not in found(q, "error"), f)
check("... at 20.8 mm: up to which height it is certain", "up to z = 20 it is certain" in run(head() + RAFT3 + PAUSE % 20.8)[1])
r, w = patched(run(head() + RAFT3)[0], PAUSE % 23)
check("... patch mode writes the file and warns, and does not also promise the nearest layer", r and "does not pause there" in w and "nearest layer" not in w, w)
r, w = patched(run(head() + RAFT3)[0], PAUSE % 20.4)
check("... patch mode at 20.4 mm: up to which height it is certain, once", r and w.count("up to z = 20 it is certain") == 1 and w.count("nearest layer") == 1, w)
p, w = run(head() + obj() + PAUSE % 23)
check("... without a raft it is refused, as before", p is None and "above the top" in w, w)

# ---- the raft at the load line, as wide as Studio prints it (NOTE-3, measured: 3.5 mm with the preset values)
R2 = 'raft_layers = 2\nbrim_type = "%s"\nbrim_width = 8'
p, w = run(head(R2 % "outer_only") + obj("position = [128, 24]"))
check("a raft on the load line where 2.1.0 refused the brim: refused, the text names the raft", p is None and "R41" in w and "a raft of 3.5 mm" in w and "y 10.5" in w and "16.5 or more" in w, w)
p, w = run(head(R2 % "auto_brim") + obj("position = [128, 24]"))
check("... with auto_brim 2.1.0 built it: builds, with a warning", p and "R41" in w and "the raft is printed over that line" in w and "16.5 or more" in w, w)
check("... the validator warns too, and has no error", p and "the raft is printed over that line" in found(p, "warning") and "R41" not in found(p, "error"), p and found(p))
p, w = run(head(R2 % "auto_brim") + obj("position = [128, 26.5]"))
check("... at the place that the text names: no warning", p and "R41" not in w and "R41" not in found(p), w)
# review of these fixes: what the messages name, and automatic places without room for the whole raft
R0 = "raft_layers = 2\n"
p, w = run(head(R0) + obj("position = [128, 5]"))
check("a raft part off the bed: the place that the message names is clear of the line", p is None and "y 26.5 to 246 fit" in w, w)
p, w = run(head(R0 + "skirt_loops = 1\nskirt_per_object = 0") + obj("position = [128, 22]"))
check("... a skirt round the plate lies outside the raft", p is None and "reaches y 6.0" in w and "at y 19 or more" in w and "15.5" not in w, w)
p, w = run(head(R0) + obj("position = [128, 121]", mesh=box(20, 241, 5)))
check("... no room for the whole raft: the place for the part, and what stays", p is None and "at y 13 or more (the raft can still lie on the line" in w, w)
p, w = run(head(R0 + "raft_expansion = 0") + obj("position = [128, 24]"))
check("... a raft that cannot be smaller: no advice to make it smaller", p and "printed over that line" in w and "make the raft smaller" not in w, w)
x1e = head(R0).replace("P1S 0.4 nozzle\"\nprocess = \"0.20mm Standard @BBL X1C", "X1E 0.6 nozzle\"\nprocess = \"0.30mm Standard @BBL X1C 0.6 nozzle", 1).replace(PLA, "Bambu PLA Basic @BBL X1C")
p, w = run(x1e + obj("position = [180, 136.6]", mesh=box(30, 236, 5)))
check("... X1E, a part on the back-right line: the advice is about that line", p is None and "back edge is at y 254.5 or less" in w and "front edge" not in w, w)
p, w = run(x1e + obj("position = [180, 245]"))
check("... X1E, room for the whole raft: the place keeps it off the line", p is None and "back edge is at y 251 or less" in w, w)
p, w = run(head(R0) + obj("position = [128, 100]", mesh=box(20, 240, 5)))
check("a deep raft part off the bed: the first place that the message names is behind the line", p is None and "y 133 to 136 fit" in w, w)
p, w = run(head(R0) + obj(mesh=box(20, 238, 5)))
check("... no room for its raft: no place is named", p and "no room to move the part" in w and "Move it so" not in w, w)
check("... nor by the validator", p and "no room to move the part" in found(p) and "Move it so" not in found(p), p and found(p))
OWN = "settings = { raft_layers = 2 }\nposition = [60, 25.5]"
p, w = run(head("skirt_loops = 1\nskirt_per_object = 0") + obj(OWN, "A") + obj("position = [180, 24.5]", "B"))
check("the skirt round a raft part and a part nearer to the line: the message names the part that has to move", p is None and "front-most is [[object]] #2 (B)" in w, w)
for deep, y0 in ((238, 13.0), (232, 16.5)):
    s = package.build(load_job(write(head(R0) + obj(mesh=box(20, deep, 5)))))
    y = s.objects[0].inst[0][1] - deep / 2
    check("automatic place of a part of %d mm: the raft is not over the edge" % deep, abs(y - y0) < 1e-6 and not any("over the edge" in m for m in s.warnings), (y, s.warnings))
for wide, deep in ((180, 203), (160, 210)):
    two = obj(mesh=box(wide, deep, 5)) + "[[object.part]]\nname = 'b'\nmesh = '%s'\nfilament = 2\n" % box(20, 20, 7)
    p, w = run(head(R0, 2) + two)
    check("two colors, a raft part of %d x %d mm that only just fits beside the tower: builds, as with 2.1.0" % (wide, deep), p and "R37" not in found(p, "error"), w)
from bambu3mf import purgeline  # noqa: E402
for wide, first, want in ((1.5, -1, 3.5), (0, -1, 2.0), (4, -1, 6.0), (1.5, 5, 6.5), (1.5, 0, 2.0)):
    got = purgeline.raft_margin({"raft_layers": "2", "raft_expansion": wide, "raft_first_layer_expansion": first}.get)[0]
    check("raft_expansion %g, raft_first_layer_expansion %g: %g mm, as sliced" % (wide, first, want), got == want, got)
job = load_job(write(head("raft_layers = 2") + obj("copies = 14", mesh=box(30, 76, 3))))
s = package.build(job)
front = min(y - ob.d / 2 for ob in s.objects for _x, y in ob.inst)
check("automatic places: the raft is clear of the load line", front >= 16.5 - 1e-6 and not any("R41" in x for x in s.warnings), (front, s.warnings))

# ---- layer G-code on a plate that prints by object (Print.cpp: only a by-layer print, or one object, gets it)
BYOBJ = 'print_sequence = "by object"'
TWO = obj("position = [60, 128]", "A") + obj("position = [190, 128]", "B")
two, w = run(head(BYOBJ) + TWO + PAUSE % 10)
check("a pause on a plate with two objects that prints by object: a warning", two and "by object" in w and "pause" in w, w)
check("... from the validator too", two and "R32" in found(two, "warning") and "by object" in found(two, "warning"), two and found(two))
p, w = run(head(BYOBJ) + obj("copies = 2") + PAUSE % 10)
check("... none for copies of one object", p and "runs no pause" not in w and "R32" not in found(p), w)
p, w = run(head() + TWO + PAUSE % 10)
check("... none by layer", p and "by object" not in w and "R32" not in found(p), w)
plain, w = run(head(BYOBJ) + TWO)
p, w = patched(plain, PAUSE % 10)
check("... patch mode warns", p and "by object" in w and "pause" in w, w)

# ---- two changes on one layer (ToolOrdering.cpp: the first in the file stays)
p, w = run(head() + obj() + "[[layer_gcode]]\nz = 10\ntemperature = 205\n" + PAUSE % 10)
check("two changes at one height: the warning names the one that Studio runs", p and "only the first of them (temperature)" in w, w)

# ---- --help is no fault
for script in ("validate_bambu_3mf.py", "sanitize_3mf.py", "build_bambu_3mf.py"):
    for args, code in ((["--help"], 0), (["-h"], 0), ([], 2)):
        r = subprocess.run([sys.executable, "-I", os.path.join(H, "..", "scripts", script)] + args, capture_output=True, text=True, encoding="utf-8")
        check("%s %s: the usage, exit %d" % (script, " ".join(args) or "alone", code), r.returncode == code and "sage" in r.stdout + r.stderr, (r.returncode, r.stdout[-200:]))

# ---- a Windows path in double quotes
for path in ("parts\\cube.stl", "parts\\up.stl", "parts\\xmas.stl", "parts\\bracket.stl", "parts\\new.stl"):
    p, w = run(head() + obj().replace("mesh = '%s'" % CUBE, 'mesh = "%s"' % path))
    check("mesh = \"%s\": the message says how to write it" % path, p is None and "single quotes" in w, w)
p, w = run(head() + "[[object]\n")
check("... another fault in the file does not talk about paths", p is None and "single quotes" not in w, w)

# ---- three backticks in a name
p, w = run(head() + obj(name="a```b", part="c```d"))
blocks = re.findall(r"```toml\n(.*?)```", run.md, re.S) if p else []
check("three backticks in a name do not end the block in the summary", len(blocks) == 1 and "builder = " in blocks[0], blocks)

# ---- a beam lattice
with open(CUBE, "rb") as fh:
    raw = fh.read()
tri = [struct.unpack("<12fH", raw[84 + 50 * i:134 + 50 * i])[3:12] for i in range(12)]
MESH = "<vertices>%s</vertices>" % "".join('<vertex x="%g" y="%g" z="%g"/>' % t[i:i + 3] for t in tri for i in (0, 3, 6))
TRIS = "<triangles>%s</triangles>" % "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % (3 * i, 3 * i + 1, 3 * i + 2) for i in range(12))
BEAMS = '<b:beamlattice minlength="0.1" radius="1"><b:beams><b:beam v1="0" v2="4"/></b:beams></b:beamlattice>'


def lattice(tris, beams):
    p = write("", "3mf")
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("_rels/.rels", '<Relationships><Relationship Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" Target="/%s" Id="r"/></Relationships>' % M3)
        z.writestr(M3, '<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:b="http://schemas.microsoft.com/'
                       '3dmanufacturing/beamlattice/2017/02"><resources><object id="1"><mesh>%s%s%s</mesh></object></resources><build><item objectid="1"/></build></model>' % (MESH, tris, beams))
    return p


p, w = run(head() + obj(mesh=lattice(TRIS, BEAMS)))
check("a 3MF with a beam lattice: a warning that the beams are missing", p and "beam lattice" in w, w)
p, w = run(head() + obj(mesh=lattice(TRIS, "")))
check("... none without one", p and "beam lattice" not in w, w)
p, w = run(head() + obj(mesh=lattice("", BEAMS)))
check("... a file with beams only: refused, and it says why", p is None and "beam lattice" in w, w)

# ---- patch mode
p, w = patched(plain, '[[filament]]\nslot = 1\npreset = "My own PLA"\n')
check("patch: an unknown preset: the text says that your own presets do not work there", p is None and "your own saved presets" in w, w)
tower, w = run(head(fil=2) + obj("position = [60, 60]", "A") + obj("position = [110, 60]", "B", 2))


def onto(t):                                               # the first object goes to the middle of the default tower place
    return re.sub(r'(<item [^>]*transform="[^"]* )60 60 ', r"\g<1>185 225 ", t, count=1)


bad = edit(tower, M3, onto)
check("the crafted file has a part on the tower", "R37" in found(bad, "error"), found(bad))
p, w = patched(bad, "[settings]\nwall_loops = 4\n")
check("patch: a tower fault that was there before is named as an old one", p and "before the patch" in w and "R37" in w, w)
p, w = patched(bad, "[settings]\nprime_tower_width = 45\n")
check("... also when the patch changes the tower", "before the patch" in w and "R37" in w, w)

print("%d failed" % len(fails))
sys.exit(1 if fails else 0)
