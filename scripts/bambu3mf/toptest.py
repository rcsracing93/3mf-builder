"""[top_surface_test]: a plate of numbered tiles, each with its own top surface settings, for the user's printer, filament and layer height.
Stdlib only; the meshes are made here. The values are a range to look at, not tuned numbers.
"""
from . import calibration

TILE_W, BODY_D, BODY_H = 40.0, 34.0, 3.0           # the face to look at
LIP_D, LIP_H = 8.0, 1.6                            # the lower lip in front, with the tile's number cut into it
TILE_D = LIP_D + BODY_D
DIGIT_SCALE, CUT = 1.4, 0.6
GAP, EDGE, FRONT = 8.0, 8.0, 30.0                  # between tiles; to the bed's sides and back; to its front (the load line and the P1S corner)
MAX_TILES = 16
KEYS = ("ironing_flow", "ironing_speed")

# the default set: (label, settings). The sub-top is monotonic in every tile
PLAIN = [("normal pattern", {"top_surface_pattern": "monotonicline"}), ("global", {}), ("plain monotonic", {"top_surface_pattern": "monotonic"}),
         ("global, top speed 100 mm-s", {"top_surface_speed": 100})]


def _iron(flow, speed, label="", **more):
    return ("iron %g pct %g mm-s%s" % (flow, speed, label), dict({"ironing_type": "topmost", "ironing_flow": flow, "ironing_speed": speed}, **more))


IRONED = [_iron(10, 30, " (Studio default)"), _iron(15, 30), _iron(20, 30), _iron(15, 60), _iron(20, 60), _iron(25, 60), _iron(30, 60), _iron(25, 100),
          _iron(20, 60, ", lines 0.10 mm", ironing_spacing=0.1), _iron(20, 60, ", across the lines", ironing_direction=90),
          _iron(20, 60, ", along the lines", ironing_direction=0),
          _iron(10, 30, ", spiral", ironing_pattern="ironingarchimedeanspiral", top_surface_pattern="monotonic")]


def tiles(table, chk):
    """[(label, settings)] of the plate, or None after an error."""
    w = "[top_surface_test]"
    if not isinstance(table, dict):
        chk.err(w, "must be a table")
        return None
    bad = [k for k in table if k not in KEYS]
    if bad:
        chk.err("%s.%s" % (w, bad[0]), "unknown key. The table takes %s" % " and ".join(KEYS))
        return None
    if not table:
        return PLAIN + IRONED
    for k in KEYS:
        v = table.get(k)
        if not isinstance(v, list) or not v or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in v):
            chk.err("%s.%s" % (w, k), "give ironing_flow and ironing_speed, each as a list of numbers, for example ironing_flow = [10, 15, 20] and ironing_speed = [30, 60]")
            return None
    own = [_iron(f, s) for f in table["ironing_flow"] for s in table["ironing_speed"]]
    if len(own) > MAX_TILES:
        chk.err(w, "%d flows x %d speeds are %d tiles; the most is %d. Make a list shorter" % (len(table["ironing_flow"]), len(table["ironing_speed"]), len(own), MAX_TILES))
        return None
    return (PLAIN if len(PLAIN) + len(own) <= MAX_TILES else []) + own


def _box_part(name, kind, shells):
    return {"name": name, "mesh": name.replace(" ", "_"), "mesh_obj": shells.mesh.finish(), "filament": 1, "type": kind, "units": "mm", "settings": {}}


def parts(number):
    """The tile's parts: the body with its lip, and the cut: a hole, a slot and the number."""
    body = calibration._Shells("Tile")
    body.box(0.0, TILE_W, LIP_D, TILE_D, 0.0, BODY_H)
    body.box(0.0, TILE_W, 0.0, LIP_D + 0.1, 0.0, LIP_H)
    cut = calibration._Shells("Cut")
    cut.cylinder(12.0, LIP_D + 17.0, -0.5, BODY_H + 0.5, 4.0, 48)
    cut.box(22.0, 34.0, LIP_D + 15.0, LIP_D + 19.0, -0.5, BODY_H + 0.5)
    text = str(number)
    k = DIGIT_SCALE
    x = TILE_W / 2.0 - (len(text) * calibration.DIGIT_W + (len(text) - 1) * calibration.DIGIT_GAP) * k / 2.0
    for ch in text:
        for x0, x1, z0, z1 in calibration.segment_boxes(ch, 0.0, 0.0):              # the digit stands in x / z there, here it lies in x / y
            cut.box(round(x + x0 * k, 4), round(x + x1 * k, 4), round(LIP_D / 2.0 + z0 * k, 4), round(LIP_D / 2.0 + z1 * k, 4), LIP_H - CUT, LIP_H + 0.3)
        x += (calibration.DIGIT_W + calibration.DIGIT_GAP) * k
    return [_box_part("Tile body", "normal_part", body), _box_part("Hole, slot and number", "negative_part", cut)]


def places(n, bed):
    """[(plate, (x, y))] for n tiles: rows from the back, so that tile 1 is at the back left; more plates on a small bed."""
    x0, y0, x1, y1 = bed
    px, py = TILE_W + GAP, TILE_D + GAP
    cols = max(1, min(4, int((x1 - x0 - 2 * EDGE + GAP) // px)))
    rows = max(1, min(4, int((y1 - y0 - FRONT - EDGE + GAP) // py)))
    left = (x0 + x1) / 2.0 - (cols * px - GAP) / 2.0
    back = y0 + FRONT + rows * py - GAP
    out = []
    for i in range(n):
        plate, at = divmod(i, cols * rows)
        row, col = divmod(at, cols)
        out.append((plate + 1, (round(left + col * px + TILE_W / 2.0, 2), round(back - row * py - TILE_D / 2.0, 2))))
    return out


def lines(listed):
    """The summary: the table, what to do, and the lines for a job."""
    out = []
    for i, (label, st) in enumerate(listed, 1):
        out.append("%3d  %s:" % (i, label))
        out += ['       %s = %s' % (k, '"%s"' % v if isinstance(v, str) else "%g" % v) for k, v in st.items()]
    return ["Each tile's number and its settings (write them under [settings] in a job):"] + out + [
        "Look at the plate in side light. First pick the best tile without ironing, then the best with ironing.",
        "Save the values as a process preset in Studio, with the filament in its name: Studio keeps ironing in the process, not in the filament.",
        "This plate does not replace Studio's own calibrations (flow ratio and the others): do those first."]
