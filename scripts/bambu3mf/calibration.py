"""Calibration temperature tower: the generated mesh. Stdlib only.

[temperature_tower] shape = "calibration" calls build_tower(temps) and trim_mesh(n). The result is one normal part (the body),
one negative part (the trim: the grooves between the bands and the round right end) and one negative part per band (the
temperature number, cut into the front face). Every part is made of closed manifold shells. Shells overlap each other on
purpose and never share a vertex (_Shells refuses a shell that would): the slicer unions them per layer, and shells that only
touched would share edges, which the 3MF reader merges into non-manifold edges.

v1.5.0: the shape follows Bambu Studio's own calibration tower (which derives from gaaZolee's "Smart compact temperature
calibration tower"). It is redrawn here from numbers measured on that tower; no mesh and no number glyph is copied.
Coordinates: x left to right, y front (0) to back (10), z up from the bed; band k starts at z = 10 (k - 1). Per band:

    left      an overhang that steps out from x 9.889 at the band bottom to x 0 at the top: a 0.6 mm lip at 30 degrees, then
              60, 45, 30 and 25 degrees from the horizontal (slant 4.1, 4.0, 3.0, 2.0 mm), then 0.93 mm straight up. The band
              top is a flat ledge over it.
    slot      a bridge test, open front and back: floor z 4.7, roof underside z 9.2 (0.8 mm roof), right end x 33.489. The
              left end is slanted in plan (x = 10.989 + 1.5 (y - 5)), so the span is 30 mm at the front, 22.5 mm in the middle
              and 15 mm at the back. Near the front the left end follows an incline (z = 4.7 + 0.9 (8.489 - x)), which leaves
              the overhang as a shell in front of the slot.
    hole      a 7 mm hole along y, through (centre x 38.53, z 5.7), over a neck (a 4.01 mm circle centred at z 2.6) cut off
              by a flat floor at z 0.991. Small round fillets join the two circles.
    cone      a stringing cone in the neck: axis x 38.529, y 5, base radius 1.188 on the floor, apex z 8.693.
    right     a rounded bulge (a profile measured at y = 5, out to x 44.487) and, in plan, a round end: a vertical 5 mm
              radius cylinder at x 39.986, y 5.
    grooves   0.4 mm 45 degree V-grooves on the front and back faces at every band joint (and the bottom and top edges).
    number    our own 7-segment digits (2.4 x 3.6 mm, 0.6 mm stroke) cut 0.6 mm into the front face, in the box x 20.589-29.994,
              z 0.607-4.273 of the band.

No base plate: band 1 stands on the bed. Highest temperature at the bottom. At most 15 bands (150 mm) on the 10 mm deep tower.
History: v1.1.1 deeper body, pins; v1.4.0 15 mm bridge, 20 degree overhang, fin; v1.5.0 Bambu's shape (no pins, no fin, no
base, 10 mm bands).
"""
import math

from .mesh import Mesh

BAND_H = 10.0
Y0, Y1 = 0.0, 10.0
MAX_BANDS = 15

# left overhang (T2): (angle from horizontal, slant length), from the band bottom up; the top-left corner is x 0
LIP = (30.0, 0.6 / math.cos(math.radians(30.0)))
OVERHANG = (LIP, (60.0, 4.1), (45.0, 4.0), (30.0, 3.0), (25.0, 2.0))
# slot (T3)
FLOOR_Z, ROOF_Z, SLOT_X1 = 4.7, 9.2, 33.489
SLANT_X5, SLANT = 10.989, 1.5                  # left end x = SLANT_X5 + SLANT (y - 5)
INCLINE_X, INCLINE = 8.489, 0.9                # z = FLOOR_Z + INCLINE (INCLINE_X - x)
# hole, neck, cone (T4, T5)
HOLE_X, HOLE_Z, HOLE_R = 38.53, 5.70, 3.50
NECK_Z, NECK_R = 2.60, 2.005
NECK_FLOOR = 0.991
FILLET_R = 0.25
CONE_X, CONE_Y, CONE_BASE_R, CONE_TOP = 38.529, 5.0, 1.188, 8.693
CONE_SIDES = 36
ARC_STEP = math.radians(5.0)
# right side (T6): the profile at y = 5, from the band bottom up, and the round end in plan
RIGHT = [(40.589, 0.0), (41.096, 0.386), (41.366, 1.104), (41.535, 1.438), (41.728, 1.753), (41.946, 2.044), (42.183, 2.307),
         (42.435, 2.543), (42.694, 2.753), (42.946, 2.933), (43.449, 3.279), (43.875, 3.604), (44.130, 3.861), (44.311, 4.150),
         (44.402, 4.372), (44.448, 4.559), (44.477, 4.764), (44.487, 4.976), (44.481, 5.195), (44.449, 5.505), (44.390, 5.851),
         (44.299, 6.241), (44.174, 6.668), (44.012, 7.126), (43.814, 7.601), (43.578, 8.077), (43.303, 8.538), (42.986, 8.968),
         (42.616, 9.354), (42.185, 9.674), (41.688, 9.896), (41.194, 9.991), (40.985, 10.0)]
ROUND_X, ROUND_Y, ROUND_R = 39.986, 5.0, 5.0
# grooves (T8)
GROOVE = 0.4
# number (T7)
LABEL_BOX = (20.589, 29.994, 0.607, 4.273)     # x0, x1, z0, z1 in the band
DIGIT_W, DIGIT_H, STROKE, DIGIT_GAP = 2.4, 3.6, 0.6, 0.9
FACE_MARGIN = 0.2                              # least room left of the first and right of the last digit, inside the box
CUT_DEPTH = 0.6
SEG_EXT = 0.15                                 # vertical segments reach this far into the horizontal ones
SEGMENTS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc",
            "8": "abcdefg", "9": "abcdfg"}
STRIP = 0.2                                    # each band from the second reaches this far down into the band below


class CalibrationError(Exception):
    pass


def _r(v):
    return round(v + 0.0, 6)


# ---- shells ------------------------------------------------------------------------------------
class _Shells:
    """Collects closed shells in one Mesh. Refuses a shell that shares a vertex with an earlier one."""

    def __init__(self, name):
        self.mesh = Mesh(name)
        self.seen = set()
        self.n = 0

    # _add, box, prism and cylinder are unchanged since 1.4.0: the flow, PA, MVS and tolerance jobs build with them, and
    # their files stay byte for byte the same.
    def _add(self, pts, tris):
        keys = [tuple(p) for p in pts]
        clash = [k for k in keys if k in self.seen]
        if clash:
            raise CalibrationError("internal: shell %d shares vertex %s with an earlier shell" % (self.n, clash[0]))
        ids = [self.mesh.vertex(*k) for k in keys]
        self.seen.update(keys)
        for a, b, c in tris:
            self.mesh.triangle(ids[a], ids[b], ids[c])
        self.n += 1

    def _add_rounded(self, pts, tris):
        """_add for the 1.5.0 shapes: coordinates rounded to 1e-6, and a shell may not repeat a vertex."""
        keys = [tuple(_r(c) for c in p) for p in pts]
        if len(set(keys)) != len(keys):
            raise CalibrationError("internal: shell %d repeats a vertex" % self.n)
        self._add(keys, tris)

    def box(self, x0, x1, y0, y1, z0, z1):
        p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        t = [(0, 2, 1), (0, 3, 2),         # bottom, normal -z
             (4, 5, 6), (4, 6, 7),         # top
             (0, 1, 5), (0, 5, 4),         # front, normal -y
             (2, 3, 7), (2, 7, 6),         # back
             (3, 0, 4), (3, 4, 7),         # left
             (1, 2, 6), (1, 6, 5)]         # right
        self._add(p, t)

    def prism(self, poly, y0, y1):
        """poly: simple polygon in (x, z), counter-clockwise seen from the front (x right, z up). Extruded from y0 to y1."""
        n = len(poly)
        pts = [(x, y0, z) for x, z in poly] + [(x, y1, z) for x, z in poly]
        tris = []
        for a, b, c in _ear_clip(poly):
            tris.append((a, b, c))                          # front face, normal -y
            tris.append((n + a, n + c, n + b))              # back face, normal +y
        for i in range(n):
            j = (i + 1) % n
            tris.append((i, n + i, n + j))                  # side quad, outward on the right of the edge
            tris.append((i, n + j, j))
        self._add(pts, tris)

    def cylinder(self, cx, cy, z0, z1, r, sides):
        pts = [(cx, cy, z0), (cx, cy, z1)]
        for i in range(sides):
            a = 2.0 * math.pi * i / sides
            pts.append((round(cx + r * math.cos(a), 6), round(cy + r * math.sin(a), 6), z0))
            pts.append((round(cx + r * math.cos(a), 6), round(cy + r * math.sin(a), 6), z1))
        tris = []
        for i in range(sides):
            j = (i + 1) % sides
            b0, t0, b1, t1 = 2 + 2 * i, 3 + 2 * i, 2 + 2 * j, 3 + 2 * j
            tris += [(0, b1, b0), (1, t0, t1), (b0, b1, t1), (b0, t1, t0)]
        self._add(pts, tris)

    # ---- 1.5.0 shapes ----
    def section(self, loops, tris2d, y0, y1, dz=0.0):
        """A shell from a plane section: loops[0] the outer loop (counter-clockwise seen from the front, x right, z up), the
        others holes (clockwise); tris2d triangles of the section as (loop, index) pairs. Extruded from y0 to y1."""
        flat = [p for lp in loops for p in lp]
        base = []
        o = 0
        for lp in loops:
            base.append(o)
            o += len(lp)
        n = len(flat)
        pts = [(x, y0, z + dz) for x, z in flat] + [(x, y1, z + dz) for x, z in flat]

        def gid(li, i):
            return base[li] + i
        tris = []
        for a, b, c in tris2d:
            ga, gb, gc = gid(*a), gid(*b), gid(*c)
            tris.append((ga, gb, gc))                       # front face, normal -y
            tris.append((n + ga, n + gc, n + gb))           # back face, normal +y
        for li, lp in enumerate(loops):
            m = len(lp)
            for i in range(m):
                a, b = gid(li, i), gid(li, (i + 1) % m)
                tris.append((a, n + a, n + b))              # side quad, outward on the right of the edge
                tris.append((a, n + b, b))
        self._add_rounded(pts, tris)

    def convex(self, planes, box):
        """The convex body {p: n . p <= d for every (n, d)} inside the box (x0, x1, y0, y1, z0, z1)."""
        pts, tris = _convex_hull_of_planes(planes, box)
        self._add_rounded(pts, tris)

    def cone(self, cx, cy, z0, r0, z1, sides):
        """A cone: base circle radius r0 at z0, apex at z1."""
        pts = [(cx, cy, z0), (cx, cy, z1)]
        for i in range(sides):
            a = 2.0 * math.pi * i / sides
            pts.append((cx + r0 * math.cos(a), cy + r0 * math.sin(a), z0))
        tris = []
        for i in range(sides):
            j = (i + 1) % sides
            tris += [(0, 2 + j, 2 + i), (1, 2 + i, 2 + j)]
        self._add_rounded(pts, tris)

    def prism_z(self, poly, z0, z1):
        """poly: simple polygon in (x, y), counter-clockwise seen from above. Extruded from z0 to z1."""
        n = len(poly)
        pts = [(x, y, z0) for x, y in poly] + [(x, y, z1) for x, y in poly]
        tris = []
        for a, b, c in _ear_clip(poly):
            tris.append((a, c, b))                          # bottom, normal -z
            tris.append((n + a, n + b, n + c))              # top
        for i in range(n):
            j = (i + 1) % n
            tris.append((i, j, n + j))
            tris.append((i, n + j, n + i))
        self._add_rounded(pts, tris)

    def prism_x(self, poly, x0, x1):
        """poly: simple polygon in (y, z), counter-clockwise seen from +x (y right, z up). Extruded from x0 to x1."""
        n = len(poly)
        pts = [(x0, y, z) for y, z in poly] + [(x1, y, z) for y, z in poly]
        tris = []
        for a, b, c in _ear_clip(poly):
            tris.append((a, c, b))                          # face at x0, normal -x
            tris.append((n + a, n + b, n + c))              # face at x1
        for i in range(n):
            j = (i + 1) % n
            tris.append((i, j, n + j))
            tris.append((i, n + j, n + i))
        self._add_rounded(pts, tris)


# ---- 2D helpers ----------------------------------------------------------------------------------
def _area2(poly):
    return sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in range(len(poly)))


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _ear_clip(poly):
    """Triangles (index triples) of a simple counter-clockwise polygon. Unchanged since 1.4.0 (see _Shells)."""
    if _area2(poly) <= 0:
        raise CalibrationError("internal: polygon is not counter-clockwise")
    idx = list(range(len(poly)))
    out = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= -1e-12 and cross(b, c, p) >= -1e-12 and cross(c, a, p) >= -1e-12

    guard = 0
    while len(idx) > 3:
        guard += 1
        if guard > 10000:
            raise CalibrationError("internal: polygon cannot be triangulated")
        for k in range(len(idx)):
            ia, ib, ic = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = poly[ia], poly[ib], poly[ic]
            if cross(a, b, c) <= 1e-12:
                continue
            if any(inside(poly[j], a, b, c) for j in idx if j not in (ia, ib, ic)):
                continue
            out.append((ia, ib, ic))
            idx.pop(k)
            break
        else:
            raise CalibrationError("internal: polygon cannot be triangulated")
    out.append((idx[0], idx[1], idx[2]))
    return out


def _ear_clip_ids(idx, pts):
    """Ear clipping of the counter-clockwise polygon pts[idx[0]], pts[idx[1]], ... An index may appear twice (a bridge to a
    hole); a point at the same place as a corner never blocks an ear."""
    idx = list(idx)
    out = []

    def inside(p, a, b, c):
        return _cross(a, b, p) >= -1e-12 and _cross(b, c, p) >= -1e-12 and _cross(c, a, p) >= -1e-12

    guard = 0
    while len(idx) > 3:
        guard += 1
        if guard > 100000:
            raise CalibrationError("internal: polygon cannot be triangulated")
        n = len(idx)
        reflex = {idx[k] for k in range(n) if _cross(pts[idx[k - 1]], pts[idx[k]], pts[idx[(k + 1) % n]]) <= 1e-12}
        for k in range(n):
            ia, ib, ic = idx[k - 1], idx[k], idx[(k + 1) % n]
            a, b, c = pts[ia], pts[ib], pts[ic]
            if _cross(a, b, c) <= 1e-12:
                continue
            corners = (a, b, c)
            if any(inside(pts[j], a, b, c) for j in reflex if j not in (ia, ib, ic) and pts[j] not in corners):
                continue
            out.append((ia, ib, ic))
            idx.pop(k)
            break
        else:
            raise CalibrationError("internal: polygon cannot be triangulated")
    out.append((idx[0], idx[1], idx[2]))
    return out


def _bridge(outer_ids, hole_ids, pts):
    """Join a clockwise hole to the counter-clockwise outer index list by a bridge from the hole's rightmost point (Eberly)."""
    m = max(hole_ids, key=lambda i: (pts[i][0], -pts[i][1]))
    mx, my = pts[m]
    best = None
    n = len(outer_ids)
    for k in range(n):
        i, j = outer_ids[k], outer_ids[(k + 1) % n]
        (x1, y1), (x2, y2) = pts[i], pts[j]
        if (y1 - my) * (y2 - my) > 0 or y1 == y2:
            continue
        x = x1 + (my - y1) * (x2 - x1) / (y2 - y1)
        if x < mx - 1e-12:
            continue
        if best is None or x < best[0]:
            best = (x, k)
    if best is None:
        raise CalibrationError("internal: no bridge for a hole")
    x, k = best
    i, j = outer_ids[k], outer_ids[(k + 1) % n]
    pk = k if pts[i][0] >= pts[j][0] else (k + 1) % n
    p = pts[outer_ids[pk]]
    tri = ((mx, my), (x, my), p)
    if _cross(*tri) < 0:
        tri = ((mx, my), p, (x, my))
    cand = []
    for kk in range(n):
        q = pts[outer_ids[kk]]
        if kk == pk or q == p:
            continue
        prev, nxt = pts[outer_ids[kk - 1]], pts[outer_ids[(kk + 1) % n]]
        if _cross(prev, q, nxt) > 1e-12:
            continue                                        # only reflex points can hide the bridge
        a, b, c = tri
        if _cross(a, b, q) >= -1e-12 and _cross(b, c, q) >= -1e-12 and _cross(c, a, q) >= -1e-12:
            ang = abs(math.atan2(q[1] - my, q[0] - mx))
            cand.append((ang, math.hypot(q[0] - mx, q[1] - my), kk))
    if cand:
        pk = min(cand)[2]
    hm = hole_ids.index(m)
    hole = hole_ids[hm:] + hole_ids[:hm + 1]
    return outer_ids[:pk + 1] + hole + outer_ids[pk:]


def _triangulate(loops):
    """Triangles of a section with holes, as ((loop, index), ...) triples."""
    pts, ids = [], []
    for li, lp in enumerate(loops):
        ids.append(list(range(len(pts), len(pts) + len(lp))))
        pts += [tuple(p) for p in lp]
    back = {}
    for li, lst in enumerate(ids):
        for i, g in enumerate(lst):
            back[g] = (li, i)
    merged = ids[0]
    for h in sorted(ids[1:], key=lambda h: -max(pts[i][0] for i in h)):
        merged = _bridge(merged, h, pts)
    return [tuple(back[g] for g in t) for t in _ear_clip_ids(merged, pts)]


# ---- convex bodies ---------------------------------------------------------------------------------
def _convex_hull_of_planes(planes, box):
    x0, x1, y0, y1, z0, z1 = box
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [[v[0], v[3], v[2], v[1]], [v[4], v[5], v[6], v[7]], [v[0], v[1], v[5], v[4]], [v[2], v[3], v[7], v[6]],
             [v[3], v[0], v[4], v[7]], [v[1], v[2], v[6], v[5]]]
    for nrm, d in planes:
        def f(p):
            return nrm[0] * p[0] + nrm[1] * p[1] + nrm[2] * p[2] - d
        new, cap = [], []
        for face in faces:
            out = []
            for i in range(len(face)):
                p, q = face[i], face[(i + 1) % len(face)]
                fp, fq = f(p), f(q)
                if fp <= 1e-9:
                    out.append(p)
                    if abs(fp) <= 1e-9:
                        cap.append(p)
                if (fp < -1e-9 and fq > 1e-9) or (fp > 1e-9 and fq < -1e-9):
                    a, b = (p, q) if p < q else (q, p)
                    fa, fb = f(a), f(b)
                    t = fa / (fa - fb)
                    x = tuple(_r(a[k] + t * (b[k] - a[k])) for k in range(3))
                    out.append(x)
                    cap.append(x)
            if len(out) >= 3:
                new.append(out)
        cap = list(dict.fromkeys(tuple(_r(c) for c in p) for p in cap))
        if len(cap) >= 3:
            cx = [sum(p[k] for p in cap) / len(cap) for k in range(3)]
            u = [cap[0][k] - cx[k] for k in range(3)]
            w = [nrm[1] * u[2] - nrm[2] * u[1], nrm[2] * u[0] - nrm[0] * u[2], nrm[0] * u[1] - nrm[1] * u[0]]
            cap.sort(key=lambda p: math.atan2(sum((p[k] - cx[k]) * w[k] for k in range(3)), sum((p[k] - cx[k]) * u[k] for k in range(3))))
            new.append(cap)
        faces = new
    pts, index, tris = [], {}, []
    for face in faces:
        ids = []
        for p in face:
            k = tuple(_r(c) for c in p)
            if k not in index:
                index[k] = len(pts)
                pts.append(k)
            if not ids or ids[-1] != index[k]:
                ids.append(index[k])
        if len(ids) > 1 and ids[0] == ids[-1]:
            ids.pop()
        for i in range(1, len(ids) - 1):
            tris.append((ids[0], ids[i], ids[i + 1]))
    return pts, tris


# ---- geometry ----------------------------------------------------------------------------------
def band_bottom(k):
    """z of the bottom of band k (1 = lowest, hottest)."""
    return BAND_H * (k - 1)


def tower_height(n):
    return BAND_H * n


def label_center(k):
    """(x, z) of the centre of the number of band k."""
    return (LABEL_BOX[0] + LABEL_BOX[1]) / 2.0, band_bottom(k) + (LABEL_BOX[2] + LABEL_BOX[3]) / 2.0


def _left_profile():
    """(x, z) of the left side, from the band top down to the band bottom."""
    pts = [(0.0, BAND_H)]
    x, z = 0.0, sum(L * math.sin(math.radians(a)) for a, L in OVERHANG)
    pts.append((0.0, z))
    for a, L in reversed(OVERHANG):
        x += L * math.cos(math.radians(a))
        z -= L * math.sin(math.radians(a))
        pts.append((x, z))
    pts[-1] = (pts[-1][0], 0.0)
    return [(_r(x), _r(z)) for x, z in pts]


def _arc(cx, cz, r, a0, a1):
    """Points on a circle from angle a0 to a1 (radians, either direction), both ends included."""
    n = max(1, int(math.ceil(abs(a1 - a0) / ARC_STEP)))
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cz + r * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def _hole_outline():
    """The hole and neck, counter-clockwise (the empty side on the left)."""
    d = HOLE_Z - NECK_Z
    A, Bq = HOLE_R + FILLET_R, NECK_R + FILLET_R
    fz = NECK_Z + (Bq * Bq - A * A + d * d) / (2 * d)          # fillet centres: |F - hole| = A, |F - neck| = B
    fdx = math.sqrt(Bq * Bq - (fz - NECK_Z) ** 2)
    out = []
    for side in (1, -1):
        fx = HOLE_X + side * fdx
        t_hole = math.atan2(fz - HOLE_Z, fx - HOLE_X)          # touch points seen from each centre
        t_neck = math.atan2(fz - NECK_Z, fx - HOLE_X)
        t_f_neck = math.atan2(NECK_Z - fz, HOLE_X - fx)
        t_f_hole = math.atan2(HOLE_Z - fz, HOLE_X - fx)
        out.append((fx, t_hole, t_neck, t_f_neck, t_f_hole))
    (fxr, th_r, tn_r, tfn_r, tfh_r), (fxl, th_l, tn_l, tfn_l, tfh_l) = out
    floor_a = math.asin((NECK_FLOOR - NECK_Z) / NECK_R)        # negative
    pts = []
    pts += _arc(HOLE_X, NECK_Z, NECK_R, floor_a, tn_r)          # right side of the neck, up
    # right fillet: clockwise around its centre, from the neck touch point to the hole touch point
    a0, a1 = tfn_r, tfh_r
    if a1 > a0:
        a1 -= 2 * math.pi
    pts += _arc(fxr, fz, FILLET_R, a0, a1)[1:]
    b0, b1 = th_r, th_l
    if b1 < b0:
        b1 += 2 * math.pi
    pts += _arc(HOLE_X, HOLE_Z, HOLE_R, b0, b1)[1:]             # over the top, counter-clockwise
    a0, a1 = tfh_l, tfn_l
    if a1 > a0:
        a1 -= 2 * math.pi
    pts += _arc(fxl, fz, FILLET_R, a0, a1)[1:]
    c0, c1 = tn_l, math.pi - floor_a
    if c1 < c0:
        c1 += 2 * math.pi
    pts += _arc(HOLE_X, NECK_Z, NECK_R, c0, c1)[1:]
    pts[-1] = (pts[-1][0], NECK_FLOOR)
    pts[0] = (pts[0][0], NECK_FLOOR)
    return [(_r(x), _r(z)) for x, z in pts]


_SECTION = {}


def _section(first):
    """(loops, triangles) of the band section at y = 5 with the slot cut out as wide as it is at the front. Cached."""
    if first in _SECTION:
        return _SECTION[first]
    left = _left_profile()                                      # top-left corner down to the bottom-left corner
    outer = list(RIGHT)
    if not first:
        outer = [(left[-1][0], -STRIP), (RIGHT[0][0], -STRIP)] + outer
    else:
        outer = [(left[-1][0], 0.0)] + outer
    outer += left[:-1] if first else left
    outer = [(_r(x), _r(z)) for x, z in outer]
    xi_top = INCLINE_X - (ROOF_Z - FLOOR_Z) / INCLINE
    slot = [(INCLINE_X, FLOOR_Z), (xi_top, ROOF_Z), (SLOT_X1, ROOF_Z), (SLOT_X1, FLOOR_Z)]     # clockwise
    hole = list(reversed(_hole_outline()))                                                    # clockwise
    loops = [outer, slot, hole]
    if _area2(outer) <= 0 or _area2(slot) >= 0 or _area2(hole) >= 0:
        raise CalibrationError("internal: section loops are not oriented")
    _SECTION[first] = (loops, _triangulate(loops))
    return _SECTION[first]


def _slot_end_planes(z0):
    """The slanted left end of the slot (it fills the part of the front-wide slot left of x = SLANT_X5 + SLANT (y - 5)).
    It reaches 0.2 mm into the floor, the roof and the incline, so it overlaps the band and shares no vertex with it."""
    s = 1.0 / math.sqrt(1 + SLANT * SLANT)
    q = 1.0 / math.sqrt(1 + INCLINE * INCLINE)
    x_at_y0 = SLANT_X5 - 5.0 * SLANT
    return [((s, -SLANT * s, 0.0), x_at_y0 * s),                                       # x - 1.5 y <= x(y = 0)
            ((-INCLINE * q, 0.0, -q), -(z0 + FLOOR_Z + INCLINE * INCLINE_X - 0.2) * q)]  # above the incline, 0.2 into it


def body_mesh(n):
    sh = _Shells("Tower body")
    for k in range(1, n + 1):
        zb = band_bottom(k)
        loops, tris = _section(k == 1)
        sh.section(loops, tris, Y0, Y1, zb)
        zf, zr = zb + FLOOR_Z - 0.2, zb + ROOF_Z + 0.2
        sh.convex(_slot_end_planes(zb), (0.0, SLANT_X5 + 5.0 * SLANT, Y0, Y1, zf, zr))
        sink = 0.4
        sh.cone(CONE_X, CONE_Y, zb + NECK_FLOOR - sink, CONE_BASE_R + sink * (CONE_BASE_R / (CONE_TOP - NECK_FLOOR)), zb + CONE_TOP,
                CONE_SIDES)
    return sh.mesh.finish()


def trim_mesh(n):
    """The negative part: V-grooves along x on the front and back at every band joint (half grooves at the bottom and the
    top), and the corners outside the round right end."""
    sh = _Shells("Tower trim")
    top = tower_height(n)
    xa, xb = -0.5, 46.0
    out = 0.3                                                   # the cutter reaches this far outside the face
    for k in range(n + 1):
        z = band_bottom(k + 1)
        lo = z if k == 0 else z - GROOVE - out                 # half grooves at the bed and at the top
        hi = z if k == n else z + GROOVE + out
        for face, inward in ((Y0, 1.0), (Y1, -1.0)):           # the face loses the triangle |y - face| < GROOVE - |z - joint|
            tri = [(face - inward * out, lo), (face + inward * GROOVE, z), (face - inward * out, hi)]
            tri = [(_r(y), _r(zz)) for y, zz in tri]
            if _area2(tri) < 0:
                tri.reverse()
            sh.prism_x(tri, xa, xb)
    # round end: the part right of x = ROUND_X that is outside the R 5 cylinder, one C-shaped prism
    m = int(math.ceil(math.pi / ARC_STEP))
    arc = [(ROUND_X + ROUND_R * math.sin(math.pi * i / m), ROUND_Y - ROUND_R * math.cos(math.pi * i / m)) for i in range(m + 1)]
    poly = arc + [(ROUND_X, Y1 + 1.0), (xb, Y1 + 1.0), (xb, Y0 - 1.0), (ROUND_X, Y0 - 1.0)]
    poly = [(_r(x), _r(y)) for x, y in poly]
    if _area2(poly) < 0:
        poly.reverse()
    sh.prism_z(poly, 0.0, top)
    return sh.mesh.finish()


def digit_cells(text):
    """[(digit char, x0)] left edges of the digit cells, the number centred in the number box."""
    width = len(text) * DIGIT_W + (len(text) - 1) * DIGIT_GAP
    box_w = LABEL_BOX[1] - LABEL_BOX[0]
    if width > box_w - 2 * FACE_MARGIN:
        raise CalibrationError("the number %s is too wide for the number box" % text)
    x = (LABEL_BOX[0] + LABEL_BOX[1]) / 2.0 - width / 2.0
    out = []
    for ch in text:
        out.append((ch, _r(x)))
        x += DIGIT_W + DIGIT_GAP
    return out


def segment_boxes(ch, x0, zc):
    """The cut boxes (x0, x1, z0, z1) of one 7-segment digit centred on height zc. Letters a..g as on a 7-segment display."""
    h = STROKE
    top, bot = zc + DIGIT_H / 2.0, zc - DIGIT_H / 2.0
    xr = x0 + DIGIT_W
    rows = {"a": (top - h, top), "g": (zc - h / 2.0, zc + h / 2.0), "d": (bot, bot + h)}
    up = (zc + h / 2.0 - SEG_EXT, top - h + SEG_EXT)
    lo = (bot + h - SEG_EXT, zc - h / 2.0 + SEG_EXT)
    cols = {"f": (x0, x0 + h, up), "b": (xr - h, xr, up), "e": (x0, x0 + h, lo), "c": (xr - h, xr, lo)}
    boxes = []
    for s in SEGMENTS[ch]:
        if s in rows:
            boxes.append((x0, xr, rows[s][0], rows[s][1]))
        else:
            a, b, (z0, z1) = cols[s]
            boxes.append((a, b, z0, z1))
    return boxes


def label_mesh(temp, k):
    sh = _Shells("Label %d" % temp)
    _xc, zc = label_center(k)
    for ch, x0 in digit_cells(str(int(temp))):
        for (xa, xb, za, zb_) in segment_boxes(ch, x0, zc):
            sh.box(_r(xa), _r(xb), Y0 - 0.3, Y0 + CUT_DEPTH, _r(za), _r(zb_))
    return sh.mesh.finish()


ROTATIONS = (0, 90, 180, 270)


def rotate_z(mesh, degrees):
    """Turn a mesh about the z axis by 0, 90, 180 or 270 degrees, counter-clockwise seen from above. Exact: coordinates are
    swapped and negated, never multiplied by a sine. 0.0 - v keeps a zero coordinate at +0 (the 3MF writer would print -0)."""
    if degrees not in ROTATIONS:
        raise CalibrationError("rotate must be 0, 90, 180 or 270")
    v = mesh.v
    for i in range(0, len(v), 3):
        x, y = v[i], v[i + 1]
        if degrees == 90:
            v[i], v[i + 1] = 0.0 - y, x
        elif degrees == 180:
            v[i], v[i + 1] = 0.0 - x, 0.0 - y
        elif degrees == 270:
            v[i], v[i + 1] = y, 0.0 - x
    return mesh


def build_tower(temps):
    """temps: nozzle temperatures, band 1 (bottom) first. Returns (body Mesh, [(temp, label Mesh)]). The trim is trim_mesh(n)."""
    if not 1 <= len(temps) <= MAX_BANDS:
        raise CalibrationError("the tower has %d bands; 1 to %d are supported" % (len(temps), MAX_BANDS))
    return body_mesh(len(temps)), [(t, label_mesh(t, k)) for k, t in enumerate(temps, 1)]


def temperatures(center=None, plus_minus=None, start=None, end=None, step=5):
    """Band temperatures, highest first. Either center +- plus_minus, or start and end. step is a positive whole number."""
    step = abs(int(step))
    if step < 1:
        raise CalibrationError("step must be at least 1")
    if center is not None:
        hi, lo = int(center) + int(plus_minus), int(center) - int(plus_minus)
    else:
        hi, lo = max(int(start), int(end)), min(int(start), int(end))
    if (hi - lo) % step:
        raise CalibrationError("the range %d to %d is not a whole number of %d C steps. Change the range or the step." % (lo, hi, step))
    temps = list(range(hi, lo - 1, -step))
    return temps
