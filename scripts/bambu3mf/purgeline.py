"""The lines a Bambu start G-code draws on the plate before the first layer (rule R41; 1.5.0 P1S, 1.5.2 every Bambu printer).
Stdlib only.

Before the first layer some Bambu start G-codes (vendored machine_start_gcode, the same in Studio 2.8.2, 2.9.1 and 2.9.2) draw
lines on the plate. A part (or its brim or skirt) that reaches into such a line is printed over it. The lines are read from the
start G-code moves with five fixed patterns, each anchored to its own start move (no G-code interpreter; `{if}` and F
expressions are not evaluated; the numbers come from the moves):

  LOAD   P1S, P1P, X1, X1 Carbon, X1E: the nozzle load line along the front.
             G1 X18.0 Y1.0 Z0.8 F18000;Move to start position    (any comment, or none)
             [G0 E.. F300] / G0 X240 E15 / G0 Y11 E0.700 / G0 X239.5 / G0 Y1.5 E0.700 / G0 X18 E15 (P1; the X1 returns with
             G0 X231 E.. / M400). 0.6 mm nozzle: up to Y 15. 0.8 mm nozzle: from Y 0.5, with a turn at X 129 each way.
  PURGE  X1, X1 Carbon, X1E 0.4: the final purge line, X 18..239, Y 2.5..12 ("G1 X18.0 Y2.5 Z0.8 F18000.0;Move to start position").
  XCALI  X1 family, drawn only when a calibration runs (counted: BUILD question 1): the extrinsic and extruder calibration lines and
         the handeye test lines, X 18..231, Y 1.5..12, between "M1002 judge_flag extrude_cali_flag / M622 J1" and its M623.
  BACK   X1E 0.2, 0.6, 0.8: an L at the back right, X 128..253 at Y 252.5..253 and X 252.5..253 at Y 128..253 (two boxes).
  ACALI  A1, drawn only when flow calibration runs: a line along Y 1 from X 108 to X 153 at Z 0.3, then a wipe on the plate to
         X 158 (G91, G1 X1 Z-0.300, G1 X4, G1 Z1, G90); box height: A1_HALF_WIDTH.

The moves are G-code coordinates. Studio writes a part at plate position p as p minus the printer's extruder_offset (P1 and X1 printers:
0x2), so lines() returns the boxes plus that offset: plate coordinates, like the part positions (2.0.0).

Front boxes in the G-code (centre lines, as 1.5.1): P1S and P1P X 18..240 by Y 1..11 (0.2, 0.4), 1..15 (0.6), 0.5..15 (0.8); X1, X1 Carbon
and X1E Y 1..12 (0.2, 0.4), 1..15 (0.6), 0.5..12 (0.8); A1 X 108..158 by Y 0..3. The other Bambu printers (A1 mini, A2L, H2C,
H2D, H2D Pro, H2S, H3C, P2S, P3C, X2D) draw their line off the plate (Y 0 or less) or in a firmware macro (G130): no box.
A line whose anchor is present but whose moves are not as above gives no box (never a guess): a line that goes on after its last
move, a relative (G91) X/Y or an arc (G2, G3) in a calibration block. The other lines keep their boxes, and lines(cfg, skipped)
names the line that was not read (1.5.3; 1.5.2 dropped every box): the builder and the validator warn with unread_message().
A start G-code without any anchor gives no box and no error. In a calibration block every X and Y of a G0/G1 move counts, travel
moves too.
"""
import functools
import math
import re

from . import wipetower

N =r"(\d+(?:\.\d+)?)"
# the comment after F18000 may be edited or missing, and the "G0 E.. F300" line may be missing (the 1.5.1 forms, NOTE-P6 item 2);
# (?!\.) keeps the final purge line's "F18000.0" out
_LOAD = re.compile(r"\nG1 X18\.0 Y" + N + r" Z0\.8 F18000(?!\.)[^\n]*\n")
_LOAD_MOVES = re.compile(r"\n(?:G0 E[\d.]+ F300\n)?(?:G0 X[\d.]+ E[\d.]+[^\n]*\n)?G0 X" + N + r" E[\d.]+[^\n]*\nG0 Y" + N + r" E[\d.]+[^\n]*\n"
                         r"G0 X[\d.]+\n(?:G0 E[\d.]+\n)?G0 Y1\.5 E[\d.]+[^\n]*\n"
                         r"(?:(?:G0 X[\d.]+ E[\d.]+[^\n]*\n)?G0 X18 E[\d.]+|G0 X[\d.]+ E[\d.]+[^\n]*\nM400)")
_PURGE = re.compile(r"\nG1 X18\.0 Y" + N + r" Z0\.8 F18000\.0;Move to start position\n")
# _END: the line after the last move of a line is not another X/Y move (a line that goes on gives no box, never a short one)
_END = r"[^\n]*(?:\n|$)(?![ \t]*G[0-3][ \t][^\n;]*[XY])"
_PURGE_MOVES = re.compile(r"G1 E\{[^}\n]*\} F1800\nM109 S\{[^}\n]*\}\nG1 Z0\.2\nG0 X" + N + r" E[\d.]+[^\n]*\nG0 Y" + N + r" E[\d.]+" + _END)
_BACK = re.compile(r"\nG1 X" + N + r" Y" + N + r" Z0\.2 F24000\.0;Move to start position\n")
_BACK_MOVES = re.compile(r"G1 E\{[^}\n]*\} F1800\nM109 S\{[^}\n]*\}\nG0 X" + N + r" E[\d.]+[^\n]*\nG0 Y" + N + r" E[\d.]+\nG0 X" + N +
                         r"\nG0 Y" + N + r" E[\d.]+\nG0 X" + N + r" E[\d.]+" + _END)
_XCALI = re.compile(r"\nM1002 judge_flag extrude_cali_flag\nM622 J1\n\s*\n\s*M1002 gcode_claim_action : 8\n")
_XJ0 = re.compile(r"\nM1002 judge_flag extrude_cali_flag\nM622 J0\n\s*G0 X" + N + r" Y" + N + r" F30000\n(?:\s*G0 X[\d.]+ E[\d.]+[^\n]*\n)?"
                  r"\s*G0 X" + N + r" E[\d.]+[^\n]*\nM623")
_HANDEYE = re.compile(r"\n;=========== handeye calibration =+\nM1002 judge_flag extrude_cali_flag\nM622 J1\n")
_ACALI = re.compile(r"\nM1002 judge_flag extrude_cali_flag\nM622 J1\n\s*G90\n\s*G1 X" + N + r" Y" + N + r" F30000\n\s*G91\n\s*G1 Z-?[\d.]+ F1200\n"
                    r"\s*G90\n\s*M83\n((?:[ \t]*G0 X[\d.]+ E[\d.]+[^\n]*\n)+)"         # every leg
                    r"[ \t]*G91\n((?:[ \t]*G1 [^\n]*\n)+)[ \t]*G90\n")                  # the wipe: relative G1 moves, then G90
_ACALI_AT = re.compile(r"\nM1002 judge_flag extrude_cali_flag\nM622 J1\n\s*G90\n\s*G1 X" + N + r" Y" + N + r" F30000\n")   # its anchor alone
_XY = re.compile(r"(?<![A-Za-z])([XY])(-?(?:\d+(?:\.\d*)?|\.\d+))")

# The A1 flow-calibration line is one line along X, so it needs a height. Its first leg, G0 X128 E10 from X 108, lays 10 mm of
# 1.75 mm filament (24.05 mm3) over 20 mm: 1.2 mm2 per mm, 4.0 mm wide at its height of 0.3 mm. Half of that on each side of
# Y 1, cut at the plate front (y 0): Y 0..3 (head REVIEW-P0 D1). The later 5 mm legs (E 0.3742) are about 0.6 mm wide.
A1_HALF_WIDTH = 2.0

FRONT, BACK_RIGHT = "front", "back-right"


def _one(v):
    if isinstance(v, list):
        return v[0] if v else None
    return v


def _block_box(text, at):
    """Box of every literal X and Y on the G0/G1 lines from `at` to the M623 that closes the first M622 after it, or None.
    Travel moves count too (the box is never smaller than the lines). None when the block cannot be read this way: an X or Y
    while G91 (relative) is on, or an arc (G2, G3)."""
    depth = 0
    rel = False
    xs, ys = [], []
    for line in text[at:].split("\n"):
        s = line.split(";", 1)[0].strip()
        if s.startswith("M622"):
            depth += 1
        elif s.startswith("M623"):
            depth -= 1
            if depth <= 0:
                break
        elif re.match(r"G91\b", s):
            rel = True
        elif re.match(r"G90\b", s):
            rel = False
        elif re.match(r"G[23]\b", s):
            return None
        elif re.match(r"G[01]\b", s):
            xy = _XY.findall(s)
            if xy and rel:
                return None
            for k, v in xy:
                (xs if k == "X" else ys).append(float(v))
    if not xs or not ys or depth > 0:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _union(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _offset(cfg):
    """(x, y) of the first nozzle's extruder_offset ("0x2"); (0, 0) when it is missing or not a pair."""
    # shortcut: the first nozzle's offset only; every bundled printer with two nozzles has 0x0 and draws no line on the plate
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)[xX](-?\d+(?:\.\d+)?)", str(_one(cfg.get("extruder_offset"))).strip())
    return (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)


def lines(cfg, skipped=None):
    """[(box, where, what)] as _gcode_lines(), with the boxes in plate coordinates."""
    found = _gcode_lines(cfg, skipped)
    if not found:
        return []
    dx, dy = _offset(cfg)
    return [((b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy), where, what) for b, where, what in found]


def _gcode_lines(cfg, skipped=None):
    """[(box, where, what)] for this machine config, front box first: box (x0, y0, x1, y1) in G-code coordinates, where FRONT or
    BACK_RIGHT, what the line's name for messages. [] when the start G-code draws no line on the plate. A line whose moves cannot
    be read gives no box; the others keep theirs, and its name is appended to the list `skipped` when one is given."""
    skipped = [] if skipped is None else skipped
    if not isinstance(cfg, dict):
        return []
    start = _one(cfg.get("machine_start_gcode"))
    if not isinstance(start, str):
        return []
    s = "\n" + start.replace("\r\n", "\n")                  # so an anchor on the first line is found too
    front, what = None, None

    def add(box, name):                                     # one front piece; the first one read names the front box
        nonlocal front, what
        front, what = (box, name) if front is None else (_union(front, box), what)

    a = _LOAD.search(s)
    if a:
        m = _LOAD_MOVES.search(s, a.end() - 1)
        ok = m is not None and m.start() - a.end() <= 400     # the moves follow the start move (a heat-up line between)
        if ok:
            y0, x1, y1 = float(a.group(1)), float(m.group(1)), float(m.group(2))
            ok = 18.0 < x1 and y0 < y1
        if ok:
            add((18.0, y0, x1, y1), "nozzle load line")
        else:
            skipped.append("nozzle load line")
    p = _PURGE.search(s)
    if p:
        m = _PURGE_MOVES.match(s, p.end())
        if m is None:
            skipped.append("final purge line")
        else:
            add((18.0, float(p.group(1)), float(m.group(1)), float(m.group(2))), "final purge line")
    c = _XCALI.search(s)
    if c:
        box = _block_box(s, c.start() + 1)
        j = _XJ0.search(s, c.end())
        if box is None or j is None:
            skipped.append("calibration lines")
        else:
            xs = (float(j.group(1)), float(j.group(3)))
            add(_union(box, (min(xs), float(j.group(2)), max(xs), float(j.group(2)))), "calibration lines (drawn when a calibration runs)")
        h = _HANDEYE.search(s)
        if h:
            hb = _block_box(s, h.start() + 1)
            if hb is None:
                skipped.append("handeye calibration lines")
            else:
                add(hb, "handeye calibration lines (drawn when a calibration runs)")
    ac = _ACALI.search(s)
    if ac is None and _ACALI_AT.search(s):                   # the anchor is there, its legs or wipe are not as read (PRE-1.5.3 finding 1)
        skipped.append("flow-calibration line")
    if ac:
        x0, y = float(ac.group(1)), float(ac.group(2))
        xs = [x0] + [float(v) for v in re.findall(r"G0 X(\d+(?:\.\d+)?) E", ac.group(3))]
        x = xs[-1]                                          # the wipe goes on from the last leg (NOTE-P6 item 1: X 153 + 1 + 4)
        for line in ac.group(4).split("\n"):
            xy = dict(_XY.findall(line.split(";", 1)[0]))
            if "Y" in xy:                                   # a wipe that leaves the line's Y: not the vendored form, no box
                xs = None
                break
            if "X" in xy:
                x += float(xy["X"])
                xs.append(x)
        if xs is None:
            skipped.append("flow-calibration line")
        else:
            add((min(xs), max(0.0, y - A1_HALF_WIDTH), max(xs), y + A1_HALF_WIDTH), "flow-calibration line (drawn when flow calibration runs)")
    out = [(front, FRONT, what)] if front else []
    b = _BACK.search(s)
    if b:
        m = _BACK_MOVES.match(s, b.end())
        if m is None:
            skipped.append("back-right line")
            return out
        xa, ya = float(b.group(1)), float(b.group(2))
        xb, yb, xc, yc, xd = (float(v) for v in m.groups())
        out.append(((min(xa, xd, xb), min(ya, yc), max(xa, xd, xb), max(ya, yc)), BACK_RIGHT, "back-right line"))
        out.append(((min(xb, xc), min(ya, yb), max(xb, xc), max(ya, yb)), BACK_RIGHT, "back-right line"))
    return out


def unread_message(line, name):
    """The R41 warning text (builder: "R41 " + text; validator: rule R41, the same text) for a line of the start G-code whose moves
    were not read (lines(cfg, skipped))."""
    return ("not checked for the %s on the %s: its moves in the start G-code are not in a form this tool reads, so no part is "
            "checked against it. The other lines are checked." % (line, name if name != "printer's" else "printer"))


def bands(cfg):
    """Every box (x0, y0, x1, y1) a part must not reach into, front box first; [] for none."""
    return [box for box, _w, _t in lines(cfg)]


def band(cfg):
    """The front box (x0, y0, x1, y1), or None: the box the builder moves an automatic group behind.
    The back-right boxes are checked (R41) but never moved away from."""
    for box, where, _t in lines(cfg):
        if where == FRONT:
            return box
    return None


def excluded(cfg):
    """The area the printer keeps free as one box in plate coordinates, or None: bed_exclude_area (P1 and X1: the front left corner, x 0..18,
    y 0..28), or wrapping_exclude_area when enable_wrapping_detection is on (P2S and H2: at the back). No bundled printer has both."""
    for key in ["bed_exclude_area"] + (["wrapping_exclude_area"] if str(_one(cfg.get("enable_wrapping_detection"))).lower() in ("1", "true") else []):
        try:
            pts = [tuple(float(v) for v in str(p).split("x")) for p in cfg.get(key) or []]
            box = tuple(f(p[i] for p in pts) for f in (min, max) for i in (0, 1))
        except (ValueError, IndexError):
            continue
        if box[2] > box[0] and box[3] > box[1]:
            return box
    return None


def excluded_message(b):
    if b[1] > 0:                                            # at the back
        return ("reaches with its box into the area that the printer keeps free for the wrapping detection (wrapping_exclude_area, x %g..%g, y %g..%g); "
                "Studio may refuse to slice it. Set enable_wrapping_detection = false, or move it so its back edge is at y %g or less" % (b[0], b[2], b[1], b[3], b[1]))
    return ("reaches with its box into the corner of the plate that the printer keeps free (bed_exclude_area, x %g..%g, y %g..%g; a round part can be clear of it); "
            "Studio may refuse to slice it. Move it so "
            "its left edge is at x %g or more, or its front edge at y %g or more" % (b[0], b[2], b[1], b[3], b[2], b[3]))


def model(cfg):
    """The printer's name for messages: printer_model without "Bambu Lab " ("X1 Carbon"), or "printer's" when unknown."""
    m = _one(cfg.get("printer_model")) if isinstance(cfg, dict) else None
    if not m:
        return "printer's"
    m = str(m)
    return m[len("Bambu Lab "):] if m.startswith("Bambu Lab ") else m


EPS = 1e-6                                                  # a box that touches the band, up to float rounding, is clear of it


def hits(box, b):
    """True when the box (x0, y0, x1, y1) overlaps the band b by more than EPS."""
    return box[2] > b[0] + EPS and box[0] < b[2] - EPS and box[3] > b[1] + EPS and box[1] < b[3] - EPS


def clear_at(b, where, m=0.0):
    """Where a part with a margin of m mm (brim, skirt) is clear of the box b: the advice text of an R41 message."""
    if where == BACK_RIGHT:                                 # one strip of the L: along X (clear below it) or along Y (clear left of it)
        if _along_x(b):
            return "its back edge is at y %g or less" % (b[1] - m)
        return "its right edge is at x %g or less" % (b[0] - m)
    return "its front edge is at y %g or more" % (b[3] + m)


def reached(box, lines, m=0.0):
    """(band, where, what, advice) for a part box grown by m that reaches lines [(band, where, what)], or None. A part that reaches
    both strips of the X1E back-right L gets band = [both strips] (message() names each) and both conditions in one advice
    (1.5.3, PRE-1.5.2 finding 4)."""
    hit = [(b, w, t) for b, w, t in lines if hits(grown(box, m), b)]
    if not hit:
        return None
    b, where, what = hit[0]
    same = [h[0] for h in hit if h[1] == where]
    return (same if len(same) > 1 else b), where, what, " and ".join(clear_at(s, where, m) for s in same)


def _at(b):
    """The text for a band, or for a list of bands (the two X1E back-right strips)."""
    return " and ".join("x %g..%g, y %g..%g" % (s[0], s[2], s[1], s[3]) for s in (b if isinstance(b, list) else [b]))


def _along_x(b):
    return b[2] - b[0] >= b[3] - b[1]


def nearest(b, where):
    """For a skirt round all parts of a plate that reaches the box b: (word, key). key(part box) is largest for the part that
    lies nearest b and that the advice of clear_at() moves: the front-most part for the front box, the back-most part for the
    back-right strip along X, the right-most part for the strip along Y."""
    if where == BACK_RIGHT:
        if _along_x(b):
            return "back-most", lambda box: box[3]
        return "right-most", lambda box: box[2]
    return "front-most", lambda box: -box[1]


def message(box, b, label=None, grow=0.0, name="printer's", where=FRONT, what="nozzle load line"):
    """The text for a part box (x0, y0, x1, y1) that reaches into b. With a brim or skirt (label, grow mm) the printed edge is
    `grow` further out. name: the printer (model()); where and what: from lines()."""
    s = "reaches into the %s that the %s start G-code draws before the first layer (%s): " % (what, name, _at(b))
    if where == BACK_RIGHT:
        s += "its back edge is at y %.1f and its right edge at x %.1f" % (box[3], box[2])
        if label and grow > 0:
            s += ", and with %s the first layer reaches y %.1f, x %.1f" % (label, box[3] + grow, box[2] + grow)
        return s
    s += "its front edge is at y %.1f" % box[1]
    if label and grow > 0:
        s += ", and with %s the first layer reaches y %.1f" % (label, box[1] - grow)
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


def _raft(get):
    """An object on a raft gets no brim of any type (Studio 2.9.2, Print.hpp, PrintObject::has_brim)."""
    return (_num(get("raft_layers")) or 0.0) > 0


def brim_margin(get):
    """(mm, label): how far a brim reaches beyond the part. outer_only, outer_and_inner and brim_ears: brim_object_gap + brim_width
    (when the width is above 0). inner_only and no_brim: 0. auto_brim: 0 here (see auto_width)."""
    return (0.0, None) if _raft(get) else _outer_brim(get)


def _outer_brim(get):
    kind = _word(get("brim_type"))
    width = _num(get("brim_width"))
    gap = _num(get("brim_object_gap")) or 0.0
    if kind in _BRIM_NAMES and width is not None and width > 0:
        return max(gap, 0.0) + width, "a %g mm %s (brim_type %s, brim_width %g, brim_object_gap %g)" % (width, _BRIM_NAMES[kind], kind, width, gap)
    return 0.0, None


def auto_width(get):
    """The widest brim Studio may add for brim_type auto_brim, or 0.0 for another brim type. Brim.cpp is not vendored; the job's own
    brim width is the bound (head REVIEW-P0 Q3)."""
    if _word(get("brim_type")) != "auto_brim" or _raft(get):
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
    # Studio's automatic first layer line width (0) is not vendored; 2 x the nozzle diameter is a stated upper bound.
    line = _line_width(get)
    return dist + loops * line, "a skirt (skirt_loops %g, skirt_distance %g, first layer line width %g)" % (loops, dist, line)


def per_object_skirt(get):
    """True when each object gets its own skirt (skirt_per_object 1, the Studio default), False for one skirt round the plate."""
    v = _word(get("skirt_per_object"))
    return v is None or v.lower() not in ("0", "false")


def object_skirt(get, process_get):
    """True when an object's own skirt counts: the object's value OR the process value says one skirt per object. Whether an
    object setting can switch the plate's skirt mode is not proven, so the object's skirt is never dropped."""
    return per_object_skirt(get) or per_object_skirt(process_get)


def _line_width(get):
    """The first layer line width skirt_margin uses: initial_layer_line_width, or 2 x the nozzle diameter when it is 0 or unknown."""
    line = _num(get("initial_layer_line_width"))
    if line is None or line <= 0:
        line = 2.0 * (_num(get("nozzle_diameter")) or 0.0)
    return line


def _larger_skirt(get, process_get):
    """An object's getter with skirt_loops, skirt_distance and the first layer line width never below the process values. Whether
    Studio reads these keys per object is not proven, so an object can raise its skirt margin but not lower it (1.5.2: the line width
    too; 0 counts as its 2 x nozzle bound on both sides)."""
    def larger(key):
        v = get(key)
        if key in ("skirt_loops", "skirt_distance"):
            p = process_get(key)
            if (_num(p) or 0.0) > (_num(v) or 0.0):
                return p
        if key == "initial_layer_line_width":
            return max(_line_width(get), _line_width(process_get))
        return v
    return larger


def raft_margin(get):
    """(mm, label): how far the first layer of a raft reaches beyond the part: raft_expansion plus raft_first_layer_expansion (-1, the preset value, is
    automatic and gives 2 mm), 2 mm at least. Measured in five slices of Studio 2.9.2.62 (P1S 0.4), not read in its source."""
    if not _raft(get):
        return 0.0, None
    wide, first = _num(get("raft_expansion")), _num(get("raft_first_layer_expansion"))
    wide, first = 1.5 if wide is None else wide, -1.0 if first is None else first
    mm = max(2.0, wide + (2.0 if first < 0 else first))
    return mm, "a raft of %g mm (raft_expansion %g, raft_first_layer_expansion %g)" % (mm, wide, first)


def raft_extra(get):
    """The part of raft_margin() that gives a warning at the start G-code's lines, not an error: what release 2.1.0 did not count, so no job that it
    built is refused. It counted the wider one of the brim, which Studio does not print there, and raft_first_layer_expansion."""
    mm = raft_margin(get)[0]
    return mm - min(mm, max(_outer_brim(get)[0], _num(get("raft_first_layer_expansion")) or 0.0, 0.0))


def margin(get, skirt=True, process_get=None):
    """(mm, label): the front margin of one object. Brim and skirt together add up (conservative: the skirt may be laid outside
    the brim). skirt=False leaves the skirt out (a combined skirt goes round the whole plate, see skirt_margin). With
    process_get, the skirt uses the larger of the object value and the process value for skirt_loops, skirt_distance and
    initial_layer_line_width (1.5.2)."""
    bm, bl = brim_margin(get)
    sm, sl = skirt_margin(_larger_skirt(get, process_get) if process_get else get) if skirt else (0.0, None)
    if _raft(get):
        bm, bl = raft_margin(get)
        bm -= raft_extra(get)
    labels = [x for x in (bl, sl) if x]
    return bm + sm, " and ".join(labels) if labels else None


def solid_brim(get):
    """(mm, label): the brim, or the first layer of a raft, that is printed for certain round one object; no skirt. auto_brim counts 0 (Studio
    decides, often for none), and brim_ears too: it needs ear points, which the builder does not write."""
    return raft_margin(get) if _raft(get) else (0.0, None) if _word(get("brim_type")) == "brim_ears" else brim_margin(get)


def brims_meet(parts):
    """parts: [(box, solid_brim(), function that gives the outline)] of one plate. (mm apart, mm needed, i, j) for the two parts whose brims run into
    each other the most, or None."""
    near = []
    for i, (a, (ma, _l), _o) in enumerate(parts):
        for j, (b, (mb, _m), _p) in enumerate(parts[i + 1:], i + 1):
            d = math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))
            if ma + mb > 0 and d < ma + mb - MEET_SLACK:
                near.append((round(d - ma - mb, 3), ma + mb, i, j))
    best, outline = None, functools.lru_cache(maxsize=None)(lambda i: parts[i][2]())
    for short, need, i, j in sorted(near):
        if best and short >= best[0] - best[1]:
            break                                           # outlines are never nearer than their boxes: no later pair can be worse
        d = max(wipetower.apart(outline(i), outline(j)), 0.0)
        if d < need - MEET_SLACK and (best is None or d - need < best[0] - best[1]):
            best = d, need, i, j
    return best


MEET_SLACK = 0.2                                            # mm: hull() rounds an outline to 0.1 mm, and the builder and the validator round it round another point


def meet_text(hit, who, a, b):
    """The warning for a pair of brims_meet(). who: both parts in words; a, b: (one part in words, its solid_brim())."""
    raft = [bool(label) and "raft" in label for _n, (_mm, label) in (a, b)]
    if not a[1][0] or not b[1][0]:                          # one of the two has no brim: Studio cuts the other's brim before it (Brim.cpp)
        (name, _m), (other, _n), r = (a, b, raft[0]) if a[1][0] else (b, a, raft[1])
        text = "the %s of %s reaches %s" % ("raft" if r else "brim", name, other)
        then = "They can print over each other or stick together" if r else "Studio cuts the brim off there, so it holds less, and it can stick to the other part"
    else:
        text = "the %s of %s can run into each other" % ("rafts" if all(raft) else "brim and the raft" if any(raft) else "brims", who)
        then = "They can print over each other or stick together" if any(raft) else "Studio then makes one brim of them, so you have to cut the parts apart after the print"
    keys = [k for k, on in (("brim_width", any(mm and not r for (_n, (mm, _l)), r in zip((a, b), raft))), ("raft_first_layer_expansion (0 is the smallest) or raft_expansion", any(raft))) if on]
    return "%s: the parts are %.1f mm apart and need %.1f mm. %s" % (text, hit[0], hit[1], then), " or ".join(keys)


def grown(box, m):
    """The box (x0, y0, x1, y1) grown by m mm on every side."""
    return (box[0] - m, box[1] - m, box[2] + m, box[3] + m) if m else tuple(box)


def raft_room(b, where, box, hard, whole, bed, lines):
    """The mm that the advice for a raft on the line b uses: the whole raft when it then has room between that line and the other side of the bed (or
    the front line), else only what is an error."""
    if not bed:
        return hard
    w, d = box[2] - box[0] + 2 * whole, box[3] - box[1] + 2 * whole
    if where == FRONT:
        return whole if b[3] + d <= bed[3] + EPS else hard
    front = max([t[0][3] for t in lines if t[1] == FRONT] or [bed[1]])
    return whole if all(front + d <= s[1] + EPS if _along_x(s) else bed[0] + w <= s[0] + EPS for s in (b if isinstance(b, list) else [b])) else hard


def raft_reached(box, lines, grow, extra, bed):
    """reached() for an error, with advice that keeps the whole raft (extra: raft_extra()) off the line when there is room for it."""
    r = reached(box, lines, grow)
    if not r or extra <= 0:
        return r
    b, where, what, advice = r
    if raft_room(b, where, box, grow, grow + extra, bed, lines) == grow:
        return b, where, what, advice + " (the raft can still lie on the line then, which is a warning)"
    return b, where, what, " and ".join(clear_at(s, where, grow + extra) for s in (b if isinstance(b, list) else [b]))


def raft_message(box, b, label, grow, name, where, what, advice, bed, lines):
    """The warning for a raft that reaches a line of the start G-code where the part does not. advice: from reached()."""
    room = raft_room(b, where, box, None, grow, bed, lines) is not None
    small = "" if label.startswith("a raft of 2 mm") else "ake the raft smaller: raft_first_layer_expansion = 0 and a smaller raft_expansion"
    return "%s; the raft is printed over that line. %s" % (message(box, b, label, grow, name, where, what), (
        "Move it so %s%s" % (advice, small and ", or m" + small) if room else
        "The bed has no room to move the part clear of it with the whole raft. " + ("M" + small if small else "Use a smaller part, or no raft")))


def auto_message(what, box, b, width, hard=0.0, name="printer's", where=FRONT, line="nozzle load line", advice=None):
    """advice: the "move it so" text from reached() (both strips in the X1E corner); else clear_at() of b."""
    edge = ("its back edge is at y %.1f and its right edge at x %.1f" % (box[3], box[2]) if where == BACK_RIGHT
            else "its front edge is at y %.1f" % box[1])
    return ("brim_type is auto_brim, and Studio may add a brim of up to %g mm to %s over the %s that the %s start G-code draws "
            "(%s; %s). The job does not show what Studio will choose. Set brim_type = \"no_brim\", or move it so %s" % (
                width, what, line, name, _at(b), edge, advice or clear_at(b, where, hard + width)))
