#!/usr/bin/env python3
"""Mesh files as people have them (2.1.0, bug hunt G2): 3MF units, mirrors, holes and unprinted bodies; collapsed triangles; STL and OBJ
forms that other programs write; a damaged file gives an error that names it. Run: python3 -I tests/test_mesh_files.py"""
import os, struct, sys, tempfile, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
from bambu3mf.mesh import read_mesh, check_mesh, MeshError  # noqa: E402

fails = []
tmp = tempfile.mkdtemp()
V = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
F = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
BED = (256, 256, 250)


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def write(name, data):
    p = os.path.join(tmp, name)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    return p


def stl_bin(tris, tail=b""):
    return b"\0" * 80 + struct.pack("<I", len(tris)) + b"".join(struct.pack("<12fH", 0, 0, 0, *[c for p in t for c in p], 0) for t in tris) + tail


def cube_tris(s=20.0):
    return [[tuple(c * s for c in V[i]) for i in t] for t in F]


def stl_text(tris):
    return "solid c\n" + "".join("facet normal 0 0 0\nouter loop\n%sendloop\nendfacet\n" % "".join("vertex %g %g %g\n" % p for p in t) for t in tris) + "endsolid c\n"


def obj3(oid, s, typ="", tris=F):
    return '<object id="%d"%s><mesh><vertices>%s</vertices><triangles>%s</triangles></mesh></object>' % (
        oid, ' type="%s"' % typ if typ else "", "".join('<vertex x="%g" y="%g" z="%g"/>' % tuple(c * s for c in v) for v in V),
        "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % t for t in tris))


def item(oid, x=0.0, mirror=False, extra=""):
    return '<item objectid="%d" transform="%d 0 0 0 1 0 0 0 1 %g 0 0"%s/>' % (oid, -1 if mirror else 1, x, extra)


def f3mf(name, objs, items, unit="millimeter", root="3D/3dmodel.model", more=()):
    p = os.path.join(tmp, name)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="t" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail" Target="/Metadata/t.png"/>'
                   '<Relationship Target="/%s" Id="r" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>' % root)
        z.writestr(root, '<?xml version="1.0"?><model unit="%s" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>%s</resources>'
                   '<build>%s</build></model>' % (unit, objs, items))
        for n, d in more:
            z.writestr(n, d)
    return p


def load(path, **kw):
    """(mesh, errors, warnings); a refusal of the reader is an error too."""
    try:
        m = read_mesh(path)
    except MeshError as e:
        return None, [str(e)], []
    except Exception as e:                                      # noqa: BLE001 - what the user would see as a bare text
        return None, ["RAW %s: %s" % (type(e).__name__, e)], []
    e, w = check_mesh(m, "part", bed=BED, **kw)
    return m, e, w


def width(m):
    lo, hi = m.bbox()
    return hi[0] - lo[0]


# ---- 3MF: the transform is in the file's unit -----------------------------------------------------------------------------
for unit, s, x, mm in (("centimeter", 2, 3, 50.0), ("inch", 1, 2, 76.2), ("micron", 20000, 30000, 50.0), ("millimeter", 20, 30, 50.0)):
    m, e, w = load(f3mf("u_%s.3mf" % unit, obj3(1, s), item(1) + item(1, x), unit))
    check("3MF in %s, two bodies with a gap: %g mm wide" % (unit, mm), not e and abs(width(m) - mm) < 1e-6, e or width(m))
inch = f3mf("inch.3mf", obj3(1, 0.3), item(1), "inch")
m, e, w = load(inch)
check("3MF in inches with a small part: no advice to set units = \"inch\"", not e and abs(width(m) - 7.62) < 1e-6 and not any("inch" in x for x in w), e or w)
m, e, w = load(inch, units="inch")
check("... and units = \"inch\" does not scale it twice; a warning says so", not e and abs(width(m) - 7.62) < 1e-6 and any("inch.3mf" in x for x in w), e or (width(m), w))

# ---- 3MF: mirror, holes, unprinted bodies, touching bodies -----------------------------------------------------------------
m, e, w = load(f3mf("mirror.3mf", obj3(1, 20) + obj3(2, 10), item(1) + item(2, 60, True)))
check("3MF with one mirrored body: both bodies are solid", not e and abs(m.volume() - 9000) < 1e-3, e or m.volume())
m, e, w = load(f3mf("twins.3mf", obj3(1, 20), item(1) + item(1, 60, True)))
check("3MF with a body and its mirror image: builds", not e and abs(m.volume() - 16000) < 1e-3, e)
for typ in ("other", "support"):
    m, e, w = load(f3mf("t_%s.3mf" % typ, obj3(1, 20, "model") + obj3(2, 10, typ), item(1) + item(2, 30)))
    check("3MF with a body of type %s (hole, modifier or support): refused, naming the file" % typ, e and "t_%s.3mf" % typ in e[0] and "separately" in e[0], e or m.volume())
m, e, w = load(f3mf("noprint.3mf", obj3(1, 20) + obj3(2, 10), item(1) + item(2, 60, extra=' printable="0"')))
check("3MF with a body set to not printable: it is left out", not e and abs(width(m) - 20) < 1e-6, e or width(m))
m, e, w = load(f3mf("touch.3mf", obj3(1, 20), item(1) + item(1, 20)))
check("3MF with two bodies that touch: builds", not e and abs(m.volume() - 16000) < 1e-3, e)
m, e, w = load(f3mf("halves.3mf", obj3(1, 20, tris=F[:6]) + obj3(2, 20, tris=F[6:]), item(1) + item(2)))
check("3MF with one closed body over two objects: still builds", not e and abs(m.volume() - 8000) < 1e-3, e)
m, e, w = load(f3mf("root.3mf", obj3(1, 20), item(1), root="3D/part-a.model"))
check("3MF whose model part has another name: read", not e and m.n_triangles == 12, e)

# a body whose own triangles are inside out is a solid body too, mirrored by its transform or not
IN = [(a, c, b) for a, b, c in F]
m, e, w = load(f3mf("inside.3mf", obj3(1, 20) + obj3(2, 10, tris=IN), item(1) + item(2, 60)))
check("3MF with one inside-out body: both bodies are solid, with a warning", not e and abs(m.volume() - 9000) < 1e-3 and any("inside-out" in x for x in w), e or (m.volume(), w))
m, e, w = load(f3mf("fixed.3mf", obj3(1, 20) + obj3(2, 10, tris=IN), item(1) + item(2, 60, True)))
check("3MF with a mirrored body that its writer turned outward already: the same", not e and abs(m.volume() - 9000) < 1e-3, e or m.volume())
m, e, w = load(f3mf("right.3mf", obj3(1, 20) + obj3(2, 10), item(1) + item(2, 60)))
check("3MF with two right bodies: no such warning", not e and not w, e or w)
prusa = '<config><object id="1"><volume firstid="0" lastid="11"><metadata type="volume" key="volume_type" value="%s"/></volume></object></config>'
m, e, w = load(f3mf("prusa.3mf", obj3(1, 20), item(1), more=[("Metadata/Slic3r_PE_model.config", prusa % "ParameterModifier")]))
check("PrusaSlicer project with a modifier: refused, naming the file", e and "prusa.3mf" in e[0] and "separately" in e[0], e)
m, e, w = load(f3mf("prusa2.3mf", obj3(1, 20), item(1), more=[("Metadata/Slic3r_PE_model.config", prusa % "ModelPart")]))
check("... with parts only: read", not e, e)
sub = ('<?xml version="1.0"?><model unit="inch" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>%s<object id="2"><components>'
       '<component objectid="1"/><component objectid="1" transform="1 0 0 0 1 0 0 0 1 2 0 0"/></components></object></resources><build/></model>' % obj3(1, 1))
comp = '<object id="9"><components><component objectid="2" p:path="/3D/s.model" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06"/></components></object>'
m, e, w = load(f3mf("nested.3mf", comp, item(9), more=[("3D/s.model", sub)]))
check("3MF in mm with a sub-model in inches: moves inside it are in inches", not e and abs(width(m) - 76.2) < 1e-6, e or width(m))

# ---- collapsed triangles ----------------------------------------------------------------------------------------------------
sliver = [[(20.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)]]
m, e, w = load(write("deg.stl", stl_bin(cube_tris() + sliver)))
check("STL with a collapsed triangle: builds, and a warning says it is dropped", not e and m.n_triangles == 12 and any("degenerate" in x for x in w), e or w)

high = [[(x + 100, y + 100, z + 50) for x, y, z in t] for t in cube_tris()]
for name, extra in (("null.stl", [[(0.0, 0.0, 0.0)] * 3]), ("line.stl", [[(0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (5.0, 0.0, 0.0)]])):
    m, e, w = load(write(name, stl_bin(high + extra)))
    check("STL %s, a collapsed triangle away from the body: its corners do not count for the size and the place" % name,
          not e and m.bbox() == ((100, 100, 50), (120, 120, 70)) and m.n_vertices == 8, e or m.bbox())
m, e, w = load(f3mf("loose.3mf", obj3(1, 20).replace("</vertices>", '<vertex x="-50" y="0" z="-9"/></vertices>'), item(1)))
check("3MF with a corner that no triangle uses: the same", not e and m.bbox() == ((0, 0, 0), (20, 20, 20)), e or m.bbox())

# ---- forms that other programs write ----------------------------------------------------------------------------------------
text = stl_text(cube_tris())
for name, data in (("upper.stl", text.upper()), ("bom.stl", b"\xef\xbb\xbf" + text.encode()), ("tail.stl", stl_bin(cube_tris(), b"\0\0"))):
    m, e, w = load(write(name, data))
    check("STL %s: read" % name, not e and abs(m.volume() - 8000) < 1e-3, e)
for first in ("solid Vertex Bracket v2", "solid vertex cube"):
    m, e, w = load(write("named.stl", text.replace("solid c\n", first + "\n", 1).replace("endsolid c", "end" + first)))
    check("STL %r: the name is not read as a corner" % first, not e and abs(m.volume() - 8000) < 1e-3, e)
vs, fs = ["%g %g %g" % tuple(c * 20 for c in v) for v in V], [" ".join(str(i + 1) for i in t) for t in F]
for name, data in (("tab.obj", "".join("v\t%s\n" % v.replace(" ", "\t") for v in vs) + "".join("  f\t%s\n" % f for f in fs)),
                   ("comment.obj", "".join("v %s # p\n" % v for v in vs) + "".join("f %s # q\n" % f for f in fs)),
                   ("cont.obj", "".join("v %s\n" % v for v in vs) + "".join("f %s \\\n %s\n" % tuple(f.split(" ", 1)) for f in fs))):
    m, e, w = load(write(name, data))
    check("OBJ %s: read" % name, not e and abs(m.volume() - 8000) < 1e-3, e)
body = "".join("v %s\n" % v for v in vs) + "g part\\\n" + "".join("f %s\n" % f for f in fs)
m, e, w = load(write("path.obj", "mtllib C:\\mats\\\n" + body))
check("OBJ with a backslash at the end of another line: the next line is read", not e and abs(m.volume() - 8000) < 1e-3, e)

# ---- a damaged file: the error names it ---------------------------------------------------------------------------------------
good = open(f3mf("good.3mf", obj3(1, 20), item(1)), "rb").read()
bad = {"comma.stl": text.replace("vertex 20 0 0", "vertex 20,0 0,0 0,0"), "cut.3mf": good[:-40], "notzip.3mf": "hello",
       "short.stl": stl_bin(cube_tris())[:-60], "count.stl": b"\0" * 80 + struct.pack("<I", 5) + stl_bin(cube_tris())[84:]}
paths = [write(n, d) for n, d in bad.items()]
paths += [f3mf("noobj.3mf", obj3(1, 20), item(7)), f3mf("badmat.3mf", obj3(1, 20), '<item objectid="1" transform="1 0 0"/>'),
          f3mf("badtri.3mf", obj3(1, 20, tris=F + [(0, 1, 99)]), item(1)),
          f3mf("loop.3mf", '<object id="1"><components><component objectid="1"/></components></object>', item(1))]
for p in paths:
    n = os.path.basename(p)
    m, e, w = load(p)
    check("damaged %s: an error with the file name" % n, e and n in e[0] and not e[0].startswith("RAW"), e)

# ---- bodies inside one mesh (second look, meshes) -------------------------------------------------------------------------------------------
def at(tris, x, y=0.0, z=0.0, turn=False):
    return [[(a + x, b + y, c + z) for a, b, c in (t[::-1] if turn else t)] for t in tris]


V2 = [tuple(c * 20 for c in v) for v in V] + [(v[0] * 20 + 20, v[1] * 20, v[2] * 20) for v in V]
F2 = F + [tuple(i + 8 for i in t) for t in F]
one_obj = '<object id="1"><mesh><vertices>%s</vertices><triangles>%s</triangles></mesh></object>' % (
    "".join('<vertex x="%g" y="%g" z="%g"/>' % v for v in V2), "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % t for t in F2))
for name, p in (("3MF, one object", f3mf("t1.3mf", one_obj, item(1))),
                ("PrusaSlicer project with two parts", f3mf("t2.3mf", one_obj, item(1), more=[("Metadata/Slic3r_PE_model.config", prusa % "ModelPart")])),
                ("OBJ", write("t3.obj", "".join("v %g %g %g\n" % v for v in V2) + "".join("f %d %d %d\n" % tuple(i + 1 for i in t) for t in F2))),
                ("ASCII STL, two solids", write("t4.stl", stl_text(cube_tris()) + stl_text(at(cube_tris(), 20))))):
    for kw, k in (({}, 1.0), ({"units": "inch"}, 25.4)):
        m, e, w = load(p, **kw)
        e = [x for x in e if "printable volume" not in x]                  # in inches it is too large for the bed; not the point here
        check("%s: two bodies that touch are fine (%s)" % (name, kw or "mm"), not e and m and abs(m.volume() / k ** 3 - 16000) < 1e-3, e or m.volume())
m, e, w = load(write("open.obj", "".join("v %g %g %g\n" % v for v in V2) + "".join("f %d %d %d\n" % tuple(i + 1 for i in t) for t in F2[:-1])))
check("... with a hole in one of them: still refused", e and "manifold" in e[0], e)

small = cube_tris(10.0)
m, e, w = load(write("inv.stl", stl_bin(cube_tris() + at(small, 40, turn=True))))
check("STL with one separate body inside out: it is turned outward, with a warning", not e and abs(m.volume() - 9000) < 1e-3 and any("inside-out" in x for x in w), e or (m.volume(), w))
m, e, w = load(write("cav.stl", stl_bin(cube_tris() + at(small, 5, 5, 5, True))))
check("... a cavity inside a body stays a cavity", not e and abs(m.volume() - 7000) < 1e-3 and not w, e or (m.volume(), w))
m, e, w = load(write("inv2.stl", stl_bin(at(cube_tris(), 0, turn=True) + at(small, 40))))
check("... the larger body inside out: both are solid", not e and abs(m.volume() - 9000) < 1e-3, e or m.volume())

m, e, w = load(write("twin.stl", stl_bin(cube_tris() + at(cube_tris(), 40, turn=True))))
check("... two equal bodies, one inside out (a mirrored copy): both are solid", not e and abs(m.volume() - 16000) < 1e-3, e or m.volume())

long = [[tuple(c * 1.005 + (1e-10 if c and k == 0 else 0) for c in p) for p in t] for k, t in enumerate(cube_tris())]
m, e, w = load(write("digits.stl", "solid c\n" + "".join(
    "facet normal 0 0 0\nouter loop\n%sendloop\nendfacet\n" % "".join("vertex %r %r %r\n" % p for p in t) for t in long) + "endsolid c\n"))
check("ASCII STL whose corners differ only behind the digits that a binary STL holds: read", not e and abs(m.volume() - 20.1 ** 3) < 0.01, e)

# ---- OBJ faces with a gap, a byte order mark ------------------------------------------------------------------------------------------------------
U = [(0, 0), (30, 0), (30, 30), (20, 30), (20, 10), (10, 10), (10, 30), (0, 30)]
for start in range(8):
    u = U[start:] + U[:start]
    faces = [tuple(reversed(range(8))), tuple(range(8, 16))] + [(i, (i + 1) % 8, (i + 1) % 8 + 8, i + 8) for i in range(8)]
    m, e, w = load(write("u.obj", "".join("v %g %g %g\n" % (x, y, z) for z in (0, 10) for x, y in u) + "".join("f %s\n" % " ".join(str(i + 1) for i in f) for f in faces)))
    area = sum(a for a, _nz, _top, _cz in m._down()) if m else 0
    check("OBJ with a U-shaped face, first corner %d: the triangles stay inside the face" % start, not e and abs(area - 700) < 1e-6 and abs(m.volume() - 7000) < 1e-6 and m.n_triangles == 28, e or (area, m.volume()))
m, e, w = load(write("bom.obj", b"\xef\xbb\xbf" + "".join("v %s\n" % v for v in vs).encode() + "".join("f %s\n" % f for f in fs).encode()))
check("OBJ with a byte order mark before the first corner: read", not e and abs(m.volume() - 8000) < 1e-3, e)

# ---- 3MF from other programs -----------------------------------------------------------------------------------------------------------------------
PROD = ' xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" p:path="/3D/a.model"'
suba = '<?xml version="1.0"?><model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>%s</resources><build/></model>' % obj3(1, 20)
m, e, w = load(f3mf("ip.3mf", obj3(1, 10), item(1) + item(1, 40, extra=PROD), more=[("3D/a.model", suba)]))
check("3MF whose build item names a file of its own: that file's object is used", not e and abs(m.volume() - 9000) < 1e-3, e or m.volume())
m, e, w = load(f3mf("ip2.3mf", "", item(1, extra=PROD), more=[("3D/a.model", suba)]))
check("... also when the main file has no such object", not e and abs(m.volume() - 8000) < 1e-3, e)
for form in ('<metadatagroup><metadata name="cura:%s" type="xs:boolean">%s</metadata></metadatagroup>', '<settings xmlns="http://software.ultimaker.com/xml/cura/3mf/2015/10"><setting key="%s">%s</setting></settings>'):
    for key in ("anti_overhang_mesh", "support_mesh", "cutting_mesh", "infill_mesh"):
        m, e, w = load(f3mf("cura.3mf", obj3(1, 20) + obj3(2, 10).replace("<mesh>", form % (key, "True") + "<mesh>"), item(1) + item(2, 40)))
        check("Cura project with a body marked %s: refused, naming the file" % key, e and "cura.3mf" in e[0] and "separately" in e[0], e or m.volume())
    m, e, w = load(f3mf("cura2.3mf", obj3(1, 20).replace("<mesh>", form % ("support_mesh", "False") + "<mesh>"), item(1)))
    check("... False is a normal body", not e, e)

m, e, w = load(write("long.stl", stl_bin([[(x * 15, y, z) for x, y, z in t] for t in cube_tris()])))
check("a part that is too large: no advice about inches, which would make it larger", e and "does not fit" in e[0] and "inch" not in e[0], e)

# ---- the wrong unit (W12)
def bar(name, k, size=(100, 40, 20)):
    return write(name, stl_bin([[tuple(c / 20 * s * k for c, s in zip(p, size)) for p in t] for t in cube_tris()]))


m, e, w = load(bar("inch.stl", 1 / 25.4))
check("drawn in inches: the line to write and where", not e and any('units = "inch" under its [[object.part]]' in x and "100 mm" in x for x in w), e or w)
m, e, w = load(bar("m.stl", 0.001))
check("drawn in meters: 100 mm, scale it by 1000", not e and any("100 mm if it was drawn in meters" in x and "by 1000" in x for x in w), e or w)
m, e, w = load(bar("m.stl", 0.001), units="inch")
check("... with units = \"inch\" it is still tiny: the warning stays", not e and any("only 2.54 mm" in x and "100 mm if it was drawn in meters" in x for x in w), e or w)
m, e, w = load(bar("mm.stl", 1), units="inch")
check("a mesh in mm with units = \"inch\": remove that line", e and "remove that line" in e[0], e)
m, e, w = load(bar("mm.stl", 1, (270, 40, 20)), units="inch")
check("... also when it is too long without it", e and "remove that line" in e[0], e)
m, e, w = load(f3mf("tiny.3mf", obj3(1, 0.01), item(1), unit="inch"))
check("a tiny part in a 3MF that says inch: no advice to write units", not e and not any("units" in x or "meters" in x for x in w), e or w)
m, e, w = load(bar("big.stl", 25.4))
check("2540 mm: check the unit of the export", e and "exports in mm" in e[0], e)
m, e, w = load(bar("long.stl", 1, (270, 40, 20)))
check("270 mm on a bed of 256: it fits when turned by 45 degrees", e and "rotate = [0, 0, 45] under its [[object]]" in e[0], e)
m, e, w = load(bar("long.stl", 1, (270, 40, 20)), rot=(0, 0, 45))
check("... and it does", not e, e)

# ---- the mesh fixes themselves (third look) -------------------------------------------------------------------------------------------------------
import math, random  # noqa: E402,E401
from bambu3mf import mesh as meshmod  # noqa: E402
random.seed(5)
C8 = [(x * 30.0, y * 20.0, z * 12.0) for x, y, z in V]
Q = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
pts, mid, faces = list(C8), {}, []
for q in Q:                                                                  # a box whose edges have one corner more in the middle
    f = []
    for a, b in zip(q, q[1:] + q[:1]):
        k = (min(a, b), max(a, b))
        if k not in mid:
            mid[k] = len(pts)
            pts.append(tuple((C8[a][i] + C8[b][i]) / 2 for i in range(3)))
        f += [a, mid[k]]
    faces.append(f)
worse, ears = [], meshmod._polygon
for n in range(150):
    a, b = random.uniform(0, 6.28), random.uniform(0, 6.28)
    turned = [(x * math.cos(a) - y * math.sin(a), (x * math.sin(a) + y * math.cos(a)) * math.cos(b) - z * math.sin(b), (x * math.sin(a) + y * math.cos(a)) * math.sin(b) + z * math.cos(b)) for x, y, z in pts]
    fs2 = [f[s:] + f[:s] for f in faces for s in [random.randrange(8)]]
    p = write("mid.obj", "".join("v %.6f %.6f %.6f\n" % v for v in turned) + "".join("f %s\n" % " ".join(str(i + 1) for i in f) for f in fs2))
    m, e, w = load(p)
    meshmod._polygon = lambda q: [(0, k, k + 1) for k in range(1, len(q) - 1)]              # as 2.0.0 cut every face
    m2, e2, w2 = load(p)
    meshmod._polygon = ears
    if e and not e2 or not e and abs(m.volume() - 7200) > 0.01:
        worse.append((n, e))
check("OBJ, a turned box with corners in the middle of its edges: none that 2.0.0 read is refused", not worse, (len(worse), worse[:1]))

hollow = cube_tris() + at(small, 5, 5, 5, True)
flip = lambda tris: [t[::-1] for t in tris]
big = cube_tris(30.0)
UNCLEAR = "may be inside-out"
for name, tris, vol in (("a hollow body that is inside out, and a right one", flip(hollow) + at(big, 40), 20000), ("a right hollow body, and a larger one inside out", hollow + at(flip(big), 40), 20000)):
    m, e, w = load(write("hollow.stl", stl_bin(tris)))
    check("STL with %s: not guessed, the volume is that of 2.0.0 and a warning says so" % name, not e and abs(m.volume() - vol) < 1e-3 and any(UNCLEAR in x for x in w), e or (m.volume(), w))
u3 = [t for f in [tuple(reversed(range(8))), tuple(range(8, 16))] + [(i, (i + 1) % 8, (i + 1) % 8 + 8, i + 8) for i in range(8)]
      for c in [[(x, y, z) for z in (0.0, 10.0) for x, y in U]] for k in meshmod._polygon([c[i] for i in f]) for t in [[c[f[i]] for i in k]]]
floor = min(y for x, y in U if 10 < x < 20) if any(10 < x < 20 for x, y in U) else max(y for x, y in U) / 2
for name, up in (("with a gap", 5.0), ("on its floor", 0.0), ("1 mm in its floor", -1.0)):
    m, e, w = load(write("slot.stl", stl_bin(flip(u3) + at(cube_tris(8.0), 11, floor + up, 1) + at(big, 60))))
    check("STL with a right body in an inside-out U, %s: the right body stays right, with a warning" % name, not e and abs(m.volume() - (-7000 + 512 + 27000)) < 1e-2 and any(UNCLEAR in x for x in w), e or (m.volume(), w))
m, e, w = load(write("none.stl", stl_bin([])))
check("STL without triangles: an error, no traceback", any("zero volume" in x for x in e), e)

five = ""
for i in range(5):
    five += "solid s\n" + "".join("facet normal 0 0 0\nouter loop\n%sendloop\nendfacet\n" % "".join("vertex %.4f %.4f %.4f\n" % q for q in t) for t in at(cube_tris(1.13), 500000 + i * 1.13, 4000000)) + "endsolid s\n"
m, e, w = load(write("five.stl", five))
check("ASCII STL far away with solids that touch: the size stays", not e and abs(width(m) - 5.65) < 1e-3 and abs(m.bbox()[1][1] - m.bbox()[0][1] - 1.13) < 1e-3, e or (width(m), m.bbox()))

loose = [[tuple(c + random.uniform(-4e-5, 4e-5) * (i < 2) for i, c in enumerate(q)) for q in tri] for tri in at(cube_tris(20.1), 500000.1, 4000000.1)]
m, e, w = load(write("loose.stl", "solid c\n" + "".join("facet normal 0 0 0\nouter loop\n%sendloop\nendfacet\n" % "".join("vertex %.6f %.6f %.6f\n" % q for q in tri) for tri in loose) + "endsolid c\n"))
check("ASCII STL far away whose corners do not meet: refused, not rounded to another size", bool(e) or abs(m.bbox()[1][1] - m.bbox()[0][1] - 20.1) < 0.01, e or m.bbox())

wrong = 0
for n in range(20):
    o = (4e6 + random.random(), 5e5 + random.random(), 4.9e6 + random.random())
    m, e, w = load(write("off.obj", "".join("v %.6f %.6f %.6f\n" % tuple(c * 2 + o[i] for i, c in enumerate(v)) for v in V) + "".join("f %s\n" % f for f in fs)))
    wrong += bool(e) or any("inside-out" in x for x in w)
check("a small body far away in x, y and z is not taken for inside out", not wrong, wrong)

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
