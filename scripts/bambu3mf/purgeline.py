"""The nozzle load line at the front of the P1S bed (rule R41, 1.5.0). Stdlib only.

Before the first layer the P1S start G-code (vendored machine_start_gcode, section "nozzle load line", the same in Studio
2.8.2, 2.9.1 and 2.9.2) draws a line along the front of the bed:

    G1 X18.0 Y1.0 Z0.8 F18000;Move to start position
    G0 X240 E15 ...        along Y 1.0               (0.6 mm nozzle: E25)
    G0 Y11 E0.700 ...      up at X 240                (0.6 mm nozzle: up to Y 15)
    G0 Y1.5 E0.700         back down to Y 1.5
    G0 X18 E15 ...         along Y 1.5

A part that reaches into the band from X 18 to that X, Y 1 to that Y is printed over the line. The band is read from these moves
in the machine config (0.2 and 0.4 mm nozzles: X 18..240, Y 1..11; 0.6 mm: X 18..240, Y 1..15). It is used only when the
printer model is the P1S and the start G-code holds the moves in this order, so a changed start G-code or another printer gets
no band. 1.5.0 covers the P1S only.
"""
import re

P1S_MODEL = "Bambu Lab P1S"
START = "G1 X18.0 Y1.0 Z0.8"
X0, Y0 = 18.0, 1.0
_MOVES = re.compile(r"\nG0 X(\d+(?:\.\d+)?) E[\d.]+[^\n]*\nG0 Y(\d+(?:\.\d+)?) E[\d.]+[^\n]*\nG0 X[\d.]+\n(?:G0 E[\d.]+\n)?"
                    r"G0 Y1\.5 E[\d.]+[^\n]*\nG0 X18 E[\d.]+")


def _one(v):
    if isinstance(v, list):
        return v[0] if v else None
    return v


def band(cfg):
    """(x0, y0, x1, y1) of the load-line band for this machine config, in bed coordinates, or None."""
    if not isinstance(cfg, dict) or _one(cfg.get("printer_model")) != P1S_MODEL:
        return None
    start = _one(cfg.get("machine_start_gcode"))
    if not isinstance(start, str):
        return None
    at = start.find(START)
    if at < 0:
        return None
    m = _MOVES.search(start, at)
    if m is None or m.start() - at > 400:                   # the moves follow the start move (a heat-up line between)
        return None
    x1, y1 = float(m.group(1)), float(m.group(2))
    if not (X0 < x1 and Y0 < y1):
        return None
    return (X0, Y0, x1, y1)


EPS = 1e-6                                                  # a box that touches the band, up to float rounding, is clear of it


def hits(box, b):
    """True when the box (x0, y0, x1, y1) overlaps the band b by more than EPS."""
    return box[2] > b[0] + EPS and box[0] < b[2] - EPS and box[3] > b[1] + EPS and box[1] < b[3] - EPS


def message(front, b, label=None, grow=0.0):
    """The text for a part whose front edge is at y `front`. With a brim or skirt (label, grow mm) the printed edge is `grow` further front."""
    s = ("reaches into the nozzle load line that the P1S start G-code draws before the first layer (x %g..%g, y %g..%g): "
         "its front edge is at y %.1f" % (b[0], b[2], b[1], b[3], front))
    if label and grow > 0:
        s += ", and with %s the first layer reaches y %.1f" % (label, front - grow)
    return s


# ---- brim and skirt (1.5.1) ---------------------------------------------------------------------------------
# A brim or a skirt is printed on the first layer, so it can reach the load line from outside the part. `get(key)` returns the
# effective value of a setting (the object's own value first, then the process or project value), as a string, a number or a
# one-element list; None when it is not known.

def _num(v):
    v = _one(v)
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _word(v):
    v = _one(v)
    return None if v is None else str(v).strip()


_BRIM_NAMES = {"outer_only": "outer brim", "outer_and_inner": "outer and inner brim", "brim_ears": "brim with ears"}


def brim_margin(get):
    """(mm, label): how far a brim reaches beyond the part. outer_only, outer_and_inner and brim_ears: brim_object_gap + brim_width
    (when the width is above 0). inner_only and no_brim: 0. auto_brim: 0 here (see auto_width)."""
    kind = _word(get("brim_type"))
    width = _num(get("brim_width"))
    gap = _num(get("brim_object_gap")) or 0.0
    if kind in _BRIM_NAMES and width is not None and width > 0:
        return max(gap, 0.0) + width, "a %g mm %s (brim_type %s, brim_width %g, brim_object_gap %g)" % (width, _BRIM_NAMES[kind], kind, width, gap)
    return 0.0, None


def auto_width(get):
    """The widest brim Studio may add for brim_type auto_brim, or 0.0 for another brim type. Brim.cpp is not vendored; the job's own
    brim width is the bound (head REVIEW-P0 Q3)."""
    if _word(get("brim_type")) != "auto_brim":
        return 0.0
    width = _num(get("brim_width"))
    if width is None or width <= 0:
        return 0.0
    return max(_num(get("brim_object_gap")) or 0.0, 0.0) + width


def skirt_margin(get):
    """(mm, label): skirt_distance + skirt_loops x initial_layer_line_width when skirt_loops is above 0, else 0."""
    loops = _num(get("skirt_loops"))
    if loops is None or loops <= 0:
        return 0.0, None
    dist = max(_num(get("skirt_distance")) or 0.0, 0.0)
    line = _num(get("initial_layer_line_width"))
    if line is None or line <= 0:
        # Studio's automatic first layer line width is not vendored; 2 x the nozzle diameter is a stated upper bound.
        line = 2.0 * (_num(get("nozzle_diameter")) or 0.0)
    return dist + loops * line, "a skirt (skirt_loops %g, skirt_distance %g, first layer line width %g)" % (loops, dist, line)


def per_object_skirt(get):
    """True when each object gets its own skirt (skirt_per_object 1, the Studio default), False for one skirt round the plate."""
    v = _word(get("skirt_per_object"))
    return v is None or v.lower() not in ("0", "false")


def object_skirt(get, process_get):
    """True when an object's own skirt counts: the object's value OR the process value says one skirt per object. Whether an
    object setting can switch the plate's skirt mode is not proven, so the object's skirt is never dropped."""
    return per_object_skirt(get) or per_object_skirt(process_get)


def _larger_skirt(get, process_get):
    """An object's getter with skirt_loops and skirt_distance never below the process values. Whether Studio reads these keys per
    object is not proven, so an object can raise its skirt margin but not lower it."""
    def larger(key):
        v = get(key)
        if key in ("skirt_loops", "skirt_distance"):
            p = process_get(key)
            if (_num(p) or 0.0) > (_num(v) or 0.0):
                return p
        return v
    return larger


def margin(get, skirt=True, process_get=None):
    """(mm, label): the front margin of one object. Brim and skirt together add up (conservative: the skirt may be laid outside
    the brim). skirt=False leaves the skirt out (a combined skirt goes round the whole plate, see skirt_margin). With
    process_get, the skirt uses the larger of the object value and the process value for skirt_loops and skirt_distance."""
    bm, bl = brim_margin(get)
    sm, sl = skirt_margin(_larger_skirt(get, process_get) if process_get else get) if skirt else (0.0, None)
    labels = [x for x in (bl, sl) if x]
    return bm + sm, " and ".join(labels) if labels else None


def grown(box, m):
    """The box (x0, y0, x1, y1) grown by m mm on every side."""
    return (box[0] - m, box[1] - m, box[2] + m, box[3] + m) if m else tuple(box)


def auto_message(what, front, b, width, hard=0.0):
    return ("brim_type is auto_brim, and Studio may add a brim of up to %g mm to %s over the nozzle load line (x %g..%g, y %g..%g; its "
            "front edge is at y %.1f). The job does not show what Studio will choose. Set brim_type = \"no_brim\", or put the front edge at "
            "y %g or more" % (width, what, b[0], b[2], b[1], b[3], front, b[3] + hard + width))
