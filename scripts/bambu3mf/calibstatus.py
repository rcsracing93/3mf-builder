"""--calib-status "<preset>": which calibration values a user filament preset changed against its system parent, and the next step.

Of your own presets it reads only the one you name (userpresets.read). It also reads the system presets and the installed Studio's version.
The flow dynamics K is stored on the printer, so it is never read or guessed. The Studio user id is masked in everything that is printed.
"""
import difflib
import os
import re
import sys

from . import studio_detect, userpresets, versions
from .profiles import STUDIO_VERSIONS, ProfileError, ProfileSet

ROWS = (("Temperature", "nozzle_temperature"), ("", "nozzle_temperature_initial_layer"), ("Flow rate", "filament_flow_ratio"),
        ("Max vol. speed", "filament_max_volumetric_speed"), ("Retraction", "filament_retraction_length"))
K_LINE = "  Flow Dynamics (K)  stored on the printer, not in a preset. Studio: Calibration tab > Flow Dynamics > Manage Result."
NEXT_TEMP = ("temperature. Print the builder's temperature tower ([temperature_tower] shape = \"calibration\"), then save the best "
             "temperature into a user filament preset in Studio.")
NEXT_FLOW = ("Flow Dynamics, if you have not done it (it cannot be read here): Calibration tab > Flow Dynamics > Manual. Then Flow Rate, "
             "only if top surfaces are rough: Calibration tab > Flow Rate > Manual, coarse then fine.")
NEXT_SPEED = "Max Volumetric Speed, only for fast prints or big nozzles: Calibration tab > Max Volumetric Speed."
NEXT_NONE = "nothing in this list. Retraction and VFA only for a problem you can see (Studio's Developer mode menu)."


def _slot(cfg, key, variant):
    """The value for one extruder variant; a 1-value array holds for every variant. None: the preset has no value for it."""
    v = cfg.get(key)
    if not isinstance(v, list):
        return v
    if len(v) == 1:
        return v[0]
    variants = cfg.get("filament_extruder_variant") or []
    i = variants.index(variant) if variant in variants else len(v)
    return v[i] if i < len(v) else None


def _same(a, b):
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):                      # "nil" or no value
        return a == b


def _same_all(a, b):
    """The same value in every slot; a 1-value array holds for every slot."""
    a, b = (v if isinstance(v, list) else [v] for v in (a, b))
    n = max(len(a), len(b))
    a, b = (v * n if len(v) == 1 else v for v in (a, b))
    return len(a) == len(b) and all(map(_same, a, b))


def _show(v):
    return "no value for this slot" if v is None else "nil (printer value)" if v == "nil" else str(v)


def _explain(name, text, override):
    """The error text with the user id masked; when the preset file was not found, also the closest user preset names."""
    try:
        folders = userpresets.id_folders(*userpresets.source(override))
    except (userpresets.UserPresetError, OSError):
        folders = []
    names = set()
    if "no file filament/" in text:
        for d in folders:
            try:
                names.update(f[:-5] for f in os.listdir(os.path.join(d, "filament")) if f.endswith(".json"))
            except OSError:
                pass
    for d in folders:                                    # the id as a whole path part, also outside a folder named user
        text = re.sub(r"(?<![^/\\\s'\"])%s(?![^/\\\s'\"])" % re.escape(os.path.basename(os.path.abspath(d))), "<id>", text)
    # a folder that cannot be listed: what follows user/ is the id
    text = re.sub(r"(^|[/\\\s'\"])(user[/\\]+)(?!user[/\\])[^/\\\s'\"]+", r"\1\2<id>", text)
    near = difflib.get_close_matches(name, sorted(names), n=4, cutoff=0.4)
    return text + ((". Closest user presets: " + "; ".join(near)) if near else "")


def run(name, printer=None, user_presets=None, high_flow=False):
    """Print the status. Returns the exit code."""
    variant = "Direct Drive High Flow" if high_flow else "Direct Drive Standard"
    try:
        ps = ProfileSet(versions.choose("auto", studio_detect.detect(), STUDIO_VERSIONS).version)
        if printer:
            ps.resolve("machine", printer)
        ps.enable_user_presets(user_presets)
        cfg, meta = ps.resolve("filament", name)
        if meta["instantiation"] != "true":
            raise ProfileError("%r is a base template, not a selectable preset" % name)
        user = meta.get("user")
        if meta.get("root"):                                 # Nothing to compare a from-scratch preset with
            raise ProfileError("%r is a preset made from scratch (no parent system preset); its calibration status cannot be read here" % name)
        raw = userpresets.read("filament", name, user_presets) if user else {}
        parent = ps.resolve("filament", meta["parent"])[0] if user else None
    except (ProfileError, versions.VersionError, userpresets.UserPresetError, OSError) as e:
        print("calibration status: " + _explain(name, str(e), user_presets), file=sys.stderr)
        return 1
    print('Calibration status of "%s" (%s preset)' % (name, "user" if user else "system"))
    if user:
        print("File: user/<id>/filament/%s.json" % name)
        print("Parent: %s (system)" % meta["parent"])
    print(ps.source_line())
    has = cfg.get("filament_extruder_variant") or ["Direct Drive Standard"]
    print("Slot: %s%s" % (variant, "" if variant in has else " (this preset has no such slot; it has: %s)" % ", ".join(has)))
    made_for = cfg.get("compatible_printers")
    if printer and made_for and printer not in made_for:
        print("Note: %r is not made for %r.%s" % (name, printer, ps.user_compat_note("filament", name, printer)))
    print("")
    changed = set()
    for label, key in ROWS:
        val = _slot(cfg, key, variant)
        line = "  %-18s %-33s %s" % (label, key, _show(val))
        if user:
            sys_val = _slot(parent, key, variant)
            if not _same(val, sys_val):
                changed.add(key)
            line = "%-61s parent %-6s %s" % (line, _show(sys_val), "CHANGED" if key in changed else "same as system")
        print(line)
    print(K_LINE)
    for key in ("pressure_advance", "enable_pressure_advance"):
        if key in raw:
            print("  %s: set in the preset, but Studio ignores it on Bambu printers." % key)
    table = {key for _label, key in ROWS} | {"filament_settings_id"}        # the last one is the preset's own name
    other = sorted(k for k in raw if k in cfg and k not in table and not _same_all(cfg[k], parent.get(k, ps.defaults.get(k))))
    if other:
        print("  Other changed keys: " + ", ".join(other))
    unknown = [k for k in meta["dropped"] if k not in table]
    if user and unknown:
        print("  Not filament settings of Studio %s, not compared: %s" % (ps.version, ", ".join(unknown)))
    print("")
    if not user:
        print("Next: this is a system preset; save your own in Studio first.")
    elif "nozzle_temperature" not in changed:
        print("Next: " + NEXT_TEMP)
    elif "filament_flow_ratio" not in changed:
        print("Next: " + NEXT_FLOW)
    elif "filament_max_volumetric_speed" not in changed:
        print("Next: " + NEXT_SPEED)
    else:
        print("Next: " + NEXT_NONE)
    return 0
