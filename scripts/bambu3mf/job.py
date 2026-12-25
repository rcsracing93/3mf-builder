"""Job file reader and checker (TOML, JSON also accepted).

load_job(path, profiles_factory) returns a Job or raises JobError carrying every problem found, each
naming its place in the file and a fix. Nothing is written before all checks pass.
"""
import difflib
import json
import math
import os
import re

from .profiles import ProfileError, ProfileSet, STUDIO_VERSIONS, studio_root, MODEL_PART_ONLY, OBJECT_ONLY
from .serialize import normalize, nil_allowed
from . import studio_detect
from . import calibration
from . import ledger as _ledger
from . import versions
from . import orient
from . import tray
from . import toptest

try:
    import tomllib
except ImportError:                      # Python 3.9 and 3.10: vendored tomli 2.0.1 (MIT, scripts/bambu3mf/_vendor/tomli)
    from ._vendor import tomli as tomllib

STUDIO_ALIASES = {"2.9.2": "2.9.2.62", "2.9.2.62": "2.9.2.62", **versions.SAME_TABLES}
OTHER_PIN = "studio = \"%s\": this release has the option table of Studio %s only, so the file is built for that version"
TOP_KEYS = {"studio", "output", "title", "printer", "process", "plate_type", "settings", "recipe", "filament", "object",
            "layer_gcode", "temperature_tower", "purge", "allow_large", "strict_version", "calibration", "ledger", "nozzle_material", "top_surface_test"}
BAD_NAME_CHARS = '<>:/\\?*"|'          # Studio drops such names (validator rule R31)
FILAMENT_KEYS = {"preset", "color", "settings", "spool", "same_tray_as"}
OBJECT_KEYS = {"name", "plate", "position", "settings", "part", "copies", "height_range", "rotate"}
RANGE_KEYS = {"min_z", "max_z", "layer_height", "filament", "settings"}
PART_KEYS = {"name", "mesh", "filament", "type", "settings", "units"}
PART_TYPES = ("normal_part", "modifier_part", "negative_part", "support_blocker", "support_enforcer")
LAYER_KEYS = {"plate", "z", "temperature", "pause", "gcode"}
TOWER_KEYS = {"shape", "start", "step", "step_height", "first_z", "steps", "plate"}
CALIB_KEYS = {"shape", "center", "plus_minus", "start", "end", "step", "plate", "rotate"}
TOWER_SHAPES = ("custom", "calibration")
RESERVED = {"filament_colour", "filament_ids", "filament_settings_id", "print_settings_id", "printer_settings_id",
            "inherits_group", "different_settings_to_system", "filament_self_index", "flush_volumes_matrix",
            "flush_volumes_vector", "flush_multiplier", "flush_multiplier_fast", "filament_map", "filament_map_2",
            "filament_volume_map", "filament_nozzle_map", "print_compatible_printers", "compatible_printers",
            "compatible_printers_condition", "inherits", "extruder"}


class JobError(Exception):
    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join("- " + p for p in self.problems))


def _closest(word, words, n=4):
    return difflib.get_close_matches(str(word), sorted(words), n=n, cutoff=0.55)


def unknown_key(key, allowed, own=""):
    """The way out for a key that does not belong here: where a Studio setting goes, else the names that are near. own: the settings table of this place."""
    with open(os.path.join(studio_root(), STUDIO_VERSIONS[-1], "options.json"), encoding="utf-8") as f:
        kinds = {o["key"]: o["preset"] for o in json.load(f)["options"]}
    for kind in ("print", "filament"):
        kinds.update({a: kind for a in {**generated_aliases(kind), **ALIASES.get(kind, {})} if a not in kinds})
    near = _closest(key, allowed)
    if kinds.get(key) not in ("print", "filament"):
        return " Closest: " + ", ".join(near) if near else own
    return FILAMENT_SETTINGS.replace("below it", "below its [[filament]]") if kinds[key] == "filament" and own == UNDER_SETTINGS else own


class Job:
    plate_default = False                                    # True: the job has no plate_type, and the builder took one


class _Check:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def err(self, where, msg):
        self.errors.append("%s: %s" % (where, msg))

    def warn(self, where, msg):
        self.warnings.append("%s: %s" % (where, msg))


def read_raw(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] == b"PK\x03\x04":
        raise ValueError("it is a 3MF or another ZIP file, not a job. Give the job file, the text file that ends in .toml")
    text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig").replace("\r\n", "\n")      # as Notepad saves it
    if path.lower().endswith(".json"):
        return json.loads(text)
    try:
        return tomllib.loads(text)
    except ValueError as e:
        raise ValueError("%s%s" % (e, BACKSLASH if re.search(r'"[A-Za-z]:\\(?!\\)|"\\\\(?!\\)', text) or re.match(r"Unescaped '\\|Invalid hex", str(e)) else _how_to_write(text, str(e))))


def _how_to_write(text, error):
    """What to change in a job file that is not TOML, for the mistakes of somebody who writes one for the first time."""
    if text.startswith("{\\rtf"):
        return ". This is a rich text file. Save it as plain text (in TextEdit: Format, Make Plain Text)"
    at = re.search(r"at line (\d+)", error)                   # only the line of the error: a comment may have them
    if re.search("[\u201c\u201d\u201e]", text.split("\n")[int(at.group(1)) - 1] if at else ""):
        return ". The line has curly quotes (\u201c \u201d), as a word processor makes them. Write straight ones: color = \"#C12E1F\""
    if error.startswith("Invalid value"):
        return ". A text, a name or a color needs straight quotes, e.g. color = \"#C12E1F\"; a number (0.2, not .2), true and false have none"
    if error.startswith("Expected '='"):
        return ". A line is a name, = and a value. The name has no spaces, e.g. wall_loops = 4"
    return ""


UNDER_SETTINGS = " A Studio setting goes under a line [settings]"
FILAMENT_SETTINGS = " A filament setting goes under a line [filament.settings] below it, a print setting under [settings]"
OBJECT_SETTINGS = " A Studio setting for this object goes under a line [object.settings] below it"
PART_SETTINGS = " A Studio setting for this part goes under a line [object.part.settings] below it"
BACKSLASH = ". In a text with double quotes a backslash starts a code. Write a Windows path with / or in single quotes, e.g. 'C:\\parts\\cube.stl'"


def coerce(option, value, where, chk):
    """One user value -> the canonical Studio text for a scalar slot. Appends to chk on error. None on error."""
    t = option["type"]
    key = option["key"]
    if isinstance(value, (list, dict)):
        chk.err(where, "%s takes one value, not a list. It counts for every nozzle." % key)
        return None
    if isinstance(value, bool):
        s = "1" if value else "0"
    else:
        s = str(value)
    if s == "nil":
        if nil_allowed(option):                 # Was option["nullable"], which is true for every per-variant list in 2.9
            return "nil"
        chk.err(where, "%s cannot be nil" % key)
        return None
    base = t.rstrip("s") if t.endswith("s") and t not in ("coBools",) else t
    def number(text):
        try:
            f = float("no" if isinstance(value, bool) else text)
        except ValueError:
            f = math.nan
        if not math.isfinite(f):
            raise ValueError("expected a number")
        return f
    try:
        if t in ("coBool", "coBools"):
            if s.strip().lower() not in ("0", "1", "true", "false"):
                raise ValueError("expected true or false")
        elif t in ("coInt", "coInts"):
            if s.strip().endswith("%"):
                raise ValueError("expected a whole number without %")
            if number(s) != int(float(s)):
                raise ValueError("expected a whole number")
        elif t in ("coFloat", "coFloats", "coPercent", "coPercents", "coFloatOrPercent", "coFloatsOrPercents"):
            if s.strip().endswith("%") and t in ("coFloat", "coFloats") and option.get("unit") != "%":
                raise ValueError("expected a number without %%%s" % ((" (" + option["unit"] + ")") if option.get("unit") else ""))
            number(s.strip().rstrip("%"))
        elif t in ("coEnum", "coEnums"):
            ek = option.get("enum_keys") or option.get("enum_values") or []
            if s not in ek:
                near = _closest(s, ek)
                raise ValueError("not one of the allowed values%s" % ((". Closest: " + ", ".join(near)) if near else ""))
        elif t in ("coString", "coStrings"):
            if re.search("[\ud800-\udfff]", s):              # a control character is fine in the project settings (JSON), not on an object (XML)
                raise ValueError("holds half a character (a surrogate), which a 3MF cannot store. Remove it")
        else:
            raise ValueError("this setting type (%s) cannot be set from a job file" % t)
    except ValueError as e:
        chk.err(where, "%s = %r: %s" % (key, value, e))
        return None
    if t in ("coInt", "coInts", "coFloat", "coFloats", "coPercent", "coPercents", "coFloatOrPercent", "coFloatsOrPercents"):
        num = float(s.strip().rstrip("%"))
        if not (t in ("coFloatOrPercent", "coFloatsOrPercents") and s.strip().endswith("%")):
            lo, hi = option.get("min"), option.get("max")
            if lo is not None and num < lo or hi is not None and num > hi:
                chk.err(where, "%s = %s is outside the allowed range %s to %s%s" % (
                    key, value, lo, hi, (" " + option["unit"]) if option.get("unit") else ""))
                return None
    single = dict(option, vector=False, type=t.rstrip("s") if t.endswith("s") and t != "coBools" else t)
    if t == "coBools":
        single["type"] = "coBool"
    if t == "coEnums":
        single["type"] = "coEnum"
    if t == "coFloatsOrPercents":
        single["type"] = "coFloatOrPercent"
    return normalize(single, s)


# Friendly names for the settings people ask for most. Each one is only a second spelling of a real Studio key and is listed in
# references/job-format.md. This hand table wins over the generated one (scripts/bambu3mf/data/aliases.json, built from Studio's
# option labels by tests/gen_aliases.py, listed in references/aliases.md). Any other unknown name gets the closest real names.
PRINT_ALIASES = {"walls": "wall_loops", "infill": "sparse_infill_density", "infill_pattern": "sparse_infill_pattern",
                 "top_layers": "top_shell_layers", "bottom_layers": "bottom_shell_layers", "supports": "enable_support",
                 "brim_size": "brim_width",
                 "color_penetration_cross_parts": "cross_part_color_penetration", "seam_headroom": "seam_embedded_headroom"}
FILAMENT_ALIASES = {"nozzle_temp": "nozzle_temperature", "nozzle_temp_first_layer": "nozzle_temperature_initial_layer",
                    "flow": "filament_flow_ratio"}
PLATE_KEY = {"Cool Plate": "cool_plate_temp", "Engineering Plate": "eng_plate_temp", "High Temp Plate": "hot_plate_temp",
             "Textured PEI Plate": "textured_plate_temp", "Supertack Plate": "supertack_plate_temp",
             "3D Effect Plate": "effect_plate_temp"}                  # Studio 2.9.2 and newer (curr_bed_type enum)
NOZZLE_CHOICE = "On a printer with two nozzles, Studio chooses the nozzle for each filament when it slices, and you can change it there; a job cannot"
DEFAULT_PLATE = "Textured PEI Plate"                         # a job without plate_type; it comes with every printer of 2.9.2 (default_bed_type)
PLATE_BED_ALIASES = ("bed_temp", "bed_temp_first_layer")      # resolved from the job's plate_type, see _settings_table
ALIASES = {"print": PRINT_ALIASES, "filament": FILAMENT_ALIASES}
_GENERATED = None


def generated_aliases(kind):
    """alias -> real key for one setting kind ("print" or "filament"), from the generated data file."""
    global _GENERATED
    if _GENERATED is None:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "aliases.json"), encoding="utf-8") as f:
            _GENERATED = json.load(f)["aliases"]
    return _GENERATED.get(kind, {})


# Infill patterns by the name Studio shows. Studio stores "Rectilinear" as zig-zag.
PATTERN_KEYS = {"sparse_infill_pattern", "top_surface_pattern", "bottom_surface_pattern", "internal_solid_infill_pattern"}
PATTERN_NAMES = {"rectilinear": "zig-zag", "aligned_rectilinear": "alignedrectilinear", "aligned rectilinear": "alignedrectilinear"}
# The builder's one default that differs from Bambu's presets: sparse infill is Rectilinear, not Grid. Grid crosses itself on
# every layer, so the nozzle drags over infill it just printed. A job that sets sparse_infill_pattern (or infill_pattern) keeps its own.
DEFAULT_SETTINGS = {"sparse_infill_pattern": "zig-zag"}


def _height_ranges(raw, by, ver, w, chk, ps, nfil):
    """[[object.height_range]]: min_z, max_z (mm from the object's bottom), layer_height, and optional [object.height_range.settings]
    with the settings a part may have (Studio's PrintRegionConfig). See ranges.py for the source."""
    out = []
    if raw is None:
        return out
    if not isinstance(raw, list):
        chk.err(w + ".height_range", "use [[object.height_range]] tables")
        return out
    region = getattr(ps, "range_options", None) or set()
    for i, r in enumerate(raw, 1):
        rw = "%s height_range #%d" % (w, i)
        if not isinstance(r, dict):
            chk.err(rw, "must be a table"); continue
        for k in r:
            if k not in RANGE_KEYS:
                chk.err("%s.%s" % (rw, k), "unknown key.%s" % ((" Closest: " + ", ".join(_closest(k, RANGE_KEYS))) if _closest(k, RANGE_KEYS) else ""))
        miss = [k for k in ("min_z", "max_z", "layer_height") if k not in r]
        if miss:
            chk.err(rw, "needs %s" % ", ".join(miss)); continue
        try:
            lo, hi, lh = (float("no" if isinstance(r[k], bool) else r[k]) for k in ("min_z", "max_z", "layer_height"))
            if not all(math.isfinite(x) for x in (lo, hi, lh)):
                raise ValueError
        except (TypeError, ValueError):
            chk.err(rw, "min_z, max_z and layer_height must be numbers (mm)"); continue
        st = _settings_table(r.get("settings", {}), ("print",), by, ver, rw + ".settings", chk, "[object.height_range.settings] (process settings only)")
        if "layer_height" in st:
            chk.err(rw + ".settings.layer_height", "set layer_height on the range itself, not in its settings")
            st.pop("layer_height")
        for k in sorted(OBJECT_ONLY & set(st)):
            chk.err(rw + ".settings." + k, "%s is an object setting: Studio reads it per object, not per height range. Set it in [object.settings] or [settings]" % k)
            st.pop(k)
        bad = sorted(k for k in st if region and k not in region)
        if bad:
            chk.err(rw + ".settings", "%s cannot be set in a height range. A range takes layer_height and the settings a part can have "
                    "(walls, infill, speeds, ...); set the others on the object" % ", ".join(bad))
            for k in bad:
                st.pop(k)
        fil = 0
        if "filament" in r:
            before = len(chk.errors)
            fil = _number(r, "filament", rw, chk, 0)
            if len(chk.errors) == before and not (1 <= fil <= max(nfil, 1)):
                chk.err(rw + ".filament", "slot %s does not exist; the job defines %d filament slot(s)" % (r["filament"], nfil))
                fil = 0
        out.append({"min_z": lo, "max_z": hi, "layer_height": lh, "filament": fil, "settings": st})
    return out


def _settings_table(tbl, owners, by, ver, where, chk, label, plate_type=None):
    out = {}
    if not isinstance(tbl, dict):
        chk.err(where, "must be a table of Studio setting names")
        return out
    aliases = {}
    for o in owners:
        aliases.update(generated_aliases(o))
    for o in owners:                               # the hand table wins
        aliases.update(ALIASES.get(o, {}))
    if "filament" in owners:                       # bed_temp means the bed temperature of the plate the job prints on
        if plate_type in PLATE_KEY:
            aliases["bed_temp"] = PLATE_KEY[plate_type]
            aliases["bed_temp_first_layer"] = PLATE_KEY[plate_type] + "_initial_layer"
        else:
            for a in ("bed_temp", "bed_temp_first_layer"):
                if a in tbl:
                    chk.err("%s.%s" % (where, a), "%s needs plate_type in the job (it is the bed temperature of that plate). Set plate_type, or use the real key, e.g. textured_plate_temp." % a)
    for key, val in list(tbl.items()):
        w = "%s.%s" % (where, key)
        if aliases.get(key, key) in PATTERN_KEYS and isinstance(val, str) and val.lower() in PATTERN_NAMES:
            val = PATTERN_NAMES[val.lower()]           # Studio's own names for these two are zig-zag / alignedrectilinear
        if key in aliases and key not in by:
            real = aliases[key]
            if real in tbl:
                chk.err(w, "%s is another spelling of %s, which is also set. Use one." % (key, real))
                continue
            key = real
        elif key in ("bed_temp", "bed_temp_first_layer") and "filament" in owners:
            continue                                  # reported above
        opt = by.get(key)
        if key in RESERVED:
            chk.err(w, "%s is set by the builder (from presets, colors and the build). Remove it.%s" % (key, " " + NOZZLE_CHOICE if key in ("filament_map", "filament_nozzle_map") else ""))
            continue
        if opt is None and key in ("filament", "object", "layer_gcode"):
            chk.err(w, "%s is not a Studio setting. It is a table of its own: a line [[%s]] (double brackets), and its keys below it" % (key, key))
            continue
        if opt is None and key in TOP_KEYS:
            chk.err(w, "%s is a key of the job, not a Studio setting. In a job that builds, write it at the top of the file, above the first line with [ ]" % key)
            continue
        if opt is None:
            near = _closest(key, by.keys())
            chk.err(w, "Studio %s has no setting %r.%s" % (ver, key, (" Closest: " + ", ".join(near)) if near else ""))
            continue
        if opt["preset"] not in owners:
            chk.err(w, "%s is a %s setting; it does not belong in %s" % (key, opt["preset"], label))
            continue
        c = coerce(opt, val, w, chk)
        if c is not None:
            out[key] = c
    return out


def _cold(ps, f, plate):
    """The filament slot has bed temperature 0 on this plate: Studio does not slice it there."""
    vals = f["settings"].get(PLATE_KEY[plate])
    vals = [vals] if vals is not None else ps.resolve("filament", f["preset"])[0].get(PLATE_KEY[plate], [])
    return bool(vals) and all(str(v) == "0" for v in vals)


def _default_plate(job, ps, used, chk):
    """The plate of a job without plate_type (used: the slots that print): DEFAULT_PLATE, else the first one that the printer has and every used filament accepts. It never stops the job."""
    fils = [(i, f) for i, f in enumerate(job.filaments, 1) if "meta" in f]
    fils = [x for x in fils if x[0] in used] or fils
    known = ps.missing_plates(job.printer)
    lacks = known or set()
    fits = [p for p in [DEFAULT_PLATE] + [p for p in ps.bed_types if p != DEFAULT_PLATE and p in PLATE_KEY] if p not in lacks and not any(_cold(ps, f, p) for _i, f in fils)]
    job.plate_type, job.plate_default = fits[0] if fits else DEFAULT_PLATE, True
    if job.plate_type != DEFAULT_PLATE or not fits:
        cold = ["filament %d (%s) has bed temperature 0 there" % (i, f["preset"]) for i, f in fils if _cold(ps, f, DEFAULT_PLATE)]
        why = "; ".join(cold + (["the printer does not have it"] if DEFAULT_PLATE in lacks else []))
        chk.warn("plate_type", "the job names no plate, and the default, %s, does not fit: %s. %s" % (DEFAULT_PLATE, why,
                 "The file is for the %s, the first plate that %severy used filament accepts. %s" % (job.plate_type, "the printer has and " if known is not None else "", "If you print on another one, set plate_type"
                     if known is not None else "The builder could not read which plates your printer has: if this is not one of them, set plate_type") if fits else
                 "No other plate fits all used filaments either, so Studio does not slice the file as it is. Set plate_type to the plate you print on, and give each filament a bed temperature for it"))
    for i, f in fils:
        own = dict(f["settings"])
        if f["meta"].get("parent"):                              # a user preset: the bed temperatures that differ from its system preset
            mine, base = (ps.resolve("filament", x)[0] for x in (f["preset"], f["meta"]["parent"]))
            own.update({k: str(mine[k][0]) for p in PLATE_KEY.values() for k in (p, p + "_initial_layer") if k not in own and mine.get(k) and mine[k] != base.get(k)})
        keys = {p: [k for k in (PLATE_KEY[p], PLATE_KEY[p] + "_initial_layer") if own.get(k, "0") != "0"] for p in PLATE_KEY}
        other = [p for p in PLATE_KEY if keys[p]]
        if other and job.plate_type not in other:
            # a plate_type in the job is checked for every slot, also one that does not print
            say = next((p for p in other if p in fits and not any("meta" in x and _cold(ps, x, p) for x in job.filaments)), None)
            chk.warn("[[filament]] #%d" % i, "%s is set, but the job names no plate and is built for the %s, so that temperature is not used. %s" % (
                " and ".join(k for p in other for k in keys[p]), job.plate_type, "Set plate_type = \"%s\" if you print on that plate" % say if say else
                "Set %s for the plate you print on, and name that plate with plate_type" % PLATE_KEY[job.plate_type]))


def _num(v):
    if isinstance(v, (list, tuple)):
        v = v[0]
    return float(str(v).strip().rstrip("%"))


def _number(tbl, key, where, chk, default=1, whole=True):
    """The number in tbl[key]; a text such as "2" is read too. Anything else is an error that names the key."""
    v = tbl.get(key, default)
    try:
        f = float("no" if isinstance(v, bool) else v)
        if not math.isfinite(f) or whole and f != int(f):
            raise ValueError
        return int(f) if whole else f
    except (TypeError, ValueError, OverflowError):
        chk.err("%s.%s" % (where, key), "%r is not a %snumber" % (v, "whole " if whole else ""))
        return default


CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _no_control(text, where, chk, path=False):
    if path and re.search("[\t\n\r\x08\x0c]", str(text or "")):
        chk.err(where, "%r holds a tab or a line break%s" % (text, BACKSLASH))
        return
    if CONTROL.search(str(text or "")):
        chk.err(where, "%r holds a control character, which a 3MF cannot store. Remove it" % (text,))


# settings that name a filament slot (0: the part's own)
SLOT_KEYS = ("wall_filament", "sparse_infill_filament", "solid_infill_filament", "support_filament", "support_interface_filament")


def layer_value(g, kind, where, chk):
    """The value of a [[layer_gcode]] table: a whole temperature, true or a text for a pause, a text for G-code."""
    v = g[kind]
    if kind == "temperature":
        return _number(g, kind, where, chk)
    if isinstance(v, str):
        _no_control(v, "%s.%s" % (where, kind), chk)
    if not (isinstance(v, str) and (v.strip() or kind == "pause")) and not (kind == "pause" and isinstance(v, int) and v > 0):
        chk.err("%s.%s" % (where, kind), "must be %s" % ("true, or a text to show" if kind == "pause" else "a text with the G-code"))
    return v


def tables(raw, key, chk):
    """The list of [[key]] tables; anything else is an error."""
    lst = raw.get(key, []) or []
    if not isinstance(lst, list):
        chk.err(key, "must be written as [[%s]] tables (double brackets)" % key)
        return []
    return lst


def tower_steps(tw, w, chk):
    """The temperature changes of [temperature_tower] shape = "custom"."""
    before = len(chk.errors)
    t = {k: _number(tw, k, w, chk, 1, k not in ("first_z", "step_height")) for k in ("start", "step", "step_height", "first_z", "steps", "plate")}
    if len(chk.errors) > before:
        return []
    if not 1 <= t["steps"] <= 1000:
        chk.err(w + ".steps", "%d. Use 1 to 1000" % t["steps"])
        return []
    if t["step_height"] == 0 and t["steps"] > 1:
        chk.err(w + ".step_height", "must not be 0")
        return []
    return [{"plate": t["plate"], "z": round(t["first_z"] + n * t["step_height"], 4), "kind": "temperature", "value": t["start"] + n * t["step"], "tower": True}
            for n in range(t["steps"])]


def _whole(tbl, key, where, chk, default=None, minimum=None):
    if key not in tbl:
        return default
    v = tbl[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v != int(v):
        chk.err("%s.%s" % (where, key), "%r is not a whole number" % (v,))
        return default
    v = int(v)
    if minimum is not None and v < minimum:
        chk.err("%s.%s" % (where, key), "%d is below the minimum %d" % (v, minimum))
        return default
    return v


def _calibration_tower(tw, job, ps, by, chk, nfil):
    """[temperature_tower] shape = "calibration": the temperatures, the generated object, the layer G-code at each band."""
    w = "[temperature_tower]"
    for k in tw:
        if k not in CALIB_KEYS:
            hint = " (it belongs to shape = \"custom\")" if k in TOWER_KEYS else ""
            chk.err("%s.%s" % (w, k), "unknown key for the calibration tower%s.%s" % (hint, (" Closest: " + ", ".join(_closest(k, CALIB_KEYS))) if _closest(k, CALIB_KEYS) else ""))
    if int(tw.get("plate", 1) if isinstance(tw.get("plate", 1), int) else 0) != 1:
        chk.err(w + ".plate", "the calibration tower is built on plate 1")
    rotate = tw.get("rotate", 0)
    if isinstance(rotate, bool) or not isinstance(rotate, int) or rotate not in calibration.ROTATIONS:
        chk.err(w + ".rotate", "%r. Use 0, 90, 180 or 270: degrees counter-clockwise seen from above (the numbers face front, "
                "right, back or left)" % (rotate,))
        rotate = None                                       # the other tower errors are still reported; nothing is built
    if not job.filaments or "meta" not in job.filaments[0]:
        return                                              # the filament errors are reported already
    if nfil > 1:
        chk.err("filament", "the calibration tower prints in one filament; the job has %d [[filament]] tables" % nfil)
        return
    f0 = job.filaments[0]
    by_range = "center" in tw or "plus_minus" in tw
    by_ends = "start" in tw or "end" in tw
    if by_range and by_ends:
        chk.err(w, "give either center / plus_minus or start / end, not both")
        return
    step = _whole(tw, "step", w, chk, 5, 1)
    try:
        if by_ends:
            if "start" not in tw or "end" not in tw:
                chk.err(w, "start and end go together")
                return
            a, b = _whole(tw, "start", w, chk), _whole(tw, "end", w, chk)
            if a is None or b is None:
                return
            temps = calibration.temperatures(start=a, end=b, step=step)
        else:
            center = _whole(tw, "center", w, chk)
            if center is None and "center" not in tw:
                cur = f0["settings"].get("nozzle_temperature")
                if cur is None:
                    cur = ps.resolve("filament", f0["preset"])[0]["nozzle_temperature"]
                center = int(round(_num(cur)))
            pm = _whole(tw, "plus_minus", w, chk, 10, 0)
            if center is None or pm is None:
                return
            temps = calibration.temperatures(center=center, plus_minus=pm, step=step)
        lo, hi = by["nozzle_temperature"].get("min"), by["nozzle_temperature"].get("max")
        if temps and (lo is not None and min(temps) < lo or hi is not None and max(temps) > hi):
            chk.err(w, "%d to %d C is outside %s to %s, what Studio allows for nozzle_temperature" % (min(temps), max(temps), lo, hi))
            return
        body, labels = calibration.build_tower(temps)
    except calibration.CalibrationError as e:
        chk.err(w, str(e))
        return
    if rotate is None:
        return
    # The first band's temperature is also the first-layer temperature.
    for key in ("nozzle_temperature", "nozzle_temperature_initial_layer"):
        old = f0["settings"].get(key)
        if old is not None and int(round(_num(old))) != temps[0]:
            chk.warn("[[filament]] #1.settings.%s" % key, "%s is replaced by %d, the temperature of the first band (the first layer prints at the first band's temperature)" % (key, temps[0]))
        f0["settings"][key] = str(temps[0])
        if f0.get("spool"):                                  # the summary names only what is in the file
            f0["spool"]["applied"] = [a for a in f0["spool"]["applied"] if a["key"] != key]
    try:
        pcfg = ps.resolve("process", job.process)[0]
    except ProfileError:
        return                                              # the process error is reported already
    first = _num(job.settings.get("initial_layer_print_height", pcfg["initial_layer_print_height"]))
    lh = _num(job.settings.get("layer_height", pcfg["layer_height"]))
    job.calibration = {"temps": temps, "band_bottoms": [calibration.band_bottom(k) for k in range(1, len(temps) + 1)]}
    for k in range(2, len(temps) + 1):                     # a change at layer top z is printed from that layer on: the first layer of the band
        zb = calibration.band_bottom(k)
        top = first + (int((zb - first) / lh + 1e-6) + 1) * lh
        job.layer_gcode.append({"plate": 1, "z": round(top, 4), "kind": "temperature", "value": temps[k - 1], "tower": True})
    trim = calibration.trim_mesh(len(temps))
    if rotate:                                              # every part turns about the same axis, so they stay in place
        for m in [body, trim] + [m for _t, m in labels]:
            calibration.rotate_z(m, rotate)
    job.calibration["rotate"] = rotate
    parts = [{"name": "Tower body", "mesh": "calibration_tower", "mesh_obj": body, "filament": 1, "type": "normal_part", "units": "mm", "settings": {}},
             {"name": "Tower trim", "mesh": "calibration_tower_trim", "mesh_obj": trim, "filament": 1,
              "type": "negative_part", "units": "mm", "settings": {}}]
    for t, m in labels:
        parts.append({"name": m.name, "mesh": "calibration_tower_%d" % t, "mesh_obj": m, "filament": 1, "type": "negative_part", "units": "mm", "settings": {}})
    settings, info = _tower_settings(job, ps, by, f0, chk)
    job.calibration.update(info)
    job.objects.append({"name": "Calibration tower", "plate": 1, "position": None, "copies": 1, "parts": parts, "settings": settings})


def _top_test(table, job, ps, by, chk, nfil):
    """[top_surface_test]: the numbered tiles as objects of the job, each with its settings."""
    if nfil > 1:
        chk.err("filament", "[top_surface_test] prints in one filament; the job has %d [[filament]] tables: keep one filament" % nfil)
    listed = toptest.tiles(table, chk)
    if listed is None or nfil != 1:
        return
    try:
        mcfg = ps.resolve("machine", job.printer)[0]
    except ProfileError:
        return                                              # the printer error is reported already
    from .package import bed_rect                           # package imports this module
    base = {"top_surface_pattern": "globalmonotonicline", "sub_top_surface_pattern": "monotonic", "ironing_type": "no ironing"}
    listed = [(label, dict(base, **st)) for label, st in listed]
    for n, ((label, st), (plate, pos)) in enumerate(zip(listed, toptest.places(len(listed), bed_rect(mcfg))), 1):
        where = "[top_surface_test] tile %d" % n
        job.objects.append({"name": "%02d %s" % (n, label), "plate": plate, "position": pos, "copies": 1, "parts": toptest.parts(n),
                            "settings": _settings_table(st, ("print",), by, ps.version, where, chk, where)})
    job.test_lines = toptest.lines(listed)


# Filament types (Studio filament_type values) that warp enough to lift a tall tower: these get a brim on the calibration tower.
# PLA, PETG, PCTG, TPU and their support materials do not.
WARPING_TYPES = ("ABS", "ABS-GF", "ASA", "ASA-AERO", "ASA-CF", "PC", "PA", "PA-CF", "PA-GF", "PA6-CF", "PPA-CF", "PPA-GF",
                 "PPS", "PPS-CF", "PET-CF", "PETG-CF")
TOWER_BRIM_WIDTH = 5.0
TOWER_BRIM_GAP = 0.1                  # the process presets' own value
TOWER_BRIM_GAP_PETG = 0.25            # PETG fuses to a tight brim (lint.py rule 6)
SCARF_KEYS = ("override_filament_scarf_seam_setting", "seam_slope_type")


def _tower_settings(job, ps, by, f0, chk):
    """Object settings of the calibration tower. A key the job sets in [settings] (or through a recipe) is left to the job:
    an object setting would win over it in Studio.

    - Scarf seam off. Studio reads seam_slope_type only when override_filament_scarf_seam_setting is on (GCode.cpp), and uses the
      filament's filament_scarf_seam_type otherwise, so both keys are set. A job that sets either one, or the filament key, is left alone.
    - alternate_extra_wall off. (Orca also turns off overhang_reverse; Bambu Studio has no such setting.)
    - A brim for a warping material: outer only, 5 mm."""
    want = {}
    if not any(k in job.settings for k in SCARF_KEYS) and "filament_scarf_seam_type" not in f0["settings"]:
        want["override_filament_scarf_seam_setting"] = True
        want["seam_slope_type"] = "none"
    if "alternate_extra_wall" not in job.settings:
        want["alternate_extra_wall"] = False
    ftype = f0["settings"].get("filament_type") or ps.resolve("filament", f0["preset"])[0].get("filament_type")
    if isinstance(ftype, (list, tuple)):
        ftype = ftype[0] if ftype else ""
    ftype = str(ftype or "").upper()
    brim = {}
    if ftype in WARPING_TYPES and str(job.settings.get("brim_type", "")) != "no_brim":
        gap = TOWER_BRIM_GAP_PETG if ftype.startswith("PETG") else TOWER_BRIM_GAP
        for k, v in (("brim_type", "outer_only"), ("brim_width", TOWER_BRIM_WIDTH), ("brim_object_gap", gap)):
            if k not in job.settings:
                brim[k] = v
    want.update(brim)
    where = "calibration tower settings"
    return _settings_table(want, ("print",), by, ps.version, where, chk, where), {"filament_type": ftype}


def _user_warning(chk, where, name, meta, cfg, ps):
    kind = meta["kind"]
    parent = meta["parent"]
    if meta.get("root"):
        # No parent to count changes against; the slot holds every value of the preset
        chk.warn(where, "%s is a user preset of this computer, made from scratch (no parent system preset, filament id %s). The 3MF holds its name, "
                 "its filament id and all of its values, not the preset itself, and names no system preset to fall back on. On another "
                 "computer Studio may not list it in the filament selector; check the slot there before printing." % (repr(name), meta["filament_id"]))
        from .privacy import PATH_RE, EMAIL_RE
        for k in sorted(cfg):
            v = cfg.get(k)
            txt = v if isinstance(v, str) else " ".join(str(x) for x in v) if isinstance(v, list) else ""
            if k in ps.options and (PATH_RE.search(txt) or EMAIL_RE.search(txt)):
                chk.warn(where, "user preset setting %s holds what looks like a local path or an e-mail address. It goes into the 3MF as it is. Edit it in Studio "
                         "(or in the file) before you share the 3MF." % k)
        if meta.get("dropped"):
            chk.warn(where, "%d key(s) of the user preset file are not %s settings of Studio %s and were ignored (as Studio does)" % (
                len(meta["dropped"]), kind, ps.version))
        return
    base, _m = ps.resolve(kind, parent)
    changed = sorted(k for k in set(cfg) | set(base) if cfg.get(k) != base.get(k) and k in ps.options)
    chk.warn(where, "%s is a user preset of this computer (parent: %s, %d setting(s) changed from its parent). The 3MF holds its name and its "
             "changed values, not the preset itself. On a computer without a user preset of that name, Studio opens the slot as the parent "
             "system preset with those values applied as edits (a project preset). The 3MF also carries the name of your preset." % (
                 repr(name), repr(parent), len(changed)))
    # D7: free text the user typed into the preset (notes, filament_notes ...) is written into the 3MF as it is. Name each key whose value looks
    # like a local path or an e-mail address; the value itself is never printed.
    from .privacy import PATH_RE, EMAIL_RE
    for k in changed:
        v = cfg.get(k)
        txt = v if isinstance(v, str) else " ".join(str(x) for x in v) if isinstance(v, list) else ""
        if PATH_RE.search(txt) or EMAIL_RE.search(txt):
            chk.warn(where, "user preset setting %s holds what looks like a local path or an e-mail address. It goes into the 3MF as it is. Edit it in Studio "
                     "(or in the file) before you share the 3MF." % k)
    if meta.get("dropped"):
        chk.warn(where, "%d key(s) of the user preset file are not %s settings of Studio %s and were ignored (as Studio does)" % (
            len(meta["dropped"]), kind, ps.version))


def _ignored_before_292(job):
    """Names of what this job sets and a Studio before 2.9.2 does not know, sorted."""
    from .flush import G_MAX
    tables = [job.settings] + [f["settings"] for f in job.filaments]
    for o in job.objects:
        tables += [o["settings"]] + [x["settings"] for x in o["parts"] + (o.get("height_ranges") or [])]
    names = {k for t in tables for k in t if k in versions.NEW_IN_292}
    if job.plate_type == "3D Effect Plate":
        names.add("3D Effect Plate")
    if any(v > G_MAX for v in (job.purge_manual or {}).values()):
        names.add("purge volumes above %d mm3" % G_MAX)
    return sorted(names)


def load_job(path, root=None, user_presets=None, strict_version=False):
    chk = _Check()
    base = os.path.dirname(os.path.abspath(path))
    try:
        raw = read_raw(path)
    except JobError:
        raise
    except Exception as e:
        raise JobError(["%s could not be read: %s" % (os.path.basename(path), e)])
    if not isinstance(raw, dict):
        raise JobError(["The job file must hold a table of settings"])
    for k in raw:
        if k not in TOP_KEYS:
            chk.err(k, "unknown job key." + unknown_key(k, TOP_KEYS, UNDER_SETTINGS))

    job = Job()
    job.path = os.path.abspath(path)
    # ---- studio version -------------------------------------------------------------------
    studio = str(raw.get("studio", "auto"))
    job.studio_note = None
    job.studio_warning = None
    job.auto_slice_check = False
    sv = raw.get("strict_version", False)
    if not isinstance(sv, bool):
        raise JobError(["strict_version: must be true or false"])
    job.strict_version = bool(strict_version or sv)
    if studio == "auto":
        requested = "auto"
    elif studio in STUDIO_ALIASES:
        requested = STUDIO_ALIASES[studio]
    elif re.fullmatch(r"\d+(\.\d+){2,3}", studio) and not job.strict_version:
        requested = "auto"                                  # the installed Studio still matters: the pin is not what is built
        chk.warn("studio", OTHER_PIN % (studio, STUDIO_VERSIONS[-1]))
    else:
        raise JobError(["studio = %r is not supported. Use %s or \"auto\"." % (
            studio, ", ".join('"%s"' % k for k in sorted(STUDIO_ALIASES) if k.count(".") == 2))])
    job.studio_installed = studio_detect.detect()           # once in every job, a pinned job too
    try:
        choice = versions.choose(requested, job.studio_installed if requested == "auto" else None, STUDIO_VERSIONS, job.strict_version)
    except versions.VersionError as e:
        raise JobError([str(e)])
    ver = choice.version
    job.studio_note = choice.note
    job.studio_warning = choice.warning
    job.studio_mode = choice.mode
    job.auto_slice_check = choice.auto_slice_check
    if choice.warning:
        chk.warn("studio", choice.warning)
    job.studio = ver
    try:
        ps = ProfileSet(ver, root)
    except ProfileError as e:
        raise JobError([str(e)])
    ps.enable_user_presets(user_presets)             # a user preset file is read only if the job names a preset that is not a system preset
    job.profiles = ps
    by = ps.options
    job.warnings = chk.warnings

    # ---- plain fields ---------------------------------------------------------------------
    job.allow_large = raw.get("allow_large", False)
    if not isinstance(job.allow_large, bool):
        chk.err("allow_large", "must be true or false")
        job.allow_large = False
    job.purge_manual, job.purge_table = None, None
    if isinstance(raw.get("purge"), dict):
        job.purge, job.purge_table = "manual", raw["purge"]
    else:
        job.purge = str(raw.get("purge", "auto"))
    if job.purge not in ("auto", "default") and not isinstance(raw.get("purge"), dict):
        chk.err("purge", "%r. Use \"auto\" (Studio's color-based purge volumes), \"default\" (140 + 140 mm3 for every pair) or a table such as { \"1>2\" = 450 }" % job.purge)
    if not isinstance(raw.get("output", ""), str):
        chk.err("output", "must be a text, the name of the 3MF")
    job.output = str(raw.get("output") or os.path.splitext(os.path.basename(path))[0] + ".3mf")
    job.title = str(raw.get("title") or os.path.splitext(os.path.basename(job.output))[0])       # never the folder: it can hold a name
    _no_control(job.output, "output", chk, True)
    _no_control(job.title, "title", chk)
    job.printer = raw.get("printer")
    job.process = raw.get("process")
    printer_ok = False
    for kind, field in (("machine", "printer"), ("process", "process")):
        name = raw.get(field)
        if not name:
            chk.err(field, "required. Give the Studio preset name%s" % (", e.g. \"Bambu Lab P1S 0.4 nozzle\"" if field == "printer" else ""))
            continue
        try:
            _cfg, meta = ps.resolve(kind, name)
            if meta["instantiation"] != "true":
                chk.err(field, "%r is a base template, not a selectable preset" % name)
            elif field == "printer":
                printer_ok = True
                ps.printer = name
            if meta.get("user"):
                _user_warning(chk, field, name, meta, _cfg, ps)
        except ProfileError as e:
            chk.err(field, str(e))
    if printer_ok and job.process and not [e for e in chk.errors if e.startswith("process")]:
        pcfg, _ = ps.resolve("process", job.process)
        cp = pcfg.get("compatible_printers")
        if cp and job.printer not in cp:
            chk.err("process", "%r is not made for %r. Presets for this printer: %s (all of them: --list process --printer \"%s\").%s" % (
                job.process, job.printer, "; ".join(ps.compatible("process", job.printer)[:8]) or "none found", job.printer,
                ps.user_compat_note("process", job.process, job.printer)))

    # ---- plate type -----------------------------------------------------------------------
    job.plate_type = None                                   # none in the job: _default_plate() below, when the used slots are known
    if raw.get("plate_type") is not None:
        pt = str(raw["plate_type"])
        names = ps.bed_types
        if pt not in names:
            chk.err("plate_type", "%r is not a plate type. Choose one of: %s" % (pt, ", ".join(n + (" (the smooth PEI plate)" if n == "High Temp Plate" else "") for n in sorted(names))))
        else:
            job.plate_type = pt

    # ---- process settings -----------------------------------------------------------------
    job.settings = _settings_table(raw.get("settings", {}), ("print",), by, ver, "[settings]", chk,
                                   "[settings] (process settings only; filament settings go under [filament.settings])")
    from . import recipes                                  # recipe = "name": job [settings] win over the recipe's keys
    job.recipes, rkeys = recipes.apply(raw.get("recipe"), job.settings, by, ver, chk, _settings_table)
    if "ironed-top" in job.recipes and not any(k in job.settings for k in ("ironing_flow", "ironing_speed", "ironing_spacing")):
        chk.warn("recipe", "ironed-top: the ironing flow, speed and spacing are not tuned for this filament; print the test plate ([top_surface_test]) "
                 "and write the best values under [settings]")
    for k, v in rkeys.items():
        job.settings.setdefault(k, v)
    try:
        pcfg = ps.resolve("process", job.process)[0]
    except ProfileError:                                    # reported above
        pcfg = {}
    for k, v in DEFAULT_SETTINGS.items():
        if k in by and k not in job.settings and pcfg.get(k, "grid") == "grid":        # only Grid is replaced, not a preset's gyroid
            job.settings[k] = v

    # ---- filaments ------------------------------------------------------------------------
    job.filaments = []
    fl = raw.get("filament")
    if fl is None or fl == []:
        chk.err("filament", "at least one [[filament]] is required")
        fl = []
    if not isinstance(fl, list):
        chk.err("filament", "must be written as [[filament]] tables")
        fl = []
    if len(fl) > 16:
        chk.err("filament", "%d filaments. Studio supports up to 16." % len(fl))
    led = _ledger.open_for_job(raw, base, fl, chk)           # None when no [[filament]] uses spool = "name"
    job.ledger_path = led.path if led else None
    for i, f in enumerate(fl, 1):
        w = "[[filament]] #%d" % i
        if not isinstance(f, dict):
            chk.err(w, "must be a table"); continue
        spool = _ledger.pick(led, f, w, chk)
        for k in f:
            if k == "nozzle":
                chk.err("%s.%s" % (w, k), "unknown key. " + NOZZLE_CHOICE)
            elif k not in FILAMENT_KEYS:
                chk.err("%s.%s" % (w, k), "unknown key." + unknown_key(k, FILAMENT_KEYS, FILAMENT_SETTINGS))
        preset = f.get("preset") or (spool["preset"] if spool else None)
        entry = {"preset": preset, "color": None, "settings": {}}
        if not preset:
            chk.err(w, "preset is required")
        else:
            try:
                fcfg, meta = ps.resolve("filament", preset)
                if meta["instantiation"] != "true":
                    chk.err(w + ".preset", "%r is a base template, not a selectable preset" % preset)
                cp = fcfg.get("compatible_printers")
                if cp and printer_ok and job.printer not in cp:
                    chk.err(w + ".preset", "%r is not made for %r. The nearest presets for this printer: %s (all of them: --list filament --printer \"%s\").%s" % (
                        preset, job.printer, "; ".join(ps.compatible("filament", job.printer, like=preset)[:8]) or "none found", job.printer,
                        ps.user_compat_note("filament", preset, job.printer)))
                entry["meta"] = meta
                if meta.get("user"):
                    _user_warning(chk, w + ".preset", preset, meta, fcfg, ps)
            except ProfileError as e:
                chk.err(w + ".preset", str(e))
        col = f.get("color")
        if col is None:
            chk.err(w, "color is required, as \"#RRGGBB\"")
        else:
            c = str(col)
            if len(c) == 7 and c[0] == "#" and all(ch in "0123456789abcdefABCDEF" for ch in c[1:]):
                entry["color"] = c.upper()
            else:
                chk.err(w + ".color", "%r is not a color. Use \"#RRGGBB\", e.g. \"#C0C0C0\"" % c)
        entry["settings"] = _settings_table(f.get("settings", {}), ("filament",), by, ver, w + ".settings", chk,
                                            "[filament.settings] (filament settings only)", job.plate_type)
        _ledger.apply(led, spool, entry, by, ver, job.plate_type, w, chk)
        job.filaments.append(entry)

    tray.load_check(job, fl, chk)
    if len(job.filaments) == len(fl):                   # else a [[filament]] was refused and the slot numbers are off
        tray.type_warnings(job, lambda s: recipes._slot_material(job, s)[1] if "meta" in job.filaments[s - 1] else None, chk)

    if job.purge_table is not None:
        from . import flush as _fl
        job.purge_manual, _errs = _fl.parse_manual(job.purge_table, len(job.filaments), job.studio)
        for _e in _errs:
            chk.err("purge", _e)

    # bed temperature for the chosen plate must be non-zero for every filament
    if job.plate_type in PLATE_KEY:
        for i, f in enumerate(job.filaments, 1):
            if "meta" in f and _cold(ps, f, job.plate_type):
                chk.err("[[filament]] #%d" % i, "%s does not support %s (%s = 0). Pick another plate or filament." % (f["preset"], job.plate_type, PLATE_KEY[job.plate_type]))

    # ---- objects --------------------------------------------------------------------------
    job.objects = []
    objs = raw.get("object")
    tw_raw = raw.get("temperature_tower")
    top_test = raw.get("top_surface_test")
    job.test_lines = None
    job.turnable = tw_raw is None and top_test is None      # rotate is refused with a temperature tower
    calib = isinstance(tw_raw, dict) and tw_raw.get("shape") == "calibration"
    o3 = [i for i, o in enumerate(objs, 1) if isinstance(o, dict) and "rotate" in o] if isinstance(objs, list) else []
    if tw_raw is not None and o3:
        chk.err("[[object]] #%d.rotate" % o3[0],"rotate cannot be used with [temperature_tower]: the tower steps are z values of the upright model. "
                "Remove rotate, or turn the model in your CAD tool")
    if "calibration" in raw:
        chk.errors.append("[calibration] was removed in 2.0. Use Bambu Studio: Calibration tab (Flow Dynamics, Flow Rate, Max Volumetric Speed). "
                          "The builder still makes the temperature tower: [temperature_tower] shape = \"calibration\".")
        objs = []
    elif top_test is not None:
        if objs:
            chk.err("object", "[top_surface_test] makes its own tiles. Remove the [[object]] tables.")
        if tw_raw is not None:
            chk.err("temperature_tower", "one test per job: remove [temperature_tower] or [top_surface_test]")
        objs = []
    elif calib:
        if objs:
            chk.err("object", "[temperature_tower] shape = \"calibration\" makes its own object. Remove the [[object]] tables.")
        objs = []
    elif objs and not isinstance(objs, list):
        chk.err("object", "must be written as [[object]] tables (double brackets)")
        objs = []
    elif not objs:
        chk.err("object", "at least one [[object]] with [[object.part]] is required")
        objs = []
    nfil = len(job.filaments)
    used = set()
    for i, o in enumerate(objs, 1):
        w = "[[object]] #%d" % i
        if not isinstance(o, dict):
            chk.err(w, "must be a table"); continue
        for k in o:
            if k in ("mesh", "filament", "units"):
                chk.err("%s.%s" % (w, k), "belongs in an [[object.part]] table under this object")
            elif k not in OBJECT_KEYS:
                chk.err("%s.%s" % (w, k), "unknown key." + unknown_key(k, OBJECT_KEYS, OBJECT_SETTINGS))
        if any(c in str(o.get("name") or "") for c in BAD_NAME_CHARS):
            chk.err(w + ".name", "%r contains one of %s, which Studio drops. Use letters, digits, spaces, - or _" % (o.get("name"), " ".join(BAD_NAME_CHARS)))
        _no_control(o.get("name"), w + ".name", chk)
        ent = {"name": str(o.get("name") or "Object %d" % i), "plate": _number(o, "plate", w, chk), "position": None,
               "copies": _number(o, "copies", w, chk), "parts": []}
        if ent["plate"] < 1:
            chk.err(w + ".plate", "plates count from 1")
        if not 1 <= ent["copies"] <= 10000:
            chk.err(w + ".copies", "must be 1 to 10000")
            ent["copies"] = 1
        pos = o.get("position")
        if pos is not None:
            if isinstance(pos, list) and len(pos) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in pos):
                ent["position"] = (float(pos[0]), float(pos[1]))
            else:
                chk.err(w + ".position", "must be [x, y] in mm")
        # shortcut: per object only (DECISIONS 150 Q3). Limit: one part of an assembly cannot be turned (turn it in CAD); upgrade with a
        #   per-part rotate key (design 1.3)
        ent["rotate"] = orient.parse_rotate(o.get("rotate"), w + ".rotate", chk)
        ent["rotate_given"] = "rotate" in o
        ent["settings"] = _settings_table(o.get("settings", {}), ("print",), by, ver, w + ".settings", chk,
                                          "[object.settings] (process settings only)")
        for text in ps.misplaced(ent["settings"], False):
            chk.warn(w + ".settings", text)
        ent["height_ranges"] = _height_ranges(o.get("height_range"), by, ver, w, chk, ps, nfil)
        parts = o.get("part")
        if not parts or not isinstance(parts, list):
            chk.err(w, "needs at least one [[object.part]]")
            parts = []
        for j, p in enumerate(parts, 1):
            pw = "%s part #%d" % (w, j)
            if not isinstance(p, dict):
                chk.err(pw, "must be a table"); continue
            for k in p:
                if k == "rotate":
                    chk.err("%s.%s" % (pw, k), "rotate is an object key: put it on the [[object]] (all parts of an object turn together)")
                elif k not in PART_KEYS:
                    chk.err("%s.%s" % (pw, k), "unknown key." + unknown_key(k, PART_KEYS, PART_SETTINGS))
            if any(c in str(p.get("name") or "") for c in BAD_NAME_CHARS):
                chk.err(pw + ".name", "%r contains one of %s, which Studio drops. Use letters, digits, spaces, - or _" % (p.get("name"), " ".join(BAD_NAME_CHARS)))
            _no_control(p.get("name"), pw + ".name", chk)
            pe = {"name": str(p.get("name") or "Part %d" % j), "mesh": None, "filament": _number(p, "filament", pw, chk), "filament_given": "filament" in p,
                  "type": p.get("type", "normal_part"), "units": str(p.get("units", "mm"))}
            if pe["type"] not in PART_TYPES:
                chk.err(pw + ".type", "%r. Choose one of: %s" % (pe["type"], ", ".join(PART_TYPES)))
            if pe["units"] not in ("mm", "inch"):
                chk.err(pw + ".units", "must be \"mm\" or \"inch\"")
            if not (1 <= pe["filament"] <= max(nfil, 1)):
                chk.err(pw + ".filament", "slot %d does not exist; the job defines %d filament slot(s)" % (pe["filament"], nfil))
            mp = p.get("mesh")
            if mp and not isinstance(mp, str):
                chk.err(pw + ".mesh", "must be a text, the path to an .stl, .obj or .3mf")
            elif not mp:
                chk.err(pw, "mesh is required (path to an .stl, .obj or .3mf, relative to the job file)")
            else:
                _no_control(mp, pw + ".mesh", chk, True)
                full = mp if os.path.isabs(mp) else os.path.normpath(os.path.join(base, mp))
                if not os.path.isfile(full):
                    if not re.search("[\t\n\r\x08\x0c]", mp):       # else _no_control() has said what is wrong
                        chk.err(pw + ".mesh", "file not found: %s" % full)
                elif not full.lower().endswith((".stl", ".obj", ".3mf")):
                    chk.err(pw + ".mesh", "unsupported format. Use .stl, .obj or .3mf (STEP is not supported; export STL from your CAD tool)")
                pe["mesh"] = full
            pe["settings"] = _settings_table(p.get("settings", {}), ("print",), by, ver, pw + ".settings", chk,
                                             "[object.part.settings] (process settings only)")
            for k in sorted(OBJECT_ONLY & set(pe["settings"])):
                chk.err("%s.settings.%s" % (pw, k), "%s is an object setting: Studio reads it per object, not per part. Set it in [object.settings] or [settings]" % k)
                pe["settings"].pop(k)
            for text in ps.misplaced(pe["settings"], True):
                chk.warn(pw + ".settings", text)
            if pe["type"] != "normal_part":
                for k in sorted(MODEL_PART_ONLY & set(pe["settings"])):
                    chk.err("%s.settings.%s" % (pw, k), "%s applies to a normal part only, not to a %s (Studio hides it for modifiers)" % (k, pe["type"]))
                    pe["settings"].pop(k)
            ent["parts"].append(pe)
        body = next((p["filament"] for p in ent["parts"] if p["type"] == "normal_part"), 1)
        for p in ent["parts"]:
            if p["type"] != "normal_part" and not p["filament_given"]:
                p["filament"] = body                            # it keeps the object's filament
            used.add(p["filament"])
        job.objects.append(ent)
    plates = {o["plate"] for o in job.objects}
    if plates and max(plates) > len(plates):                    # said here: the layout goes through every number up to the highest
        chk.errors.append("Plate %d has no objects. Plates must be numbered 1, 2, 3 without gaps." % min(k for k in range(1, len(plates) + 2) if k not in plates))
    stables, pcfg = [("[settings]", job.settings)], {}
    prints = {p["filament"] for o in job.objects for p in o["parts"] if p["type"] in ("normal_part", "modifier_part")} | {r["filament"] for o in job.objects for r in o.get("height_ranges") or []}
    try:
        pcfg, meta = ps.resolve("process", job.process)
        if meta.get("user"):                                    # a system preset names no other slot
            stables.append(("process preset %r" % job.process, {k: str(int(_num(pcfg[k]))) for k in SLOT_KEYS if k in pcfg and k not in job.settings}))
    except ProfileError:
        pass                                                    # reported above
    for i, o in enumerate(job.objects, 1):
        ranges = o.get("height_ranges") or []
        used.update(r["filament"] for r in ranges)
        stables += [("[[object]] #%d.settings" % i, o["settings"])] + [("[[object]] #%d height_range #%d.settings" % (i, j), r["settings"]) for j, r in enumerate(ranges, 1)]
        stables += [("[[object]] #%d part #%d.settings" % (i, j), p["settings"]) for j, p in enumerate(o["parts"], 1)]
    idle = {"[[object]] #%d part #%d.settings" % (i, j) for i, o in enumerate(job.objects, 1) for j, p in enumerate(o["parts"], 1) if p["type"] not in ("normal_part", "modifier_part")}
    supports = any(p["type"] == "support_enforcer" for o in job.objects for p in o["parts"]) or any(
        str(t.get(k)).strip().lower() not in ("none", "", "0", "0.0", "false")
        for t in [dict(pcfg, **job.settings)] + [t for w, t in stables if w.startswith("[[object]]")] for k in ("enable_support", "raft_layers", "enforce_support_layers"))
    for where, t in stables:
        for k in t if where.startswith("[[object]]") else ():
            _no_control(t[k], "%s.%s" % (where, k), chk)
        for k in ("layer_height", "initial_layer_print_height"):
            if k in t and _num(t[k]) <= 0:
                chk.err("%s.%s" % (where, k), "must be more than 0")
        for k in SLOT_KEYS:
            if k in t:
                used.add(int(float(t[k])))
                if where not in idle and (supports or not k.startswith("support_")):
                    prints.add(int(float(t[k])))
                if nfil and int(float(t[k])) > nfil:
                    sup = k.startswith("support_")
                    # no other slot to print with, or nothing prints with it; the job's own [settings] support_* was always refused
                    harmless = (nfil == 1 or sup and not supports) and not (sup and where == "[settings]")
                    (chk.warn if harmless else chk.err)("%s.%s" % (where, k), "slot %s does not exist; the job defines %d filament slot(s) (0: the part's own filament)" % (t[k], nfil))
    if job.plate_type is None and raw.get("plate_type") is None:
        _default_plate(job, ps, prints, chk)
    if nfil:
        for s in range(1, nfil + 1):
            if s not in used and job.objects:
                chk.warn("[[filament]] #%d" % s, "no part uses this slot. It stays in the project, and nothing is printed or purged with it.")

    # ---- layer g-code ---------------------------------------------------------------------
    job.layer_gcode = []
    for i, g in enumerate(tables(raw, "layer_gcode", chk), 1):
        w, before = "[[layer_gcode]] #%d" % i, len(chk.errors)
        if not isinstance(g, dict) or "z" not in g:
            chk.err(w, "needs z (mm)"); continue
        for k in g:
            if k not in LAYER_KEYS:
                chk.err("%s.%s" % (w, k), "unknown key")
        kinds = [k for k in ("temperature", "pause", "gcode") if k in g]
        if len(kinds) != 1:
            chk.err(w, "give exactly one of temperature, pause or gcode"); continue
        one = {"plate": _number(g, "plate", w, chk), "z": _number(g, "z", w, chk, whole=False), "kind": kinds[0], "value": layer_value(g, kinds[0], w, chk)}
        if len(chk.errors) == before:
            job.layer_gcode.append(one)
    tw = raw.get("temperature_tower")
    job.calibration = None
    if tw is not None:
        w = "[temperature_tower]"
        if not isinstance(tw, dict):
            chk.err(w, "must be a table")
        elif tw.get("shape", "custom") not in TOWER_SHAPES:
            chk.err(w + ".shape", "%r. Use \"calibration\" (the builder makes the tower) or \"custom\" (your mesh; the default)" % (tw.get("shape"),))
        elif calib and top_test is None:
            _calibration_tower(tw, job, ps, by, chk, nfil)
        else:
            miss = [k for k in ("start", "step", "step_height", "first_z", "steps") if k not in tw]
            for k in tw:
                if k == "rotate":
                    chk.err("%s.%s" % (w, k), "rotate is for shape = \"calibration\" only; turn your own tower model in the mesh")
                elif k not in TOWER_KEYS:
                    chk.err("%s.%s" % (w, k), "unknown key")
            if miss:
                chk.err(w, "missing: %s" % ", ".join(miss))
            else:
                job.layer_gcode += tower_steps(tw, w, chk)
    if top_test is not None and tw_raw is None:
        _top_test(top_test, job, ps, by, chk, nfil)
    hot, there = {}, {}
    for g in job.layer_gcode:
        one = (g["kind"], g["value"] if isinstance(g["value"], str) or g["kind"] != "pause" else "")           # true and "" are the same plain pause
        if there.setdefault((g["plate"], g["z"]), one) != one and g["kind"] + there[(g["plate"], g["z"])][0] != "temperature" * 2:
            chk.warn("layer_gcode z=%g" % g["z"], "plate %d has two different changes at this height, and Studio runs only the first of them (%s). Put them on two layers, or in one gcode text" % (
                g["plate"], there[(g["plate"], g["z"])][0]))
        if g["kind"] == "temperature":
            if hot.setdefault((g["plate"], g["z"]), g["value"]) != g["value"]:
                chk.err("layer_gcode z=%g" % g["z"], "plate %d has a temperature change at this height twice" % g["plate"])
            nt = by["nozzle_temperature"]
            lo, hi = nt.get("min"), nt.get("max")
            v = g["value"]
            if not isinstance(v, (int, float)) or (lo is not None and v < lo) or (hi is not None and v > hi):
                chk.err("layer_gcode z=%s" % g["z"], "temperature %r is outside %s to %s" % (v, lo, hi))
    recipes.check_support(job, raw, chk)                    # E2, E3, E11, E13, the hint line

    if chk.errors:
        raise JobError(chk.errors)
    if choice.mode == "older" and versions.vtuple(job.studio_installed)[:3] < (2, 9, 2):
        names = _ignored_before_292(job)
        if names:
            i = chk.warnings.index("studio: " + choice.warning)
            job.studio_warning += versions.IGNORES.format(installed=job.studio_installed, names=", ".join(names))
            chk.warnings[i] = "studio: " + job.studio_warning
    note = ps.left_out([("machine", job.printer), ("process", job.process)] + [("filament", f["preset"]) for f in job.filaments])
    if note:
        chk.warn("profiles", note)
    return job
