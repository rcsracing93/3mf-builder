"""Support checks G1-G6 on sliced G-code (design 2.0a2 section 5). Called by tests/forward_check.py (content checks, real
Studio on the Mac) and tests/studio_slice.py (T16, CI).
    checks(raw, f3mf, gcodes, version) -> [(name, ok, detail)]
raw = the job TOML as a dict (mesh paths absolute, or `root` = the job's folder), f3mf = the built 3MF, gcodes = the sliced plate G-code
files, version = the Studio that sliced ("2.9.2.65", or None; a bottom gap 0 prints as the top gap on every version, DECISIONS 155).
Expectations come from the job file, the recipe data and the meshes. A gap or switch the job and the recipe do not set is the profile
value, read from the G-code config block. The 3MF gives only where the builder placed each object (its build item).
  G1 style: the config block support_style is the job's or the recipe's value (only when one of them sets it)
  G2 gaps: top = first object layer over the overhang - its layer height - top of the last support move below, inside the overhang box;
     bottom = same from an upward face of the mesh below the overhang (only where there is one, N8; only support moves that start at or
     above the face, NOTE-P13). Expected effective_gap(), 0.005 mm
  G3 the interface filament prints only Support interface and Prime tower (interface-only jobs: an interface slot, not for the body)
  G4 tool loads (M620 S<n>A, n < 255): each load is a job slot; the interface slot loads at least once
  G5 Prime tower feature present exactly when the job predicts a tower (2 or more used filaments, enable_prime_tower)
  G6 a Support or Support interface extrusion inside each overhang box, below it
Every check says how many items it measured. 0 measured is NOT CHECKED, a failure.
shortcut: overhangs and faces are boxes, not outlines; G2 and G6 suit block meshes (shelf, c_bracket), not figures. Upgrade with outlines.
shortcut: plate 1 only (every support probe job has one plate). Upgrade when a support job has more plates."""
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
sys.path.insert(0, HERE)
from bambu3mf import recipes, orient, job as jobmod, mesh as meshmod   # noqa: E402
import harness                                  # noqa: E402

NC = "NOT CHECKED (0 measured)"
TOL = 0.005
SUPPORT = ("Support", "Support interface", "Support transition")
NOT_OBJECT = SUPPORT + ("Prime tower", "Custom", "")
NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
_NUM = re.compile(r"([XYZE])(-?\d*\.?\d+)")


def parse(gcode_path):
    """One pass: {"moves": [(feature, slot, x, y, z, layer_height, x0, y0)], "loads": [slot], "features": set, "block": config block}.
    A move is an extrusion (E > 0) with X or Y, from (x0, y0) to (x, y). slot is 1-based (M620 S<n>A loads filament n + 1)."""
    moves, loads, feats = [], [], set()
    feat, slot, lh = "", None, 0.0
    x = y = z = 0.0
    with open(gcode_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith(";"):
                if line.startswith("; FEATURE:"):
                    feat = line.split(":", 1)[1].strip()
                    feats.add(feat)
                elif line.startswith("; LAYER_HEIGHT:"):
                    lh = float(line.split(":", 1)[1])
                continue
            if line.startswith("M620 S"):
                m = re.match(r"M620 S(\d+)A", line)
                if m and int(m.group(1)) < 255:
                    slot = int(m.group(1)) + 1
                    loads.append(slot)
                continue
            if not line.startswith(("G0", "G1", "G2", "G3")):
                continue
            vals = dict(_NUM.findall(line.split(";", 1)[0]))
            has_xy = "X" in vals or "Y" in vals
            x0, y0 = x, y
            x = float(vals.get("X", x))
            y = float(vals.get("Y", y))
            z = float(vals.get("Z", z))
            if has_xy and float(vals.get("E", 0)) > 0:
                moves.append((feat, slot, x, y, z, lh, x0, y0))
    return {"moves": moves, "loads": loads, "features": feats, "block": harness.config_block(gcode_path)}


def _placements(f3mf):
    """[(x, y)] per object in job order: the translation of each object's first build item (the builder writes the items in object order,
    and an object's mesh is centred on its normal-part box)."""
    root = ET.fromstring(zipfile.ZipFile(f3mf).read("3D/3dmodel.model"))
    seen, out = [], []
    for it in root.find(NS + "build").findall(NS + "item"):
        if it.get("objectid") in seen:
            continue
        seen.append(it.get("objectid"))
        t = [float(v) for v in it.get("transform").split()]
        out.append((t[9], t[10]))
    return out


def faces(raw, root, f3mf, first_layer, offset=(0.0, 0.0)):
    """[(object name, overhangs, upward faces)], each a list of (z, (x0, y0, x1, y1)): horizontal mesh faces grouped by z.
    Overhangs face down and sit above the first layer; upward faces sit above the plate. The boxes are plate positions minus offset, the
    printer's extruder_offset: Studio writes its G-code that way (B3: P1S 0x2, the part at plate y 128 prints at y 126).
    shortcut: horizontal faces only. Limit: G2 and G6 see no tilted overhang of a turned part, so a job turned by another angle with
    support fails T16 as NOT CHECKED; such jobs run in the RECORD step. Upgrade with tilted faces when a probe job turns by another
    angle under support."""
    out = []
    for (px, py), o in zip(_placements(f3mf), raw.get("object", [])):
        tri = []
        rot = orient.parse_rotate(o.get("rotate"), "rotate", jobmod._Check())     # a turned object: turned as the builder turns it
        for p in o.get("part", []):
            if p.get("type", "normal_part") != "normal_part":
                continue
            path = p["mesh"] if os.path.isabs(p["mesh"]) else os.path.join(root, p["mesh"])
            m = meshmod.read_mesh(path)
            if rot:
                m.turn(*rot)
            v = m.v
            tri += [tuple((v[3 * i], v[3 * i + 1], v[3 * i + 2]) for i in m.t[k:k + 3]) for k in range(0, len(m.t), 3)]
        zs = [c[2] for t in tri for c in t]
        xs = [c[0] for t in tri for c in t]
        ys = [c[1] for t in tri for c in t]
        cx, cy, z0 = (min(xs) + max(xs)) / 2 + offset[0], (min(ys) + max(ys)) / 2 + offset[1], min(zs)
        down, up = {}, {}
        for a, b, c in tri:
            nz = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(a[2] - b[2]) > 1e-6 or abs(a[2] - c[2]) > 1e-6 or abs(nz) < 1e-9:
                continue
            zz = round(a[2] - z0, 4)
            box = (min(a[0], b[0], c[0]) - cx + px, min(a[1], b[1], c[1]) - cy + py, max(a[0], b[0], c[0]) - cx + px, max(a[1], b[1], c[1]) - cy + py)
            grp = down if nz < 0 else up
            if (nz < 0 and zz > first_layer + 1e-6) or (nz > 0 and zz > 1e-6):
                old = grp.get(zz)
                grp[zz] = box if old is None else (min(old[0], box[0]), min(old[1], box[1]), max(old[2], box[2]), max(old[3], box[3]))
        out.append((o.get("name", "object"), sorted(down.items()), sorted(up.items())))
    return out


def _inside(m, box):
    """True when the move's segment (x0, y0)-(x, y) touches the box: Studio's interface lines are long and cross an overhang box with both
    ends outside (DECISIONS 137, NOTE-P10). Liang-Barsky clipping."""
    x0, y0, dx, dy = m[6], m[7], m[2] - m[6], m[3] - m[7]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - box[0]), (dx, box[2] - x0), (-dy, y0 - box[1]), (dy, box[3] - y0)):
        if p == 0:
            if q < 0:
                return False
        elif p < 0:
            t0 = max(t0, q / p)
        else:
            t1 = min(t1, q / p)
    return t0 <= t1


def _num(v, default=0.0):
    try:
        return float(v[0] if isinstance(v, list) else v)
    except (TypeError, ValueError, IndexError):
        return default


def _on(v):
    return str(v[0] if isinstance(v, list) else v).strip().lower() in ("1", "true")


def _old_bottom(version):
    """True: bottom gap 0 with a top gap above 0 prints as the top gap on every Studio 2.8.2 to 2.9.2.65, 2.9.2.65 too (DECISIONS 155,
    NOTE-P13: the real support_t4 G-code of all 4 CI versions beats the [S10] source reading). The version is not needed."""
    return True


def bottom_gap(sup, box, zup, zov):
    """The printed bottom gap over an upward face at zup (box = the face under the overhang at zov): bottom of the lowest support move
    above the face, inside the box, minus zup. None when no support move stands there.
    Only a move whose bottom (z - layer height) is at or above the face counts (NOTE-P13): a move that starts below the face cannot stand on
    it (support_t4: support at z 3.13, layer 0.267, prints beside the face at 3.00 and touches its box)."""
    above = [m for m in sup if _inside(m, box) and zup + TOL < m[4] <= zov + TOL and m[4] - m[5] >= zup - TOL]
    if not above:
        return None
    low = min(above, key=lambda m: m[4])
    return round(low[4] - low[5] - zup, 4) + 0.0                                    # + 0.0: no "-0.000"


def checks(raw, f3mf, gcodes, version=None, root=None):
    out = []
    if not gcodes:
        return [("support", False, NC + ": no G-code")]
    g = parse(gcodes[0])
    blk = g["block"]
    given = raw.get("recipe")
    names = [n for n in ([given] if isinstance(given, str) else list(given or [])) if n in recipes.SUPPORT["recipes"]]
    rec = recipes.RECIPES[names[0]] if names else {}
    st = raw.get("settings") or {}

    def val(key):
        """The job's value, then the recipe's, then the profile value (the config block)."""
        if key in st:
            return st[key]
        if key in rec.get("settings", {}):
            return rec["settings"][key]
        return blk.get(key)

    def by_job(key):
        return st.get(key, rec.get("settings", {}).get(key))

    # G1 style
    style = by_job("support_style")
    if style is not None:
        out.append(("G1 support_style", str(blk.get("support_style")) == str(style), "config block %s, job or recipe %s" % (blk.get("support_style"), style)))
    nfil = len(raw.get("filament", []))
    parts = {int(p.get("filament", 1)) for o in raw.get("object", []) for p in o.get("part", []) if p.get("type", "normal_part") == "normal_part"}
    sif, sf = int(_num(val("support_interface_filament"))), int(_num(val("support_filament")))
    support_on = _on(val("enable_support"))
    used = parts | ({s for s in (sif, sf) if s > 0} if support_on else set())
    tower = _on(st.get("enable_prime_tower", True)) and len(used) > 1
    layer = _num(val("layer_height"), 0.2)
    rounds = tower or not _on(val("independent_support_layer_height"))
    top, bottom = _num(val("support_top_z_distance")), _num(val("support_bottom_z_distance"))
    moves = g["moves"]
    sup = [m for m in moves if m[0] in SUPPORT]
    # G2, G6 per overhang
    g2, g6 = [], []
    root = root or HERE
    # shortcut: the first nozzle's offset. Limit: one-nozzle printers; upgrade when a support job runs on a two-nozzle printer
    offset = [float(v) for v in blk["extruder_offset"].split(",")[0].lower().split("x")]
    for name, downs, ups in faces(raw, root, f3mf, _num(blk.get("initial_layer_print_height"), 0.2), offset):
        for zov, box in downs:
            below = [m for m in sup if _inside(m, box) and m[4] <= zov + TOL]
            g6.append((bool([m for m in below if m[0] in ("Support", "Support interface")]), "%s overhang z %.2f: %d support moves below" % (name, zov, len(below))))
            over = [m for m in moves if m[0] not in NOT_OBJECT and _inside(m, box) and m[4] > zov + TOL]
            if not below or not over:
                g2.append((False, "%s overhang z %.2f top gap: %s" % (name, zov, NC)))
                continue
            first = min(over, key=lambda m: m[4])
            got = round(first[4] - first[5] - max(m[4] for m in below), 4) + 0.0          # + 0.0: no "-0.000"
            want = recipes.effective_gap(top, layer, rounds)
            g2.append((abs(got - want) <= TOL, "%s overhang z %.2f top gap %.3f mm, want %.3f" % (name, zov, got, want)))
            for zup, ubox in ups:
                ov = (max(box[0], ubox[0]), max(box[1], ubox[1]), min(box[2], ubox[2]), min(box[3], ubox[3]))
                if zup >= zov or ov[0] >= ov[2] or ov[1] >= ov[3]:
                    continue
                got = bottom_gap(sup, ov, zup, zov)
                if got is None:
                    g2.append((False, "%s face z %.2f bottom gap: %s" % (name, zup, NC)))
                    continue
                b = bottom
                if bottom < 0 or (bottom == 0 and top > 0):
                    b = top if (_old_bottom(version) if bottom == 0 else True) else 0.0
                want = recipes.effective_gap(b, layer, rounds)
                g2.append((abs(got - want) <= TOL, "%s face z %.2f bottom gap %.3f mm, want %.3f" % (name, zup, got, want)))
    out.append(("G2 gaps", bool(g2) and all(x for x, _ in g2), " | ".join(d for _, d in g2) or NC + ": no overhang in the meshes"))
    # G3 interface-only jobs
    not_body = _on(val("support_interface_not_for_body"))
    if sif and not_body and sif not in parts:
        mine = [m for m in moves if m[1] == sif]
        bad = sorted({m[0] for m in mine if m[0] not in ("Support interface", "Prime tower")})
        out.append(("G3 interface filament", bool(mine) and not bad, "%d extrusions with slot %d; other features: %s" % (len(mine), sif, bad or "none")
                    if mine else NC))
    # G4 tool loads
    loads = g["loads"]
    bad = [s for s in loads if not 1 <= s <= nfil]
    ok = bool(loads) and not bad and (not sif or sif in loads)
    layers = len({round(m[4], 3) for m in moves})
    out.append(("G4 tool loads", ok, "%d loads (%s) over %d extrusion heights; not a job slot: %s; interface slot %s loaded: %s" % (
        len(loads), ",".join(str(s) for s in loads), layers, bad or "none", sif or "-", (sif in loads) if sif else "-")))
    # G5 prime tower
    has = "Prime tower" in g["features"]
    out.append(("G5 prime tower", has == tower, "job predicts %s (%d used filaments), G-code has %s" % (
        "a tower" if tower else "no tower", len(used), "a Prime tower feature" if has else "none")))
    out.append(("G6 support under each overhang", bool(g6) and all(x for x, _ in g6), " | ".join(d for _, d in g6) or NC + ": no overhang in the meshes"))
    return out


if __name__ == "__main__":                       # the head's manual run on one sliced job
    if len(sys.argv) < 4:
        raise SystemExit("usage: python3 tests/support_check.py JOB.toml BUILT.3mf PLATE.gcode [STUDIO_VERSION]")
    from bambu3mf.job import tomllib
    with open(sys.argv[1], "rb") as fh:
        _raw = tomllib.load(fh)
    for n, ok, d in checks(_raw, sys.argv[2], [sys.argv[3]], sys.argv[4] if len(sys.argv) > 4 else None, os.path.dirname(os.path.abspath(sys.argv[1]))):
        print("%s %s: %s" % ("ok  " if ok else "FAIL", n, d))
