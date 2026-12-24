"""Orientation (2.0.0-alpha.3): the object key rotate = [x, y, z], in degrees, X first, then Y, then Z, about the fixed plate axes.
The builder turns the mesh (Mesh.turn); every transform in the file stays identity plus offset.
shortcut: one small module (parse, checks, hint, summary text, data loader); the mesh measures stay in mesh.py. Limit: none.
"""
import json
import math
import os
import re

from . import wipetower

CONTACT_MIN = 20.0              # mm2 (O7) and mm2 (O8): head choices, no source (design 3; probes p3-p5 check them on real Studio)
OVERHANG_MIN = 25.0
STRENGTH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "strength.json")
with open(STRENGTH, encoding="utf-8") as _f:
    DATA = json.load(_f)


def _one(v, default=None):
    return (v[0] if v else default) if isinstance(v, list) else (default if v is None else v)


def _f(x):
    return ("%.1f" % x).rstrip("0").rstrip(".")


def parse_rotate(value, where, chk):
    """None (no key, or all three angles 0 after % 360) or a tuple of three floats in [0, 360). O1 on a bad value."""
    if value is None:
        return None
    if not (isinstance(value, list) and len(value) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
            and all(math.isfinite(v) and -360 <= v <= 360 for v in value)):
        chk.err(where, "must be [x, y, z] in degrees, each from -360 to 360 (X first, then Y, then Z, about the plate axes)")
        return None
    rot = []
    for v in value:
        a = float(v) % 360.0
        rot.append(0.0 if a == 360.0 else a)            # -1e-20 % 360.0 is 360.0
    return tuple(rot) if any(rot) else None


def check(job, objs, cfg):
    """O7 (contact) and O8 (overhang) warning lines for each turned object (design 3.1-3.3). Never an error. Objects without a turn
    are not checked (D7)."""
    from .recipes import SUPPORT
    band = float(_one(cfg.get("initial_layer_print_height"), 0.2))
    recipe = any(r in SUPPORT["recipes"] for r in getattr(job, "recipes", []))
    out = []
    for ob in objs:
        if not ob.src.get("rotate"):
            continue
        normal = [p for p in ob.parts if p.subtype == "normal_part"]
        z0 = ob.lo[2]
        area = sum(p.mesh.contact_area(z0, band) for p in normal)
        if area < CONTACT_MIN:
            out.append('object "%s": after the turn it stands on an edge or a point: about %d mm2 lies on the plate (under %d mm2). Almost '
                       'no bed contact: the print will likely fail. Use support, a brim, or a flat face (a bevel) in the model.'
                       % (ob.name, round(area), CONTACT_MIN))
        if recipe or wipetower.support_on(ob.src["settings"], cfg) or any(p.subtype == "support_enforcer" for p in ob.parts):
            continue
        # shortcut: support_threshold_angle 0 ("auto" in Studio) is read as 30. Limit: such a job can get a line Studio would not agree
        #   with; upgrade when Studio's auto threshold is read from its source
        angle = float(_one(ob.src["settings"].get("support_threshold_angle", cfg.get("support_threshold_angle")), 30)) or 30.0
        over = sum(p.mesh.overhang_area(z0, band, angle) for p in normal)
        if over >= OVERHANG_MIN:
            out.append('object "%s": after the turn about %d mm2 of faces point down at less than %s deg, and support is off. '
                       'Add recipe = "support-tree" or turn on support. Not applied.' % (ob.name, round(over), _f(angle)))
    return out


def _tallest(ob):
    return max((p for p in ob.parts if p.subtype == "normal_part"), key=lambda p: p.mesh.bbox()[1][2] - p.mesh.bbox()[0][2])


def _filament(ob, cfg):
    """(slot, filament_type) of the object's tallest normal part."""
    part = _tallest(ob)
    return part.filament, str(_one((cfg.get("filament_type") or [])[part.filament - 1:part.filament], ""))


def turned_line(ob):
    """'turned X 45, Y 0, Z 0 deg (X, then Y, then Z); was 20 x 20 x 20 mm' (the box of the normal parts as drawn), or None."""
    if not ob.src.get("rotate"):
        return None
    boxes = [p.mesh.bbox0 for p in ob.parts if p.subtype == "normal_part"]
    was = [max(b[1][i] for b in boxes) - min(b[0][i] for b in boxes) for i in range(3)]
    return "turned X %.9g, Y %.9g, Z %.9g deg (X, then Y, then Z); was %s x %s x %s mm" % (ob.src["rotate"] + tuple(_f(x) for x in was))


HEIGHT = "Height ranges and layer G-code z values count from the plate after the turn."


def _n(x, places=9):
    s = ("%.*f" % (places, x)).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


FEA_KEYS = ("wall_loops", "outer_wall_line_width", "inner_wall_line_width", "top_shell_layers", "bottom_shell_layers", "sparse_infill_density",
            "sparse_infill_pattern")


def _q(s):
    """Text as a TOML string. JSON's own form, but no surrogate pairs (TOML has none) and no bare DEL."""
    return json.dumps(str(s), ensure_ascii=False).replace("\x7f", "\\u007f")


def _toml(v):
    """A setting value as TOML: a plain number stays a number, all else is text ("15%", "gyroid")."""
    s = str(_one(v, ""))
    return s if re.fullmatch(r"-?(0|[1-9]\d*)(\.\d+)?", s) else _q(s)


def fea_block(ob, cfg):
    """The FEA handoff block of an object (design 6.2, D10): R = Rz Ry Rx, the print Z axis in the source mesh frame, the final print
    settings of the object (its tallest normal part's), and each modifier part with its box as drawn and the keys it sets, and each negative part with
    its box (it cuts that material away)."""
    from . import __version__
    rot = ob.src.get("rotate") or (0.0, 0.0, 0.0)
    cs = []
    for a in rot:
        exact = {0.0: (1, 0), 90.0: (0, 1), 180.0: (-1, 0), 270.0: (0, -1)}.get(a)
        cs.append(exact or (math.cos(math.radians(a)), math.sin(math.radians(a))))
    (cx, sx), (cy, sy), (cz, sz) = cs
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
    mul = lambda a, b: [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]   # noqa: E731
    r = mul(rz, mul(ry, rx))
    row = lambda v: ", ".join(_n(x) for x in v)                                                         # noqa: E731
    slot, ftype = _filament(ob, cfg)
    body = _tallest(ob)
    final = dict(cfg, **dict(ob.src["settings"], **body.src["settings"]))
    other = ["part %s" % _q(p.name) for p in ob.parts if p.subtype == "normal_part" and p is not body and p.src["settings"] != body.src["settings"]]
    other += ["height range %s to %s mm" % (_n(r["min_z"]), _n(r["max_z"])) for r in ob.src.get("height_ranges") or []]
    mods = []
    for p in ob.parts:
        if p.subtype in ("modifier_part", "negative_part"):
            lo, hi = p.mesh.bbox0
            cut = p.subtype == "negative_part"
            mods += ["[[orientation.%s.%s]]" % (_q(ob.name), "negative_part" if cut else "modifier"), "name = %s" % _q(p.name),
                     "box_min_mm = [%s]" % ", ".join(_n(x, 3) for x in lo), "box_max_mm = [%s]" % ", ".join(_n(x, 3) for x in hi),
                     "removes_material = true" if cut else
                     "settings = {%s}" % ", ".join("%s = %s" % (k, _toml(v)) for k, v in sorted(p.src["settings"].items()))]
    return "\n".join([
        "[orientation.%s]" % _q(ob.name),
        "mesh = [%s]" % ", ".join(_q(x) for x in dict.fromkeys(os.path.basename(p.src["mesh"]) for p in ob.parts)),
        'units = "%s"' % ob.parts[0].src["units"],
        "rotate_deg = [%.9g, %.9g, %.9g]" % rot,                # after % 360: -90 shows as 270
        'order = "X, then Y, then Z, about the fixed plate axes (R = Rz Ry Rx)"',
        "matrix = [%s]" % ",  ".join(row(v) for v in r),
        "build_dir_in_mesh = [%s]" % row(r[2]),
        "size_on_plate_mm = [%s, %s, %s]" % (_n(ob.w, 3), _n(ob.d, 3), _n(ob.h, 3)),
        "layer_height = %s" % _one(ob.src["settings"].get("layer_height", cfg.get("layer_height"))),      # per object: Studio reads none from a part
        "filament = { slot = %d, type = %s }" % (slot, _q(ftype))]
        + ["%s = %s" % (k, _toml(final[k])) for k in FEA_KEYS if k in final]
        + ["# not in these values: %s" % x for x in other]
        + ['builder = "%s"' % __version__] + mods) + "\n"


def hint(job, objs, cfg):
    """One hint: line, or None (design 5.1): a tall thin object (h >= 20 mm and h >= 4 x the smaller base side) in a job with no rotate
    key and no tower. The lay-down turn that gives the lower height and fits the bed; strength across layers from
    strength.json for the filament of the object's tallest part. Never 45 deg (that needs the load case: the FEA offer).
    shortcut: the hint reads the box, not the load. Limit: a tall part with no load gets the line too; the user silences it with
    rotate = [0, 0, 0]. Upgrade with the FEA load case (2.0.0 item E).
    shortcut: tension only. Limit: impact across layers is worse (12 to 52 % on the sheets) and the hint does not say so; upgrade when
    impact data is in strength.json."""
    if any(o.get("rotate_given") for o in job.objects) or getattr(job, "calibration", None) \
            or any(g.get("tower") for g in job.layer_gcode):
        return None
    tall = [ob for ob in objs if ob.h >= 20.0 and ob.h >= 4 * min(ob.w, ob.d)]
    if not tall:
        return None
    ob = max(tall, key=lambda o: o.h / min(o.w, o.d))         # max() keeps the first of equals: a tie goes to the first in job order
    from .package import bed_rect
    b = bed_rect(cfg)
    fits = lambda x, y: x <= b[2] - b[0] and y <= b[3] - b[1]   # noqa: E731
    axes = [("[0, 90, 0]", (ob.h, ob.d)), ("[90, 0, 0]", (ob.w, ob.h))]
    if ob.w > ob.d:
        axes.reverse()
    turn = next((t for t, box in axes if fits(*box)), None)
    if turn is None:
        return None
    slot, ftype = _filament(ob, cfg)
    ftype = ftype or "this filament"                          # no filament_type in the config: no row, the generic range
    row = DATA["types"].get(ftype) or {}
    fibre = row.get("fibre") or (not row and ftype.endswith(("-CF", "-GF")))
    use = row if row.get("maker_pct") else DATA["generic"]
    return ('hint: object "%s" stands %s mm tall on a %s x %s mm base. A pull or bend along its length loads the layer bonds: across layers '
            '%s keeps about %d to %d %% of its in-plane strength in maker tests [%s]%s.%s If it carries load, lay it down with rotate = %s. '
            'Not applied.' % (ob.name, _f(ob.h), _f(ob.w), _f(ob.d), ftype, use["maker_pct"][0], use["maker_pct"][1], ", ".join(use["sources"]),
                              "" if use is row else " (no maker data for %s)" % ftype, " Fibres do not help across layers." if fibre else "", turn))
