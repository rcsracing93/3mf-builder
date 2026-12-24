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
check("3MF with one inside-out body: both bodies are solid", not e and abs(m.volume() - 9000) < 1e-3, e or m.volume())
m, e, w = load(f3mf("fixed.3mf", obj3(1, 20) + obj3(2, 10, tris=IN), item(1) + item(2, 60, True)))
check("3MF with a mirrored body that its writer turned outward already: the same", not e and abs(m.volume() - 9000) < 1e-3, e or m.volume())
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

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
