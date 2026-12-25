"""Build summary (3f): what was built, in plain text, with the purge table in grams."""
import os
from . import orient
from . import ranges as rangesmod
from . import tray
from .calibration import BAND_H as TOWER_BAND_H


TOWER_NEXT = ("Pick the best band. In Studio set Nozzle temperature on the filament and Save As a user preset.", "Check with --calib-status.")


def purge_table(cfg, n):
    m = [float(v) for v in cfg.get("flush_volumes_matrix", [])]
    if n < 2 or not m or len(m) % (n * n):                   # two nozzles: a block each, nozzle 1's is shown
        return None
    mult = float((cfg.get("flush_multiplier") or ["1"])[0])
    dens = [float(d) for d in cfg.get("filament_density", ["1.24"] * n)]
    grams = [[m[i * n + j] * mult * dens[j] / 1000.0 for j in range(n)] for i in range(n)]
    return grams


def _tower_brim(job, cfg):
    """The brim of the calibration tower: object settings (the builder's), else the job or preset values."""
    so = job.objects[0]["settings"]

    def get(k, default=None):
        v = so.get(k, cfg.get(k, default))
        return v[0] if isinstance(v, list) else v
    btype = get("brim_type", "auto_brim")
    by_builder = any(k in so for k in ("brim_type", "brim_width", "brim_object_gap"))
    who = "added for %s" % job.calibration["filament_type"] if by_builder else "from the job or the preset; the builder adds none"
    if btype in ("no_brim", "auto_brim"):
        return "Tower brim: %s (%s)" % (btype, who)
    return "Tower brim: %s, %s mm wide, gap %s mm (%s)" % (btype, get("brim_width"), get("brim_object_gap"), who)


def plate_line(job, cfg):
    """One line, the same in both summaries: "Plate: Textured PEI (default)"."""
    return "Plate: %s%s" % (str(cfg.get("curr_bed_type")).replace(" Plate", ""), " (default)" if getattr(job, "plate_default", False) else "")


def format_summary(job, s):
    from .job import PLATE_KEY
    cfg = s.config
    n = s.result.n
    L = []
    L.append("Built %s" % os.path.abspath(s.path))
    L.append("  Bambu Studio %s | %s | %s" % (job.studio, job.printer, job.process))
    L.append("  " + job.profiles.source_line())
    L.append("  " + plate_line(job, cfg))
    L.append("  Walls %s, infill %s %s, layer %s mm" % (cfg.get("wall_loops"), cfg.get("sparse_infill_density"), {"zig-zag": "rectilinear", "alignedrectilinear": "aligned rectilinear"}.get(cfg.get("sparse_infill_pattern"), cfg.get("sparse_infill_pattern")), cfg.get("layer_height")))
    L.append("")
    L.append("Filaments")
    for i, f in enumerate(job.filaments):
        nt = cfg["nozzle_temperature"]
        vf = s.result.vf
        start = sum(vf[:i])
        bed = (cfg.get(PLATE_KEY.get(cfg.get("curr_bed_type") or "")) or [])[i:i + 1]
        L.append("  %d  %s  %s  nozzle %s C%s  flow %s" % (i + 1, f["color"], f["preset"], nt[start], "  bed %s C" % bed[0] if bed else "", cfg["filament_flow_ratio"][start]))
        sp = f.get("spool")
        if sp:
            L.append("     spool %s (ledger %s%s): %s" % (sp["name"], sp["ledger"], (", measured " + sp["date"]) if sp.get("date") else "",
                                                           ", ".join("%s %s" % (a["key"], a["value"]) for a in sp["applied"]) or "no values"))
    L.append("")
    L.append("Plates")
    for k in range(1, s.plates + 1):
        for ob in s.objects:
            if ob.src["plate"] == k:
                size = "%s x %s x %s mm" % (rangesmod._g(round(ob.w, 2)), rangesmod._g(round(ob.d, 2)), rangesmod._g(round(ob.h, 2)))
                parts = ", ".join("%s (filament %d)" % (p.name, p.filament) for p in ob.parts)
                L.append("  plate %d: %s x%d, %s; %s" % (k, ob.name, len(ob.inst), size, parts))
                if orient.turned_line(ob):
                    L.append("    " + orient.turned_line(ob))
                for r in ob.src.get("height_ranges") or []:
                    L.append("    height %s-%s mm: layer %s mm%s%s" % (rangesmod._g(r["min_z"]), rangesmod._g(r["max_z"]), rangesmod._g(r["layer_height"]),
                             (", filament %d" % r["filament"]) if r.get("filament") else "",
                             "".join(", %s %s" % (k, _val(v)) for k, v in sorted(r["settings"].items()))))
    if n > 1 and len(cfg.get("nozzle_diameter") or []) > 1:
        L.append("  Nozzles: Studio chooses one for each filament when it slices. Look there before you load the spools.")
    turned = [ob for ob in s.objects if orient.turned_line(ob)]
    if turned:
        L.append("  " + orient.HEIGHT)
    if getattr(job, "calibration", None):
        t = job.calibration["temps"]
        L.append("")
        L.append("Calibration tower: %d bands of %g mm, %d C at the bottom down to %d C at the top" % (len(t), TOWER_BAND_H, t[0], t[-1]))
        if job.calibration.get("rotate"):
            L.append("  Turned %d degrees (counter-clockwise seen from above): the numbers face the %s" % (
                job.calibration["rotate"], {90: "right", 180: "back", 270: "left"}[job.calibration["rotate"]]))
        L.append("  " + _tower_brim(job, cfg))
        L += ["  " + x for x in TOWER_NEXT]
    if job.layer_gcode:
        L.append("")
        L.append("Layer G-code (%d steps)" % len(job.layer_gcode))
        for g in sorted(job.layer_gcode, key=lambda x: (x["plate"], x["z"])):
            L.append("  plate %d  z %s  %s %s" % (g["plate"], rangesmod._g(g["z"]), g["kind"], g["value"]))
    t = purge_table(cfg, n)
    if t:
        L.append("")
        L.append("Purge per color change, grams (from filament in the row to filament in the column; approximate%s)" % ("; when both print with the same nozzle" if len(cfg.get("nozzle_diameter") or []) > 1 else ""))
        head = "      " + "".join("%8d" % (j + 1) for j in range(n))
        L.append(head)
        for i in range(n):
            L.append("  %3d " % (i + 1) + "".join(("%8s" % ("-" if i == j else "%.2f" % t[i][j])) for j in range(n)))
        L += ["  Prime tower: x %s, y %s (plate %d)" % (cfg["wipe_tower_x"][k - 1], cfg["wipe_tower_y"][k - 1], k) for k in s.towers]
        mx = max(t[i][j] for i in range(n) for j in range(n) if i != j)
        L.append("  Largest single purge %.2f g. Mode: %s" % (mx, job.purge))
    if getattr(job, "test_lines", None):
        L += ["", "Top surface test"] + job.test_lines
    if getattr(job, "swap_lines", None):
        L += ["", "Swap plan"] + job.swap_lines
        if not getattr(job, "slice_runs", False):
            L.append(tray.NOT_CHECKED)
    if getattr(job, "support_lines", None):
        L.append("")
        L += job.support_lines
    if getattr(job, "orient_lines", None):
        L.append("")
        L += job.orient_lines
    if getattr(job, "top_line", None):
        L += ["", job.top_line]
    for w in s.warnings:
        L.append("")
        L.append("warning: " + w)
    return "\n".join(L) + "\n"


# ---- summary file (<name>.summary.md) ---------------------------------------------------------------------------------
def _studio_text(v):
    """2.8.2.61 -> "2.8.2 (build 61)": four numbers in a row look like an IP address to the privacy scan."""
    p = str(v).split(".")
    return "%s (build %s)" % (".".join(p[:3]), p[3]) if len(p) == 4 else str(v)


def summary_path(path_3mf):
    """<output name without .3mf>.summary.md next to the 3MF."""
    base = path_3mf[:-4] if path_3mf.lower().endswith(".3mf") else path_3mf
    return base + ".summary.md"


def _val(v):
    return ("true" if v else "false") if isinstance(v, bool) else v if isinstance(v, str) else repr(v)


def format_summary_md(job, s, slice_info=None):
    """Plain Markdown record of a build. Only file names, never full paths. slice_info: None, or (ok, message, plates)."""
    from .job import PLATE_KEY
    cfg = s.config
    n = s.result.n
    vf = s.result.vf
    out = os.path.basename(s.path)
    bed_key = PLATE_KEY.get(cfg.get("curr_bed_type") or "")
    L = ["# Build summary: %s" % out, ""]
    L += ["- Printer: %s" % job.printer, "- Process: %s" % job.process,
          "- " + plate_line(job, cfg), "- Bambu Studio: %s" % _studio_text(job.studio),
          "- Profiles: %s from %s" % (_studio_text(job.profiles.source.version), job.profiles.source.label),
          "- Job file: %s" % os.path.basename(job.path), ""]
    if job.settings:
        L += ["## Job settings (overrides of the process preset)", ""]
        L += ["- `%s` = `%s`" % (k, _val(job.settings[k])) for k in sorted(job.settings)]
        L.append("")
    L += ["## Filament slots", ""]
    for i, f in enumerate(job.filaments):
        start = sum(vf[:i])
        nz = cfg["nozzle_temperature"][start]
        bed = (cfg.get(bed_key) or [None] * (i + 1))[i] if bed_key else None
        pre = cfg["filament_settings_id"][i] if cfg.get("filament_settings_id") else f["preset"]
        col = cfg["filament_colour"][i] if cfg.get("filament_colour") else f["color"]
        L.append("%d. %s, color %s, nozzle %s C, bed %s" % (i + 1, pre, col, nz, ("%s C" % bed) if bed is not None else "n/a"))
        from .ledger import summary_lines
        L += summary_lines(f)
        from_ledger = {a["key"] for a in (f.get("spool") or {}).get("applied", [])}
        for k in sorted(f["settings"]):
            if k not in from_ledger:
                L.append("    - override `%s` = `%s`" % (k, _val(f["settings"][k])))
    L += ["", "## Objects and parts", ""]
    for ob in s.objects:
        src = ob.src
        L.append("- %s: plate %d, %d cop%s, %s x %s x %s mm" % (ob.name, src["plate"], len(ob.inst), "y" if len(ob.inst) == 1 else "ies",
                 rangesmod._g(round(ob.w, 2)), rangesmod._g(round(ob.d, 2)), rangesmod._g(round(ob.h, 2))))
        if orient.turned_line(ob):
            L.append("    - " + orient.turned_line(ob))
        for k in sorted(src["settings"]):
            L.append("    - object override `%s` = `%s`" % (k, _val(src["settings"][k])))
        for r in src.get("height_ranges") or []:
            L.append("    - height range %s-%s mm: layer height `%s`%s" % (rangesmod._g(r["min_z"]), rangesmod._g(r["max_z"]), rangesmod._g(r["layer_height"]),
                     (", filament %d" % r["filament"]) if r.get("filament") else ""))
            for k in sorted(r["settings"]):
                L.append("        - override `%s` = `%s`" % (k, _val(r["settings"][k])))
        for p in ob.parts:
            L.append("    - part %s: filament %d, type %s" % (p.name, p.filament, p.src["type"]))
            for k in sorted(p.src["settings"]):
                L.append("        - override `%s` = `%s`" % (k, _val(p.src["settings"][k])))
    L.append("")
    if getattr(job, "calibration", None):
        t = job.calibration["temps"]
        L += ["## Calibration tower", "", "- %d bands of %g mm: %s C, bottom to top (the first band's temperature is also the first-layer temperature)" % (len(t), TOWER_BAND_H, ", ".join(str(x) for x in t)),
              "- " + _tower_brim(job, cfg)] + ["- " + x for x in TOWER_NEXT] + [""]
    if getattr(job, "swap_lines", None):
        L += ["## Swap plan", ""] + [("    - " + x[2:]) if x.startswith("  ") else "- " + x for x in job.swap_lines]
        L += ["- " + x for x in (tray.slice_lines(job, slice_info[2]) if slice_info else [tray.NOT_CHECKED])] + [""]
    if getattr(job, "support_lines", None):
        L += ["## Support", ""] + ["- " + x for x in job.support_lines] + [""]
    if getattr(job, "test_lines", None):
        L += ["## Top surface test", ""] + ["    " + x for x in job.test_lines] + [""]
    if not getattr(job, "calibration", None) and not getattr(job, "test_lines", None):      # generated parts have no source mesh
        L += ["## Orientation", ""] + ["- " + x for x in getattr(job, "orient_lines", None) or []]
        L += ["- " + orient.HEIGHT] if any(orient.turned_line(ob) for ob in s.objects) else []
        for ob in s.objects:                                 # the FEA handoff block (D10): the builder never runs FEA
            L += ["", "```toml", orient.fea_block(ob, s.config).replace("```", "\\u0060" * 3) + "```"]      # a name with three backticks would end the block
        L.append("")
    if getattr(job, "top_line", None):
        L += ["## Top surface", "", "- " + job.top_line, ""]
    L += ["## Layer G-code", ""]
    if job.layer_gcode:
        for g in sorted(job.layer_gcode, key=lambda x: (x["plate"], x["z"])):
            what = {"pause": "pause", "temperature": "nozzle temperature %s C" % g["value"], "gcode": "custom G-code: %s" % repr(g["value"])}[g["kind"]]
            L.append("- plate %d, z %s mm: %s" % (g["plate"], rangesmod._g(g["z"]), what))
    else:
        L.append("None.")
    L += ["", "## Warnings", ""]
    L += ["- " + w for w in s.warnings] if s.warnings else ["None."]
    if slice_info is not None:
        ok, msg, plates = slice_info
        L += ["", "## Studio slice check", "", "- Result: %s" % msg]
        for pl in plates or []:
            L.append("- plate %d: print time %s, filament %s g" % (pl["plate"], pl.get("time") or "n/a",
                     ("%.2f" % pl["grams"]) if pl.get("grams") is not None else "n/a"))
        from .studio_detect import usage_table_md
        L += usage_table_md(plates or [])
    return "\n".join(L) + "\n"


def write_summary_file(job, s, slice_info=None):
    p = summary_path(s.path)
    with open(p, "w", encoding="utf-8", errors="backslashreplace") as fh:
        fh.write(format_summary_md(job, s, slice_info))
    return p
