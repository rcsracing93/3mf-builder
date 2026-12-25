"""Setting recipes: a named group of real Studio process settings, chosen with `recipe = "name"` in a job.

A recipe only fills keys. The job's own [settings] always win. Every recipe key goes through the same checks as a user setting
(job._settings_table). A recipe is refused when Studio (the job's version) lacks a key, or does not accept a value.
The keys and values are listed in references/job-format.md ("Recipes"); tests/test_recipes.py checks that the two agree.
"""
import json
import math
import os
from . import ranges

RECIPES = {
    "visible-face": {
        "purpose": "The best look on visible faces: hidden seam, smooth top surfaces.",
        "settings": {
            "wall_generator": "arachne",                         # variable-width walls, no gaps in thin features
            "wall_loops": 3,                                     # PerimeterGenerator.cpp: inner-outer-inner needs 3 walls or more
            "wall_sequence": "inner-outer-inner wall",           # the outer wall is pressed against a printed inner wall on both sides
            "override_filament_scarf_seam_setting": True,        # GCode.cpp reads seam_slope_type only when this is on
            "seam_slope_type": "external",                       # scarf seam on the outer contour ("Contour" in Studio)
            "top_surface_pattern": "globalmonotonicline",        # one sweep over the whole top
            "sub_top_surface_pattern": "monotonic",              # the layer under a top surface does not print through
        },
    },
    "smooth-top": {
        "purpose": "A smooth top without ironing: one sweep over the whole top.",
        "settings": {
            "top_surface_pattern": "globalmonotonicline",
            "sub_top_surface_pattern": "monotonic",
            "ironing_type": "no ironing",
        },
    },
    "ironed-top": {
        "purpose": "smooth-top with ironing of the last layer. Flow, speed and spacing stay the preset's or yours.",
        "settings": {
            "top_surface_pattern": "globalmonotonicline",
            "sub_top_surface_pattern": "monotonic",
            "ironing_type": "topmost",
        },
    },
    "strong": {
        "purpose": "Stronger parts: more walls, denser gyroid infill, thicker bottom.",
        "settings": {
            "wall_loops": 4,
            "sparse_infill_pattern": "gyroid",
            "sparse_infill_density": "30%",
            "bottom_shell_layers": 5,
        },
    },
    "fast-draft": {
        "purpose": "A quick draft: thick layers, little infill, few shell layers.",
        "settings": {
            "layer_height": 0.28,
            "sparse_infill_density": "8%",
            "top_shell_layers": 4,
            "bottom_shell_layers": 2,
        },
    },
}


SUPPORT_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "support_recipes.json")


def load_support(path=SUPPORT_DATA):
    """The support recipe data (schema 1). A recipe with by_layer_height rows is refused."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for name, r in data["recipes"].items():
        if r.get("by_layer_height"):
            # shortcut: no per-layer lookup in alpha.2, so no recipe may change a per-layer value; add the lookup with RC2 or RC11
            raise ValueError("%s: recipe %s has by_layer_height rows; this builder has no per-layer lookup" % (path, name))
    return data


SUPPORT = load_support()
RECIPES.update(SUPPORT["recipes"])           # the support recipes go through apply() like the others
# shortcut: no plugin or registry: the four recipes ship in this one data file, no user recipe files; upgrade when users ask for their own
# shortcut: RC4, RC5, RC6a and RC6b are one recipe (support-interface); the pair table row carries the per-pair note, so a pair cannot get
#   its own key values; upgrade with a new recipe when a pair needs other values


def material(filament_id, filament_type, is_support):
    """Material name of a filament for the support pair table: the id table, then PVA, then any support filament, then the type."""
    if filament_id in SUPPORT["ids"]:
        return SUPPORT["ids"][filament_id]
    if filament_type == "PVA":
        return "PVA"
    if is_support:
        return "other support filament"
    return filament_type


def same_material(a, b):
    """Same material for the support checks: a -CF or -GF type counts as its base (PLA-CF and PLA, PETG-CF and PETG; DECISIONS 140).
    Every CF and GF filament_type in the vendored presets is written <base>-CF or <base>-GF."""
    # shortcut: only the -CF and -GF suffixes are stripped (PLA-AERO, PA6-CF -> PA6, not PA); upgrade when a preset writes another form
    base = lambda m: m[:-3] if isinstance(m, str) and m.endswith(("-CF", "-GF")) else m  # noqa: E731
    return base(a) == base(b)


def effective_gap(gap, layer, rounds):
    """The support gap Studio prints. rounds = prime tower on or independent_support_layer_height off: Slicing.cpp then rounds the gap to
    whole layers with std::round(gap / layer + 0.0001), and a gap above 0 never prints below one layer (DECISIONS 137, measured T6).
    math.floor(x + 0.5) is std::round for these positive values; Python's round() rounds ties to even."""
    if not rounds:
        return gap
    v = math.floor(gap / layer + 0.0001 + 0.5) * layer
    return round(max(v, layer) if gap > 0 else v, 6)


def _one(v):
    return v[0] if isinstance(v, list) else v


def _on(v):
    return str(_one(v)).strip().lower() in ("1", "true")


def _slot_material(job, slot):
    """(material name, filament_type) of a job slot (1-based), with the slot's own filament_type override."""
    f = job.filaments[slot - 1]
    cfg, meta = job.profiles.resolve("filament", f["preset"])
    t = _one(f["settings"].get("filament_type", cfg.get("filament_type")))
    return material(meta.get("filament_id"), t, _on(cfg.get("filament_is_support"))), t


def _allowed_with(body, interface):
    return any(body in r["body"] and r["with"] == interface and r["recipe"] == "support-interface" for r in SUPPORT["pairs"]["allowed"])


def check_support(job, raw, chk):
    """Load-time support cases: E2 (two support recipes), E3 (no interface slot), E11 (nozzle_material), E13 (support-tpu on a non-TPU
    filament). Sets job.nozzle_material and job.support_lines (recipe notes, the not-print-tested line, or one hint line)."""
    job.support_lines = []
    job.nozzle_material = None
    nm = raw.get("nozzle_material")
    if nm in ("stainless_steel", "hardened_steel"):
        job.nozzle_material = nm
        job.support_lines.append("Nozzle material: %s (from the job; not written to the 3MF)" % nm)
    elif nm is not None:
        chk.err("nozzle_material", "%r is not a nozzle material. Use \"hardened_steel\" or \"stainless_steel\"." % (nm,))
    sup = [r for r in job.recipes if r in SUPPORT["recipes"]]
    # shortcut: one support recipe per job, applied to the whole job: no per-object recipe and no mixing across objects; objects that
    #   need other support settings get them by hand in [object.settings]; upgrade with a per-object recipe key
    if len(sup) > 1:
        chk.err("recipe", "one support recipe per job; this job names %s. Keep one." % " and ".join(sup))
    parts = sorted({p["filament"] for ob in job.objects for p in ob["parts"]} |
                   {s for ob in job.objects for s in ranges.job_filaments(ob.get("height_ranges"))})
    mats = {s: _slot_material(job, s) for s in range(1, len(job.filaments) + 1) if "meta" in job.filaments[s - 1]}
    sif = job.settings.get("support_interface_filament")
    sif = int(float(str(_one(sif)))) if sif not in (None, "") else 0
    if "support-interface" in sup and not sif:
        chk.err("[settings].support_interface_filament", "recipe support-interface needs the interface slot. Set support_interface_filament = <slot> "
                "in [settings], for example 2 for the second [[filament]].")
    if "support-tpu" in sup:
        bad = ["slot %d is %s" % (s, mats[s][1]) for s in parts if s in mats and mats[s][1] != "TPU"]
        if bad:
            chk.err("recipe", "support-tpu is for soft TPU (filament_type TPU) only, and %s. Use support-tree for other materials." % ", ".join(bad))
    if sup:
        name = sup[0]
        # notes are keyed "<body><<interface>" (a PETG body on a PLA interface sticks less on large flat areas [W6])
        # shortcut: RC5's large flat interface area warning is a fixed note line, not a geometry check: it shows on every PETG body with
        #   a PLA interface; upgrade when the builder measures flat interface areas
        keys = {"always"} | {"%s<%s" % (mats[b][0], mats[sif][0]) for b in parts if b in mats and sif in mats and b != sif}
        job.support_lines += ["recipe %s: %s" % (name, t) for k, t in sorted(RECIPES[name]["notes"].items()) if k in keys]
        if name == "support-interface":
            said = {}                                       # {text: names of the objects it is true for}
            for ob in job.objects:
                st = {**job.settings, **(ob.get("settings") or {})}
                own, base = (int(float(str(_one(st.get(k)) or 0))) for k in ("support_interface_filament", "support_filament"))
                if not _on(st.get("enable_support")) or own not in mats:
                    continue
                body = {p["filament"] for p in ob["parts"]} | set(ranges.job_filaments(ob.get("height_ranges")))
                apart = float(str(_one(st.get("support_top_z_distance", 0)))) == 0 and all(b in mats and _allowed_with(mats[b][0], mats[own][0]) for b in body)
                said.setdefault("The layers that touch the part: slot %d (%s). The rest: %s.%s" % (
                    own, mats[own][0], "slot %d" % base if base else "the filament that is loaded at that moment (support_filament = 0)" if len(parts) > 1 else "the part's filament", " The gap of 0 mm is meant: the two materials do not bond." if apart else ""), []).append(ob["name"])
            job.support_lines += ["Support is on%s. %s" % (" for " + ", ".join(names) if len(said) > 1 or len(names) < len(job.objects) else "", t) for t, names in said.items()]
        job.support_lines.append("recipe %s: not print-tested. A small test print is offered, never required." % name)
        return
    if not _on(job.settings.get("enable_support")):
        return
    # shortcut: the hint reads the job's part filaments, not the geometry or the finished file (it cannot see an overhang); upgrade when the builder reads overhangs from the meshes
    for s in [s for s in ([sif] if sif else mats) if s in mats]:
        if not parts or not all(b in mats and _allowed_with(mats[b][0], mats[s][0]) for b in parts):
            continue                                        # the recipe is for the whole job
        b = parts[0]
        recipe = "[%s]" % ", ".join('"%s"' % r for r in job.recipes + ["support-interface"]) if job.recipes else '"support-interface"'
        off = any(not _on(t.get("support_interface_not_for_body", "1")) for t in [job.settings] + [ob.get("settings") or {} for ob in job.objects])
        job.support_lines.append('hint: recipe "support-interface" fits %s (slot %d) with %s (slot %d): Bambu\'s zero-gap interface. '
                                 'To use it, %s recipe = %s at the top of the job%s%s%s.' % (
                                     mats[b][0], b, mats[s][0], s, "write" if job.recipes else "add", recipe, "" if sif else ", and support_interface_filament = %d under [settings]" % s,
                                     ", and remove support_filament" if any(str(_one(t.get("support_filament", "0"))) not in ("", "0") for t in [job.settings] + [ob.get("settings") or {} for ob in job.objects]) else "",
                                     ", and remove support_interface_not_for_body" if off else ""))
        return


def names():
    return sorted(RECIPES)


def _allowed(opt):
    return list(opt.get("enum_values") or opt.get("enum_keys") or [])


def apply(raw_value, user_settings, by, ver, chk, settings_table, table=None):
    """Check `recipe = ...` and return (names, {key: value}) of the keys to add: recipe keys the job's [settings] did not set.
    `settings_table` is job._settings_table (passed in, so this module does not import job). `table` replaces RECIPES in tests."""
    table = RECIPES if table is None else table
    if raw_value is None:
        return [], {}
    given = [raw_value] if isinstance(raw_value, str) else raw_value
    if not isinstance(given, list) or not given or not all(isinstance(x, str) for x in given):
        chk.err("recipe", "must be a recipe name or a list of names. Recipes: %s" % ", ".join(sorted(table)))
        return [], {}
    wanted, merged, owner = [], {}, {}
    for name in given:
        if name not in table:
            chk.err("recipe", "unknown recipe %r. Recipes: %s" % (name, ", ".join(sorted(table))))
            continue
        if name in wanted:
            continue
        wanted.append(name)
        for key, val in table[name]["settings"].items():
            if key in merged and str(merged[key]) != str(val) and key not in user_settings:   # the job's own value settles a clash
                chk.err("recipe", "recipes %s and %s set %s to different values (%r and %r). Use one of them, or set %s in [settings]." % (
                    owner[key], name, key, merged[key], val, key))
                continue
            merged.setdefault(key, val)
            owner.setdefault(key, name)
    out = {}
    for key, val in merged.items():
        if key in user_settings:
            continue                                  # the job wins
        opt = by.get(key)
        if opt is None:
            chk.err("recipe", "recipe %s sets %s, which Studio %s does not have. The recipe cannot be used." % (owner[key], key, ver))
            continue
        if opt.get("type") in ("coEnum", "coEnums") and _allowed(opt) and str(val) not in _allowed(opt):
            chk.err("recipe", "recipe %s sets %s = %r, which Studio %s does not accept." % (owner[key], key, val, ver))
            continue
        out[key] = val
    checked = settings_table(out, ("print",), by, ver, "recipe", chk, "a recipe (process settings only)") if out else {}
    return wanted, checked
