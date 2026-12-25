"""Settings lint: warnings only, never blocks a build.

Every rule uses a preset or option field that exists in the Studio source (v02.08.02.61 and v02.09.01.70). The comment on a rule names the
field and where Studio uses it. No field, no rule. Rules that were considered and dropped:
  - bed temperature outside a range: no filament preset field gives a bed range (only the per-plate temperatures themselves). A bed
    temperature of 0 on the selected plate is not a lint: Studio refuses to slice ("Plate %d: %s does not support filament %s",
    Print.cpp Print::validate). The builder stops on it (job.py) and the validator reports it as an error (R39).
  - enclosure needed on an open printer: Studio's own warning (SelectMachine.cpp, "high temperature slicing") reads the connected printer's
    chamber and door, not a preset. The preset-side form is rule 4 below.
Abrasive filament (rule 8, 2.0.0-alpha.2): no printer preset holds the nozzle (Studio takes it from the connected printer,
SelectMachine.cpp is_nozzle_hrc_matched; "nozzle_type" and "nozzle_hrc" are in the ignore list of PrintConfig.cpp), so the job states it
with the key nozzle_material, and the rule compares required_nozzle_HRC against that (DECISIONS 121).
"""


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _slot(cfg, key, i, n, vf):
    """The value of a per-filament list for slot i (0-based). Lists have one entry per slot or one per slot and nozzle variant."""
    lst = cfg.get(key)
    if not isinstance(lst, list) or not lst:
        return None
    if len(lst) == sum(vf):
        return lst[sum(vf[:i])]
    if len(lst) == n:
        return lst[i]
    return lst[0]


def _sloped_top(mesh, least=50.0):
    """More than `least` mm2 of upward faces between flat and 60 degrees from flat."""
    v, t, total = mesh.v, mesh.t, 0.0
    for i in range(0, len(t), 3):
        a, b, c = (v[3 * t[i + k]:3 * t[i + k] + 3] for k in range(3))
        u, w = [b[j] - a[j] for j in range(3)], [c[j] - a[j] for j in range(3)]
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        size = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) ** 0.5
        if size and 0.5 < n[2] / size < 0.999:
            total += size / 2.0
            if total > least:
                return True
    return False


def _flat_tops(mesh, step=0.01):
    """{height: mm2} of the faces that look straight up."""
    v, t, out = mesh.v, mesh.t, {}
    for i in range(0, len(t), 3):
        a, b, c = (v[3 * t[i + k]:3 * t[i + k] + 3] for k in range(3))
        if abs(a[2] - b[2]) < step and abs(a[2] - c[2]) < step:
            up = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if up > 0:
                z = round(a[2], 1)
                out[z] = out.get(z, 0.0) + up / 2.0
    return out


def top_hint(job, cfg, objs, least=400.0):
    """One top: line about the largest flat top, or None: the reader decides whether people will see it and asks the user about the look. Not when the job
    names a top pattern or ironing itself, and not on a test plate or tower.
    shortcut: with more than one part in an object only the top of the object counts (a color part can cover another one)."""
    if getattr(job, "test_lines", None) or getattr(job, "calibration", None) or any(g.get("tower") for g in job.layer_gcode):
        return None
    if any(k in d for k in ("top_surface_pattern", "ironing_type") for d in [job.settings] + [ob.src["settings"] for ob in objs]):
        return None
    best = (0.0, None)
    for ob in objs:
        bodies = [p for p in ob.parts if p.subtype == "normal_part"]
        area = 0.0
        for p in bodies:
            lo, hi = p.mesh.bbox()
            flat = _flat_tops(p.mesh) if len(p.mesh.t) <= 3000000 else {}          # a million triangles: about a second
            if len(bodies) == 1:
                area = max(flat.values(), default=0.0)
            elif ob.h / 2.0 + p.cobj[2] + (hi[2] - lo[2]) / 2.0 > ob.h - 0.05:
                area += sum(a for z, a in flat.items() if abs(z - hi[2]) < 0.11)
        if area > best[0] + 1e-6:
            best = (area, ob)
    area, ob = best
    if area < least:
        return None
    return ("top: [[object]] #%d (%s) has a flat top of about %d cm2. If people will see it, ask how the top must look: recipe = \"smooth-top\" (no extra time to speak of) "
            "or \"ironed-top\" (smoother, takes longer) - references/top-surfaces.md" % (ob.index, ob.name, round(area / 100.0)))


def lint(job, cfg, objs, res):
    """Returns a list of warning texts. job: loaded job; cfg: built project config; objs: objects with parts and meshes; res: build_config result."""
    out = []
    n, vf = res.n, res.vf

    # Rule 1. Nozzle temperature outside the filament's recommended range.
    # Fields: nozzle_temperature, nozzle_temperature_initial_layer against nozzle_temperature_range_low / _high. Studio shows the same
    # warning ("Nozzle may be blocked when the temperature is out of recommended range", ConfigManipulation.cpp
    # check_nozzle_temperature_range and check_nozzle_temperature_initial_layer_range).
    for i in range(n):
        lo = _num(_slot(cfg, "nozzle_temperature_range_low", i, n, vf))
        hi = _num(_slot(cfg, "nozzle_temperature_range_high", i, n, vf))
        if lo is None or hi is None:
            continue
        for key, label in (("nozzle_temperature", "nozzle temperature"), ("nozzle_temperature_initial_layer", "first layer nozzle temperature")):
            t = _num(_slot(cfg, key, i, n, vf))
            if t is not None and (t < lo or t > hi):
                out.append("lint: filament %d (%s): %s %g C is outside the recommended range %g to %g C of this filament "
                           "(nozzle_temperature_range_low / _high). Studio warns that the nozzle may block." % (
                               i + 1, job.filaments[i]["preset"], label, t, lo, hi))

    # ironing_type "top" irons every top, so each step of a slope or a curve gets lines. Geometry: upward faces neither flat nor steep.
    for ob in objs:
        for p in ob.parts:
            mode = p.src["settings"].get("ironing_type", ob.src["settings"].get("ironing_type", cfg.get("ironing_type")))
            if p.subtype == "normal_part" and mode == "top" and _sloped_top(p.mesh):
                out.append("lint: [[object]] #%d (%s): ironing_type = \"top\" irons every step of its sloped or curved top, and each step shows lines. "
                           "Use ironing_type = \"topmost\" (only the last layer of the object)." % (ob.index, ob.name))
                break

    # Rule 4. Chamber temperature asked of a printer that cannot control the chamber.
    # Fields: filament chamber_temperatures (Studio treats 40 C and above as "high temperature slicing", SelectMachine.cpp) and printer
    # support_chamber_temp_control (PrintConfig.cpp; Tab.cpp shows chamber_temperatures only when it is 1).
    if str(cfg.get("support_chamber_temp_control", "0")) in ("0", "false"):
        for i in range(n):
            c = _num(_slot(cfg, "chamber_temperatures", i, n, vf))
            if c is not None and c >= 40:
                out.append("lint: filament %d (%s): chamber temperature %g C is asked, but the printer preset has no chamber temperature control "
                           "(support_chamber_temp_control = 0). The material needs a warm enclosed chamber; the printer will not heat it." % (
                               i + 1, job.filaments[i]["preset"], c))

    # Rule 5. Inlay thinner than one layer. Geometry and layer_height only (no preset field needed).
    # A normal part of another filament than the tallest normal part of its object, lower than layer_height (object or part override,
    # else the process value), cannot be printed as its own layer. (Two layer G-code steps closer than one layer cannot occur: the
    # builder refuses a z that is not a layer top.)
    base_lh = _num(cfg.get("layer_height"))
    for ob in objs:
        lh = _num(ob.src["settings"].get("layer_height")) or base_lh
        normal = []
        for p in ob.parts:
            if p.subtype == "normal_part":
                lo, hi = p.mesh.bbox()
                normal.append((hi[2] - lo[2], p))
        if len(normal) < 2:
            continue
        base = max(normal, key=lambda t: t[0])[1]
        for h, p in normal:
            plh = _num(p.src["settings"].get("layer_height")) or lh
            if p.filament != base.filament and plh and h < plh - 1e-9:
                out.append("lint: object %s, part %s (filament %d) is %.3g mm high, less than one layer (%g mm). It will not print as its own "
                           "colour. Make it at least one layer high." % (ob.name, p.name, p.filament, h, plh))

    # Rule 6. PETG fuses to a tight brim.
    # Fields: filament_type ("PETG" and "PETG-CF" in the Bambu PETG presets; fdm_filament_pet.json and "Bambu PETG-CF @base.json"),
    # brim_type (options.json enum: auto_brim, brim_ears, outer_only, inner_only, outer_and_inner, no_brim),
    # brim_width and brim_object_gap (process presets: 5 mm and 0.1 mm, fdm_process_common.json). The brim keys are object settings too, so an
    # object override wins over the process value. Which brim counts:
    #   - outer_only, inner_only, outer_and_inner with brim_width above 0: a brim is printed. Warn.
    #   - auto_brim (the Studio default; no process preset sets brim_type): Studio computes a width per object from its height, area
    #     and adhesion, and uses 0 (no brim) when the result is under 5 mm (Brim.cpp configBrimWidthByVolumes, 2.9.2 :731-766), so many
    #     objects get no brim. Warn only when the job itself sets brim_object_gap for it (a value the user chose and can fix), with
    #     "if Studio adds a brim". A job that leaves the 0.1 mm preset gap alone gets no warning, or every PETG job would carry one.
    #   - brim_ears: not covered (the ears are discs, and the preset data does not say the gap acts on them). no_brim: none.
    # Which filament: the filament of each normal part that touches the bottom of the object (the first layer; a brim only touches that).
    for ob in objs:
        so = ob.src["settings"]
        btype = so.get("brim_type", cfg.get("brim_type"))
        width = _num(so.get("brim_width", cfg.get("brim_width")))
        gap = _num(so.get("brim_object_gap", cfg.get("brim_object_gap")))
        if gap is None or gap >= 0.2 - 1e-9:
            continue
        auto = btype == "auto_brim"
        if auto:
            if "brim_object_gap" not in so and "brim_object_gap" not in job.settings:
                continue
        elif btype not in ("outer_only", "inner_only", "outer_and_inner") or not width or width <= 0:
            continue
        normal = [(p.mesh.bbox()[0][2], p) for p in ob.parts if p.subtype == "normal_part"]
        if not normal:
            continue
        low = min(z for z, _p in normal)
        for slot in sorted({p.filament for z, p in normal if z <= low + 1e-6}):
            ftype = str(_slot(cfg, "filament_type", slot - 1, n, vf) or "")
            if not ftype.upper().startswith("PETG"):
                continue
            out.append("lint: object %s, filament %d (%s, %s): PETG fuses to a tight brim; set brim_object_gap = 0.25. The gap is %g mm "
                       "(brim_object_gap) with brim_type = %s%s." % (
                           ob.name, slot, job.filaments[slot - 1]["preset"], ftype, gap, btype,
                           ", so this applies if Studio adds a brim" if auto else ""))

    # Rule 7. Support gaps that Studio prints in another way than the setting reads (design 3.2, 3.3).
    # Bottom gap 0 with a top gap above 0 prints as the top gap on every Studio 2.8.2 to 2.9.2.65 (DECISIONS 155: the real G-code of
    # all four versions, 2.9.2.65 too, beats the Slicing.cpp [S10] reading), so the line does not depend on the installed Studio. A negative
    # bottom gap gets no line. Versions are written "2.9.2 build 65": four numbers in a row read as an IP address to the privacy scan
    # (summary._studio_text).
    # Top gap 0 with a tree type and style default: Studio prints tree hybrid (SupportParameters.hpp [S12]).
    from .recipes import SUPPORT, _one, _on
    if _on(cfg.get("enable_support")):
        top = _num(_one(cfg.get("support_top_z_distance")))
        bottom = _num(_one(cfg.get("support_bottom_z_distance")))
        if bottom == 0 and top and top > 0:
            out.append('lint: support_bottom_z_distance = 0 prints as the top gap (%.2f mm)' % top
                       + ' in every Studio from 2.8.2 to 2.9.2 build 65, not as "no gap".')
        if (top == 0 and str(_one(cfg.get("support_type"))).startswith("tree") and _one(cfg.get("support_style")) == "default"
                and not any(r in SUPPORT["recipes"] for r in getattr(job, "recipes", []))):
            out.append("lint: top support gap 0 with tree support: Studio prints tree hybrid, not organic.")

    # Rule 9. A layer height of the job outside what the printer preset gives for the nozzle (min_layer_height, max_layer_height; Slicing.cpp
    # min/max_layer_height_from_nozzle, as for height ranges), and a first layer higher than the nozzle is wide. A preset's own value is not judged.
    from .ranges import layer_limits
    lo, hi = layer_limits(cfg)
    nozzle = _num(_one(cfg.get("nozzle_diameter")))
    for where, st in [("", job.settings)] + [("object %s: " % o["name"], o["settings"]) for o in job.objects]:
        lh, first = _num(st.get("layer_height")), _num(st.get("initial_layer_print_height"))
        if lh is not None and not lo - 1e-9 <= lh <= hi + 1e-9:
            out.append("lint: %slayer_height = %g mm is outside %g to %g mm, the limits of this printer and nozzle. It can print badly or not at all." % (where, lh, lo, hi))
        if first is not None and nozzle and first > nozzle + 1e-9:
            out.append("lint: %sinitial_layer_print_height = %g mm is more than the nozzle diameter (%g mm). It can print badly or not at all." % (where, first, nozzle))

    # Rule 8. Abrasive filament without a stated hardened nozzle (DECISIONS 121: a warning in every job, never a stop).
    # Fields: required_nozzle_HRC (PrintConfig.cpp), or a filament_type ending in -CF / -GF (ABS-GF and ASA-CF have HRC 3 in the presets).
    # No preset holds the nozzle, so the job key nozzle_material states it (support_recipes.json "abrasive").
    # shortcut: every filament slot counts, used or not (an unused CF slot triggers it); upgrade when lint gets the used set
    # shortcut: no check of nozzle size against nozzle material (a 0.2 nozzle job with hardened_steel builds); upgrade when a printer
    #   preset or the job says which hardened nozzles exist
    ab = SUPPORT["abrasive"]
    nm = getattr(job, "nozzle_material", None)
    if nm != "hardened_steel":
        for i in range(n):
            ftype = str(_slot(cfg, "filament_type", i, n, vf) or "")
            hrc = _num(_slot(cfg, "required_nozzle_HRC", i, n, vf))
            if (hrc is not None and hrc >= ab["min_hrc"]) or ftype.upper().endswith(tuple(ab["type_suffixes"])):
                out.append(("lint: filament %d (%s) needs a hardened nozzle; the job says stainless_steel. The nozzle will wear." if nm else
                            "lint: filament %d (%s) needs a hardened nozzle. Set nozzle_material = \"hardened_steel\" if your nozzle is hardened.")
                           % (i + 1, ftype))
    return out
