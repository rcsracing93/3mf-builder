"""Mesh readers (STL binary/ASCII, OBJ, plain 3MF) and mesh checks. Stdlib only.

A Mesh holds vertices as one flat array('d') (x, y, z, ...) and triangles as array('I') (3 indices each).
Vertices are merged by exact coordinates, as Studio does on STL load.
"""
import array
import math
import os
import re
import struct
import sys
import zipfile
import xml.etree.ElementTree as ET


class MeshError(Exception):
    pass


class Mesh:
    def __init__(self, name=""):
        self.name = name
        self.v = array.array("d")
        self.t = array.array("I")
        self._index = {}
        self.unit = "millimeter"            # the unit a 3MF names; its values are converted to mm

    # ---- building -------------------------------------------------------------------------
    def vertex(self, x, y, z):
        key = (x, y, z)
        i = self._index.get(key)
        if i is None:
            i = len(self.v) // 3
            self._index[key] = i
            self.v.extend(key)
        return i

    def triangle(self, a, b, c):
        self.t.extend((a, b, c))

    def finish(self):
        self._index = {}
        return self

    @property
    def n_triangles(self):
        return len(self.t) // 3

    @property
    def n_vertices(self):
        return len(self.v) // 3

    # ---- geometry --------------------------------------------------------------------------
    def bbox(self):
        xs, ys, zs = self.v[0::3], self.v[1::3], self.v[2::3]
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def scale(self, f):
        for i in range(len(self.v)):
            self.v[i] *= f

    def turn(self, rx, ry, rz):
        """Turn every vertex in place, degrees, X first, then Y, then Z, each about the fixed axis (counter-clockwise seen from its
        positive end). Multiples of 90 swap and negate (exact; 0.0 - v keeps a zero at +0, the writer would print -0). Other angles use
        one sine and one cosine per step; a coordinate under 1e-9 mm after such a step becomes 0.0 (design 2.1, 2.2)."""
        v = self.v
        for a, i, j in ((rx, 1, 2), (ry, 2, 0), (rz, 0, 1)):     # the step turns the pair (i, j): X (y, z), Y (z, x), Z (x, y)
            a = float(a) % 360.0
            if a == 0.0 or a == 360.0:                          # -1e-20 % 360.0 is 360.0 (design 1.2 step 2)
                continue
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            for k in range(0, len(v), 3):
                p, q = v[k + i], v[k + j]
                if a == 90.0:
                    v[k + i], v[k + j] = 0.0 - q, p
                elif a == 180.0:
                    v[k + i], v[k + j] = 0.0 - p, 0.0 - q
                elif a == 270.0:
                    v[k + i], v[k + j] = q, 0.0 - p
                else:
                    p, q = p * c - q * s, p * s + q * c
                    v[k + i], v[k + j] = (0.0 if abs(p) < 1e-9 else p), (0.0 if abs(q) < 1e-9 else q)
        return self

    def _down(self):
        """(projected xy area, unit normal z, min z, centroid z) of every triangle that faces down."""
        v, t = self.v, self.t
        for k in range(0, len(t), 3):
            a, b, c = t[k] * 3, t[k + 1] * 3, t[k + 2] * 3
            ux, uy, uz = v[b] - v[a], v[b + 1] - v[a + 1], v[b + 2] - v[a + 2]
            wx, wy, wz = v[c] - v[a], v[c + 1] - v[a + 1], v[c + 2] - v[a + 2]
            nx, ny, nz = uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx
            if nz < 0:
                zs = (v[a + 2], v[b + 2], v[c + 2])
                yield -nz / 2.0, nz / math.sqrt(nx * nx + ny * ny + nz * nz), max(zs), sum(zs) / 3.0

    def contact_area(self, z0, band):
        """mm2 on the plate: the xy area of the down-facing triangles whose three corners lie within band of z0 (design 3.1, O7).
        shortcut: whole triangles only. Limit: a coarse curved bottom can show a low area and a false warning; upgrade with a slice."""
        return sum(area for area, _nz, top, _cz in self._down() if top <= z0 + band)

    def overhang_area(self, z0, band, angle):
        """mm2 of overhang: the xy area of the triangles whose slope from horizontal is under angle (unit normal z below -cos(angle))
        and whose centroid is above z0 + band (design 3.2, O8).
        shortcut: bridges count as overhang. Limit: a turned part with a bridged hole can get a false O8 line; upgrade with a bridge test."""
        lim = -math.cos(math.radians(angle))
        return sum(area for area, nz, _top, cz in self._down() if nz < lim and cz > z0 + band)

    def volume(self):
        v, t = self.v, self.t
        total = 0.0
        for i in range(0, len(t), 3):
            a, b, c = t[i] * 3, t[i + 1] * 3, t[i + 2] * 3
            ax, ay, az, bx, by, bz, cx, cy, cz = v[a], v[a + 1], v[a + 2], v[b], v[b + 1], v[b + 2], v[c], v[c + 1], v[c + 2]
            total += ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)
        return total / 6.0

    def flip(self):
        t = self.t
        for i in range(0, len(t), 3):
            t[i + 1], t[i + 2] = t[i + 2], t[i + 1]

    def edge_report(self):
        """(open_edges, repeated_directed_edges, 0). Closed manifold with outward orientation
        gives (0, 0, 0): every directed edge appears once and its reverse appears once."""
        seen = {}
        t = self.t
        for i in range(0, len(t), 3):
            a, b, c = t[i], t[i + 1], t[i + 2]
            for e in ((a, b), (b, c), (c, a)):
                seen[e] = seen.get(e, 0) + 1
        open_e = nonman = 0
        for (a, b), n in seen.items():
            if n > 1:
                nonman += 1            # same directed edge twice: shared by 3+ faces, or faces with mixed orientation
            elif (b, a) not in seen:
                open_e += 1            # edge with no partner: hole
        incons = 0
        return open_e, nonman, incons

    def degenerate(self):
        v, t = self.v, self.t
        bad = 0
        for i in range(0, len(t), 3):
            a, b, c = t[i], t[i + 1], t[i + 2]
            if a == b or b == c or a == c:
                bad += 1
        return bad

    def drop_degenerate(self):
        t = self.t
        self.t = array.array("I", (i for k in range(0, len(t), 3) if len({t[k], t[k + 1], t[k + 2]}) == 3 for i in t[k:k + 3]))

    def drop_unused(self):
        """Corners that no triangle uses go: they would count for the size and the place on the plate."""
        used = sorted(set(self.t))
        if len(used) < self.n_vertices:
            new = {old: i for i, old in enumerate(used)}
            self.v = array.array("d", (self.v[i * 3 + k] for i in used for k in range(3)))
            self.t = array.array("I", (new[i] for i in self.t))


# ---- readers -----------------------------------------------------------------------------------
def _stl_binary(data, name):
    n = struct.unpack_from("<I", data, 80)[0]
    m = Mesh(name)
    off = 84
    for _ in range(n):
        x = struct.unpack_from("<9f", data, off + 12)
        a = m.vertex(*x[0:3]); b = m.vertex(*x[3:6]); c = m.vertex(*x[6:9])
        m.triangle(a, b, c)
        off += 50
    return m.finish()


_VERT = re.compile(rb"vertex\s+([-+.\d]\S*|nan\S*|inf(?=\s))\s+(\S+)\s+(\S+)", re.I)


def _stl_ascii(data, name):
    m = Mesh(name)
    pts = []
    for mt in _VERT.finditer(data):
        pts.append(m.vertex(float(mt.group(1)), float(mt.group(2)), float(mt.group(3))))
        if len(pts) == 3:
            m.triangle(*pts)
            pts = []
    if pts:
        raise MeshError("%s: ASCII STL ends inside a facet" % name)
    return m.finish()


def read_stl(path):
    with open(path, "rb") as f:
        data = f.read()
    name = os.path.basename(path)
    tail = len(data) - 84 - 50 * struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else -1
    if tail == 0:
        return _stl_binary(data, name)
    if data[:3] == b"\xef\xbb\xbf":                       # a UTF-8 byte order mark
        data = data[3:]
    if data.lstrip()[:5].lower() == b"solid":
        m = _stl_ascii(data, name)
        if m.n_triangles:
            return m
    if 0 < tail < 50 and len(data) > 134:               # a few bytes after the last triangle; a whole triangle more is a wrong count
        return _stl_binary(data, name)
    raise MeshError("%s: not a valid STL file (neither binary nor ASCII)" % name)


def read_obj(path):
    m = Mesh(os.path.basename(path))
    verts = []
    with open(path, "rb") as f:
        held = b""
        for lineno, raw in enumerate(f, 1):
            raw = held + raw.split(b"#", 1)[0].strip()
            held = b""
            if raw.endswith(b"\\") and raw[:1] in (b"v", b"f"):      # the line goes on
                held = raw[:-1] + b" "
                continue
            p = raw.split()
            try:
                if p[:1] == [b"v"]:
                    verts.append((float(p[1]), float(p[2]), float(p[3])))
                    continue
                if p[:1] != [b"f"]:
                    continue
                idx = []
                for tok in p[1:]:
                    i = int(tok.split(b"/")[0])
                    if i == 0 or abs(i) > len(verts):
                        raise IndexError
                    idx.append(verts[i - 1] if i > 0 else verts[i])
            except (ValueError, IndexError):
                raise MeshError("%s line %d: not a valid OBJ vertex or face (%s)" % (m.name, lineno, raw[:60].decode("utf-8", "replace").strip()))
            ids = [m.vertex(*p) for p in idx]
            for k in range(1, len(ids) - 1):           # fan triangulation of polygons
                m.triangle(ids[0], ids[k], ids[k + 1])
    if not m.n_triangles:
        raise MeshError("%s: no faces found" % m.name)
    return m.finish()


_UNIT_MM = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "meter": 1000.0, "inch": 25.4, "foot": 304.8}


def read_3mf(path):
    """Plain 3MF (any producer): all mesh objects referenced by printable build items, transforms applied, unit converted to mm. An object
    that is not a solid body (a hole, modifier or support in a Studio project) is refused: it would print as a solid."""
    name = os.path.basename(path)
    z = zipfile.ZipFile(path)
    root_name = None
    rels = z.read("_rels/.rels").decode("utf-8")
    tag = next((t for t in re.findall(r"<Relationship\s[^>]*>", rels) if re.search(r"""Type=["'][^"']*/3dmodel["']""", t)), rels)
    mt = re.search(r"""Target=["'](/?[^"']+\.model)["']""", tag)
    root_name = (mt.group(1).lstrip("/") if mt else "3D/3dmodel.model")
    m = Mesh(name)
    single = "Export each body separately (STL) and give each one its own [[object.part]] with its type"
    prusa = "Metadata/Slic3r_PE_model.config"             # PrusaSlicer names its modifiers there, not on the object
    if prusa in z.namelist() and re.search(rb'key="volume_type" value="(?!ModelPart")', z.read(prusa)):
        raise MeshError("%s: this PrusaSlicer project holds a hole, modifier or support body. As a mesh it would print as a solid. %s" % (name, single))

    def parse(partname):
        tree = ET.fromstring(z.read(partname))
        ns = tree.tag[1:tree.tag.index("}")] if tree.tag.startswith("{") else ""
        q = lambda t: "{%s}%s" % (ns, t) if ns else t
        scale = _UNIT_MM.get(tree.get("unit", "millimeter"), 1.0)
        objs = {}
        for o in tree.iter(q("object")):
            mesh = o.find(q("mesh"))
            comps = [(c.get("objectid"), c.get("transform"), c.get("{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path"))
                     for c in o.iter(q("component"))]
            objs[o.get("id")] = (mesh, comps, o.get("type", "model"))
        return tree, q, scale, objs

    tree, q, scale, objs = parse(root_name)
    cache = {}

    def mat(s):
        if not s:
            return (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)
        M = tuple(float(x) for x in s.split())
        if len(M) != 12:
            raise ValueError("a transform needs 12 numbers: %s" % s[:60])
        return M

    def apply(M, p):
        x, y, z_ = p
        return (M[0] * x + M[3] * y + M[6] * z_ + M[9], M[1] * x + M[4] * y + M[7] * z_ + M[10], M[2] * x + M[5] * y + M[8] * z_ + M[11])

    def compose(A, B):                 # A after B
        def col(M, i):
            return (M[i], M[i + 1], M[i + 2])
        out = []
        for c in range(3):
            v = (B[c * 3], B[c * 3 + 1], B[c * 3 + 2])
            out.extend(apply(A[:9] + (0, 0, 0), v))
        t = apply(A, (B[9], B[10], B[11]))
        return tuple(out) + t

    def emit(objid, M, objs_, q_, scale_):
        mesh, comps, typ = objs_[objid]
        if typ != "model":
            raise MeshError("%s: object %s is not a solid body (type \"%s\": a hole, modifier or support). As a mesh it would print as a solid. %s" % (name, objid, typ, single))
        if mesh is not None:
            f = scale_ / scale                          # to the unit of the main model part: its transforms are in that unit too
            m._index = {}                               # bodies that touch keep their own corners
            bodies.append(len(m.t))
            ids = [m.vertex(*(c * scale for c in apply(M, (float(v.get("x")) * f, float(v.get("y")) * f, float(v.get("z")) * f)))) for v in mesh.iter(q_("vertex"))]
            b, c = ("v2", "v3") if (M[0] * (M[4] * M[8] - M[5] * M[7]) - M[1] * (M[3] * M[8] - M[5] * M[6]) + M[2] * (M[3] * M[7] - M[4] * M[6])) >= 0 \
                else ("v3", "v2")                       # a mirrored body would be inside out
            for t in mesh.iter(q_("triangle")):
                m.triangle(ids[int(t.get("v1"))], ids[int(t.get(b))], ids[int(t.get(c))])
        for cid, tr, path in comps:
            T = mat(tr)
            Mc = compose(M, T[:9] + tuple(x * scale_ / scale for x in T[9:]))      # a sub-model can have its own unit
            if path:
                part = path.lstrip("/")
                if part not in cache:
                    cache[part] = parse(part)
                _t, q2, s2, o2 = cache[part]
                emit(cid, Mc, o2, q2, s2)
            else:
                emit(cid, Mc, objs_, q_, scale_)

    items = list(tree.iter(q("item")))
    if not items:
        raise MeshError("%s: no build items" % name)
    bodies = []
    for it in items:
        if it.get("printable", "1") not in ("0", "false"):
            emit(it.get("objectid"), mat(it.get("transform")), objs, q, scale)
    if not m.n_triangles:
        raise MeshError("%s: no triangles found in the bodies that are set to print" % name)
    for a, b in zip(bodies, bodies[1:] + [len(m.t)]) if len(bodies) > 1 else ():       # one body: check_mesh turns it
        one = Mesh()
        one.v, one.t = m.v, m.t[a:b]
        if one.volume() < 0 and not one.edge_report()[0]:
            one.flip()
            m.t[a:b] = one.t
    if len(bodies) > 1 and m.edge_report()[0]:          # one closed body, saved as several open meshes: join the corners
        m._index = {}
        ids = [m.vertex(*m.v[i:i + 3]) for i in range(0, len(m.v), 3)]
        m.t = array.array("I", (ids[i] for i in m.t))
    m.unit = tree.get("unit", "millimeter")
    return m.finish()


def read_mesh(path):
    ext = os.path.splitext(path)[1].lower()
    reader = {".stl": read_stl, ".obj": read_obj, ".3mf": read_3mf}.get(ext)
    if reader is None:
        raise MeshError("%s: unsupported format" % os.path.basename(path))
    try:
        return reader(path)
    except (MeshError, MemoryError):
        raise
    except Exception as e:                              # noqa: BLE001 - whatever a damaged file causes, the user gets its name
        raise MeshError("%s cannot be read as a %s file; it is damaged or not of that type. Export it again (%s: %s)" % (
            os.path.basename(path), ext[1:].upper(), type(e).__name__, e))


# ---- checks ------------------------------------------------------------------------------------
WARN_TRI, STRONG_TRI, STOP_TRI = 2_000_000, 5_000_000, 10_000_000


def check_mesh(mesh, where, units="mm", bed=None, allow_large=False, rot=None):
    """Returns (errors, warnings). May flip the mesh in place if it is inside-out (reported as a warning).
    bed = (xsize, ysize, zsize) printable volume in mm, or None. rot = the object's (x, y, z) turn in degrees, or None: the mesh is
    turned after the volume check and before the size check; mesh.bbox0 keeps the box before the turn."""
    errs, warns = [], []
    if _UNIT_MM.get(mesh.unit, 1.0) != 1.0:              # a 3MF that names its unit is in mm already
        if units == "inch":
            warns.append("%s: %s says that its unit is %s and was converted to mm already, so units = \"inch\" is ignored. Remove it" % (where, mesh.name, mesh.unit))
        units = mesh.unit
    if units == "inch" and mesh.unit != "inch":
        mesh.scale(25.4)
    for x in mesh.v:
        if not math.isfinite(x):
            errs.append("%s: the mesh has NaN or infinite coordinates" % where)
            return errs, warns
    n = mesh.n_triangles
    if n > STOP_TRI and not allow_large:
        errs.append("%s: %s triangles. Above %s the build stops; reduce the mesh (decimate to 0.01-0.02 mm tolerance) or set allow_large = true in the job" % (
            where, format(n, ","), format(STOP_TRI, ",")))
    elif n > STRONG_TRI:
        warns.append("%s: %s triangles is very large; load and slice will be slow and use a lot of memory. Decimate to 0.01-0.02 mm tolerance." % (where, format(n, ",")))
    elif n > WARN_TRI:
        warns.append("%s: %s triangles is large. A 0.4 mm nozzle cannot print detail finer than 0.01-0.02 mm; decimating is free." % (where, format(n, ",")))
    deg = mesh.degenerate()
    if deg:
        warns.append("%s: %d degenerate triangles (repeated corner) were dropped, as Studio does" % (where, deg))
        mesh.drop_degenerate()
    mesh.drop_unused()
    open_e, nonman, incons = mesh.edge_report()
    if open_e or nonman or incons:
        errs.append("%s: the mesh is not a closed manifold (%d open edges, %d edges shared by 3+ faces, %d with mixed orientation). Repair it in your CAD or mesh tool, or in Studio's repair, and export again." % (
            where, open_e, nonman, incons))
        return errs, warns
    vol = mesh.volume()
    if vol < 0:
        mesh.flip()
        warns.append("%s: the mesh was inside-out (negative volume); the builder turned it outward" % where)
        vol = -vol
    if vol < 1e-9:
        errs.append("%s: the mesh has zero volume" % where)
        return errs, warns
    mesh.bbox0 = mesh.bbox()
    if rot:
        mesh.turn(*rot)
    lo, hi = mesh.bbox() if rot else mesh.bbox0
    size = tuple(hi[i] - lo[i] for i in range(3))
    size0 = tuple(mesh.bbox0[1][i] - mesh.bbox0[0][i] for i in range(3))     # the inch hint reads the box as drawn
    big = max(size0)
    fits_inch = bed is not None and all(s * 25.4 <= b for s, b in zip(size0, bed))
    if units == "mm" and big < 10.0 and fits_inch:
        warns.append("%s: the largest side is %.2f mm (%.0f mm if it was drawn in inches, which still fits the bed). If the model is in inches, set units = \"inch\" on this part. The builder never rescales on its own." % (
            where, big, big * 25.4))
    if bed:
        if size[0] > bed[0] or size[1] > bed[1] or size[2] > bed[2]:
            tip = ""
            if units == "mm" and all(s / 25.4 <= b for s, b in zip(size, bed)):
                tip = " It would fit if it were in inches?"
            errs.append("%s: %.1f x %.1f x %.1f mm does not fit the printable volume %.0f x %.0f x %.0f mm%s.%s" % (
                where, size[0], size[1], size[2], bed[0], bed[1], bed[2],
                (" after rotate = [%s]" % ", ".join("%.9g" % a for a in rot)) if rot else "", tip))
    return errs, warns
