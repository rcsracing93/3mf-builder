"""Height ranges (Studio's "height range modifier"): settings, above all the layer height, for a z band of one object.

Studio keeps them in Metadata/layer_config_ranges.xml (bbs_3mf.cpp, same in 2.8.2 and 2.9.1):

    <objects>
     <object id="1">                      1-based position of the object in the model (build order), not the 3MF object id
      <range min_z="0" max_z="2.4">       mm from the bottom of the object
       <option opt_key="layer_height">0.12</option>
       <option opt_key="wall_loops">4</option>
      </range>
     </object>
    </objects>

What the source fixes (2.9.1 line numbers; 2.8.2 is the same code):
- Every range carries layer_height. Slicing reads it without a check (Slicing.cpp layer_height_profile_from_ranges, :257), so a range
  without it is not usable.
- A range may also carry the settings a part may carry: PrintRegionConfig (GUI_ObjectList.cpp :1568 uses get_options(true)), and
  "extruder": the filament of the band, 0 = the object's own. The GUI writes layer_height and extruder (0) in every range it makes
  (GUI_ObjectList.cpp :3772-3777); a range filament also prints in the band (PrintObject.cpp region_config_from_model_volume).
- Ranges are trimmed one by the other in z order (PrintApply.cpp LayerRanges::assign); the GUI never makes overlapping ranges.
- A layer height outside the nozzle's limits makes Studio drop the whole profile (PrintObject::update_layer_height_profile, the
  "nozzle_range_reset" path; limits from Slicing.cpp min/max_layer_height_from_nozzle).
- Organic tree supports refuse variable layer heights (Print.cpp :1532). A prime tower needs every object on the plate to have the same
  layer z series (Print.cpp :1609 / :1657).
"""
import math
import xml.etree.ElementTree as ET

FILE = "Metadata/layer_config_ranges.xml"
EPS = 1e-6
MIN_LAYER = 0.01          # Slicing.cpp MIN_LAYER_HEIGHT
MIN_LAYER_DEFAULT = 0.07  # Slicing.cpp MIN_LAYER_HEIGHT_DEFAULT (min_layer_height 0)


def _g(x):
    s = ("%.6f" % float(x)).rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def to_xml(by_obj):
    """by_obj: {object index (1-based): [(min_z, max_z, [(key, serialized value), ...]), ...]}. Studio's own layout (beautified)."""
    if not by_obj:
        return None
    out = ['<?xml version="1.0" encoding="utf-8"?>\n<objects>\n']
    for idx in sorted(by_obj):
        out.append(' <object id="%d">\n' % idx)
        for lo, hi, opts in sorted(by_obj[idx], key=lambda r: (r[0], r[1])):
            out.append('  <range min_z="%s" max_z="%s">\n' % (_g(lo), _g(hi)))
            for k, v in sorted(opts):                     # Studio writes a range's keys in key order (DynamicConfig is a sorted map)
                out.append('   <option opt_key="%s">%s</option>\n' % (k, _esc(str(v))))
            out.append("  </range>\n")
        out.append(" </object>\n")
    out.append("</objects>\n")
    return "".join(out)


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def parse(text):
    """Returns ({object index: [(min_z, max_z, {key: value})]}, [problem, ...]). Follows the reader in bbs_3mf.cpp."""
    probs = []
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        return {}, ["not well-formed XML (%s)" % e]
    if root.tag != "objects":
        return {}, ["root element is <%s>, Studio reads <objects>" % root.tag]
    out = {}
    for ob in root:
        if ob.tag != "object":
            continue
        try:
            idx = int(ob.get("id", "-1"))
        except ValueError:
            idx = -1
        if idx <= 0:
            probs.append("object id %r is not a positive integer (Studio: \"Found invalid object id\")" % ob.get("id"))
            continue
        if idx in out:
            probs.append("object %d is listed twice (Studio keeps the first: \"Found duplicated layer config range\")" % idx)
            continue
        rs = []
        for r in ob:
            if r.tag != "range":
                continue
            try:
                lo, hi = float(r.get("min_z")), float(r.get("max_z"))
            except (TypeError, ValueError):
                probs.append("object %d: a range has no numeric min_z / max_z" % idx)
                continue
            opts = {}
            for o in r:
                if o.tag == "option" and o.get("opt_key"):
                    opts[o.get("opt_key")] = (o.text or "").strip()
            rs.append((lo, hi, opts))
        out[idx] = rs
    return out, probs


def layer_limits(cfg, extruder=1):
    """(min, max) layer height Studio allows for the nozzle (Slicing.cpp min/max_layer_height_from_nozzle)."""
    def at(key, default):
        v = cfg.get(key, default)
        if isinstance(v, list):
            v = v[min(max(extruder, 1), len(v)) - 1] if v else default
        try:
            return float(v)
        except (TypeError, ValueError):
            return float(default)
    lo = at("min_layer_height", 0)
    lo = MIN_LAYER_DEFAULT if lo == 0 else max(MIN_LAYER, lo)
    hi = at("max_layer_height", 0)
    hi = max(lo, 0.75 * at("nozzle_diameter", 0.4) if hi == 0 else hi)
    return lo, hi


def check(ranges, where, limits, region_keys=None, height=None):
    """Checks one object's ranges [(min_z, max_z, {key: value})]. Returns (errors, warnings) as strings."""
    errs, warns = [], []
    lo_lim, hi_lim = limits
    prev = None
    for lo, hi, opts in sorted(ranges, key=lambda r: (r[0], r[1])):
        w = "%s range %s-%s mm" % (where, _g(lo), _g(hi))
        if not (lo >= 0 and hi > lo + EPS):
            errs.append("%s: needs 0 <= min_z < max_z" % w)
            continue
        if prev is not None and lo < prev - EPS:
            errs.append("%s overlaps the range below it (ends at %s mm). Studio trims overlapping ranges; make them meet or leave a gap" % (w, _g(prev)))
        prev = max(prev or 0, hi)
        if height is not None and lo >= height - EPS:
            errs.append("%s starts at or above the top of the object (%s mm); Studio ignores it" % (w, _g(height)))
        elif height is not None and hi > height + 0.001:
            warns.append("%s ends above the top of the object (%s mm); Studio stops it at the top" % (w, _g(height)))
        lh = opts.get("layer_height")
        if lh in (None, ""):
            errs.append("%s has no layer_height. Studio needs one in every range" % w)
        else:
            try:
                h = float(lh)
            except ValueError:
                errs.append("%s: layer_height %r is not a number" % (w, lh))
            else:
                if not (lo_lim - EPS <= h <= hi_lim + EPS):
                    errs.append("%s: layer_height %s mm is outside the nozzle's limits %s-%s mm. Studio then drops every height range of the object" % (
                        w, _g(h), _g(lo_lim), _g(hi_lim)))
                elif hi - lo < h - EPS:
                    warns.append("%s is thinner than one layer (%s mm); it may not change any layer" % (w, _g(h)))
        if region_keys is not None:
            bad = sorted(k for k in opts if k not in ("layer_height", "extruder") and k not in region_keys)
            if bad:
                errs.append("%s: %s cannot be set in a height range (only layer_height and the settings a part can have)" % (w, ", ".join(bad)))
    return errs, warns


def layer_top(z, first, heights, starts=()):
    """Whether z is the top of a layer for one of the layer heights. None: not known, a height range starts below z."""
    # shortcut: the layers inside and above a height range are not worked out, so a z on the normal layer tops counts as good there too;
    #   upgrade when a slice shows how Studio places them
    if any(h > 0 and z >= first - EPS and abs(z - (first + round((z - first) / h) * h)) <= 0.0011 for h in heights):
        return True
    return None if any(z > s + EPS for s in starts) else False


# Studio 2.9.2, Print.cpp: only a print by layer, or of one object, gets its layer actions
BY_OBJECT = ("the plate prints by object and holds more than one object, so Studio runs no pause, temperature change or G-code at a height there. Print it "
             "by layer (print_sequence = \"by layer\"), or put each object on its own plate")


def raft_room(metas, cfg, first, lh):
    """mm that a raft lifts the parts of a plate, at most (Studio 2.9.2, Slicing.cpp): the first layer, each further raft layer at 0.75 x the nozzle or
    the layer height, and the gap, which can be rounded up to whole layers; and the half layer that the last layer can end above the part. metas: the own
    settings of the objects."""
    # shortcut: a raft of another nozzle size (multi_nozzle_diameter_mode) can have a thicker first layer; upgrade when a user meets it
    def num(v, d):
        try:
            v = float((v[0] if v else d) if isinstance(v, list) else v)
        except (TypeError, ValueError):
            return d
        return v if math.isfinite(v) else d
    nozzle = max([num(x, 0.4) for x in cfg.get("nozzle_diameter") or []] or [0.4])
    room = 0.0
    for m in metas:
        layers, h, gap = (num(m.get(k, cfg.get(k)), d) for k, d in (("raft_layers", 0.0), ("layer_height", lh), ("raft_contact_distance", 0.0)))
        if layers > 0:
            thick = max(h, 0.75 * nozzle)
            room = max(room, first + (layers - 0.5) * thick + max(gap, math.floor(gap / h + 0.5001) * h if h > 1e-3 else 0.0))
    return room


OVER_RAFT = ", but nothing at all when that height is above the top layer: up to z = %s it is certain"


def above_raft(top, room, plate):
    """The warning for a change above the top layer of a plate with a raft. top: the height of the parts; room: raft_room()."""
    return ("above the top of the model on plate %d (%s mm, at most %.2f mm on its raft), so Studio does not pause there and runs no temperature change or G-code. "
            "Give z = %s or less" % (plate, _g(top), top + room, _g(top)))


def layer_note(z, first, lh, own, starts, unknown, plate):
    """None when z is a layer top on the plate, else ("warn" or "error", text). own: the layer heights of its objects; starts: where their
    height ranges start; unknown: an object has a raft (it lifts the part) or variable layer heights."""
    if z < first - EPS:
        return "error", None
    if unknown:
        return "warn", "not checked, an object on plate %d has a raft or variable layer heights" % plate
    top = layer_top(z, first, own, starts)
    if top is None:
        return "warn", "not checked, an object on plate %d has height ranges below it" % plate
    if not top and own != {lh}:
        return "warn", "not the top of a layer of the objects on plate %d (their own layer_height: %s mm)" % (plate, ", ".join(_g(h) for h in sorted(own)))
    return None if top else ("error", None)


def signature(ranges, height):
    """What decides the layer z series of an object: the bands with a layer height other than its own (height). Bands that meet count as one."""
    out = []
    for lo, hi, o in sorted(ranges, key=lambda r: (r[0], r[1])):
        try:
            h = float(o.get("layer_height"))
        except (TypeError, ValueError):
            h = str(o.get("layer_height"))
        if h == height:
            continue
        if out and out[-1][2] == h and abs(out[-1][1] - lo) < 1e-4:
            out[-1] = (out[-1][0], round(hi, 4), h)
        else:
            out.append((round(lo, 4), round(hi, 4), h))
    return tuple(out)


def job_filaments(ranges):
    """extruders() for the height ranges of a job."""
    return extruders([(0, 0, dict(r["settings"], extruder=r.get("filament") or 0)) for r in ranges or []])


def extruders(ranges):
    """The filaments (1-based) the ranges print with: their own one, and the ones for walls and infill (0: none given)."""
    out = set()
    for _lo, _hi, o in ranges:
        for k in ("extruder", "wall_filament", "sparse_infill_filament", "solid_infill_filament"):
            try:
                e = int(str(o.get(k, "0")).strip() or 0)
            except ValueError:
                continue
            if e > 0:
                out.add(e)
    return out
