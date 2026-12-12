#!/usr/bin/env python3
"""Calibration tower features (1.5.0: Bambu Studio's tower shape, redrawn): the finished shape probed against target numbers
T1-T8 measured on Bambu Studio's tower and written out below (left overhang, tapered bridge slot, hole and cone, round right
end, band grooves, number box); every shell closed and outward for 1 to 15 bands, no shared vertices; digit labels for several
3-digit ranges; the brim and seam object settings per material class, and job values that win; the 15-band tower.
Run: python3 -I tests/test_tower_features.py"""
import json, math, os, sys, tempfile, zipfile
import xml.etree.ElementTree as ET
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, H)
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf.job import load_job
from bambu3mf import package, calibration as cal, validate, summary

fails = []
count = [0]


def check(name, cond, extra=""):
    count[0] += 1
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


# ---- geometry, measured from the finished mesh ------------------------------------------------
def verts(m):
    return [(m.v[i], m.v[i + 1], m.v[i + 2]) for i in range(0, len(m.v), 3)]


def tris(m):
    v = verts(m)
    return [(v[m.t[i]], v[m.t[i + 1]], v[m.t[i + 2]]) for i in range(0, len(m.t), 3)]


def shells(m):
    """Connected components: [(vertex list, triangle list)]."""
    parent = list(range(len(m.v) // 3))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for i in range(0, len(m.t), 3):
        r = find(m.t[i])
        for j in (1, 2):
            parent[find(m.t[i + j])] = r
    v = verts(m)
    out = {}
    for i in range(0, len(m.t), 3):
        r = find(m.t[i])
        e = out.setdefault(r, (set(), []))
        e[0].update(m.t[i:i + 3])
        e[1].append(tuple(v[k] for k in m.t[i:i + 3]))
    return [([v[k] for k in sorted(ids)], t) for ids, t in out.values()]


def bbox(pts):
    return tuple(min(p[i] for p in pts) for i in range(3)), tuple(max(p[i] for p in pts) for i in range(3))


def ray_x_hits(t_list, y, z):
    """x of every crossing of the line (y, z) = const with the triangles, with the x sign of the normal."""
    out = []
    for a, b, c in t_list:
        u = [b[i] - a[i] for i in range(3)]
        w = [c[i] - a[i] for i in range(3)]
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        if abs(n[0]) < 1e-12:
            continue
        s = []
        for p, q in ((a, b), (b, c), (c, a)):
            s.append((q[1] - p[1]) * (z - p[2]) - (q[2] - p[2]) * (y - p[1]))
        if all(x > 0 for x in s) or all(x < 0 for x in s):
            x = a[0] - (n[1] * (y - a[1]) + n[2] * (z - a[2])) / n[0]
            out.append((x, 1 if n[0] > 0 else -1))
    return sorted(out)


def solid_spans(shell_list, y, z):
    """Merged x intervals that are inside any shell, on the line (y, z)."""
    spans = []
    for _v, t in shell_list:
        hits = ray_x_hits(t, y, z)
        xs = []
        for x, _s in hits:                                    # a shared diagonal can report one crossing twice
            if not xs or x - xs[-1] > 1e-7:
                xs.append(x)
        spans += [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1] + 1e-9:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


# 1.5.0: the target is Bambu Studio's own tower (Resources/calib/temperature_tower in the app), measured in plane sections for
# this release (T1-T8 below). The numbers are written out here, not taken from the module. The finished shape is what the slicer prints: the union of the body shells minus
# the negative parts (the trim: band grooves and the round right end; the labels). Tolerance 0.05 mm on the Y = 5 section and
# for flat features, 0.10 mm for curved features off Y = 5: a probe 0.05 (0.10) inside the target outline must be solid and
# a probe the same distance outside must be empty.
B = 10.0                                                        # band height (T1)
TOL, TOL_CURVED = 0.05, 0.10
JIT = (1.3e-7, 2.9e-7)                                          # probes never sit exactly on an edge of a triangle


class Solid:
    """Point-in-part test for one finished tower: inside a body shell and inside no negative shell."""

    def __init__(self, body, negatives):
        self.pos = [self._prep(t) for _v, t in shells(body)]
        self.neg = [self._prep(t) for m in negatives for _v, t in shells(m)]

    @staticmethod
    def _prep(t_list):
        lo, hi = bbox([p for tri in t_list for p in tri])
        return lo, hi, t_list

    @staticmethod
    def _inside(sh, p):
        lo, hi, t_list = sh
        if not all(lo[i] - 1e-9 <= p[i] <= hi[i] + 1e-9 for i in range(3)):
            return False
        y, z = p[1] + JIT[0], p[2] + JIT[1]
        n = 0
        for a, b, c in t_list:                                  # ray along +x
            s = []
            for u, w in ((a, b), (b, c), (c, a)):
                s.append((w[1] - u[1]) * (z - u[2]) - (w[2] - u[2]) * (y - u[1]))
            if not (all(v > 0 for v in s) or all(v < 0 for v in s)):
                continue
            ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            wx, wy, wz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            nx, ny, nz = uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx
            if abs(nx) < 1e-12:
                continue
            x = a[0] - (ny * (y - a[1]) + nz * (z - a[2])) / nx
            if x > p[0]:
                n += 1
        return n % 2 == 1

    def __call__(self, p):
        return any(self._inside(s, p) for s in self.pos) and not any(self._inside(s, p) for s in self.neg)


def edge(tag, solid, inner, outer):
    """inner must be solid, outer must be empty."""
    a, b = solid(inner), solid(outer)
    check(tag, a and not b, "inner %s solid %s, outer %s solid %s" % (tuple(round(c, 3) for c in inner), a, tuple(round(c, 3) for c in outer), b))


def outline(tag, solid, pts, y, z0, solid_right, tol=TOL, skip=lambda x, z: False):
    """Probe both sides of every segment of a polyline in the plane Y = y (points (x, z) from the band bottom z0) at its middle."""
    n = 0
    for (x1, z1), (x2, z2) in zip(pts, pts[1:]):
        dx, dz = x2 - x1, z2 - z1
        ln = math.hypot(dx, dz)
        if ln < 0.15:
            continue
        nx, nz = (dz / ln, -dx / ln) if solid_right else (-dz / ln, dx / ln)    # the solid side
        mx, mz = (x1 + x2) / 2, (z1 + z2) / 2
        if skip(mx, mz):
            continue
        edge("%s: segment (%.3f, %.3f)-(%.3f, %.3f)" % (tag, x1, z1, x2, z2), solid,
             (mx + nx * tol, y, z0 + mz + nz * tol), (mx - nx * tol, y, z0 + mz - nz * tol))
        n += 1
    return n


LEFT = [(9.889, 0.0), (9.289, 0.346), (7.239, 3.897), (4.411, 6.725), (1.813, 8.225), (0.0, 9.071), (0.0, 10.0)]     # T2, walking up
HOLE = [(39.717, 0.991), (39.950, 1.193), (40.150, 1.428), (40.310, 1.691), (40.429, 1.976), (40.502, 2.275), (40.524, 2.495),
        (40.538, 2.670), (40.600, 2.835), (40.696, 2.950), (41.036, 3.258), (41.319, 3.588), (41.564, 3.958), (41.763, 4.361),
        (41.907, 4.787), (41.996, 5.224), (42.029, 5.660), (42.006, 6.095), (41.928, 6.533), (41.794, 6.962), (41.605, 7.369),
        (41.367, 7.746), (41.091, 8.085), (40.779, 8.380), (40.422, 8.643), (40.029, 8.862), (39.468, 9.072), (38.881, 9.182),
        (38.282, 9.191), (37.691, 9.098), (37.125, 8.906), (36.599, 8.620), (36.130, 8.249), (35.731, 7.803), (35.414, 7.296),
        (35.188, 6.742), (35.059, 6.158), (35.032, 5.560), (35.107, 4.966), (35.282, 4.394), (35.551, 3.860), (35.908, 3.380),
        (36.406, 2.906), (36.496, 2.755), (36.520, 2.670), (36.556, 2.275), (36.629, 1.976), (36.748, 1.691), (36.908, 1.428),
        (37.108, 1.193), (37.341, 0.991)]                                                                                # T4, void on the left
BULGE = [(41.096, 0.386), (41.366, 1.104), (41.535, 1.438), (41.728, 1.753), (41.946, 2.044), (42.183, 2.307), (42.435, 2.543),
         (42.694, 2.753), (42.946, 2.933), (43.449, 3.279), (43.875, 3.604), (44.130, 3.861), (44.311, 4.150), (44.402, 4.372),
         (44.448, 4.559), (44.477, 4.764), (44.487, 4.976), (44.481, 5.195), (44.449, 5.505), (44.390, 5.851), (44.299, 6.241),
         (44.174, 6.668), (44.012, 7.126), (43.814, 7.601), (43.578, 8.077), (43.303, 8.538), (42.986, 8.968), (42.616, 9.354),
         (42.185, 9.674), (41.688, 9.896), (41.194, 9.991)]                                                                 # T6, walking up


def cone_r(z):                                                   # T5
    return 1.188 - 0.1544 * (z - 0.991)


def round_end(y):                                                # T6 in plan: the vertical R 5 mm cylinder at X 39.986, Y 5
    return 39.986 + math.sqrt(25.0 - (y - 5.0) ** 2)


def shell_volumes(shell_list):
    """Signed volume of each shell: > 0 when its faces point outward."""
    out = []
    for _v, t_list in shell_list:
        s = 0.0
        for a, b, c in t_list:
            s += a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])
        out.append(s / 6.0)
    return out


# every band count: each part closed, every shell outward (one inside-out shell would leave the whole-mesh checks clean)
for n in range(1, cal.MAX_BANDS + 1):
    body, labels = cal.build_tower([200 + 5 * i for i in range(n)][::-1])
    trim = cal.trim_mesh(n)
    bad = []
    for m in [body, trim] + [l for _t, l in labels]:
        sl = shells(m)
        vols = shell_volumes(sl)
        keys = verts(m)
        if m.edge_report() != (0, 0, 0) or m.degenerate() or min(vols) <= 0 \
                or len({tuple(round(c, 5) for c in p) for p in keys}) != len(keys):
            bad.append((m.name, m.edge_report(), min(vols)))
    check("%d band(s): body, trim and labels closed, every shell outward (%d body shells), no shared vertex" % (n, len(shells(body))),
          not bad and len(shells(body)) == 3 * n, bad[:2])
sl = shells(cal.build_tower([220])[0])
flipped = [(v, [(a, c, b) for a, b, c in t]) if i == 1 else (v, t) for i, (v, t) in enumerate(sl)]
check("teeth: one inside-out shell is found by the per-shell volume check",
      min(shell_volumes(sl)) > 0 and min(shell_volumes(flipped)) < 0 and sum(shell_volumes(flipped)) > 0)

for temps in ([230, 225, 220, 215, 210], [240], [300 - 5 * i for i in range(15)]):
    n = len(temps)
    body, labels = cal.build_tower(temps)
    trim = cal.trim_mesh(n)
    tag = "%d bands" % n
    for m in [body, trim] + [l for _t, l in labels]:
        check("%s: %s is closed manifold, no degenerate triangle, positive volume" % (tag, m.name),
              m.edge_report() == (0, 0, 0) and m.degenerate() == 0 and m.volume() > 0, m.edge_report())
    for m in (body, trim):
        keys = verts(m)
        check("%s: %s: no two vertices at one place (shells share no vertex), %d vertices" % (tag, m.name, len(keys)),
              len({tuple(round(c, 5) for c in p) for p in keys}) == len(keys))
    sl = shells(body)
    check("%s: %d body shells = (band, slot end, cone) per band" % (tag, len(sl)), len(sl) == 3 * n, len(sl))
    lo, hi = body.bbox()
    check("%s: T1 bounding box X 0 .. 44.487, Y 0 .. 10, Z 0 .. %d (no base plate)" % (tag, 10 * n),
          abs(lo[0]) <= TOL and abs(hi[0] - 44.487) <= TOL and abs(lo[1]) < 1e-9 and abs(hi[1] - 10.0) < 1e-9
          and abs(lo[2]) < 1e-9 and abs(hi[2] - B * n) < 1e-9, (lo, hi))
    S = Solid(body, [trim] + [l for _t, l in labels])
    bands = sorted({1, (n + 1) // 2, n})
    for k in bands:
        z0 = B * (k - 1)
        t = "%s band %d" % (tag, k)
        # T1 bed contact / band bottom: X 9.889 .. 40.589 at Y = 5
        edge("%s: T1 left end of the band bottom X 9.889" % t, S, (9.889 + 0.08, 5.0, z0 + 0.02), (9.889 - 0.12, 5.0, z0 + 0.02))
        # T2 left overhang
        outline("%s: T2 left overhang" % t, S, LEFT, 5.0, z0, solid_right=True)
        # T3 slot
        edge("%s: T3 floor z 4.700" % t, S, (22.0, 5.0, z0 + 4.7 - TOL), (22.0, 5.0, z0 + 4.7 + TOL))
        edge("%s: T3 roof underside z 9.200" % t, S, (22.0, 5.0, z0 + 9.2 + TOL), (22.0, 5.0, z0 + 9.2 - TOL))
        edge("%s: T3 roof 0.8 thick (solid at z 9.95)" % t, S, (22.0, 5.0, z0 + 9.95), (22.0, 5.0, z0 + 9.2 - TOL))
        edge("%s: T3 right end X 33.489" % t, S, (33.489 + TOL, 5.0, z0 + 7.0), (33.489 - TOL, 5.0, z0 + 7.0))
        for y, z in ((9.5, 6.0), (8.0, 7.0), (5.0, 7.0), (3.5, 8.0), (2.0, 8.5)):
            xs = 10.989 + 1.5 * (y - 5.0)
            d = TOL / math.cos(math.atan(1 / 1.5))                # along X, 0.05 from the slanted plane
            edge("%s: T3 slanted left end at Y %.1f is X %.3f" % (t, y, xs), S, (xs - d, y, z0 + z), (xs + d, y, z0 + z))
        for y, z in ((0.5, 6.5), (1.0, 6.0), (1.5, 7.0)):
            xi = 8.489 - (z - 4.7) / 0.9
            d = TOL / math.sin(math.atan(0.9))
            edge("%s: T3 front incline at Y %.1f z %.1f is X %.3f" % (t, y, z, xi), S, (xi - d, y, z0 + z), (xi + d, y, z0 + z))
        edge("%s: T3 span 15.000 at the back (left end X 18.489)" % t, S, (18.489 - 0.06, 9.99, z0 + 7.0), (18.489 + 0.06, 9.99, z0 + 7.0))
        # T4 hole, through: the Y = 5 outline (cone side excluded) and Y = 1.5
        outline("%s: T4 hole at Y 5" % t, S, HOLE, 5.0, z0, solid_right=True, skip=lambda x, z: z < 1.4)
        outline("%s: T4 hole at Y 1.5" % t, S, HOLE, 1.5, z0, solid_right=True)
        edge("%s: T4 neck floor z 0.991 (Y 1.5)" % t, S, (38.53, 1.5, z0 + 0.991 - TOL), (38.53, 1.5, z0 + 0.991 + TOL))
        # T5 cone
        for z in (1.5, 2.5, 5.5, 7.5):
            r = cone_r(z)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                edge("%s: T5 cone radius %.3f at z %.1f (%+d, %+d)" % (t, r, z, dx, dy), S,
                     (38.529 + dx * max(r - TOL, 0.0), 5.0 + dy * max(r - TOL, 0.0), z0 + z),
                     (38.529 + dx * (r + TOL), 5.0 + dy * (r + TOL), z0 + z))
        edge("%s: T5 cone apex z 8.693" % t, S, (38.529, 5.0, z0 + 8.693 - 0.1), (38.529, 5.0, z0 + 8.693 + TOL))
        # T6 right bulge at Y = 5, and the round end in plan
        outline("%s: T6 bulge at Y 5" % t, S, BULGE, 5.0, z0, solid_right=False)
        for y in (0.5, 1.0, 2.0, 8.0, 9.0):
            xr = round_end(y)
            edge("%s: T6 round end at Y %.1f is X %.3f (z 5.5)" % (t, y, xr), S, (xr - TOL_CURVED, y, z0 + 5.5), (xr + TOL_CURVED, y, z0 + 5.5))
        # T8 band joints: 0.4 mm 45 degree grooves on the front and the back
        for zj, label in ((z0, "bottom"), (z0 + B, "top")):
            for x in (20.0, 5.0) if label == "top" else (20.0,):
                for dz in (0.0, 0.3, -0.3):
                    zz = zj + dz
                    if zz < 0 or zz > B * n or (x < 9.889 and dz >= 0):   # left of 9.889 the next band is empty (T2 ledge)
                        continue
                    yb = 0.4 - abs(dz)
                    edge("%s: T8 %s groove at X %.0f z %+.1f: front Y %.2f" % (t, label, x, dz, yb), S,
                         (x, yb + 0.06, zz + (0.02 if zz == 0 else -0.02 if zz == B * n else 0.0)), (x, yb - 0.06, zz + (0.02 if zz == 0 else -0.02 if zz == B * n else 0.0)))
                    edge("%s: T8 %s groove at X %.0f z %+.1f: back Y %.2f" % (t, label, x, dz, 10 - yb), S,
                         (x, 10 - yb - 0.06, zz + (0.02 if zz == 0 else -0.02 if zz == B * n else 0.0)), (x, 10 - yb + 0.06, zz + (0.02 if zz == 0 else -0.02 if zz == B * n else 0.0)))
    # no pins, no fin, no base plate: the slot is empty at mid height across its whole floor
    for k in bands:
        z0 = B * (k - 1)
        empty = [x for x in [15.0 + 2.0 * i for i in range(10)] if S((x, 7.5, z0 + 6.0))]    # the slanted end is at x 14.739
        check("%s band %d: nothing stands in the slot (no pins, no fin)" % (tag, k), not empty, empty)
    check("%s: no base plate: empty at X 5, Y 5, z 0.5 and at Y -1" % tag, not S((5.0, 5.0, 0.5)) and not S((20.0, -1.0, 0.5)))

# ---- labels: 3-digit temperatures read back -------------------------------------------------------
from tower_read import read_label    # noqa: E402
for temps in ([280, 275, 270, 265, 260, 255, 250], [230, 225, 220, 215, 210, 205, 200, 195, 190], [199, 188, 177, 166, 144, 133, 111]):
    _body, labels = cal.build_tower(temps)
    read = [read_label(m, t, k) for k, (t, m) in enumerate(labels, 1)]
    check("labels %d-%d: %d numbers read back" % (temps[0], temps[-1], len(read)), read == [str(t) for t in temps], read)
    for k, (t, m) in enumerate(labels, 1):                     # T7: inside Bambu's number box, cut 0.6 deep into the front face
        lo, hi = m.bbox()
        z0 = B * (k - 1)
        check("label %d: inside the number box X 20.589-29.994, z 0.607-4.273, cut 0.6 deep" % t,
              lo[0] >= 20.589 - 1e-9 and hi[0] <= 29.994 + 1e-9 and lo[2] >= z0 + 0.607 - 1e-9 and hi[2] <= z0 + 4.273 + 1e-9
              and abs(hi[1] - 0.6) < 1e-9 and lo[1] < 0, (lo, hi))

# ---- object settings per material class ------------------------------------------------------------
tmp = tempfile.mkdtemp()


def make(preset, extra="", filament_extra="", version="2.9.2", name="t"):
    p = os.path.join(tmp, name + ".toml")
    with open(p, "w") as fh:
        fh.write('studio = "%s"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n'
                 'plate_type = "Textured PEI Plate"\n[[filament]]\npreset = "%s"\ncolor = "#000000"\n%s%s[temperature_tower]\nshape = "calibration"\n'
                 % (version, preset, filament_extra, extra))
    j = load_job(p)
    out = os.path.join(tmp, name + ".3mf")
    s = package.build(j, out)
    with zipfile.ZipFile(out) as z:
        root = ET.fromstring(z.read("Metadata/model_settings.config"))
        cfg = json.loads(z.read("Metadata/project_settings.config"))
    obj = {m.get("key"): m.get("value") for m in root.find("object").findall("metadata") if m.get("key")}
    return j, s, out, obj, cfg


SEAM = {"override_filament_scarf_seam_setting": "1", "seam_slope_type": "none", "alternate_extra_wall": "0"}
CASES = [("Bambu PLA Basic @BBL P1S 0.4 nozzle", "PLA", None), ("Bambu PETG Basic @BBL X1C", "PETG", None),
         ("Bambu TPU 95A @BBL X1C", "TPU", None), ("Bambu PLA-CF @BBL X1C", "PLA-CF", None),
         ("Bambu ASA @BBL X1C 0.4 nozzle", "ASA", "0.1"), ("Bambu ABS @BBL P1S 0.4 nozzle", "ABS", "0.1"),
         ("Bambu PC @BBL P1S", "PC", "0.1"), ("Bambu PAHT-CF @BBL X1C", "PA-CF", "0.1"), ("Bambu PA6-GF @BBL X1C", "PA-GF", "0.1"),
         ("Bambu PET-CF @BBL X1C", "PET-CF", "0.1"), ("Bambu PETG-CF @BBL X1C 0.4 nozzle", "PETG-CF", "0.25")]
for ver in ("2.8.2", "2.9.1", "2.9.2"):
    for preset, ftype, gap in CASES:
        j, s, out, obj, cfg = make(preset, version=ver)
        tag = "%s %s" % (ver, ftype)
        check("%s: filament type read as %s" % (tag, ftype), j.calibration["filament_type"] == ftype, j.calibration["filament_type"])
        check("%s: scarf seam off and alternate extra wall off on the object" % tag, all(obj.get(k) == v for k, v in SEAM.items()), obj)
        if gap is None:
            check("%s: no brim keys" % tag, not [k for k in obj if k.startswith("brim")], obj)
            check("%s: summary says the builder adds no brim" % tag, "the builder adds none" in summary.format_summary(j, s))
        else:
            got = (obj.get("brim_type"), obj.get("brim_width"), obj.get("brim_object_gap"))
            check("%s: brim outer_only 5 mm gap %s" % (tag, gap), got == ("outer_only", "5", gap), got)
            for text in (summary.format_summary(j, s), summary.format_summary_md(j, s)):
                check("%s: brim in the summary" % tag, "outer_only, 5 mm wide, gap %s mm (added for %s)" % (gap, ftype) in text)
        rep = validate.validate(out, mode="strict")
        check("%s: validates strict, no error" % tag, not rep.errors, [str(f) for f in rep.errors][:3])

# no brim lint for the PETG-CF tower at the builder's 0.25 mm
_j, s, _o, _obj, _c = make("Bambu PETG-CF @BBL X1C 0.4 nozzle")
check("PETG-CF: no PETG brim lint", not [w for w in s.warnings if "PETG fuses" in w], s.warnings)

# ---- the job wins ------------------------------------------------------------------------------
ASA = "Bambu ASA @BBL X1C 0.4 nozzle"


def proc_diff(cfg):
    return cfg["different_settings_to_system"][0].split(";")


_j, s, _o, obj, cfg = make(ASA, '[settings]\nbrim_width = 8\nbrim_object_gap = 0.2\n')
check("job brim_width and gap win: not on the object", "brim_width" not in obj and "brim_object_gap" not in obj and obj.get("brim_type") == "outer_only", obj)
check("job brim values are in the project and in different_settings_to_system",
      cfg["brim_width"] == "8" and cfg["brim_object_gap"] == "0.2" and "brim_object_gap" in proc_diff(cfg), (cfg.get("brim_width"), proc_diff(cfg)))
_j, s, _o, obj, cfg = make(ASA, '[settings]\nbrim_type = "no_brim"\n')
check("job no_brim: no brim keys at all on the object", not [k for k in obj if k.startswith("brim")] and cfg["brim_type"] == "no_brim", obj)
check("job no_brim: summary", "Tower brim: no_brim (from the job" in summary.format_summary(_j, s))
_j, s, _o, obj, cfg = make(ASA, '[settings]\nbrim_type = "outer_and_inner"\n')
check("job brim_type wins, width and gap still filled in", "brim_type" not in obj and obj.get("brim_width") == "5" and cfg["brim_type"] == "outer_and_inner", obj)
_j, _s, _o, obj, cfg = make("Bambu PLA Basic @BBL P1S 0.4 nozzle", '[settings]\nbrim_type = "outer_only"\nbrim_width = 4\n')
check("a job brim on PLA is kept and listed", cfg["brim_type"] == "outer_only" and "brim_type" in proc_diff(cfg) and "brim_type" not in obj, proc_diff(cfg))
for key, val in (("seam_slope_type", '"external"'), ("override_filament_scarf_seam_setting", "true")):
    _j, _s, _o, obj, cfg = make(ASA, '[settings]\n%s = %s\n' % (key, val))
    check("job %s wins: neither scarf key on the object" % key,
          "seam_slope_type" not in obj and "override_filament_scarf_seam_setting" not in obj and key in proc_diff(cfg), (obj, proc_diff(cfg)))
_j, _s, _o, obj, cfg = make(ASA, '[settings]\nalternate_extra_wall = true\n')
check("job alternate_extra_wall wins", "alternate_extra_wall" not in obj and cfg["alternate_extra_wall"] == "1", obj)
_j, _s, _o, obj, cfg = make(ASA, filament_extra='[filament.settings]\nfilament_scarf_seam_type = "external"\n')
check("a filament scarf setting in the job wins", "override_filament_scarf_seam_setting" not in obj and obj.get("alternate_extra_wall") == "0", obj)
_j, _s, _o, obj, cfg = make("Bambu PLA Basic @BBL P1S 0.4 nozzle", name="plain")
check("PLA tower has exactly the three seam and wall keys besides name and extruder",
      sorted(k for k in obj if k not in ("name", "extruder")) == sorted(SEAM), obj)
_j, _s, _o, obj, cfg = make("Bambu PLA Basic @BBL P1S 0.4 nozzle", '[settings]\nseam_slope_type = "all"\n', version="2.9.1", name="w")
check("recipe and job scarf keys stay process settings", cfg["seam_slope_type"] == "all", cfg["seam_slope_type"])

# ---- P1S placement and the 15-band tower (MAX_BANDS 15 on a 10 mm deep tower) -----------------------------
for version in ("2.8.2", "2.9.2"):
    p = os.path.join(tmp, "big.toml")
    with open(p, "w") as fh:
        fh.write('studio = "%s"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\nplate_type = "Textured PEI Plate"\n[[filament]]\n'
                 'preset = "%s"\ncolor = "#000000"\n[temperature_tower]\nshape = "calibration"\nstart = 300\nend = 230\nstep = 5\n' % (version, ASA))
    jb = load_job(p)
    s = package.build(jb, os.path.join(tmp, "big.3mf"))
    ob = s.objects[0]
    x, y = ob.inst[0]
    x0, y0 = x - ob.w / 2, y - ob.d / 2
    check("%s 15 bands: %g x %g x %g mm" % (version, ob.w, ob.d, ob.h), abs(ob.w - 44.487) < 0.05 and abs(ob.d - 10.0) < 1e-6 and abs(ob.h - 150) < 1e-6)
    parts = [(p_["name"], p_["type"]) for p_ in jb.objects[0]["parts"]]
    check("%s: parts are the body, one negative trim and 15 negative labels" % version,
          parts[0] == ("Tower body", "normal_part") and parts[1] == ("Tower trim", "negative_part")
          and len(parts) == 17 and all(t_ == "negative_part" for _n, t_ in parts[1:]), parts[:3])
    rep = validate.validate(os.path.join(tmp, "big.3mf"), mode="strict")
    check("%s: 15-band tower validates strict, no error" % version, not rep.errors, [str(f) for f in rep.errors][:3])
    check("%s: front edge Y %.1f >= 16 and clear of X 0-18 / Y 0-28, brim included" % (version, y0),
          y0 - 5.0 >= 16 and not (x0 - 5 < 18 and y0 - 5 < 28))

print("%d checks" % count[0])
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
