"""Config builder: job -> the full project_settings.config dictionary.

Layers (PresetBundle::full_fff_config): option defaults, process preset, filament presets (n), printer
preset, project options. Job overrides go on top of the resolved system presets. Every key whose final
value differs from the system preset is listed in `different_settings_to_system`, computed by diff.
"""
import json
import math

from .serialize import normalize

EXCLUDE = {
    "compatible_printers", "compatible_printers_condition", "compatible_prints", "compatible_prints_condition",
    "compatible_machine_expression_group", "compatible_process_expression_group", "inherits",
    "preset_name", "preset_names", "extruder", "filament_map_2", "filament_retract_lift_above",
    "filament_retract_lift_below", "first_layer_sequence_choice", "other_layers_sequence_choice",
    "print_host", "print_host_webui", "printhost_apikey", "printhost_cafile", "printhost_password",
    "printhost_port", "printhost_user",
}
# keys set by the builder (not copied from a preset); never listed in the diff lists
BUILDER_KEYS = {"print_settings_id", "filament_settings_id", "printer_settings_id", "inherits_group",
                "different_settings_to_system", "filament_ids", "filament_colour", "filament_multi_colour",
                "filament_self_index", "print_compatible_printers", "extruder_ams_count",
                "extruder_nozzle_stats", "extruder_nozzle_stats_new", "curr_bed_type",
                "wipe_tower_x", "wipe_tower_y", "flush_volumes_matrix", "flush_volumes_vector",
                "flush_multiplier", "flush_multiplier_fast"}
# project options that hold one entry per filament (default element repeated n times)
PER_FILAMENT_PROJECT = {"filament_colour_type", "filament_is_mixed", "filament_mixed_components",
                        "filament_mixed_sublayer_ratios", "filament_mixed_gradient", "filament_mixed_gradient_range",
                        "filament_mixed_gradient_curve", "filament_mixed_gradient_per_part", "filament_map",
                        "filament_nozzle_map", "filament_volume_map"}
# filament options that keep their own length per filament (Preset::normalize skips them; PrintConfig.cpp filament_dev_options, both tags)
FILAMENT_DEV_OPTIONS = {"filament_dev_ams_drying_ams_limitations", "filament_dev_ams_drying_temperature",
                        "filament_dev_ams_drying_time", "filament_dev_ams_drying_heat_distortion_temperature",
                        "filament_dev_chamber_drying_bed_temperature", "filament_dev_chamber_drying_time",
                        "filament_dev_drying_softening_temperature", "filament_dev_drying_cooling_temperature"}
# Project string lists Studio grows lazily: default is one "" entry, and every reader pads on demand
# (Plater.cpp "while (values.size() <= idx) push_back"). Unlike filament_is_mixed, filament_mixed_gradient,
# filament_mixed_gradient_curve and filament_mixed_gradient_per_part, PresetBundle does not resize them on load, so a
# real 2.8.2.61 save of a 2-filament project holds 1 entry. Both tags (v02.08.02.61, v02.09.01.70). Any length 1..n is valid.
LAZY_PROJECT_LISTS = {"filament_mixed_components", "filament_mixed_sublayer_ratios", "filament_mixed_gradient_range"}
AMS_NONE = "1#0|4#0"


class ConfigError(Exception):
    pass


def written_keys(options, project_options):
    keys = []
    for o in options:
        k = o["key"]
        if k in EXCLUDE or (o["preset"] == "other" and k.startswith("extruder_nozzle_")):
            continue
        if o["preset"] == "project" and k not in project_options:
            continue
        keys.append(k)
    return keys


def _listify(v):
    return list(v) if isinstance(v, list) else [v]


def nozzle_types(cfg):
    """nozzle_volume_type, one per nozzle: when the list is shorter than the nozzles (a two-nozzle printer), the printer's
    default_nozzle_volume_type, else the first entry (Fable 1.5.3 item 4: a missing default gave "None#1")."""
    nz = len(_listify(cfg.get("nozzle_diameter") or [])) or 1
    nvt = _listify(cfg.get("nozzle_volume_type") or ["Standard"])
    if len(nvt) < nz:
        d = [t for t in _listify(cfg.get("default_nozzle_volume_type") or []) if t]
        nvt = [d[e] if e < len(d) else nvt[0] for e in range(nz)]
    return nvt


def active_variants(cfg):
    """The extruder variant each nozzle prints with: extruder_type + nozzle_volume_type, e.g. "Direct Drive Standard"
    (PresetBundle update_values_to_printer_extruders, as flush.py). The builder needs nozzle 1's (every filament goes on nozzle 1);
    R7 checks the nozzle filament_map names (Fable 1.5.3-p7 a)."""
    et = _listify(cfg.get("extruder_type") or ["Direct Drive"])
    return ["%s %s" % (et[e] if e < len(et) else et[0], t) for e, t in enumerate(nozzle_types(cfg))]


# Studio's NozzleVolumeType numbers as it writes them in filament_volume_map. Only these two are read off a real
# save (Studio 02.09.02.65, H3C: "0 0 0 4" for three 1.75 mm slots and one 2.85 mm TPU slot).
VOLUME_MAP = {"Standard": "0", "TPU285": "4"}
TOOL_ONLY = ("TPU285",)          # nozzle kinds that are a tool of their own on the printer (H3C, P3C: the 2.85 mm TPU tool)


def filament_variant(cfg, i, nozzle=1):
    """The extruder variant filament i (0-based) prints with on this nozzle. A nozzle of the kind "Hybrid" holds
    tools of more than one kind, and filament_volume_map says which kind each filament takes (as Studio 02.09.02.65 saves an H3C
    project with a 2.85 mm TPU slot: nozzle_volume_type Hybrid, filament_volume_map 4 for that slot). Any other nozzle: active_variants."""
    act = active_variants(cfg)
    e = nozzle - 1 if 0 < nozzle <= len(act) else 0
    types = nozzle_types(cfg)
    if types[e] != "Hybrid":
        return act[e]
    et = _listify(cfg.get("extruder_type") or ["Direct Drive"])
    vm = _listify(cfg.get("filament_volume_map") or [])
    name = {v: k for k, v in VOLUME_MAP.items()}.get(str(vm[i]) if i < len(vm) else "0")
    return "%s %s" % (et[e] if e < len(et) else et[0], name) if name else None


def _fit(vals, n):
    """Pad (repeat the first value) or cut to n."""
    vals = list(vals)
    if not vals:
        return vals
    while len(vals) < n:
        vals.append(vals[0])
    return vals[:n]


class Result:
    pass


def build_config(job, plates=1, max_height=0.0, wipe_xy=None, flush=None):
    """Return a Result with .config (sorted dict), .diff (lists per preset) and .notes."""
    ps = job.profiles
    by = ps.options
    n = len(job.filaments)
    keys = written_keys(by.values(), ps.project_options)
    pcfg, pmeta = ps.resolve("process", job.process)
    mcfg, mmeta = ps.resolve("machine", job.printer)
    fres = [ps.resolve("filament", f["preset"]) for f in job.filaments]
    # A user preset slot is compared with its parent system preset (Studio: cfg.diff(parent->config)), a system preset with itself.
    pbase = ps.resolve("process", pmeta["parent"])[0] if pmeta.get("parent") else pcfg
    fbase = [ps.resolve("filament", m["parent"])[0] if m.get("parent") else c for c, m in fres]

    def norm(k, v, src=None):
        """The saved form of the value v of key k. src: (kind, preset name) when v comes from a preset, for the error text.
        A one-element list for a single-value option is its one value: some printer presets write a single value that way
        (enable_long_retraction_when_cut = ["2"] on the Bambu Lab X1, 2.8.2 to 2.9.2), and Studio's JSON loader joins a list
        into one text before it reads the value (1.5.2 P1c). A value that cannot be read is a JobError naming key and preset,
        never a traceback: a longer list for a single-value option, a number that cannot be read or is too large, a bool that is
        not 0, 1, true or false (PRE-1.5.2 finding 1; "nil" only for a nullable option, NOTE-P6)."""
        o = by[k]
        t = o["type"]
        bad = False
        if isinstance(v, list) and not o["vector"] and t not in ("coPoint", "coPoints", "coPointsGroups"):
            if len(v) == 1:
                v = v[0]
            else:
                bad = True
        if not bad and t in ("coBool", "coBools"):
            ok = ("0", "1", "true", "false", "nil") if o.get("nullable") else ("0", "1", "true", "false")   # NOTE-P6 item 6
            bad = any(str(x).strip().lower() not in ok for x in (v if isinstance(v, list) else [v]))
        if not bad:
            try:
                return normalize(o, v)
            except (ValueError, TypeError, AttributeError, OverflowError, KeyError, IndexError):   # NOTE-P6 item 5
                bad = True
        from .job import JobError                       # here, not at the top: job imports modules that import config
        where = "the %s preset %s" % src if src else "the option default"
        raise JobError(["%s: %s = %s cannot be read as %s. Fix or replace the preset." % (where, k, json.dumps(v), t)])

    def default(k):
        d = by[k]["default"]
        return norm(k, d) if d is not None else None

    vp = len(mcfg.get("printer_extruder_variant", [])) or 1       # printer variants (P1S: 2)
    # A filament keeps its own variants, each one the printer has (H2D 0.4: 3 of the printer's 7; 1.5.3 P1, REVIEW-P0 option b)
    pv = _listify(mcfg.get("printer_extruder_variant") or ["Direct Drive Standard"])   # the validator's default (R7)
    vf = []
    for i, (fc, _m) in enumerate(fres):
        vf.append(len(fc.get("filament_extruder_variant", [])) or vp)
        fv = _listify(fc.get("filament_extruder_variant") or [])
        # a preset can also list nozzle kinds that this printer does not have (0.8 mm nozzles): Studio looks its own up by name (PrintConfig.cpp)
        if fv != pv and sorted(fv) == sorted(pv):                # the printer's own: in its order (R7, Fable 1.5.3 item 3)
            raise ConfigError("filament %d (%s) lists the extruder variants %s; the printer lists them as %s. Pick a filament made for this printer." % (
                i + 1, job.filaments[i]["preset"], ", ".join(fv), ", ".join(pv)))

    cfg = {}
    system = {}          # key -> system (preset) value, same shape as cfg[key]
    sys_fil = [dict() for _ in range(n)]   # per filament: key -> slice
    dev_fil = [dict() for _ in range(n)]   # the same with the job's values, for FILAMENT_DEV_OPTIONS (each its own length)

    for k in keys:
        o = by[k]
        owner = o["preset"]
        if owner == "print":
            raw = pcfg.get(k)
            v = norm(k, raw, ("process", job.process)) if raw is not None else default(k)
            if v is not None and o["vector"] and o["variant"] == "print":
                v = _fit(v, vp)
            if pbase is pcfg:
                sv = v
            else:
                sraw = pbase.get(k)
                sv = norm(k, sraw, ("process", pmeta["parent"])) if sraw is not None else default(k)
                if sv is not None and o["vector"] and o["variant"] == "print":
                    sv = _fit(sv, vp)
            system[k] = sv
            if k in job.settings:
                ov = job.settings[k]
                if o["vector"]:
                    v = [ov] * vp if o["variant"] == "print" else [ov]
                else:
                    v = ov
            cfg[k] = v
        elif owner == "printer":
            raw = mcfg.get(k)
            v = norm(k, raw, ("printer", job.printer)) if raw is not None else default(k)
            system[k] = v
            cfg[k] = v
        elif owner == "filament":
            parts = []
            for i, (fc, _m) in enumerate(fres):
                raw = fc.get(k)
                fv = norm(k, raw, ("filament", job.filaments[i]["preset"])) if raw is not None else default(k)
                braw = fbase[i].get(k)
                bv = norm(k, braw, ("filament", _m.get("parent") or job.filaments[i]["preset"])) if braw is not None else default(k)
                if o["vector"]:
                    if o["variant"] == "filament":
                        slot, bslot = _fit(fv, vf[i]), _fit(bv, vf[i])
                    elif k in FILAMENT_DEV_OPTIONS:
                        slot, bslot = list(fv), list(bv)
                    else:
                        slot = [fv[0]] if fv else [""]
                        bslot = [bv[0]] if bv else [""]
                    sys_fil[i][k] = list(bslot)
                    ov = job.filaments[i]["settings"].get(k)
                    if ov is not None:
                        if isinstance(ov, list):
                            slot = list(ov)
                        else:
                            slot = [ov] * (vf[i] if o["variant"] == "filament" else max(len(slot), 1))
                    dev_fil[i][k] = slot
                    parts.extend(slot)
                else:
                    sys_fil[i][k] = bv
                    ov = job.filaments[i]["settings"].get(k)
                    parts = ov if ov is not None else (fv if i == 0 else parts)
            cfg[k] = parts
        else:
            cfg[k] = default(k)

    # ---- builder-set keys ----------------------------------------------------------------------
    cfg["print_settings_id"] = job.process
    cfg["printer_settings_id"] = job.printer
    cfg["filament_settings_id"] = [f["preset"] for f in job.filaments]
    cfg["filament_ids"] = [m["filament_id"] for _c, m in fres]
    cfg["filament_colour"] = [f["color"] for f in job.filaments]
    cfg["filament_multi_colour"] = [f["color"] for f in job.filaments]
    cfg["filament_self_index"] = [str(i + 1) for i in range(n) for _ in range(vf[i])]
    cfg["print_compatible_printers"] = norm("print_compatible_printers", pcfg.get("compatible_printers", [])) \
        if "print_compatible_printers" in by else pcfg.get("compatible_printers", [])
    cfg["extruder_ams_count"] = [AMS_NONE] * 2
    act = active_variants(cfg)
    own_tool = {}                                              # Filament index -> the tool kind it needs
    for i, (fc, _m) in enumerate(fres):
        fv = _listify(fc.get("filament_extruder_variant") or [])
        if fv and act[0] not in fv:                            # every filament goes on nozzle 1 (filament_map 1, below; Fable 1.5.3-p7 a)
            # A filament made only for a tool of its own that this printer has (the 2.85 mm TPU tool of the H3C and
            # P3C) is not refused: the project is written as Studio saves it, see below.
            et0 = act[0].rsplit(" ", 1)[0] if nozzle_types(cfg)[0] and act[0].endswith(nozzle_types(cfg)[0]) else "Direct Drive"
            kind = next((t for t in TOOL_ONLY if len(act) == 1 and "%s %s" % (et0, t) in fv and "%s %s" % (et0, t) in pv), None)
            if kind:
                own_tool[i] = kind
                continue
            raise ConfigError("filament %d (%s) has the extruder variant %s, not the one the printer prints with on nozzle 1 (%s: extruder_type "
                              "and nozzle_volume_type). Pick a filament made for this printer and nozzle." % (
                                  i + 1, job.filaments[i]["preset"], ", ".join(fv), act[0]))
    stats = ["%s#1" % t for t in nozzle_types(cfg)]          # one entry per nozzle
    if len(stats) > 1 and "nozzle_volume_type" in keys:
        # one entry per nozzle: with fewer, Studio's command line calculates the purge volumes again and drops those of the job (BambuStudio.cpp)
        cfg["nozzle_volume_type"] = nozzle_types(cfg)
    cfg["extruder_nozzle_stats"] = stats
    cfg["extruder_nozzle_stats_new"] = list(stats)
    # 2.9.1 only (real 2.9.1.70 save, 4-color fixture): nozzle diameter per filament and physical slot per extruder
    if "filament_diameter_map" in keys:
        nd = _listify(cfg.get("nozzle_diameter") or ["0.4"])
        cfg["filament_diameter_map"] = [str(nd[0])] * n
    if "extruder_nozzle_slot" in keys:
        cfg["extruder_nozzle_slot"] = ["0"] * len(stats)
    cfg["curr_bed_type"] = job.plate_type or cfg.get("curr_bed_type") or default("curr_bed_type")
    for k in PER_FILAMENT_PROJECT:
        if k in cfg and k in keys:
            d = default(k)
            cfg[k] = [d[0] if d else ""] * n
    cfg["filament_map"] = ["1"] * n
    cfg["filament_nozzle_map"] = ["0"] * n          # fresh Studio 2.8.2 save (4-color fixture): 0, not 1
    cfg["filament_colour_type"] = ["0"] * n
    cfg["filament_volume_map"] = ["0"] * n
    if own_tool:
        # As Studio 02.09.02.65 saves an H3C project with a 2.85 mm TPU slot: the nozzle is "Hybrid" (tools of more
        # than one kind) and filament_volume_map names the kind for each slot. Which rack place holds the tool is device state Studio fills in.
        # The rack names the tool kinds (Studio's save: "Standard#7|TPU285#1"). With the kind named, Studio's command line also takes that
        # tool's process values (default_acceleration 20000,5000); without it, it slices everything as the standard tool.
        cfg["extruder_nozzle_stats_new"] = ["|".join("%s#1" % t for t in [nozzle_types(cfg)[0]] + sorted(set(own_tool.values())))]
        cfg["nozzle_volume_type"] = ["Hybrid"]
        for i, kind in own_tool.items():
            cfg["filament_volume_map"][i] = VOLUME_MAP[kind]
    # purge volumes: one matrix and one multiplier per nozzle
    if flush is None:
        flush = _flush(job, cfg, by, fres)
    for k in ("flush_multiplier", "flush_multiplier_fast"):
        if cfg.get(k):
            cfg[k] = _fit(cfg[k], len(stats))
    cfg["flush_volumes_matrix"] = flush["matrix"]
    cfg["flush_volumes_vector"] = flush["vector"]
    # wipe tower position
    if wipe_xy is None:
        from . import wipetower
        xs = [float(p.split("x")[0]) for p in cfg["printable_area"]]
        ys = [float(p.split("x")[1]) for p in cfg["printable_area"]]
        tall = max_height if isinstance(max_height, list) else [max_height] * plates      # a list: one height per plate
        at = [wipetower.position(cfg, n, h, (min(xs), min(ys), max(xs), max(ys))) for h in tall]
    else:
        at = [wipe_xy] * plates
    cfg["wipe_tower_x"] = ["%g" % x for x, _y in at]
    cfg["wipe_tower_y"] = ["%g" % y for _x, y in at]

    # ---- checks that need n ------------------------------------------------------------------------
    for k in ("support_filament", "support_interface_filament"):
        if k in job.settings and not 0 <= int(job.settings[k]) <= n:
            raise ConfigError("%s = %s: filament slots are 0 (auto) to %d" % (k, job.settings[k], n))

    # ---- diff lists ------------------------------------------------------------------------------
    diff_print = sorted(k for k in keys if by[k]["preset"] == "print" and k not in BUILDER_KEYS
                        and cfg[k] != system[k])
    diff_fil = []
    for i in range(n):
        lst = []
        for k, slot in sys_fil[i].items():
            if k in BUILDER_KEYS:
                continue
            o = by[k]
            if o["vector"]:
                if k in FILAMENT_DEV_OPTIONS:
                    cur = dev_fil[i][k]
                else:
                    start = sum(vf[:i]) if o["variant"] == "filament" else i
                    width = vf[i] if o["variant"] == "filament" else 1
                    cur = cfg[k][start:start + width]
            else:
                cur = cfg[k]
            if cur != slot:
                lst.append(k)
        diff_fil.append(sorted(lst))
    diff_printer = sorted(k for k in keys if by[k]["preset"] == "printer" and k not in BUILDER_KEYS
                          and cfg[k] != system[k])
    diffs = [";".join(diff_print)] + [";".join(d) for d in diff_fil] + [";".join(diff_printer)]
    cfg["different_settings_to_system"] = diffs
    # Studio writes Preset::inherits() of each edited preset (PresetBundle.cpp 2.8.2 :3531-3545, 2.9.1 :5043-5057): a user preset names its
    # parent system preset; a system preset has no "inherits" once loaded, so its entry is empty even when something differs (real saves with
    # a diff list and no inherits_group; patch mode writes it the same way).
    cfg["inherits_group"] = [pmeta["parent"] if pmeta.get("parent") else ""] + \
                            [fres[i][1]["parent"] if fres[i][1].get("parent") else "" for i in range(n)] + [""]

    # Studio writes each list only if one entry is not empty; a real save with unmodified presets omits both (4-color fixture)
    if not any(diffs):
        del cfg["different_settings_to_system"]
    if not any(cfg["inherits_group"]):
        del cfg["inherits_group"]
    cfg["version"] = job.profiles.tag_version
    cfg["name"] = "project_settings"
    cfg["from"] = "project"
    res = Result()
    res.config = {k: cfg[k] for k in sorted(cfg)}
    res.diffs = diffs
    res.n = n
    res.vp = vp
    res.vf = vf
    res.own_tool = own_tool
    return res


def _flush(job, cfg, by, fres):
    import os
    from . import flush as fl
    from .profiles import studio_root
    n = len(job.filaments)
    mode = getattr(job, "purge", "auto")
    act = active_variants(cfg)
    if n == 1:
        return {"matrix": ["0"] * len(act), "vector": ["140", "140"]}
    tables = fl.Tables(os.path.join(studio_root(), job.studio, "flush"))
    # Studio 2.9.2, BambuStudio.cpp: a block of n x n per nozzle, nozzle 1 first, each with the data set of that nozzle's own variant
    slots = list(zip(_listify(cfg.get("printer_extruder_id") or []), _listify(cfg.get("printer_extruder_variant") or [])))
    sets = _listify(cfg.get("nozzle_flush_dataset") or ["0"])
    res = {"matrix": []}
    for e, variant in enumerate(act):
        at = slots.index((str(e + 1), variant)) if (str(e + 1), variant) in slots else 0
        one = fl.build_matrix(cfg, tables, mode="auto" if mode == "manual" else mode, nozzle_flush_dataset=int(sets[at if at < len(sets) else 0]))
        res["matrix"] += one["matrix"]
        res["vector"] = one["vector"]
    if mode == "manual":
        fl.apply_manual(res, getattr(job, "purge_manual", None) or {}, n)
    return res


def dumps(config):
    return json.dumps(config, indent=4, ensure_ascii=False) + "\n"
