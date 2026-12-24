#!/usr/bin/env python3
"""Real-slicer test: build every example job, slice it in a real Bambu Studio, grade the result.

Usage:
  python3 tests/studio_slice.py --studio-dir DIR --version 2.9.2 [--jobs examples/*.toml]
                                [--report report.json] [--other-studio-dir DIR2 --other-version 2.9.1]

DIR is an extracted AppImage (the folder that holds bin/bambu-studio) or any folder with bin/bambu-studio.
Checks per job (names follow the design review):
  T3  plain slice returns Success and one G-code file per plate
  T4  slice with --uptodate returns Success and one G-code file per plate
  T5  G-code config block carries the job intent (settings the builder wrote)
  T6  plain and --uptodate config blocks are equal
  T7  filaments used in the result are exactly the filament slots the job uses
  T8  multi-colour: tool changes and prime tower present; single colour: no prime tower
  T9  log scan: no [error] or [warning] lines
  T10 temperature tower / pause: the change sits on the layer the job asked for
  T11 re-export (--export-3mf) validates, and re-slicing the export succeeds
  T12 (needs --other-studio-dir) the file built for version N slices in the other Studio
  T13 the real prime tower does not overlap the printed model; T14 it sits, with its brim, inside the box R37 reserves
  Expectations of intent come from the job FILE (raw TOML) and the meshes; T5 and T14 compare the written file with the G-code.
  T5b the settings, colors and presets the job file asks for are in the G-code with the job's value; T10p pauses sit on the layer asked for
  T15 height ranges: every layer inside a range has the range's height, the layers away from the ranges the base height, and Studio's
      re-save keeps the ranges
  T16 support jobs (a support recipe or enable_support): tests/support_check.py G1-G6 on the G-code
  T2 passes with zero strict findings, except the probe jobs in T2_ALLOW: they must have exactly the rules named there (R43 by design)
  T7 and T16 known failures (T7_KNOWN, T16_KNOWN): a listed job with exactly the listed failure passes and says KNOWN FAILURE
  T9 known log lines (T9_KNOWN): the ZFiller line is ignored in orient_p6 only, the T commands of Bambu's own G-code in the friend jobs only
  RECORDED (is_graded): T5 of the T5_RECORD jobs, and T6 and the T14 of the T14_RECORD jobs in a Studio before 2.9.2. Such a result is neither passed nor failed.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, tempfile, time, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from bambu3mf import package, job as jobmod, purgeline, validate, wipetower, mesh as meshmod  # noqa: E402
sys.path.insert(0, HERE)
import harness as H  # noqa: E402
tomllib = jobmod.tomllib



def run_studio(sdir, args, workdir, timeout=600):
    sdir = os.path.abspath(sdir)                                 # Studio runs in workdir, so a relative path would not resolve
    workdir = os.path.abspath(workdir)
    exe = os.path.join(sdir, "bin", "bambu-studio")
    env = dict(os.environ, LD_LIBRARY_PATH=os.path.join(sdir, "bin"), LC_ALL="C")
    cmd = [exe] + args
    if not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
        cmd = ["xvfb-run", "-a"] + cmd
    t0 = time.time()
    p = subprocess.run(cmd, cwd=workdir, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=timeout)
    out = p.stdout.decode("utf-8", "replace")
    if p.returncode != 0 and not _START_FAIL:                  # show the first failure's log once, so CI says why
        _START_FAIL.append(1)
        print("Studio exit %d. The last lines of its output:\n%s" % (p.returncode, out[-2000:]))
    return p.returncode, out, time.time() - t0


_START_FAIL = []


def read_result(outdir):
    try:
        return json.load(open(os.path.join(outdir, "result.json")))
    except Exception:
        return None







# design 2.0a2 5.3: the support probe jobs fire R43 by design; R16 on a two-nozzle printer says that the table rules were skipped
T2_ALLOW = {"support_t2": {"R43"}, "support_t4": {"R43"}, "support_t6": {"R43"}, "friend_h2c": {"R16"}, "friend_h2d": {"R16"}}
# examples of functions that Studio 2.9.1 does not have (color penetration, 3D Effect Plate, seam headroom, purge volumes above 900)
NEEDS_292 = {"inlay_no_penetration", "effect_plate", "seam_headroom", "purge_matrix"}


def t2_result(name, findings):
    """(ok, detail) for T2: no strict finding, or for a T2_ALLOW job exactly its expected rules (each present, no other rule)."""
    want = T2_ALLOW.get(name, set())
    got = {f.rule for f in findings}
    ok = got == want
    detail = "validator findings: %d%s" % (len(findings), (": " + "; ".join("%s %s" % (f.rule, f.msg[:60]) for f in findings[:3])) if findings else "")
    if want:
        detail += "; expected rules %s, missing %s, other %s" % (sorted(want), sorted(want - got) or "none", sorted(got - want) or "none")
    return ok, detail


def t14_result(ext, bx, offset=(0.0, 0.0)):
    """(ok, detail) for T14: the real tower ext (x0, y0, x1, y1 in the G-code, brim included) sits inside the reserved box bx (with its brim,
    wipetower.reach), 1 mm slack. offset: the printer's extruder_offset; Studio writes plate positions minus it."""
    dx, dy = offset
    ext = (ext[0] + dx, ext[1] + dy, ext[2] + dx, ext[3] + dy)
    ok = bool(bx) and ext[0] >= bx[0] - 1 and ext[1] >= bx[1] - 1 and ext[2] <= bx[2] + 1 and ext[3] <= bx[3] + 1
    return ok, "real tower %s inside reserved box %s" % (tuple(round(v, 1) for v in ext), tuple(round(v, 1) for v in bx[:4]) if bx else None)


# Known T7 and T16 failures of the orientation probe jobs: {job: (the exact failure, the reason)}, the same on Studio 2.8.2 to 2.9.2.65
T7_KNOWN = {"orient_p6": (
    "plate 1: slots [1, 2]; 123 layers, z 17.20: tools [0], expected [0, 1]; z 24.00: tools [1], expected [0, 1]",
    "Studio prints one of the two parts alone in two layers of the turned part: the body at z 17.20, the inlay at z 24.00")}
T16_KNOWN = {"orient_p5b": (
    "G2 gaps: NOT CHECKED (0 measured): no overhang in the meshes | "
    "G6 support under each overhang: NOT CHECKED (0 measured): no overhang in the meshes",
    "turned 45 deg, no flat overhang face; G2 and G6 measure flat faces only (support_check.faces)")}


def t7_result(name, ok, detail):
    """(ok, detail) for T7. A T7_KNOWN job with exactly its known failure passes, and the detail says KNOWN FAILURE and why."""
    known, why = T7_KNOWN.get(name, (None, ""))
    return (True, detail + "; KNOWN FAILURE: " + why) if not ok and detail == known else (ok, detail)


# Known T9 log lines: {job: (pattern, the reason)}. Studio 2.8.2 prints it without the [file:line] part.
T9_KNOWN = {"orient_p6": (
    r"\[error\]\s+(\[FillFloatingConcentric\.cpp:\d+ detect_floating_line\] )?ZFiller: encounter idx from clip: 7\s*$",
    "Studio's own filler prints the ZFiller line and the slice succeeds; it can drop a piece of a narrow fill there")}
_T = r"\[error\]\s+\[GCodeProcessor\.cpp:\d+ process_T\] Invalid T command \(T(%s)\)\.\s*$"
_T_WHY = "the start and end G-code of Bambu's own preset holds this T command, and Studio's reader does not know it"
T9_KNOWN.update({"friend_" + p: (_T % "65535", _T_WHY) for p in ("p2s", "h3c", "p3c")})
T9_KNOWN.update({"friend_" + p: (_T % "1001|65279|65535", _T_WHY) for p in ("h2c", "h2d")})


def t9_result(name, noisy):
    """(ok, detail) for T9 from the scan_log lines. A T9_KNOWN job may print its known line; every other line fails."""
    known, why = T9_KNOWN.get(name, (None, ""))
    left = [l for l in noisy if not (known and re.search(known, l))]
    detail = "%d unexpected log lines%s" % (len(left), (": " + left[0][-110:]) if left else "")
    return not left, detail + ("; KNOWN FAILURE: " + why if len(left) < len(noisy) else "")


def t16_result(name, rows):
    """(ok, detail) for T16 from the support_check rows. A T16_KNOWN job whose failed rows are exactly the known ones passes, as in T7."""
    detail = " | ".join("%s %s: %s" % ("ok" if ok else "FAIL", n, d) for n, ok, d in rows)
    known, why = T16_KNOWN.get(name, (None, ""))
    if " | ".join("%s: %s" % (n, d) for n, ok, d in rows if not ok) == known:
        return True, detail + "; KNOWN FAILURE: " + why
    return bool(rows) and all(ok for _n, ok, _d in rows), detail


# Studio gives each of the two filaments its own nozzle on these printers, so it counts 0 filament changes. T7 proves both print on each layer.
T8_NOZZLES = {"friend_h3c", "friend_p3c"}


# T5 is not proven yet for these printers: no real slice of them has been graded. Grade it after the first CI report is read.
T5_RECORD = {"friend_p2s", "friend_h2c", "friend_h3c", "friend_p3c", "friend_h2d"}


# Studio 2.9.1 makes the tower of these jobs (supports in a second filament) up to 4 mm larger than 2.9.2 does, README "Limits".
T14_RECORD = {"support_interface", "support_t2", "support_t6"}


def is_graded(test, name, version):
    """False when the result is only recorded: T5 of a T5_RECORD job, and T6 in a Studio before 2.9.2 (there --uptodate puts back that
    Studio's own preset values, so plain and --uptodate differ for a good file), and there T14 of a T14_RECORD job."""
    return not (test == "T5" and name in T5_RECORD or (test == "T6" or test == "T14" and name in T14_RECORD) and not H._at_least(version, (2, 9, 2)))


def raw_job(path):
    if path.endswith(".json"):
        return json.load(open(path))
    return tomllib.load(open(path, "rb"))


def expected_slots(raw):
    by_plate = {}
    for o in raw.get("object", []):
        pl = int(o.get("plate", 1))
        for p in o.get("part", []):
            if p.get("type", "normal_part") == "normal_part":
                by_plate.setdefault(pl, set()).add(int(p.get("filament", 1)))
    return by_plate


class Report:
    def __init__(self, version):
        self.version = version
        self.rows = []

    def add(self, job, test, ok, detail=""):
        """A result that is_graded says to record only is printed as RECORDED and does not count as passed or failed."""
        graded = is_graded(test, job, self.version)
        self.rows.append({"job": job, "test": test, "ok": bool(ok), "recorded": not graded, "detail": detail})
        print("  %-4s %-5s %s" % (test, "RECORDED" if not graded else "PASS" if ok else "FAIL", detail))

    def graded(self):
        return [r for r in self.rows if not r["recorded"]]

    def failed(self):
        return [r for r in self.graded() if not r["ok"]]


def slice_once(sdir, f3mf, outdir, uptodate=False):
    os.makedirs(outdir, exist_ok=True)
    args = ["--debug", "2", "--slice", "0", "--outputdir", outdir]
    if uptodate:
        args.insert(0, "--uptodate")
    args.append(f3mf)
    rc, log, secs = run_studio(sdir, args, os.path.dirname(f3mf))
    return rc, log, secs, read_result(outdir)


def gcode_files(outdir):
    return sorted(glob.glob(os.path.join(outdir, "plate_*.gcode")))


def retarget(jobfile, build_version, work):
    """Copy a TOML job into work with its studio line replaced (added when the job has none) and mesh paths made absolute."""
    base = os.path.dirname(os.path.abspath(jobfile))
    txt = open(jobfile).read()
    txt, n = re.subn(r'(?m)^studio\s*=\s*"[^"]*"', 'studio  = "%s"' % build_version, txt)
    if not n:
        txt = 'studio  = "%s"\n' % build_version + txt
    txt = re.sub(r'mesh\s*=\s*"([^"/][^"]*)"', lambda m: 'mesh = "%s"' % os.path.join(base, m.group(1)), txt)
    txt = re.sub(r'(?m)^ledger\s*=\s*"([^"/][^"]*)"', lambda m: 'ledger = "%s"' % os.path.join(base, m.group(1)), txt)   # relative to the job
    out = os.path.join(work, os.path.basename(jobfile))
    open(out, "w").write(txt)
    return out


def check_job(jobfile, sdir, version, work, rep, other=None, build_version=None, tamper=None):
    """Build, slice and grade one job. Expectations come from the job file and the mesh files (tests/harness.py), never from the
    builder's own output. `tamper(path)` may change the built 3MF before it is sliced (used by the mutation test)."""
    name = os.path.splitext(os.path.basename(jobfile))[0]
    print("== %s (Studio %s%s)" % (name, version, ", file built for %s" % build_version if build_version else ""))
    if build_version:
        jobfile = retarget(jobfile, build_version, work)
    raw = raw_job(jobfile)
    f3 = os.path.join(work, name + ".3mf")
    try:
        job = jobmod.load_job(jobfile)
        summ = package.build(job, f3)
    except Exception as e:  # noqa
        rep.add(name, "T1", False, "build failed: %s" % e)
        return
    read_mesh = meshmod.read_mesh
    for i, f in enumerate(raw.get("filament", [])):
        if "preset" not in f and i < len(job.filaments):
            f["preset"] = job.filaments[i]["preset"]                       # a ledger spool gave the preset (spool = "...")
    if (raw.get("temperature_tower") or {}).get("shape") == "calibration":
        # the builder made the meshes (calibration tower): grade against the loaded job's parts
        gen = {p["mesh"]: p["mesh_obj"] for o in job.objects for p in o["parts"]}
        raw["object"] = [{"name": o["name"], "plate": o["plate"], "part": [{"mesh": p["mesh"], "type": p["type"], "filament": p["filament"]} for p in o["parts"]]}
                         for o in job.objects]
        read_mesh = lambda path: gen[os.path.basename(path)]                  # noqa: E731
    if tamper:
        tamper(f3)
    findings = validate.validate(f3, privacy=True).findings
    rep.add(name, "T2", *t2_result(name, findings))
    nplates = H.job_plates(raw)                     # from the job file, not from the builder
    n = len(job.filaments)
    root = os.path.dirname(os.path.abspath(jobfile))

    out1, out2 = os.path.join(work, name + ".plain"), os.path.join(work, name + ".uptodate")
    rc1, log1, s1, res1 = slice_once(sdir, f3, out1)
    g_all = gcode_files(out1)
    ok1 = rc1 == 0 and res1 and res1.get("return_code") == 0 and len(g_all) == nplates
    rep.add(name, "T3", ok1, "rc=%s result=%s gcode=%d plates=%d %.0fs" % (
        rc1, res1 and res1.get("error_string"), len(g_all), nplates, s1))
    rc2, log2, s2, res2 = slice_once(sdir, f3, out2, uptodate=True)
    g_all2 = gcode_files(out2)
    ok2 = rc2 == 0 and res2 and res2.get("return_code") == 0 and len(g_all2) == nplates
    rep.add(name, "T4", ok2, "rc=%s result=%s gcode=%d %.0fs" % (rc2, res2 and res2.get("error_string"), len(g_all2), s2))
    # T9 first: a log problem is worth knowing even when the slice failed
    noisy = H.scan_log(log1) + H.scan_log(log2)
    rep.add(name, "T9", *t9_result(name, noisy))
    if not ok1:
        return

    blk1 = H.config_block(g_all[0])
    differ, missing = H.compare_config(summ.config, blk1, job.profiles.options, n, version)
    rep.add(name, "T5", not differ and not missing, "written config vs G-code: %d differ, %d missing%s" % (
        len(differ), len(missing), (": " + "; ".join(differ[:3] + missing[:3])) if differ or missing else ""))
    intent = H.job_intent(raw, job, blk1, n)
    rep.add(name, "T5b", not intent, "job settings vs G-code: %d wrong%s" % (len(intent), (": " + "; ".join(intent[:3])) if intent else ""))
    if ok2:
        blk2 = H.config_block(g_all2[0])
        diff = sorted(set(blk1) ^ set(blk2)) + [k for k in blk1 if k in blk2 and blk1[k] != blk2[k]]
        rep.add(name, "T6", not diff, "%d keys differ between plain and --uptodate%s" % (
            len(diff), (": " + ", ".join(diff[:6])) if diff else ""))

    # T7 / T8 / T13: per plate, from the job and the mesh files
    parsed = {}
    for k in range(1, nplates + 1):
        gp = os.path.join(out1, "plate_%d.gcode" % k)
        parsed[k] = H.parse_body(gp)
    ids = {i + 1: (job.profiles.resolve("filament", f["preset"])[1] or {}).get("filament_id") for i, f in enumerate(raw.get("filament", []))}
    t7, t8, t13 = [], [], []
    sup = H.support_slots(raw)                      # support and interface slots are used filaments too (NOTE-P10)
    for k, sp in enumerate(res1.get("sliced_plates", []), 1):
        ranges = H.part_ranges(raw, root, read_mesh, k)
        slots = {s for s, _a, _b in ranges}
        ok, d = H.check_filaments_result(sp, slots, ids, sup)
        ok2_, d2 = H.check_layer_tools(parsed[k]["layers"], ranges)
        t7.append((ok and ok2_, "plate %d: %s; %s" % (k, d, d2)))
        ok, d = H.check_tower(sp, len(slots | sup), name in T8_NOZZLES)
        t8.append((ok, "plate %d: %s" % (k, d)))
        if len(slots | sup) > 1:
            ok, d = H.check_tower_clear(parsed[k]["tower"], parsed[k]["layers"])
            t13.append((ok, "plate %d: %s" % (k, d)))
    rep.add(name, "T7", *t7_result(name, all(x for x, _ in t7) and len(t7) == nplates, " | ".join(d for _, d in t7)))
    rep.add(name, "T8", all(x for x, _ in t8) and len(t8) == nplates, " | ".join(d for _, d in t8))
    if t13:
        rep.add(name, "T13", all(x for x, _ in t13), " | ".join(d for _, d in t13))
    # T14: the real tower sits inside the box R37 reserves (and so cannot be on a part)
    for k in range(1, nplates + 1):
        ext = parsed[k]["tower"]
        if ext and len({s for s, _a, _b in H.part_ranges(raw, root, read_mesh, k)} | sup) > 1:
            mcfg = job.profiles.resolve("machine", raw["printer"])[0]
            boxes = [b for b in wipetower.tower_boxes(summ.config, len(summ.config["filament_colour"]), summ.max_height, package.bed_rect(mcfg), k,
                                                      package.tower_plates(summ.objects, summ.config, nplates).get(k)) if b[4] == "file"]
            ok, d = t14_result(ext, wipetower.reach(summ.config, boxes[0], summ.max_height) if boxes else None, purgeline._offset(mcfg))
            rep.add(name, "T14", ok, "plate %d %s" % (k, d))

    # T10
    if raw.get("temperature_tower"):
        tw = raw["temperature_tower"]
        if tw.get("shape") == "calibration":
            want = [(g["z"], g["value"]) for g in job.layer_gcode if g.get("tower")]
        else:
            want = [(tw["first_z"] + i * tw["step_height"], tw["start"] + i * tw["step"]) for i in range(int(tw["steps"]))]
        ok, d = H.check_temps(parsed[int(tw.get("plate", 1))], want)
        rep.add(name, "T10", ok, d)
    pz = {}
    for g in raw.get("layer_gcode", []):
        if "pause" in g:
            pz.setdefault(int(g.get("plate", 1)), []).append(g["z"])
    if raw.get("layer_gcode"):
        res = [H.check_pauses(parsed[k], pz.get(k, [])) for k in range(1, nplates + 1)]
        rep.add(name, "T10p", all(x for x, _ in res), " | ".join("plate %d: %s" % (k, d) for k, (_x, d) in enumerate(res, 1)))

    # T11 re-export: what Studio itself saves must still hold the job
    exp3 = os.path.join(work, name + ".reexport.3mf")
    rc3, log3, _ = run_studio(sdir, ["--export-3mf", exp3, f3], work)
    ok = rc3 == 0 and os.path.exists(exp3) and zipfile.is_zipfile(exp3)
    detail = "export rc=%s" % rc3
    if ok:
        tri = {}
        for i, o in enumerate(job.objects, 1):
            for j, pe in enumerate(o["parts"], 1):
                tri[(i, j)] = (pe.get("mesh_obj") or meshmod.read_mesh(pe["mesh"])).n_triangles
        ok, d = H.check_export(H.read_export(exp3), job, tri)
        detail += ", " + d
        if ok:
            rcs, logs, _, ress = slice_once(sdir, exp3, os.path.join(work, name + ".rx2"))
            ok = rcs == 0 and ress and ress.get("return_code") == 0
            detail += ", reslice rc=%s" % rcs
    rep.add(name, "T11", ok, detail)

    # T15 height ranges: the G-code layers follow the job's ranges, and Studio's own re-save keeps them
    hr = [(o, o.get("height_range")) for o in raw.get("object", []) if o.get("height_range")]
    if hr:
        from bambu3mf import ranges as rg
        res = []
        for o, rs in hr:
            k = int(o.get("plate", 1))
            want = [(float(r["min_z"]), float(r["max_z"]), float(r["layer_height"])) for r in rs]
            res.append(H.check_height_ranges(parsed[k]["layers"], want, float(blk1.get("layer_height", "0.2")),
                                             float(blk1.get("initial_layer_print_height", "0.2"))))
        kept = "re-export missing"
        if os.path.exists(exp3):
            with zipfile.ZipFile(exp3) as z:
                txt = z.read(rg.FILE).decode() if rg.FILE in z.namelist() else ""
            got, _p = rg.parse(txt) if txt else ({}, [])
            built, _p = rg.parse(zipfile.ZipFile(f3).read(rg.FILE).decode())
            same = {i: rg.signature(v, None) for i, v in got.items()} == {i: rg.signature(v, None) for i, v in built.items()}   # every band counts
            kept = "re-export keeps the ranges" if same else "re-export ranges differ: %s" % got
            res.append((same, kept))
        else:
            res.append((False, kept))
        rep.add(name, "T15", all(x for x, _ in res), " | ".join(d for _, d in res))

    # T16 support: G1-G6 from the job file, the recipe data and the meshes (tests/support_check.py)
    from bambu3mf import recipes
    given = raw.get("recipe")
    if any(r in recipes.SUPPORT["recipes"] for r in ([given] if isinstance(given, str) else list(given or []))) or \
            str((raw.get("settings") or {}).get("enable_support", "")).lower() in ("1", "true"):
        import support_check
        rep.add(name, "T16", *t16_result(name, support_check.checks(raw, f3, g_all, version, root)))

    # T12 other Studio: same checks that need no second run configuration
    if other:
        osd, over = other
        outo = os.path.join(work, name + ".other")
        rco, logo, so, reso = slice_once(osd, f3, outo)
        ok = rco == 0 and reso and reso.get("return_code") == 0 and len(gcode_files(outo)) == nplates
        detail = "file built for %s sliced in %s: rc=%s %s" % (job.studio, over, rco, reso and reso.get("error_string"))
        if ok:
            res_o = [H.check_filaments_result(sp, {s for s, _a, _b in H.part_ranges(raw, root, read_mesh, k)}, ids, H.support_slots(raw))
                     for k, sp in enumerate(reso.get("sliced_plates", []), 1)]
            ok = all(x for x, _ in res_o) and len(res_o) == nplates
            detail += "; " + " | ".join(d for _, d in res_o)
        rep.add(name, "T12", ok, detail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--studio-dir", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--other-studio-dir")
    ap.add_argument("--other-version")
    ap.add_argument("--jobs", nargs="*")
    ap.add_argument("--build-version", help="build every job for this Studio version (2.9.2) instead of the job's own")
    ap.add_argument("--report")
    ap.add_argument("--work")
    a = ap.parse_args()
    jobs = a.jobs or H.list_examples(paths=True)
    work = os.path.abspath(a.work) if a.work else tempfile.mkdtemp(prefix="studio_slice_")
    os.makedirs(work, exist_ok=True)
    rep = Report(a.version)
    other = (a.other_studio_dir, a.other_version) if a.other_studio_dir else None
    for j in jobs:
        if os.path.basename(j)[:-5] in NEEDS_292 and not H._at_least(a.version, (2, 9, 2)):
            print("== %s: skipped, it uses a function that is new in Studio 2.9.2" % os.path.basename(j)[:-5])
            continue
        check_job(j, a.studio_dir, a.version, work, rep, other, a.build_version)
    bad = rep.failed()
    print("\n%d checks, %d failed, %d recorded (not graded)" % (len(rep.graded()), len(bad), len(rep.rows) - len(rep.graded())))
    if a.report:
        json.dump({"studio": a.version, "build": a.build_version or "job default (2.9.2)", "rows": rep.rows}, open(a.report, "w"), indent=1)
    return 1 if bad or not rep.graded() else 0                     # a run that checked nothing is not a pass


if __name__ == "__main__":
    sys.exit(main())
