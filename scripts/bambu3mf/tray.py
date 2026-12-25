"""same_tray_as: two filament slots that use one AMS tray, with the spool swapped at a pause.

Nothing here changes the 3MF (a 3MF does not say which tray a slot uses). This module checks the job, writes the swap plan, and reads
the G-code of a slice check. A pause at z runs before the layer whose top is z: the old color prints in layers with a top below z, the
new one in layers with a top at z or above.
"""
import math
import re

from . import ranges, wipetower

EPS = 1e-4
NOT_CHECKED = "Not checked in a sliced file (--slice-check does that, with Bambu Studio installed): the color changes at the pauses."
FEATURE_KEYS = ("wall_filament", "sparse_infill_filament", "solid_infill_filament")
SUPPORT_KEYS = ("support_filament", "support_interface_filament")
CHANGE_WORDS = re.compile(r"swap|change|replace|spool|filament", re.I)


def load_check(job, fil_tables, chk):
    """same_tray_as of each [[filament]] -> job.same_tray {slot: the slot whose tray it uses}."""
    n = len(fil_tables)
    refs = {}
    for i, f in enumerate(fil_tables, 1):
        if not isinstance(f, dict) or "same_tray_as" not in f:
            continue
        w, v = "[[filament]] #%d.same_tray_as" % i, f["same_tray_as"]
        if isinstance(v, bool) or not isinstance(v, int):
            chk.err(w, "%r is not a slot number. Write the number of the [[filament]] whose tray this one uses, for example same_tray_as = 1" % (v,))
        elif not 1 <= v <= n:
            chk.err(w, "slot %d does not exist; the job has %d [[filament]] tables" % (v, n))
        elif v == i:
            chk.err(w, "slot %d names itself. Name the slot that prints first from the same tray, or remove the line" % i)
        else:
            refs[i] = v
    loop = set()
    for i in refs:
        seen, at = [], i
        while at in refs and at not in seen:
            seen.append(at)
            at = refs[at]
        if at in seen:
            loop.update(seen[seen.index(at):])
    if loop:
        chk.err("same_tray_as", "slots %s name each other in a loop. The slot that prints first has no same_tray_as" % ", ".join(map(str, sorted(loop))))
    named = {}
    for i, v in sorted(refs.items()):
        if i in loop:
            continue
        w = "[[filament]] #%d.same_tray_as" % i
        if v > i:
            chk.err(w, "%d is a later slot. Name a lower slot number: the color that prints first comes first in the job" % v)
        elif v in named:
            chk.err(w, "slot %d names slot %d already. For a third color in this tray, name the second: same_tray_as = %d" % (named[v], v, named[v]))
        else:
            named[v] = i
    job.same_tray = refs


def type_warnings(job, slot_type, chk):
    for i, v in sorted(job.same_tray.items()):
        a, b = slot_type(v), slot_type(i)
        if a and b and a != b:
            chk.warn("[[filament]] #%d.same_tray_as" % i, "slot %d is %s and slot %d is %s, and they share one tray. Check that the new one can print on the old "
                     "one, and set the nozzle and bed temperature for both; flush the nozzle well after the swap" % (v, a, i, b))


def chain(same, slot):
    """The slots of slot's tray, first color first."""
    while slot in same:
        slot = same[slot]
    out, after = [slot], {v: k for k, v in same.items()}
    while out[-1] in after:
        out.append(after[out[-1]])
    return out


def _int(v):
    try:
        return int(float(v[0] if isinstance(v, list) else v))
    except (TypeError, ValueError, IndexError):
        return 0


def _float(v):
    return float(v[0] if isinstance(v, list) else v)


def _spans(objs, cfg):
    """[(slot, bottom, top, name, layer height of the object, the object's settings)] of what the parts print, z from the bed without a raft. A height range with its own filament or
    wall / infill filament takes its band from the parts, as Studio does (PrintObject.cpp region_config_from_model_volume: the range is applied last)."""
    out = []
    for ob in objs:
        om, bands = ob.src["settings"], ob.src.get("height_ranges") or []
        lh = _float(om.get("layer_height", cfg["layer_height"]))
        for p in ob.parts:
            pm = p.src["settings"]
            body = p.subtype == "normal_part"
            own = body or p.subtype == "modifier_part" and bool(p.src.get("filament_given"))
            if not (own or p.subtype == "modifier_part" and any(k in pm for k in FEATURE_KEYS)):
                continue
            lo, hi = p.mesh.bbox()
            z0 = ob.h / 2.0 + p.cobj[2] - (hi[2] - lo[2]) / 2.0
            z0, z1 = max(z0, 0.0), min(z0 + hi[2] - lo[2], ob.h)
            # shortcut: a modifier does not take its volume away from the body (that needs geometry), so the body counts at full height;
            #   upgrade when a user colors a band with a modifier and gets a false "overlap" (a height range works today)
            edges = sorted({z0, z1} | {e for r in bands for e in (r["min_z"], r["max_z"]) if z0 < e < z1})
            for a, b in zip(edges, edges[1:]):
                if b - a <= EPS:
                    continue
                r = next((r for r in bands if body and r["min_z"] <= (a + b) / 2.0 < r["max_z"]), None)
                extra = dict(r["settings"]) if r else {}
                base = p.filament if own else next(q.filament for q in ob.parts if q.subtype == "normal_part")
                over = r.get("filament") if r else 0
                feature = []
                for k in FEATURE_KEYS:                        # resolve_filament_value: range, part, object; else the band's filament; else (body only) the global one
                    local = next((d[k] for d in (extra, pm, om) if k in d), None)
                    n = _int(local) if local is not None else _int(cfg.get(k, 0)) if body and not over else 0
                    feature.append(n or over or base)
                for slot in sorted(set(feature)):
                    out.append((slot, a, b, "%s, part %s%s" % (ob.name, p.name, ", height range" if r else ""), lh, om))
    return out


def _support(objs, cfg):
    """{slot: key} of the slots that print support, a support interface or a raft: their heights are known only after the slice."""
    out = {}
    for ob in objs:
        om = ob.src["settings"]
        if wipetower.support_on(om, cfg):
            for k in SUPPORT_KEYS:
                slot = _int(om.get(k, cfg.get(k, 0)))
                if slot > 0:
                    out.setdefault(slot, k)
    return out


def _last_top(z, first, lh):
    """The top of the last layer whose middle is below z (the last layer that prints a part ending at z)."""
    return first + max(math.ceil((z + lh / 2.0 - first) / lh - EPS) - 1, 0) * lh


def _first_top(z, first, lh):
    """The top of the first layer whose middle is above z."""
    return first if z < first / 2.0 else first + (math.floor((z + lh / 2.0 - first) / lh + EPS) + 1) * lh


def check(job, objs, cfg, nplates, errs, warns):
    """The build checks and the swap plan. Sets job.swaps {plate: [(old, new, z or None)]} and job.swap_lines."""
    job.swaps, job.swap_lines = {}, []
    same = getattr(job, "same_tray", {})
    first = _float(cfg["initial_layer_print_height"])
    g = ranges._g
    color = lambda s: job.filaments[s - 1]["color"]                                  # noqa: E731
    plates = {}
    for k in range(1, nplates + 1):
        on = [ob for ob in objs if ob.src["plate"] == k]
        spans, support = _spans(on, cfg), _support(on, cfg)
        used = {s[0] for s in spans} | set(support)
        pauses = sorted((x for x in job.layer_gcode if x["plate"] == k and x["kind"] == "pause"), key=lambda x: x["z"])
        if not same:
            named = next((x for x in pauses if isinstance(x["value"], str) and CHANGE_WORDS.search(x["value"])), None)
            if named and len(used) > 1:
                warns.append("plate %d: the pause at z = %s names a change of filament, and no slot has same_tray_as. The purge then stays that of the first "
                             "color. Give the new color its own [[filament]] with same_tray_as = <the slot whose tray it uses>." % (k, g(named["z"])))
            continue
        groups = {}                                                                  # {first slot of the tray: the slots that print here, in order}
        for s in sorted(used):
            c = chain(same, s)
            groups[c[0]] = [x for x in c if x in used]
        plates[k] = groups
        by_object = str(cfg.get("print_sequence")) == "by object" and sum(len(ob.inst) for ob in on) > 1
        lift = lambda x: ranges.raft_room([x[5]], cfg, first, _float(cfg["layer_height"]))     # noqa: E731  a raft lifts the parts, at most this
        mixed = any(abs(r["layer_height"] - _float(ob.src["settings"].get("layer_height", cfg["layer_height"]))) > EPS
                    for ob in on for r in ob.src.get("height_ranges") or [])
        for slots in groups.values():
            for old, new in zip(slots, slots[1:]):
                pair = "plate %d, slots %d and %d (one tray)" % (k, old, new)
                if by_object:
                    errs.append("%s: the plate prints by object and holds more than one object, and Studio runs no pause there. Set print_sequence = \"by layer\" "
                                "in [settings], or put each color on its own plate" % pair)
                    continue
                for s in (old, new):
                    if s in support:
                        warns.append("%s: slot %d prints support (%s), and its height is not known before the slice.%s Run with --slice-check to check the swap." % (
                            pair, s, support[s], "" if pauses else " The plate has no pause: add one where the spool is to change."))
                a, b = [x for x in spans if x[0] == old], [x for x in spans if x[0] == new]
                z = None
                if a and b:
                    top = max(a, key=lambda x: x[2])
                    low = min(b, key=lambda x: x[1])
                    last = max(_last_top(x[2], first, x[4]) for x in a)
                    start = min(_first_top(x[1], first, x[4]) for x in b)
                    room = max(lift(x) for x in a + b)
                    slack = max(x[4] for x in a + b) if room or mixed else 0.0       # the layer tops are then not known exactly
                    # the window for the pause: a raft lifts each object by nearly its room (less at most one layer)
                    after = max(_last_top(x[2], first, x[4]) + max(lift(x) - slack, -slack) for x in a)
                    until = min(_first_top(x[1], first, x[4]) + lift(x) + slack for x in b)
                    if max(x[2] for x in b) <= min(x[1] for x in a) + EPS:
                        errs.append("%s: slot %d prints below slot %d. The color that prints first has the lower slot number: swap the two [[filament]] tables, "
                                    "so that same_tray_as of the upper color names the lower one" % (pair, new, old))
                        continue
                    if start <= last + EPS - slack:
                        errs.append("%s: the colors overlap in height. Slot %d (%s) prints up to z = %s, and slot %d (%s) starts at z = %s. One tray holds one spool "
                                    "at a time: move a part, or give one of the colors its own tray. A color that is a band of one part: use [[object.height_range]] "
                                    "with filament, not a modifier part" % (pair, old, top[3], g(top[2]), new, low[3], g(low[1])))
                        continue
                    z = next((x["z"] for x in pauses if after + EPS < x["z"] <= until + EPS), None)
                    if z is None and room:
                        errs.append("%s: no pause between slot %d and slot %d. The raft lifts the parts by up to %s mm: add [[layer_gcode]] with plate = %d, pause = true "
                                    "and the z where Studio's preview shows the change" % (pair, old, new, g(round(room, 2)), k))
                        continue
                    if z is None:
                        lo_z = last + min(x[4] for x in a)
                        errs.append("%s: no pause between the last layer of slot %d (z = %s, %s) and the first layer of slot %d (z = %s, %s). Add [[layer_gcode]] "
                                    "with plate = %d, pause = true and z = %s%s" % (pair, old, g(last), top[3], new, g(start), low[3], k, g(start),
                                                                              # the latest height: another filament is then more often loaded, so the tray is free
                                                                              " (or an earlier layer top, from %s)" % g(lo_z) if start > lo_z + EPS else ""))
                        continue
                    if slack:
                        warns.append("%s: a raft or a height range with another layer height moves the layers, so the pause height is not checked: see in Studio's preview "
                                     "that the pause at z = %s is between the two colors" % (pair, g(z)))
                job.swaps.setdefault(k, []).append((old, new, z))
    if same:
        job.swap_lines = _plan(job, plates, color, len(cfg.get("nozzle_diameter") or []) < 2)


def _plan(job, plates, color, one_nozzle):
    g = ranges._g
    roots = sorted({r for groups in plates.values() for r in groups})
    letter = {r: chr(ord("A") + i) for i, r in enumerate(roots)}
    name = lambda s: "slot %d (%s)" % (s, color(s))                                   # noqa: E731
    lines, loaded, had = [], {}, set()
    for k, groups in sorted(plates.items()):
        lines.append("Plate %d" % k)
        for r, slots in sorted(groups.items()):
            if r in loaded and loaded[r] != slots[0]:
                lines.append("  Before plate %d starts, put the %s spool (slot %d) %sin tray %s." % (k, color(slots[0]), slots[0], "back " if slots[0] in had else "", letter[r]))
            lines.append("  Tray %s: %s%s" % (letter[r], name(slots[0]), "".join((" first, then " if i == 0 else ", then ") + name(s) for i, s in enumerate(slots[1:]))))
            loaded[r] = slots[-1]
            had.update(slots)
        for slots in groups.values():
            if len(slots) > 1:
                who = " and ".join("slot %d" % s for s in slots)
                lines.append("  In Studio's send window pick the same AMS tray for %s. Studio does not do this by itself, and may show the color as wrong. That is right here." % who)
        for old, new, z in sorted(job.swaps.get(k, []), key=lambda x: (x[2] is None, x[2] or 0)):
            if z is None and not any(x["plate"] == k and x["kind"] == "pause" for x in job.layer_gcode):
                lines.append("  Add a pause where slot %d ends; without it the printer does not stop for the %s spool." % (old, color(new)))
                continue
            lines.append("  %s the printer pauses. Take the %s spool out, put the %s spool in, resume." % (
                "At z %s mm" % g(z) if z is not None else "At the pause where slot %d ends" % old, color(old), color(new)))
    most = max((len(x) for x in plates.values()), default=0)
    if most > 4 and one_nozzle:
        lines.append("Note: a plate here needs %d trays, and one AMS has 4. You need a second AMS, or more colors that share a tray." % most)
    return lines


def check_gcode(lines, swaps, pause_gcode, plate):
    """Warnings for one sliced plate. swaps: [(old slot, new slot, z or None)]. M620 S<n>A loads filament n + 1 (255 unloads)."""
    mark = next((x.strip() for x in str(pause_gcode).split("\n") if x.strip() and not x.strip().startswith(";")), None)
    events, z = [], 0.0                                                              # ("load", slot, z) and ("pause", None, z)
    for line in lines:
        line = line.strip()
        if line.startswith("; Z_HEIGHT:"):
            z = float(line.split(":", 1)[1])
        elif mark and line == mark:
            events.append(("pause", None, z))
        else:
            m = re.match(r"M620 S(\d+)A", line)
            if m and int(m.group(1)) < 16:
                events.append(("load", int(m.group(1)) + 1, z))
    out, g = [], ranges._g
    for old, new, at in swaps:
        where = "plate %d, slot %d then slot %d" % (plate, old, new)
        loads = [(i, s, h) for i, (kind, s, h) in enumerate(events) if kind == "load"]
        for (_i, a, _h), (_j, b, h) in zip(loads, loads[1:]):
            if {a, b} == {old, new}:
                out.append("%s: the two colors of the tray follow each other directly at z = %s, with no other filament between, so the printer may see no change "
                           "of tray. Watch the first layer of the new color." % (where, g(h)))
                break
        # shortcut: the pause is found by its height, within 0.45 mm (the thickest layer); upgrade when two pauses that close are used
        found = sorted((i for i, (kind, _s, h) in enumerate(events) if kind == "pause" and (at is None or abs(h - at) < 0.45)),
                       key=lambda i: 0 if at is None else abs(events[i][2] - at))
        if at is None:                                  # height unknown: the last pause after the old color and before the new one
            last_old = max((i for i, s, _h in loads if s == old), default=-1)
            first_new = min((i for i, s, _h in loads if s == new), default=len(events))
            found = [i for i in found if last_old < i < first_new][-1:] or found
        if not found:
            out.append("%s: no pause found in the G-code%s. Check in Studio's preview that the printer stops there." % (where, "" if at is None else " at z = %s" % g(at)))
            continue
        p = found[0]
        now = next((s for i, s, _h in reversed(loads) if i < p), None)
        if now == old:
            out.append("%s: the old color (slot %d) is loaded at the pause. Unload it on the printer first, then change the spool." % (where, old))
        if any(s == old for i, s, _h in loads if i > p):
            out.append("%s: the old color (slot %d) prints after the pause, when its spool is gone. Move the pause up." % (where, old))
        if any(s == new for i, s, _h in loads if i < p):
            out.append("%s: the new color (slot %d) prints before the pause, with the old spool in the tray. Move the pause down." % (where, new))
    return out


def reader(job, pause_gcode):
    """The read function for studio_detect.slice_details."""
    def read(plate, path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            return check_gcode(fh, job.swaps.get(plate, []), pause_gcode, plate)
    return read


def slice_lines(job, plates):
    """What the slice check says about the swaps, from slice_details' plates."""
    if not job.swaps:
        return []
    if not plates or not set(job.swaps) <= {p["plate"] for p in plates}:
        return ["The slice check left no G-code to read, so the color changes at the pauses are not checked."]
    out = ["warning: " + w for p in plates for w in p.get("notes") or []]
    return out or ["Swap check in the sliced file: no problem found."]
