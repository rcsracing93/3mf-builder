"""Package writer: layout, split-model 3MF, model_settings.config, custom G-code, deterministic ZIP.

Formats follow what Bambu Studio writes (checked against real 2.8.2 and 2.9.1 saves).
Output is byte-identical for the same job (fixed ZIP order and timestamps, hash-derived UUIDs).
Stdlib only.
"""
import array
import hashlib
import math
import os
import time
import zipfile
from xml.sax.saxutils import escape

from . import config as cfgmod
from . import mesh as meshmod
from . import lint as lintmod
from . import wipetower
from . import orient
from . import purgeline
from . import ranges as rangesmod
from . import tray
from .job import JobError
from .serialize import normalize

GAP = 5.0                 # mm between objects (shelf packing)
LOGICAL_PLATE_GAP = 0.2   # PartPlateList: stride = plate size * (1 + gap)
CHUNK = 20000
XMLNS = ('xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
         'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
         'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"')
MODEL_OPEN = '<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" %s>\n' % XMLNS
REL_MODEL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
BUILD_UUID = "2c7c17d8-22b5-4d84-8835-1976022ea369"
SUBTYPE = {"normal_part": "normal_part", "modifier": "modifier_part", "modifier_part": "modifier_part",
           "negative_part": "negative_part", "support_enforcer": "support_enforcer", "support_blocker": "support_blocker"}


def g9(x):
    return "%.9g" % x


def gs(x):
    s = "%.6f" % x
    s = s.rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def colum_count(count):
    value = math.sqrt(count)
    r = math.floor(value + 0.5)
    return int(r + 1) if value > r else int(r)


def fake_uuid(*parts):
    h = hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()
    return "%s-%s-4%s-%s%s-%s" % (h[0:8], h[8:12], h[13:16], "89ab"[int(h[16], 16) % 4], h[17:20], h[20:32])


# ---- bed ---------------------------------------------------------------------------------------
def bed_rect(machine_cfg):
    pts = []
    for s in machine_cfg.get("printable_area", []):
        a, b = str(s).replace(",", "x").split("x")
        pts.append((float(a), float(b)))
    if not pts:
        raise JobError(["The printer preset has no printable_area"])
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


# ---- model assembly ---------------------------------------------------------------------------
class Part:
    pass


class Obj:
    pass


def load_geometry(job, bed, height):
    """Read and check every mesh. Returns (objects, errors, warnings). Each Obj has parts with .mesh."""
    errs, warns = [], list(job.warnings)
    cache = {}
    objs = []
    for oi, o in enumerate(job.objects, 1):
        ob = Obj()
        ob.src = o
        ob.index = oi
        ob.name = o["name"]
        ob.parts = []
        for pj, p in enumerate(o["parts"], 1):
            where = "[[object]] #%d part #%d (%s)" % (oi, pj, os.path.basename(p["mesh"]))
            # o.get: the calibration tower has no rotate key; the last one because only a normal part is checked against the bed
            alone = getattr(job, "turnable", True) and o.get("copies", 1) == 1 and sum(q["type"] == "normal_part" for q in o["parts"]) == 1
            key = (p["mesh"], p["units"], o.get("rotate"), p["type"] == "normal_part")
            if key not in cache:
                try:
                    m = p["mesh_obj"] if p.get("mesh_obj") is not None else meshmod.read_mesh(p["mesh"])
                except meshmod.MeshError as e:
                    errs.append("%s: %s" % (where, e)); continue
                e2, w2 = meshmod.check_mesh(m, where, units=p["units"], bed=None if p["type"] != "normal_part" else (bed[2] - bed[0], bed[3] - bed[1], height),
                                            allow_large=getattr(job, "allow_large", False), rot=o.get("rotate"), turn=alone)
                errs.extend(e2); warns.extend(w2)
                cache[key] = (m, bool(e2))
            m, bad = cache[key]
            if bad:
                continue
            pt = Part()
            pt.src = p
            pt.mesh = m
            pt.name = p["name"]
            pt.filament = p["filament"]
            pt.subtype = SUBTYPE.get(p["type"], "normal_part")
            pt.id = 0
            ob.parts.append(pt)
        objs.append(ob)
    total = sum(pt.mesh.n_triangles for ob in objs for pt in ob.parts)
    if total > meshmod.STOP_TRI and not getattr(job, "allow_large", False):
        errs.append("the project has %s triangles in all parts together. Above %s the build stops; decimate the meshes or set allow_large = true in the job" % (
            format(total, ","), format(meshmod.STOP_TRI, ",")))
    elif total > meshmod.WARN_TRI and not any("triangles" in w for w in warns):
        warns.append("the project has %s triangles in all parts together; load and slice will be slow" % format(total, ","))
    if not errs:
        for ob in objs:
            # shortcut: the box counts normal parts only (as before 2.0.0-alpha.3), also after a turn. Limit: a modifier that reaches
            #   below the body after the turn is not on the plate; upgrade when a modifier must stand on the plate (design 2.5)
            normal = [p for p in ob.parts if p.subtype == "normal_part"]
            if not normal:
                errs.append("[[object]] #%d (%s) has no normal part; modifiers and negative parts need a body" % (ob.index, ob.name))
                continue
            los = []; his = []
            for p in normal:
                lo, hi = p.mesh.bbox()
                los.append(lo); his.append(hi)
            lo = [min(l[i] for l in los) for i in range(3)]
            hi = [max(h[i] for h in his) for i in range(3)]
            ob.lo, ob.hi = lo, hi
            ob.w, ob.d, ob.h = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
            if ob.h > height + 1e-6:
                errs.append("[[object]] #%d (%s): its parts together are %.1f mm high; the printer prints up to %.0f mm. Check that the meshes come from one "
                            "assembly (same origin and unit), or put the parts in separate objects" % (ob.index, ob.name, ob.h, height))
            ob.shift = ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, (lo[2] + hi[2]) / 2.0)
            # Studio's own form (bbs_3mf.cpp, center_geometry_after_creation): every part mesh is centered on its own
            # bbox, the component transform carries the part's offset inside the object, and the part "matrix" holds
            # the same offset. csrc = part center in the source mesh's coordinates (also written as source_offset).
            for p in ob.parts:
                plo, phi = p.mesh.bbox()
                p.csrc = tuple((plo[i] + phi[i]) / 2.0 for i in range(3))
                p.cobj = tuple(p.csrc[i] - ob.shift[i] for i in range(3))
    return objs, errs, warns


def _reach(ob):
    """How far the first layer of an object reaches beyond it: brim and skirt (ob.grow), or the whole raft."""
    return getattr(ob, "grow", 0.0) + getattr(ob, "extra", 0.0)


def _clash(fixed, boxes):
    """The first positioned object that a box (object, x, y) overlaps (the same test as the overlap check in layout), or None."""
    for ob, x, y in boxes:
        for f in fixed:
            fx, fy = f.inst[0]
            if abs(x - fx) < (ob.w + f.w) / 2 - 1e-6 and abs(y - fy) < (ob.d + f.d) / 2 - 1e-6:
                return f
    return None


def _wide_ok(place, tw, th, cx, cy, maxw, keep_out, avoid, corner, sk, front=True):
    """Whether a group with the wide by-object gap is as good as one with the small gap: the brims are on the bed, and no part reaches a line of
    the start G-code or the corner that the printer keeps free. front False: an automatic brim over the front line does not count (the small gap has it too)."""
    m = max(_reach(ob) for _s, _x, _y, ob in place) + sk
    if tw + 2 * m > maxw:
        return False
    x0, y0 = cx - tw / 2.0, (max(cy, keep_out[3] + th / 2.0 + m) if keep_out is not None else cy) - th / 2.0      # where layout() puts it
    every = []
    for _s, px, py, ob in place:
        b = (x0 + px, y0 + py, x0 + px + ob.w, y0 + py + ob.d)
        every.append(purgeline.grown(b, _reach(ob) + sk))
        if corner and purgeline.hits(b, corner) or any(purgeline.hits(purgeline.grown(b, getattr(ob, "grow", 0.0) + getattr(ob, "auto", 0.0) + sk), a) for a in (avoid or []) + [keep_out if front else None] if a):
            return False
    # one skirt round the plate is checked as one box round all parts (R41)
    return not (sk > 0 and any(purgeline.hits(tuple(f(b[i] for b in every) for i, f in enumerate((min, min, max, max))), a) for a in avoid or []))


def _outline(ob):
    """The outline of an object's normal parts, round its center."""
    if not hasattr(ob, "outline"):
        ob.outline = wipetower.hull((x - ob.shift[0], y - ob.shift[1]) for p in ob.parts if p.subtype == "normal_part" for x, y in zip(p.mesh.v[0::3], p.mesh.v[1::3]))
    return ob.outline


def layout(objs, bed, errs, keep_out=None, combined=None, notes=None, avoid=None, by_object=None, warns=None, corner=None, tight=()):
    """Assign (plate, x, y) per instance, in the bed coordinates of the printable area (the same on every plate). Returns plates count.
    keep_out: the front load-line box (purgeline.band, bed coordinates; the back-right boxes are checked, never moved from); a centred group whose boxes, grown by their brim or skirt
    margin (ob.grow; combined: {plate: (mm, label)} for a skirt round the plate), reach into it moves back until the front-most
    grown edge is at the band's back edge, when the part boxes still fit on the bed (R41 reports the rest). The move is not made
    when it would put the group on a positioned part of the plate, or (avoid: the other line boxes, the X1E back-right line)
    into another line. notes (a dict with "blocked" and "shifted") records that:
    blocked[plate] = (text naming the part, ids of the automatic objects); shifted[plate] = [(slot, y after, y before, object)], so that
    build() can undo a move that lands on the prime tower. by_object: (distance the print head needs round a finished part, nozzle height) when the parts
    print one after the other; a plate without positioned parts gets that distance when it fits, else warns says so. Such a plate gets room for the
    brims of its parts too when it fits (notes["roomy"] has its number), not on the plates in tight. corner: the area the printer keeps free, or None."""
    if notes is None:
        notes = {"blocked": {}, "shifted": {}, "roomy": set()}
    nplates = 0
    for ob in objs:
        nplates = max(nplates, ob.src["plate"])
    used = {ob.src["plate"] for ob in objs}
    for k in range(1, nplates + 1):
        if k not in used:
            errs.append("Plate %d has no objects. Plates must be numbered 1, 2, 3 without gaps." % k)
    cx, cy = (bed[0] + bed[2]) / 2.0, (bed[1] + bed[3]) / 2.0
    for k in range(1, nplates + 1):
        items = []
        fixed = []
        for ob in objs:
            if ob.src["plate"] != k:
                continue
            ob.inst = []
            if ob.src["position"] is not None:
                if ob.src["copies"] != 1:
                    errs.append("[[object]] #%d: position can only be used with copies = 1" % ob.index)
                    continue
                ob.inst.append([ob.src["position"][0], ob.src["position"][1]])
                fixed.append(ob)
                continue
            for c in range(ob.src["copies"]):
                slot = [0.0, 0.0]
                ob.inst.append(slot)
                items.append((ob, slot))
        if not items:
            continue
        # shelf packing in job order, then center the group on the bed
        maxw = bed[2] - bed[0]
        room = bed[3] - (keep_out[3] if keep_out is not None else bed[1]) - 2 * max(_reach(ob) for ob, _s in items) - 2 * (combined or {}).get(k, (0.0, None))[0]
        sk = (combined or {}).get(k, (0.0, None))[0]

        def pack(gap):
            x = y = rowh = 0.0
            place = []
            for ob, slot in items:
                if x > 0 and x + ob.w > maxw:
                    x = 0.0; y += rowh + gap; rowh = 0.0
                place.append((slot, x, y, ob))
                x += ob.w + gap
                rowh = max(rowh, ob.d)
            return place, max(px + ob.w for _s, px, _y, ob in place), max(py + ob.d for _s, _x, py, ob in place)
        place, tw, th = pack(GAP)
        brims = sum(sorted((getattr(ob, "brim", 0.0) for ob, _s in items), reverse=True)[:2]) if k not in tight else 0.0      # the two widest
        head = by_object[0] if by_object and max(ob.h for ob, _s in items) > by_object[1] else 0.0
        for gap in sorted({g for g in (head, brims) if g > GAP}, reverse=True) if not fixed else ():
            wide = pack(gap)
            if wide[1] <= maxw and wide[2] <= room and _wide_ok(*wide, cx, cy, maxw, keep_out, avoid, corner, sk,
                                                                _wide_ok(place, tw, th, cx, cy, maxw, keep_out, None, None, sk)):
                place, tw, th = wide
                notes["roomy"].add(k)
                break
        gy = cy
        if keep_out is not None:
            front = cy - th / 2.0
            group = (cx - tw / 2.0, front, cx + tw / 2.0, front + th)
        # the whole raft behind the line when it fits, else what R41 refuses (ob.grow)
        for reach in (_reach, lambda ob: getattr(ob, "grow", 0.0)) if keep_out is not None else ():
            if gy != cy:
                break
            notes["blocked"].pop(k, None)
            # every box grown by its brim or skirt margin (0 without one: then this is the plain group box test)
            hit = purgeline.hits(group, keep_out) or (sk > 0 and purgeline.hits(purgeline.grown(group, sk), keep_out))
            lift = sk                                       # how far the front-most grown edge is in front of the part boxes
            for _s, px, py, ob in place:
                m = reach(ob)
                if m + sk > 0:                              # the plate skirt lies outside each object's own brim
                    x0 = cx - tw / 2.0 + px
                    hit = hit or purgeline.hits(purgeline.grown((x0, front + py, x0 + ob.w, front + py + ob.d), m + sk), keep_out)
                    lift = max(lift, sk + m - py)
            if hit:
                need = keep_out[3] + th / 2.0 + lift        # behind the load line (R41): the front-most grown edge on its back edge
                # not into another line either (the X1E back-right line, PRE-1.5.2 finding 3): then R41 names the front line
                lands = any(purgeline.hits(purgeline.grown((cx - tw / 2.0 + px, need - th / 2.0 + py, cx - tw / 2.0 + px + ob.w,
                                                            need - th / 2.0 + py + ob.d), reach(ob) + sk), b)
                            for b in (avoid or []) for _s, px, py, ob in place)
                # a raft over the back edge is worse than one on the line: Studio may refuse to slice it
                off = any(getattr(ob, "extra", 0.0) and need - th / 2.0 + py + ob.d + reach(ob) > bed[3] + 1e-6 for _s, _x, py, ob in place) if reach is _reach else False
                if need + th / 2.0 <= bed[3] + 1e-9 and not lands and not off:
                    gy = need
            if gy != cy:
                # the move must not put the group on a positioned part of this plate (the prime tower is checked in build())
                def boxes_at(g):
                    return [(ob, cx - tw / 2.0 + px + ob.w / 2.0, g - th / 2.0 + py + ob.d / 2.0) for _s, px, py, ob in place]
                clash = _clash(fixed, boxes_at(gy))
                if clash is not None and _clash(fixed, boxes_at(cy)) is None:
                    notes["blocked"][k] = ("[[object]] #%d (%s)" % (clash.index, clash.name), {id(ob) for _s, _x, _y, ob in place})
                    gy = cy
                else:
                    notes["shifted"][k] = [(slot, gy - th / 2.0 + py + ob.d / 2.0, cy - th / 2.0 + py + ob.d / 2.0, ob)
                                           for slot, _x, py, ob in place]
        for slot, px, py, ob in place:
            slot[0] = cx - tw / 2.0 + px + ob.w / 2.0
            slot[1] = gy - th / 2.0 + py + ob.d / 2.0
    # bounds check
    for ob in objs:
        for n, (x, y) in enumerate(getattr(ob, "inst", []), 1):
            if x - ob.w / 2 < bed[0] - 1e-6 or x + ob.w / 2 > bed[2] + 1e-6 or y - ob.d / 2 < bed[1] - 1e-6 or y + ob.d / 2 > bed[3] + 1e-6:
                fronts = [keep_out[3] + _reach(ob), keep_out[3] + getattr(ob, "grow", 0.0)] if keep_out else []           # behind the load line, when the part fits there
                low = (bed[0] + ob.w / 2, next((y0 for y0 in fronts if y0 + ob.d <= bed[3]), bed[1]) + ob.d / 2)
                errs.append("[[object]] #%d (%s) instance %d does not fit on plate %d (%.1f x %.1f mm on a %.0f x %.0f mm bed). %s." % (
                    ob.index, ob.name, n, ob.src["plate"], ob.w, ob.d, bed[2] - bed[0], bed[3] - bed[1],
                    "Change its position, the middle of the part: x %s to %s and y %s to %s fit on the bed" % tuple(rangesmod._g(v) for v in (
                        math.ceil(low[0] * 100 - 1e-6) / 100, math.floor((bed[2] - ob.w / 2) * 100 + 1e-6) / 100,
                        math.ceil(low[1] * 100 - 1e-6) / 100, math.floor((bed[3] - ob.d / 2) * 100 + 1e-6) / 100))
                    if ob.src["position"] is not None and ob.w <= bed[2] - bed[0] and ob.d <= bed[3] - bed[1]
                    else "Use fewer copies, another plate, or a smaller model"))
    for k in range(1, nplates + 1):
        boxes = [(ob, i, x, y) for ob in objs if ob.src["plate"] == k for i, (x, y) in enumerate(getattr(ob, "inst", []))]
        near = []
        for a in range(len(boxes)):
            for b in range(a + 1, len(boxes)):
                A, B = boxes[a], boxes[b]
                dx, dy = abs(A[2] - B[2]) - (A[0].w + B[0].w) / 2, abs(A[3] - B[3]) - (A[0].d + B[0].d) / 2
                if dx < -1e-6 and dy < -1e-6:
                    errs.append("Plate %d: [[object]] #%d and #%d overlap. Change position or use automatic placement." % (k, A[0].index, B[0].index))
                elif by_object and max(A[0].h, B[0].h) > by_object[1]:
                    near.append((math.hypot(max(dx, 0.0), max(dy, 0.0)), a, b))
        # shortcut: the distance only, not the height under the rod (extruder_clearance_height_to_rod); upgrade when a user meets it
        near = near and warns is not None and wipetower.too_near(near, lambda i: [(x + boxes[i][2], y + boxes[i][3]) for x, y in _outline(boxes[i][0])], by_object[0])
        if near:
            warns.append("plate %d: print_sequence is \"by object\", and [[object]] #%d and #%d are %.1f mm apart. The print head needs %g mm round a part "
                         "that is already printed (extruder_clearance_max_radius), so it can hit it, and Studio may refuse to slice. Put fewer parts on the plate, "
                         "set positions further apart, or use print_sequence = \"by layer\"." % (k, boxes[near[1]][0].index, boxes[near[2]][0].index, near[0], by_object[0]))
    return nplates


def set_margins(job, objs, mcfg):
    """Brim and skirt margins for R41 (purgeline.py): sets ob.grow / ob.grow_label (the object's own brim, and its own skirt when
    skirts are per object) and ob.auto (the widest brim Studio may add for auto_brim). Returns {plate: (mm, label)} for a skirt
    round the whole plate (skirt_per_object 0; process values only). An object's own setting wins over the process value, but
    its skirt_loops and skirt_distance never lower the skirt below the process one."""
    ps = job.profiles
    pcfg = ps.resolve("process", job.process)[0]
    defaults = getattr(ps, "defaults", {}) or {}

    def process_get(key):
        for src in (job.settings, pcfg):
            if key in src:
                return src[key]
        if key == "nozzle_diameter":
            return mcfg.get(key)
        return defaults.get(key)

    combined = {}
    plate_skirt = purgeline.skirt_margin(process_get) if not purgeline.per_object_skirt(process_get) else (0.0, None)
    for ob in objs:
        so = ob.src["settings"]

        def get(key, so=so):
            return so[key] if key in so else process_get(key)

        ob.grow, ob.grow_label = purgeline.margin(get, skirt=purgeline.object_skirt(get, process_get), process_get=process_get)
        ob.extra = purgeline.raft_extra(get)                # a raft: no brim, but its wider first layer
        ob.auto = purgeline.auto_width(get) or ob.extra
        ob.solid = purgeline.solid_brim(get)
        ob.brim = ob.solid[0]
        if plate_skirt[0] > 0:
            combined[ob.src["plate"]] = plate_skirt
    return combined


def _too_large(ob, bed, lines, skirt, turnable, corner):
    """What to do with an object that a line of the start G-code stops, when it has no place, or only one beside the line; else None."""
    spot = _has_place(ob, [], bed, lines, skirt)
    m = getattr(ob, "grow", 0.0) + skirt
    if spot and max([b[3] for b, where, _t in lines if where == purgeline.FRONT] or [bed[1]]) + m + ob.d <= bed[3] + 1e-6:
        return None                                         # it fits behind the line
    spot = spot and _has_place(ob, [corner] if corner else [], bed, lines, skirt)
    if spot:
        return "It fits only beside that line, alone on its plate and with copies = 1: position = [%s, %s]%s" % (
            *map(rangesmod._g, spot), ". Or set skirt_per_object = 1" if skirt else "")
    turn = turnable and not ob.src.get("rotate_given") and _has_place(ob, [], bed, lines, skirt, True)
    return "The part is too large for a place clear of that line. %s smaller part%s" % (
        "Turn it with rotate = [0, 0, 90] on the object, or use a" if turn else "Use a", ", or less brim, skirt or raft" if m else "")


def _has_place(ob, keep, bed, lines, skirt=0.0, turned=False):
    """A place (x, y of the center) for the object, alone on the plate, or None: on the bed and clear of the boxes in keep and, with its brim and skirt, of the
    start G-code's lines. If there is one, there is also one against an edge of the bed or of such a box, so only those are tried."""
    w, d = (ob.d, ob.w) if turned else (ob.w, ob.d)
    g = getattr(ob, "grow", 0.0) + skirt
    away = [(t, 0.0) for t in keep] + [(t[0], g) for t in lines]
    xs, ys = ([bed[i + 2] - s, bed[i]] + [v for b, m in away for v in (b[i] - m - s, b[i + 2] + m)] for i, s in ((0, w), (1, d)))
    for x in xs:
        for y in ys:
            b = (x, y, x + w, y + d)
            if x >= bed[0] - 1e-6 and y >= bed[1] - 1e-6 and b[2] <= bed[2] + 1e-6 and b[3] <= bed[3] + 1e-6 \
                    and not any(wipetower.hits(b, t) for t in keep) and not purgeline.reached(b, lines, g):
                return x + w / 2.0, y + d / 2.0
    return None


def load_line_collisions(objs, lines, errs, warns=None, combined=None, blocked=None, name="printer's", bed=None, turnable=True, corner=None):
    """R41: no part may reach into a line the printer's start G-code draws on the plate (purgeline.lines: [(box, where, what)];
    name: the printer for the messages). A part counts with the brim or skirt it prints (ob.grow). With warns, an auto_brim object
    that Studio's brim might push over a line gets a warning. bed: with it, a part that is too large for any place says so (turnable: the job may use rotate). blocked: {plate: (what, ids)}: layout did not move that plate's
    automatic group behind the front line because the move would put it on `what`; the message of such a part says so."""
    if not lines:
        return
    blocked = blocked or {}

    def why(k, where, ob=None, line="nozzle load line"):
        what, ids = blocked.get(k, (None, ()))
        if where != purgeline.FRONT or what is None or (ob is not None and id(ob) not in ids):
            return ""
        short = "load line" if "load line" in line else line.split(" (")[0]   # the A1: "the flow-calibration line"
        return "; moving the grid behind the %s would put it on %s" % (short, what)

    flagged = set()
    for ob in objs:
        grow = getattr(ob, "grow", 0.0)
        for n, (x, y) in enumerate(getattr(ob, "inst", []), 1):
            box = (x - ob.w / 2.0, y - ob.d / 2.0, x + ob.w / 2.0, y + ob.d / 2.0)
            r = purgeline.raft_reached(box, lines, grow, getattr(ob, "extra", 0.0), bed)
            if r:
                grow = _reach(ob)                           # the message names the real edge of a raft
                b, where, what, advice = r
                todo = bed and _too_large(ob, bed, lines, (combined or {}).get(ob.src["plate"], (0.0, None))[0], turnable, corner) \
                    or "Move it with position = [x, y] so %s, or put fewer objects on the plate" % advice
                errs.append("R41 plate %d: [[object]] #%d (%s)%s %s%s. %s." % (ob.src["plate"], ob.index, ob.name,
                                                                    (" instance %d" % n) if len(ob.inst) > 1 else "",
                                                                    purgeline.message(box, b, ob.grow_label, grow, name, where, what),
                                                                    why(ob.src["plate"], where, ob, what), todo))
                flagged.add(id(ob))
                break
    for k, (sk, label) in sorted((combined or {}).items()):
        # each part box grown by its own brim first, then the union grown by the skirt (the skirt lies outside the brim)
        boxes = [(ob, purgeline.grown((x - ob.w / 2.0, y - ob.d / 2.0, x + ob.w / 2.0, y + ob.d / 2.0), getattr(ob, "grow", 0.0)))
                 for ob in objs if ob.src["plate"] == k for (x, y) in getattr(ob, "inst", [])]
        if not boxes:
            continue
        # the union box is a safe-side stand-in for Studio's convex hull round all objects
        union = (min(b[1][0] for b in boxes), min(b[1][1] for b in boxes), max(b[1][2] for b in boxes), max(b[1][3] for b in boxes))
        # shortcut: a plate skirt over both X1E back-right strips names the first strip only (each strip has its own nearest part),
        # upgrade when a user meets it
        for b, where, what in lines:
            if not purgeline.hits(purgeline.grown(union, sk), b):
                continue
            most, key = purgeline.nearest(b, where)
            ob, gbox = max(boxes, key=lambda t: key(t[1]))
            g = getattr(ob, "grow", 0.0)
            part = (gbox[0] + g, gbox[1] + g, gbox[2] - g, gbox[3] - g)
            tot = _reach(ob) + sk
            both = " and ".join(x for x in (ob.grow_label, label) if x)
            errs.append("R41 plate %d: the skirt round all objects on the plate (the %s is [[object]] #%d (%s)) %s%s. %s." % (
                            k, most, ob.index, ob.name, purgeline.message(part, b, both, tot, name, where, what), why(k, where, None, what),
                            bed and _too_large(ob, bed, lines, sk, turnable, corner) or "Move the %s part with position = [x, y] so %s, or put fewer objects on the plate, "
                            "or set skirt_per_object = 1" % (most, purgeline.clear_at(b, where, purgeline.raft_room(b, where, part, g + sk, tot, bed, lines)))))
            flagged.add(id(ob))
            break
    if warns is None:
        return
    for ob in objs:
        wide = getattr(ob, "auto", 0.0)
        if wide <= 0 or id(ob) in flagged:
            continue
        grow = getattr(ob, "grow", 0.0)
        for n, (x, y) in enumerate(getattr(ob, "inst", []), 1):
            box = (x - ob.w / 2.0, y - ob.d / 2.0, x + ob.w / 2.0, y + ob.d / 2.0)
            skp = (combined or {}).get(ob.src["plate"], (0.0, None))[0]
            r = purgeline.reached(box, lines, grow + wide + skp)
            if r:
                b, where, what, advice = r
                if getattr(ob, "extra", 0.0):
                    warns.append("R41 plate %d: [[object]] #%d (%s)%s %s." % (ob.src["plate"], ob.index, ob.name, (" instance %d" % n) if len(ob.inst) > 1 else "",
                                 purgeline.raft_message(box, b, ob.grow_label, grow + wide + skp, name, where, what, advice, bed, lines)))
                    break
                warns.append("R41 plate %d: [[object]] #%d (%s)%s: %s." % (
                    ob.src["plate"], ob.index, ob.name, (" instance %d" % n) if len(ob.inst) > 1 else "",
                    purgeline.auto_message("the part", box, b, wide, grow + skp, name, where, what, advice)))
                break


def _own_filament(p):
    """The part's filament goes into the file for a normal part, and for a modifier when the job names one; else the object's counts."""
    return p.subtype == "normal_part" or p.subtype == "modifier_part" and bool(p.src.get("filament_given"))


def tower_plates(objs, cfg, nplates):
    """{plate: (number of used filaments, "supports", "raft" or "", wipetower.plate_cfg())} for the plates that get a prime tower: more than one used filament (or smooth
    timelapse, wrapping detection), as the validator's R37. Studio sizes the tower for that number; the text says what makes it grow
    (wipetower.SUPPORT_EXTRA)."""
    out = {}
    for k in range(1, nplates + 1):
        obs = [ob for ob in objs if ob.src["plate"] == k]
        # as model_settings() writes it: the object has its first normal part's filament, a part only where _own_filament() says so
        used = wipetower.plate_filaments(cfg, [{
            "meta": dict(ob.src["settings"], extruder=next(p.filament for p in ob.parts if p.subtype == "normal_part")),
            "parts": [{"subtype": p.subtype, "paint": None,
                       "meta": dict(p.src["settings"], **({"extruder": p.filament} if _own_filament(p) else {}))} for p in ob.parts]} for ob in obs])
        used = used.union(*(rangesmod.job_filaments(ob.src.get("height_ranges")) for ob in obs))
        by_object = cfg.get("print_sequence") == "by object" and sum(len(ob.inst) for ob in obs) != 1
        if wipetower.has_wipe_tower(cfg, used) and not by_object:
            sup = any(wipetower.support_on(dict(ob.src["settings"], raft_layers="0"), cfg) for ob in obs)
            out[k] = (len(used), "supports" if sup else "raft" if any(wipetower.support_on(ob.src["settings"], cfg) for ob in obs) else "",
                      wipetower.plate_cfg(cfg, [ob.src["settings"] for ob in obs]))
    return out


def _box(ob, x, y, m=0.0):
    return purgeline.grown((x - ob.w / 2.0, y - ob.d / 2.0, x + ob.w / 2.0, y + ob.d / 2.0), m)


def _over(ob, bed):
    """mm that an object with its brim, skirt or raft goes over the edge of the bed (below 0: inside)."""
    return max(wipetower.beyond(bed, _box(ob, x, y, _reach(ob))) for x, y in ob.inst)


def _fits(moved, others, keep, cfg, bed, lines, skirt, auto=True, free=True):
    """True when each (object, x, y) of moved is on the bed, off the corner the printer keeps free, and with its brim clear of the boxes
    in keep, the start G-code's lines and the others. auto: a brim that Studio may add (auto_brim) must be clear of the lines too.
    free False: the area for the wrapping detection does not count."""
    corner = purgeline.excluded(cfg if free else dict(cfg, enable_wrapping_detection="0"))
    if skirt > 0:                                       # one skirt round everything on the plate, as R41 checks it
        every = [_box(ob, x, y, getattr(ob, "grow", 0.0)) for ob, x, y in moved + others]
        union = tuple(f(b[i] for b in every) for i, f in enumerate((min, min, max, max)))
        if purgeline.reached(union, lines, skirt):
            return False
    for ob, x, y in moved:
        b, g, raft = _box(ob, x, y), getattr(ob, "grow", 0.0), getattr(ob, "extra", 0.0) if auto else 0.0
        if raft and wipetower.beyond(bed, purgeline.grown(b, g + raft)) > 1e-6:
            return False
        if b[0] < bed[0] - 1e-6 or b[1] < bed[1] - 1e-6 or b[2] > bed[2] + 1e-6 or b[3] > bed[3] + 1e-6 or (corner and wipetower.hits(b, corner)) \
                or any(wipetower.hits(purgeline.grown(b, g + raft), t) for t in keep) or purgeline.reached(b, lines, g + (getattr(ob, "auto", 0.0) if auto else 0.0) + skirt):
            return False
        for o, ox, oy in others:
            m = g + getattr(o, "grow", 0.0)
            if abs(x - ox) < (ob.w + o.w) / 2.0 + m - 1e-6 and abs(y - oy) < (ob.d + o.d) / 2.0 + m - 1e-6:
                return False
    return True


def _steps(boxes, keep):
    """The moves (dx, dy, direction) that take the boxes, as one, past an edge of a box in keep, smallest first."""
    x0, y0, x1, y1 = (f(b[i] for b in boxes) for i, f in enumerate((min, min, max, max)))
    return sorted((s for t in keep for s in ((t[0] - x1, 0.0, "left"), (t[2] - x0, 0.0, "right"), (0.0, t[1] - y1, "front"), (0.0, t[3] - y0, "back"))),
                  key=lambda s: abs(s[0]) + abs(s[1]))


def clear_tower(objs, cfg, heights, bed, towers, lines, combined):
    """Moves a plate's automatic group, as one, by the smallest step that takes it clear of the prime tower and its brim. The group stays
    where it is when no such place fits (_fits); undo_tower_shifts or tower_collisions then reports it. Returns the plates of such groups."""
    stuck = set()
    for k, (n, grows, own) in towers.items():
        keep = [wipetower.reach(cfg, t, heights[k]) for t in wipetower.tower_boxes(own, n, heights[k], bed, k, grows)]
        group = [(ob, slot) for ob in objs if ob.src["plate"] == k and ob.src["position"] is None for slot in ob.inst]
        fixed = [(ob, *ob.inst[0]) for ob in objs if ob.src["plate"] == k and ob.src["position"] is not None]
        near = [b for ob, s in group for b in [_box(ob, *s, _reach(ob))] if any(wipetower.hits(b, t) for t in keep)]
        hard = [b for ob, s in group for b in [_box(ob, *s, getattr(ob, "grow", 0.0))] if any(wipetower.hits(b, t) for t in keep)]      # none: only a raft touches, no move that is worse
        if not near:
            continue
        skirt = (combined or {}).get(k, (0.0, None))[0]
        # next tries: an automatic brim may reach a line, a part may reach the area for the wrapping detection. R41 warns about both; that is
        # better than a stop on the tower
        corner = purgeline.excluded(cfg)
        # shortcut: the first 12 positioned parts give steps too (the time grows with their square); upgrade when a full plate finds no place
        past = keep + ([corner] if corner else []) + [_box(ob, x, y, getattr(ob, "grow", 0.0)) for ob, x, y in fixed[:12]]
        moves = _steps(near, past)
        if hard and hard != near:                           # no room for the whole raft: the shorter moves, a raft in the tower's brim is a warning
            moves += _steps(hard, past)
        both = sorted(((a[0], b[1], "") for a in moves if a[0] for b in moves if b[1]), key=lambda s: abs(s[0]) + abs(s[1]))
        step = next(((dx, dy) for tries in (moves, both) for auto, free in ((True, True), (False, True), (False, False))[:3 if hard else 1] for dx, dy, _to in tries
                     if _fits([(ob, s[0] + dx, s[1] + dy) for ob, s in group], fixed, keep, cfg, bed, lines, skirt, auto, free)), (0.0, 0.0))
        if step == (0.0, 0.0):
            stuck.add(k)
        for _ob, s in group:
            s[0] += step[0]
            s[1] += step[1]
    return stuck


def brim_warnings(objs, nplates):
    """One warning per plate for the two parts whose brims run into each other the most (purgeline.brims_meet)."""
    out = []
    for k in range(1, nplates + 1):
        on = [(ob, x, y) for ob in objs if ob.src["plate"] == k for x, y in ob.inst]
        hit = purgeline.brims_meet([(_box(ob, x, y), ob.solid, lambda ob=ob, x=x, y=y: [(px + x, py + y) for px, py in _outline(ob)]) for ob, x, y in on])
        if hit:
            d, need, i, j = hit
            a, b = on[i][0], on[j][0]
            who = "two copies of [[object]] #%d (%s)" % (a.index, a.name) if a is b else "[[object]] #%d (%s) and #%d (%s)" % (a.index, a.name, b.index, b.name)
            text, keys = purgeline.meet_text(hit, who, *[("[[object]] #%d (%s)" % (o.index, o.name), o.solid) for o in (a, b)])
            out.append("plate %d: %s. %s fewer parts on the plate, or set a smaller %s." % (k, text, (      # the builder had no room for more, so a position does not help there
                "They need %.1f mm more room: put" if a.src["position"] is None or b.src["position"] is None else "Put them %.1f mm further apart with position = [x, y], put") % (need - d), keys))
    return out


def undo_tower_shifts(objs, cfg, heights, bed, shifted, towers):
    """layout() moved some plates' automatic groups behind the load line. Where that move put a group on the prime tower (and the
    group where layout first centred it was clear of it), put the group back and return {plate: (text, ids)} for R41 to explain.
    A group that the move took off a positioned part stays where it is (R37 then reports the tower)."""
    blocked = {}
    for k, moved in sorted((k, m) for k, m in shifted.items() if k in towers):
        fixed = [ob for ob in objs if ob.src["plate"] == k and ob.src["position"] is not None]
        for tb in wipetower.tower_boxes(towers[k][2], towers[k][0], heights[k], bed, k):      # clear_tower() found no free place for the group
            x0, y0, x1, y1 = tb[:4]

            def hit(which, x0=x0, y0=y0, x1=x1, y1=y1):        # which: 1 = the moved y, 2 = the centred y
                return any(s[0][0] + s[3].w / 2 > x0 and s[0][0] - s[3].w / 2 < x1 and s[which] + s[3].d / 2 > y0 and s[which] - s[3].d / 2 < y1
                           for s in moved)

            if hit(1) and not hit(2) and _clash(fixed, [(s[3], s[0][0], s[2]) for s in moved]) is None:
                for s in moved:
                    s[0][1] = s[2]
                blocked[k] = ("the prime tower (x %.0f..%.0f, y %.0f..%.0f)" % (x0, x1, y0, y1), {id(s[3]) for s in moved})
                break
    return blocked


def tower_collisions(objs, cfg, heights, bed, towers, lines, combined, errs, warns):
    """R37: on a plate that gets a prime tower (tower_plates), the tower must lie inside the printable area and clear of every object, at the
    position in the file and at the position Studio derives itself (it may recompute it on load). Its brim, and its growth with supports
    or a raft, give warnings. The bed test uses Studio's own size: in real slices (P1S, A1, A1 mini, P2S, H2S, H2D) the tower had that size, and
    the larger box that keeps parts away would stop jobs that print."""
    for k, (n, grows, own_cfg) in towers.items():
        boxes = wipetower.tower_boxes(own_cfg, n, heights[k], bed, k)
        if not boxes:
            continue
        obs = [ob for ob in objs if ob.src["plate"] == k]
        placed = [(ob, x, y) for ob in obs for x, y in ob.inst]
        auto = sum(ob.src["position"] is None for ob, _x, _y in placed)
        r = wipetower.reach(cfg, wipetower.tower_boxes(own_cfg, n, heights[k], bed, k, grows)[0], heights[k])     # the builder writes the position Studio derives
        w0, d0 = wipetower.estimate_size(own_cfg, n, heights[k])
        own = [(x0, y0, x0 + w0, y0 + d0) for x0, y0, *_rest in boxes]
        out = wipetower.beyond(bed, wipetower.reach(cfg, own[0], heights[k]))
        if out > 1e-6:
            warns.append("R37 plate %d: the brim of the prime tower goes %.1f mm over the edge of the printable area. Set a smaller "
                         "prime_tower_brim_width in [settings]." % (k, out))
        named = set()
        for i, (ob, x, y) in enumerate(placed):
            b = _box(ob, x, y, _reach(ob))
            if ob.index in named or not wipetower.hits(b, r) or wipetower.hits(_box(ob, x, y), boxes[0]):
                continue
            named.add(ob.index)
            fix = "Put it on another plate, or put fewer or smaller parts on this one"
            if ob.src["position"] is not None or auto == 1:          # a position for one part of a group moves the rest of the group
                for dx, dy, to in _steps([b], [r]):
                    nx, ny = (float("%.2f" % (v + (math.copysign(0.005, d) if d else 0.0))) for v, d in ((x + dx, dx), (y + dy, dy)))
                    if _fits([(ob, nx, ny)], placed[:i] + placed[i + 1:], [r], cfg, bed, lines, (combined or {}).get(k, (0.0, None))[0]):
                        fix = "Move it %.1f mm to the %s: position = [%.2f, %.2f]" % (abs(dx) + abs(dy), to, nx, ny)
                        break
            # shortcut: the validator counts a brim or raft here (R37), no skirt and no brim_ears, so it can be silent; upgrade when a user meets it
            warns.append("R37 plate %d: [[object]] #%d (%s)%s is in the brim of the prime tower (x %.0f..%.0f, y %.0f..%.0f with the brim); "
                         "the first layers would print over each other. %s." % (
                             k, ob.index, ob.name, "" if wipetower.hits(_box(ob, x, y), r) else " with its own %s" % ("raft" if "raft" in (ob.solid[1] or "") else "brim"), r[0], r[2], r[1], r[3], fix))
        for x0, y0, x1, y1 in own:
            if wipetower.beyond(bed, (x0, y0, x1, y1)) > 1e-6:
                errs.append("R37 plate %d: the prime tower (x %.0f..%.0f, y %.0f..%.0f) is not inside the printable area. Use a smaller prime_tower_width or fewer colors." % (k, x0, x1, y0, y1))
        for (x0, y0, x1, y1, _src) in boxes:
            for ob in obs:
                if any(wipetower.hits(_box(ob, x, y), (x0, y0, x1, y1)) for x, y in ob.inst):
                    errs.append("R37 plate %d: [[object]] #%d (%s) overlaps the prime tower (x %.0f..%.0f, y %.0f..%.0f). %s." % (
                        k, ob.index, ob.name, x0, x1, y0, y1,
                        "The part is too large for a place beside the tower. %s enable_prime_tower = false in [settings] (without a tower the colors can "
                        "mix a little where they change), or use a smaller part" % ("Set" if k in tower_plates([ob], cfg, k) else "Put it on another plate, set")
                        if not _has_place(ob, [t[:4] for t in boxes], bed, lines, (combined or {}).get(k, (0.0, None))[0])
                        else ("Use fewer copies" if ob.src["copies"] > 1 else "Move it with position = [x, y]") + ", or put it on another plate" + (
                            ". Thin layers make the tower larger, also an object's own layer_height" if any("layer_height" in o.src["settings"] for o in obs) else "")))
        # one message per problem is enough
    errs[:] = list(dict.fromkeys(errs))


def out_of_reach(objs, cfg, free=lambda ob, x, y: True):
    """Warnings for a filament that no single nozzle can print: a printer with two nozzles gives each its own area, and Studio puts a filament
    on one nozzle for the whole plate (Studio 2.9.2, Print.cpp). free(object, x, y): whether an object alone on its plate can stand there."""
    # shortcut: the filament of each normal part only, no supports, brims, painted colors, height ranges or *_filament settings; upgrade when a user meets one of these at the edge
    areas = [bed_rect({"printable_area": str(a).split(",")}) for a in cfg.get("extruder_printable_area") or []]
    if len(areas) < 2:
        return []
    boxes = {}
    for ob in objs:
        for p in ob.parts:
            if p.subtype == "normal_part":
                lo, hi = p.mesh.bbox()
                for x, y in ob.inst:
                    b = tuple(c + s * (hi[i] - lo[i]) / 2.0 for s in (-1, 1) for i, c in enumerate((x + p.cobj[0], y + p.cobj[1])))
                    boxes.setdefault((ob.src["plate"], p.filament), []).append(b)
    out, whole = [], {key: tuple(fn(e[i] for e in every) for i, fn in enumerate((min, min, max, max))) for key, every in boxes.items()}

    def reached(b, dx=0.0, dy=0.0):
        return any(wipetower.beyond(a, (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy)) <= 1e-6 for a in areas)
    for (k, f), b in sorted(whole.items()):
        if not reached(b):
            on, mine = [ob for ob in objs if ob.src["plate"] == k], [v for (p, _f), v in whole.items() if p == k]
            widest = max(a[2] - a[0] for a in areas)
            fix = "Use a smaller part, move the parts closer together, or put them on two plates"
            if len(boxes[k, f]) == 1 and b[2] - b[0] > widest:
                fix = "Use a part that is at most %.0f mm wide" % widest
            elif len(on) == 1 and len(on[0].inst) == 1:     # alone on the plate: a place at one side, when every filament is reached there
                x, y = on[0].inst[0]
                fix = "Use a smaller part, or less brim or skirt if there is one" if len(boxes[k, f]) == 1 else "Bring the parts of this object closer together in your CAD tool, or use smaller ones"
                spots = []
                for v in mine:
                    for a in areas:
                        d = [max(a[i] - v[i], 0.0) + min(a[i + 2] - v[i + 2], 0.0) for i in (0, 1)]
                        spots += [tuple(float("%.2f" % (c + m + (math.copysign(r, m) if m else 0.0))) for c, m in zip((x, y), d)) for r in (0.0, 0.005)]      # or rounded away from the edge
                spots = [t for t in spots if all(reached(v, t[0] - x, t[1] - y) for v in mine) and free(on[0], *t)]
                if spots:
                    fix = "Put it at one side of the plate: position = [%s, %s]" % tuple(map(rangesmod._g, min(spots, key=lambda t: abs(t[0] - x) + abs(t[1] - y))))
            out.append("plate %d: filament %d prints from x %.0f to %.0f, and no nozzle of this printer can reach all of that (%s). Studio prints a filament with "
                       "one nozzle per plate, so it may refuse to slice. %s." % (
                           k, f, b[0], b[2], ", ".join("nozzle %d: x %.0f to %.0f" % (i, a[0], a[2]) for i, a in enumerate(areas, 1)), fix))
    return out


# ---- XML text -----------------------------------------------------------------------------------
def root_model(job, objs, items, date):
    app = "BambuStudio-%s" % job.profiles.tag_version
    meta = {"Application": app, "BambuStudio:3mfVersion": "1", "Copyright": "", "CreationDate": date, "Description": "",
            "Designer": "", "DesignerCover": "", "DesignerUserId": "", "License": "", "ModificationDate": date,
            "Origin": "", "ProfileCover": "", "ProfileDescription": "", "ProfileTitle": "", "Title": job.title}
    out = [MODEL_OPEN]
    for k in sorted(meta):
        out.append(' <metadata name="%s">%s</metadata>\n' % (k, escape(meta[k])))
    out.append(" <resources>\n")
    ident = " ".join(["1 0 0 0 1 0 0 0 1 0 0 0"][:1])
    for ob in objs:
        out.append('  <object id="%d" p:UUID="%08x-61cb-4c03-9d28-80fed5dfa1dc" type="model">\n   <components>\n' % (ob.wid, ob.index))
        for p in ob.parts:
            out.append('    <component p:path="/3D/Objects/object_%d.model" objectid="%d" p:UUID="%08x-b206-40ff-9872-83e8017abed1" transform="%s"/>\n' % (
                ob.index, p.id, (p.pidx - 1) + (ob.index << 16),
                "1 0 0 0 1 0 0 0 1 %s %s %s" % tuple(g9(x) for x in p.cobj)))
        out.append("   </components>\n  </object>\n")
    out.append(" </resources>\n")
    out.append(' <build p:UUID="%s">\n' % BUILD_UUID)
    for (ob, inst, tx, ty, tz) in items:
        out.append('  <item objectid="%d" p:UUID="%08x-b1ec-4553-aec9-835e5b724bb4" transform="1 0 0 0 1 0 0 0 1 %s %s %s" printable="1"/>\n' % (
            ob.wid, ob.wid + (inst << 16), g9(tx), g9(ty), g9(tz)))
    out.append(" </build>\n</model>\n")
    return "".join(out)


def mesh_stream(ob):
    """Yield text chunks of one sub-model file."""
    yield MODEL_OPEN + ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n <resources>\n'
    for p in ob.parts:
        sx, sy, sz = p.csrc
        yield '  <object id="%d" p:UUID="%08x-81cb-4c03-9d28-80fed5dfa1dc" type="%s">\n   <mesh>\n    <vertices>\n' % (
            p.id, (p.pidx - 1) + (ob.index << 16), "model" if p.subtype == "normal_part" else "other")
        v = array.array("f", p.mesh.v)           # float32, as Studio stores
        if max(map(abs, p.csrc)) > 10000:         # far from the origin (a map, a building) float32 is too coarse: center first
            v = array.array("f", (c - p.csrc[i % 3] for i, c in enumerate(p.mesh.v)))
            sx = sy = sz = 0.0
        nv = len(v) // 3
        for s in range(0, nv, CHUNK):
            e = min(nv, s + CHUNK)
            lines = []
            for i in range(s, e):
                lines.append('     <vertex x="%s" y="%s" z="%s"/>\n' % (
                    g9(v[3 * i] - sx), g9(v[3 * i + 1] - sy), g9(v[3 * i + 2] - sz)))
            yield "".join(lines)
        yield "    </vertices>\n    <triangles>\n"
        t = p.mesh.t
        nt = len(t) // 3
        for s in range(0, nt, CHUNK):
            e = min(nt, s + CHUNK)
            yield "".join('     <triangle v1="%d" v2="%d" v3="%d"/>\n' % (t[3 * i], t[3 * i + 1], t[3 * i + 2]) for i in range(s, e))
        yield "    </triangles>\n   </mesh>\n  </object>\n"
    yield " </resources>\n <build/>\n</model>\n"


def _meta(key, value, ind):
    return '%s<metadata key="%s" value="%s"/>\n' % (ind, key, escape(str(value), {'"': "&quot;"}))


def model_settings(job, objs, nplates, by, n, vp=1, _volume_map=None):
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<config>\n']
    for ob in objs:
        normal = [p for p in ob.parts if p.subtype == "normal_part"]
        ob_ext = normal[0].filament
        out.append('  <object id="%d">\n' % ob.wid)
        out.append(_meta("name", ob.name, "    "))
        out.append(_meta("extruder", ob_ext, "    "))
        for k in sorted(ob.src["settings"]):
            out.append(_meta(k, _value(by, k, ob.src["settings"][k], vp), "    "))
        out.append('    <metadata face_count="%d"/>\n' % sum(p.mesh.n_triangles for p in ob.parts))
        for p in ob.parts:
            out.append('    <part id="%d" subtype="%s" uuid="%s">\n' % (p.id, p.subtype, fake_uuid(job.title, ob.index, p.pidx, p.name)))
            out.append(_meta("name", p.name, "      "))
            out.append(_meta("matrix", "1 0 0 %s 0 1 0 %s 0 0 1 %s 0 0 0 1" % tuple(g9(x) for x in p.cobj), "      "))
            out.append(_meta("source_file", os.path.basename(p.src["mesh"]), "      "))
            out.append(_meta("source_object_id", 0, "      "))
            out.append(_meta("source_volume_id", 0, "      "))
            out.append(_meta("source_offset_x", g9(p.csrc[0]), "      "))
            out.append(_meta("source_offset_y", g9(p.csrc[1]), "      "))
            out.append(_meta("source_offset_z", g9(p.csrc[2]), "      "))
            if _own_filament(p):
                out.append(_meta("extruder", p.filament, "      "))
            for k in sorted(p.src["settings"]):
                out.append(_meta(k, _value(by, k, p.src["settings"][k], vp), "      "))
            out.append('      <mesh_stat face_count="%d" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n' % p.mesh.n_triangles)
            out.append("    </part>\n")
        out.append("  </object>\n")
    ident = 100
    for k in range(1, nplates + 1):
        out.append("  <plate>\n")
        out.append(_meta("plater_id", k, "    "))
        out.append(_meta("plater_name", "", "    "))
        out.append(_meta("locked", "false", "    "))
        out.append(_meta("filament_map_mode", "Auto For Flush", "    "))
        out.append(_meta("filament_maps", " ".join(["1"] * n), "    "))
        out.append(_meta("filament_volume_maps", " ".join(_volume_map or ["0"] * n), "    "))
        for ob in objs:
            if ob.src["plate"] != k:
                continue
            for i in range(len(ob.inst)):
                ident += 1
                out.append("    <model_instance>\n")
                out.append(_meta("object_id", ob.wid, "      "))
                out.append(_meta("instance_id", i, "      "))
                out.append(_meta("identify_id", ident, "      "))
                out.append("    </model_instance>\n")
        out.append("  </plate>\n")
    out.append("</config>\n")
    return "".join(out)


def height_ranges_xml(objs, by, vp=1):
    """Metadata/layer_config_ranges.xml. The object id there is the object's 1-based place in the model (build order), which is the
    job order here: the build items are written sorted by object (see build), and Studio makes its model objects in that order."""
    by_obj = {}
    for ob in objs:
        for r in ob.src.get("height_ranges") or []:
            opts = [("layer_height", rangesmod._g(r["layer_height"])), ("extruder", str(r.get("filament", 0)))]
            opts += [(k, _value(by, k, r["settings"][k], vp)) for k in sorted(r["settings"])]
            by_obj.setdefault(ob.index, []).append((r["min_z"], r["max_z"], opts))
    return rangesmod.to_xml(by_obj)


def _check_ranges_output(path, rep=None):
    """Runs the validator's height range rule (R40) on the finished file: it needs the object heights, the plates and the prime tower.
    A file that breaks it is removed and the build fails."""
    from . import validate as vmod
    rep = rep or vmod.validate(path)
    bad = [f for f in rep.findings if f.rule == "R40" and (f.level == "error" or "dropped" in (f.keys or ()))]
    if bad:
        os.remove(path)
        raise JobError([("" if "layer_height" in (f.keys or ()) else "height range: ") + f.msg for f in bad])
    return ["height range: %s" % f.msg for f in rep.findings if f.rule == "R40" and f.level == "warning"]


def _check_support_output(path, job, rep=None):
    """R42 and R43 on the finished file (design 2.0a2 3.1). By the finding's part (keys), never its text: soft_tpu (E6) stops every job;
    pair and slot (E4, E5, E10) stop a support recipe job and are warnings in other jobs; R43 lines are warnings, except the bottom-gap
    line (lint rule 7 gives the version text). A stopped build removes the file."""
    from . import validate as vmod
    from .recipes import SUPPORT
    rep = rep or vmod.validate(path)
    recipe_job = any(r in SUPPORT["recipes"] for r in getattr(job, "recipes", []))
    errs, warns = [], []
    for f in rep.findings:
        keys = f.keys or frozenset()
        if f.rule == "R42":
            (errs if "soft_tpu" in keys or recipe_job else warns).append("support: %s" % f.msg)
        elif f.rule == "R43" and "bottom_gap" not in keys:
            warns.append("support: %s" % f.msg)
    if errs:
        os.remove(path)
        raise JobError(errs)
    return warns


def _value(by, key, v, vp=1):
    """The text of a setting on an object, part or height range. vp: the entries that a per-nozzle setting needs on a printer with more than one
    nozzle; Studio keeps the print's value for a nozzle that has no entry here (Studio 2.9.2, PrintObject.cpp)."""
    nv = normalize(by[key], v)
    if isinstance(nv, list):
        if by[key].get("variant") == "print" and len(nv) == 1:
            return ",".join([str(nv[0])] * vp)
        return ";".join(str(x) for x in nv)
    return nv


def custom_gcode_xml(job, cfg, n, plate_heights, nplates, objs=(), warns=None):
    """Returns (xml text or None). Raises JobError on bad z."""
    if not job.layer_gcode:
        return None
    first = float(cfg["initial_layer_print_height"]) if not isinstance(cfg["initial_layer_print_height"], list) else float(cfg["initial_layer_print_height"][0])
    lh = float(cfg["layer_height"]) if not isinstance(cfg["layer_height"], list) else float(cfg["layer_height"][0])
    errs = []
    by_plate = {}
    for g in job.layer_gcode:
        k = g["plate"]
        if k < 1 or k > nplates:
            errs.append("[[layer_gcode]] z=%s: plate %d does not exist (the job has %d)" % (g["z"], k, nplates)); continue
        z = g["z"]
        steps = (z - first) / lh
        nearest = first + round(steps) * lh
        here = [ob.src for ob in objs if ob.src["plate"] == k]
        own = {float(o["settings"].get("layer_height", lh)) for o in here} or {lh}
        raft = max([float(o["settings"].get("raft_layers", cfg.get("raft_layers") or 0)) for o in here] or [0])
        level, text = rangesmod.layer_note(z, first, lh, own, [r["min_z"] for o in here for r in o.get("height_ranges") or []], raft > 0, k) or (None, None)
        top, room = plate_heights[k], rangesmod.raft_room([o["settings"] for o in here], cfg, first, lh)
        high = z > top + 0.0011 + room
        if level == "warn" and not (high and room):
            if warns is not None:
                warns.append("[[layer_gcode]] z=%s: %s. Studio runs it at the nearest layer%s" % (gs(z), text, rangesmod.OVER_RAFT % gs(top) if room and z > top + 0.0011 else ""))
        elif level == "error":
            lo = max(first, nearest)
            errs.append("[[layer_gcode]] z=%s is not the top of a layer (first layer %.3g, then every %.3g mm). Nearest layer top: %s" % (z, first, lh, gs(lo)))
            continue
        if high and not room:
            errs.append("[[layer_gcode]] z=%s is above the top of the model on plate %d (%s mm)" % (z, k, gs(top)))
            continue
        if high and warns is not None:                      # no stop: 2.1.0 built it up to a few mm above the raft
            warns.append("[[layer_gcode]] z=%s: %s" % (gs(z), rangesmod.above_raft(top, room, k)))
        by_plate.setdefault(k, []).append(g)
    if errs:
        raise JobError(errs)
    for k in sorted(by_plate) if cfg.get("print_sequence") == "by object" and warns is not None else ():
        if sum(ob.src["plate"] == k for ob in objs) > 1:
            warns.append("[[layer_gcode]] plate %d: %s" % (k, rangesmod.BY_OBJECT))
    pause = cfg.get("machine_pause_gcode", "")
    mode = "SingleExtruder" if n == 1 else "MultiAsSingle"
    out = ['<?xml version="1.0" encoding="utf-8"?>\n<custom_gcodes_per_layer>\n']
    for k in sorted(by_plate):
        out.append('<plate>\n<plate_info id="%d"/>\n' % k)
        for g in sorted(by_plate[k], key=lambda x: x["z"]):
            if g["kind"] == "temperature":
                typ, extra, gc = 4, "M104 S%d" % int(g["value"]), "M104 S%d" % int(g["value"])
            elif g["kind"] == "pause":
                typ = 1
                extra = g["value"] if isinstance(g["value"], str) else ""
                gc = pause if isinstance(pause, str) else ""
            else:
                typ, extra, gc = 4, str(g["value"]), str(g["value"])
            q = {'"': "&quot;", "\n": "&#10;"}
            out.append('<layer top_z="%s" type="%d" extruder="1" color="" extra="%s" gcode="%s"/>\n' % (gs(g["z"]), typ, escape(extra, q), escape(gc, q)))
        out.append('<mode value="%s"/>\n</plate>\n' % mode)
    out.append("</custom_gcodes_per_layer>\n")
    return "".join(out)


# ---- ZIP ------------------------------------------------------------------------------------------
def _info(name):
    zi = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = 0o644 << 16
    zi.create_system = 3
    return zi


class Writer:
    def __init__(self, path):
        self.z = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True)

    def text(self, name, s):
        self.z.writestr(_info(name), s.encode("utf-8"), compresslevel=6)

    def stream(self, name, chunks):
        with self.z.open(_info(name), "w", force_zip64=True) as f:
            for c in chunks:
                f.write(c.encode("utf-8"))

    def close(self):
        self.z.close()


def replace_output(tmp, path):
    """Puts the finished file in place. Windows refuses that while another program has the old one open."""
    try:
        os.replace(tmp, path)
    except OSError as e:
        os.remove(tmp)
        raise JobError(["%s cannot be written (%s). If it is open in Bambu Studio, close it there, or give the new file another name with --out" % (path, e.strerror or e)])


def check_output(path, own):
    """The output goes into a folder that exists and never over one of the user's own files (own: the job file and its meshes)."""
    if not os.path.isdir(os.path.dirname(path)):
        raise JobError(["the output folder %s does not exist. Make it, or give another place with output in the job or --out" % os.path.dirname(path)])
    if os.path.isdir(path):
        raise JobError(["the output %s is a folder. Give a file name, for example %s" % (path, os.path.join(path, "project.3mf"))])
    for f in own:
        if os.path.exists(path) and os.path.exists(f) and os.path.samefile(path, f):
            raise JobError(["the output would overwrite %s, which the job reads. Give the project another name with output = \"...\" in the job or --out" % os.path.basename(f)])


def build(job, out_path=None):
    """Build the 3MF for a loaded job. Returns a Summary-like object with .path .config .objects .warnings."""
    ps = job.profiles
    mcfg, _m = ps.resolve("machine", job.printer)
    bed = bed_rect(mcfg)
    height = float(mcfg.get("printable_height", ["250"])[0] if isinstance(mcfg.get("printable_height"), list) else mcfg.get("printable_height", 250))
    objs, errs, warns = load_geometry(job, bed, height)
    nplates = 0
    unread = []
    lines = purgeline.lines(mcfg, unread)                   # bed coordinates, like the instance positions
    keep_out = purgeline.band(mcfg)                         # the front box: the automatic move goes behind it
    pname = purgeline.model(mcfg)
    unread = ["R41 " + purgeline.unread_message(u, pname) for u in unread]
    warns.extend(unread)
    if not errs:
        combined = set_margins(job, objs, mcfg)
        seq = job.settings.get("print_sequence", ps.resolve("process", job.process)[0].get("print_sequence"))
        head = [float(mcfg.get(k, d)) for k, d in (("extruder_clearance_max_radius", 68), ("nozzle_height", 4))]

        def place(tight=(), warns=None):
            notes = {"blocked": {}, "shifted": {}, "roomy": set()}
            nplates = layout(objs, bed, errs, keep_out, combined, notes, [b for b, w, _t in lines if w != purgeline.FRONT], head if seq == "by object" else None, warns,
                             purgeline.excluded(dict(mcfg, **job.settings)), tight)
            load_line_collisions(objs, lines, errs, None, combined, notes["blocked"], pname, bed, job.turnable, purgeline.excluded(mcfg))
            return notes, nplates
        notes, nplates = place(warns=warns)
    if errs:
        raise JobError(errs + ["warning: " + u for u in unread])   # a line not read stays visible when the job stops (Fable 1.5.3 item 6)
    plate_heights = {k: max(ob.h for ob in objs if ob.src["plate"] == k) for k in range(1, nplates + 1)}
    max_h = max(plate_heights.values())
    job.warnings = warns
    before_lint = len(warns)
    res = cfgmod.build_config(job, plates=nplates, max_height=[plate_heights[k] for k in range(1, nplates + 1)])
    cfg = res.config
    n = res.n
    for i in sorted(res.own_tool):          # Studio's command line does not keep filament_volume_map, so a slice check does not prove the tool
        warns.append("filament %d (%s) prints only with the 2.85 mm TPU tool. The project names that tool, but this is not yet confirmed in the Studio window: "
                     "check in Studio that this filament is on the 2.85 mm tool before you print." % (i + 1, job.filaments[i]["preset"]))
    warns.extend(lintmod.lint(job, cfg, objs, res))          # settings lint: warnings only, never blocks
    warns.extend(orient.check(job, objs, cfg))               # O7, O8: turned objects only, warnings only
    job.orient_lines = [h for h in [orient.hint(job, objs, cfg)] if h]
    job.top_line = lintmod.top_hint(job, cfg, objs)
    towers = tower_plates(objs, cfg, nplates)
    for k, (used, _grows, own) in towers.items():           # build_config() does not know the plates' filaments: it sized for all slots
        for key, v in zip(("wipe_tower_x", "wipe_tower_y"), wipetower.position(own, used, plate_heights[k], bed)):
            cfg[key][k - 1] = "%g" % v
    stuck = clear_tower(objs, cfg, plate_heights, bed, towers, lines, combined)
    tight = {k for k in notes["roomy"] for on in [[ob for ob in objs if ob.src["plate"] == k]]
             if k in stuck or out_of_reach(on, cfg) or any(_over(ob, bed) > 1e-6 for ob in on)}
    if tight:       # the room for the brims leaves no place beside the prime tower, or none that one nozzle reaches, or puts a brim over the edge: the small gap again
        def faults(k, stuck):
            on = [ob for ob in objs if ob.src["plate"] == k]
            return k in stuck, bool(out_of_reach(on, cfg)), any(_over(ob, bed) > 1e-6 for ob in on)
        wide = {k: faults(k, stuck) for k in tight}
        notes = place(tight)[0]                             # errs is empty here: what this trial adds is not the job's fault
        again = clear_tower(objs, cfg, plate_heights, bed, towers, lines, combined)
        keep = tight if errs else {k for k in tight - stuck if faults(k, again) >= wide[k]}
        errs.clear()
        if keep:                                            # the small gap does not help there: keep the room for the brims
            notes = place(tight - keep)[0]
            clear_tower(objs, cfg, plate_heights, bed, towers, lines, combined)
    undone = {}
    if notes["shifted"]:
        # a group that layout moved behind the load line must not land on the prime tower (the tower needs cfg, so it is checked here)
        undone = undo_tower_shifts(objs, cfg, plate_heights, bed, notes["shifted"], towers)
        if undone:
            load_line_collisions(objs, lines, errs, None, combined, undone, pname, bed, job.turnable, purgeline.excluded(mcfg))
    late = []                                               # the auto_brim warnings are about the final places
    load_line_collisions(objs, lines, [], late, combined, undone, pname, bed)
    warns[before_lint:before_lint] = late
    tower_collisions(objs, cfg, plate_heights, bed, towers, lines, combined, errs, warns)
    warns.extend(brim_warnings(objs, nplates))

    def free(ob, x, y):
        k = ob.src["plate"]
        keep = [wipetower.reach(cfg, t, plate_heights[k]) for n, grows, own in [towers[k]] for t in wipetower.tower_boxes(own, n, plate_heights[k], bed, k, grows)] if k in towers else []
        return wipetower.beyond(bed, _box(ob, x, y, _reach(ob))) <= 1e-6 and _fits([(ob, x, y)], [], keep, cfg, bed, lines, combined.get(k, (0.0, None))[0])
    warns.extend(out_of_reach(objs, cfg, free))
    each = res.vp if len(cfgmod.nozzle_types(cfg)) > 1 else 1   # entries of a per-nozzle setting on an object
    corner = purgeline.excluded(cfg)
    for ob in objs:
        over = _over(ob, bed)
        if over > 1e-6:                                     # the part itself is inside (layout), so this is its brim, skirt or raft
            warns.append("plate %d: [[object]] #%d (%s): %s goes %.1f mm over the edge of the printable area; Studio may refuse to slice it. Make it "
                         "smaller, or move the part away from the edge." % (ob.src["plate"], ob.index, ob.name, ob.grow_label, over))
        if corner and any(wipetower.hits(_box(ob, x, y), corner) for x, y in ob.inst):
            warns.append("R41 plate %d: [[object]] #%d (%s) %s (position = [x, y])." % (ob.src["plate"], ob.index, ob.name, purgeline.excluded_message(corner)))
    xml_gc = None
    try:
        xml_gc = custom_gcode_xml(job, cfg, n, plate_heights, nplates, objs, warns)
    except JobError as e:
        errs.extend(e.problems)
    tray.check(job, objs, cfg, nplates, errs, warns)
    if errs:
        raise JobError(errs + ["warning: " + u for u in unread])

    # ids (spec 3.3): one counter for parts and wrappers
    counter = 1
    for ob in objs:
        for j, p in enumerate(ob.parts, 1):
            p.id = counter; p.pidx = j; counter += 1
        ob.wid = counter; counter += 1

    # build items: object origin = center of the normal-part bbox; z = half height
    cols = colum_count(nplates)
    sx = (bed[2] - bed[0]) * (1.0 + LOGICAL_PLATE_GAP)
    sy = (bed[3] - bed[1]) * (1.0 + LOGICAL_PLATE_GAP)
    items = []
    for ob in objs:
        k = ob.src["plate"] - 1
        ox, oy = (k % cols) * sx, -(k // cols) * sy
        for i, (x, y) in enumerate(ob.inst):
            items.append((ob, i, ox + x, oy + y, ob.h / 2.0))
    items.sort(key=lambda t: (t[0].index, t[1]))

    date = time.strftime("%Y-%m-%d", time.gmtime(int(os.environ.get("SOURCE_DATE_EPOCH", time.time()))))
    if out_path:
        path = os.path.abspath(out_path)               # --out is relative to where the command runs
    else:
        path = job.output                              # "output" in the job is relative to the job file
        if not os.path.isabs(path):
            path = os.path.join(os.path.dirname(job.path), path)
    check_output(path, [job.path] + [f for f in [job.ledger_path] if f] + [p["mesh"] for o in job.objects for p in o["parts"] if p.get("mesh_obj") is None])
    tmp = path + ".part"
    w = Writer(tmp)
    try:
        w.text("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
               ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
               ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
               ' <Default Extension="png" ContentType="image/png"/>\n <Default Extension="gcode" ContentType="text/x.gcode"/>\n</Types>')
        w.text("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
               ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="%s"/>\n</Relationships>' % REL_MODEL)
        w.text("3D/3dmodel.model", root_model(job, objs, items, date))
        rels = ['<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n']
        for i, ob in enumerate(objs, 1):
            rels.append(' <Relationship Target="/3D/Objects/object_%d.model" Id="rel-%d" Type="%s"/>\n' % (ob.index, i, REL_MODEL))
        rels.append("</Relationships>")
        w.text("3D/_rels/3dmodel.model.rels", "".join(rels))
        for ob in objs:
            w.stream("3D/Objects/object_%d.model" % ob.index, mesh_stream(ob))
        w.text("Metadata/project_settings.config", cfgmod.dumps(cfg))
        w.text("Metadata/model_settings.config", model_settings(job, objs, nplates, ps.options, n, each, list(cfg.get("filament_volume_map") or []) or None))
        if xml_gc:
            w.text("Metadata/custom_gcode_per_layer.xml", xml_gc)
        xml_ranges = height_ranges_xml(objs, ps.options, each)
        if xml_ranges:
            w.text(rangesmod.FILE, xml_ranges)
        w.text("Metadata/slice_info.config", '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n  <header>\n    <header_item key="X-BBL-Client-Type" value="slicer"/>\n'
               '    <header_item key="X-BBL-Client-Version" value="%s"/>\n  </header>\n</config>\n' % ps.tag_version)
        seq = ",".join('"plate_%d":{"nozzle_sequence":[],"optimal_assignment":[],"sequence":[]}' % k for k in sorted(range(1, nplates + 1), key=str))
        w.text("Metadata/filament_sequence.json", "{%s}" % seq)
        w.close()
        support = n >= 2 or any(str((o.get("settings") or {}).get("enable_support", cfg.get("enable_support"))).lower() in ("1", "true")
                                for o in [{"settings": {}}] + list(job.objects))
        if xml_ranges or support or towers:
            from . import validate as vmod
            rep = vmod.validate(tmp)                               # one validator run for both checks
            warns.extend(_check_ranges_output(tmp, rep))
            if support:
                warns.extend(_check_support_output(tmp, job, rep))
    except BaseException:                                          # the user's earlier file stays, and no partial one
        try:
            w.close()
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        raise
    replace_output(tmp, path)

    class Summary:
        pass
    s = Summary()
    s.path = path
    s.result = res
    s.config = cfg
    s.objects = objs
    s.plates = nplates
    s.towers = sorted(towers)                                # the plates that get a prime tower
    s.items = items
    s.warnings = warns
    s.max_height = max_h
    return s
