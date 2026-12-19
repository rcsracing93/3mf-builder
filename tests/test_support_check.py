"""The support G-code grader (tests/support_check.py) on the head's sample: tests/data/support_sample.gcode, cut from the slice of
tests/jobs/support_t7.toml (mesh examples/data/shelf.stl). G1-G6 pass on the sample; edited copies fail the right check (G2, G3, G5, G6).
Also the T2 allow dict of tests/studio_slice.py (path z2), and the NOTE-P10 harness fixes: an interface line across the overhang box (z3),
the probe jobs built for each Studio version (z4), support slots in T7 and T8 (z5);
NOTE-P11/P12: the T14 known failures support_t2 and support_t6 only (z6); NOTE-P13: the G2 bottom gap and bottom 0 (z7);
B3: the boxes follow the printer's extruder_offset (z8). Run: python3 -I tests/test_support_check.py"""
import os, re, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, HERE)
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import studio_detect             # noqa: E402
studio_detect.detect = lambda: None             # no test reads the real Studio
from bambu3mf import package, validate          # noqa: E402
from bambu3mf.job import load_job, tomllib      # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


JOB = os.path.join(HERE, "jobs", "support_t7.toml")
SAMPLE = os.path.join(HERE, "data", "support_sample.gcode")
tmp = tempfile.mkdtemp()


def edited(name, fn):
    """A copy of the sample, each line passed through fn(line, state) -> line; state carries the current feature and Z_HEIGHT."""
    p = os.path.join(tmp, name)
    st = {"feature": "", "z": 0.0}
    with open(SAMPLE, encoding="utf-8") as fi, open(p, "w", encoding="utf-8") as fo:
        for line in fi:
            if line.startswith("; FEATURE:"):
                st["feature"] = line.split(":", 1)[1].strip()
            elif line.startswith("; Z_HEIGHT:"):
                st["z"] = float(line.split(":", 1)[1])
            fo.write(fn(line, st))
    return p


def result(res, prefix):
    return [(n, ok, d) for n, ok, d in res if n.startswith(prefix)]


try:
    import support_check
    raw = tomllib.load(open(JOB, "rb"))
    f3 = os.path.join(tmp, "t7.3mf")
    package.build(load_job(JOB), f3)
    res = support_check.checks(raw, f3, [SAMPLE], "2.9.2.62", os.path.dirname(JOB))
    for n, ok, d in res:
        print("     %s %s: %s" % ("ok  " if ok else "FAIL", n, d))
    for g in ("G1", "G2", "G3", "G4", "G5", "G6"):
        r = result(res, g)
        check("(z) %s passes on the sample" % g, len(r) == 1 and r[0][1], r)
    check("(z) G2 measures the top gap 0 under the shelf", any("top gap 0.000 mm, want 0.000" in d for n, _ok, d in result(res, "G2")), result(res, "G2"))
    check("(z) G4 sees the interface slot load (slot 2)", "interface slot 2 loaded: True" in result(res, "G4")[0][2], result(res, "G4"))

    # G3: a Support move in the interface tool
    p = edited("g3.gcode", lambda ln, st: "; FEATURE: Support\n" if ln.startswith("; FEATURE: Support interface") and st["z"] == 7.8 else ln)
    r = result(support_check.checks(raw, f3, [p], "2.9.2.62", os.path.dirname(JOB)), "G3")
    check("(z) a Support move in the interface tool fails G3", r and not r[0][1], r)
    # G2: the top interface layer moved down by one layer
    p = edited("g2.gcode", lambda ln, st: "G1 Z7.8\n" if ln == "G1 Z8\n" and st["z"] == 8.0 else ln)
    r = result(support_check.checks(raw, f3, [p], "2.9.2.62", os.path.dirname(JOB)), "G2")
    check("(z) the interface layer moved by one layer fails G2", r and not r[0][1] and "top gap 0.200 mm" in r[0][2], r)
    # G5: the prime tower lines removed (every line from "; FEATURE: Prime tower" to the next feature line)
    p = edited("g5.gcode", lambda ln, st: "" if st["feature"] == "Prime tower" else ln)
    r = result(support_check.checks(raw, f3, [p], "2.9.2.62", os.path.dirname(JOB)), "G5")
    check("(z) prime tower lines removed fail G5", r and not r[0][1], r)
    # G6: the support moved outside the overhang box (X + 100 on every support move, and on every travel, so a support line does not start
    # at an unmoved place: G6 reads the whole segment)
    def shift(ln, st):
        travel = re.match(r"G[0-3] ", ln) and not re.search(r" E\d*\.?\d", ln)
        if (st["feature"] in ("Support", "Support interface", "Support transition") or travel) and re.match(r"G[0-3] ", ln) and " X" in ln:
            return re.sub(r"X(-?\d*\.?\d+)", lambda m: "X%.3f" % (float(m.group(1)) + 100), ln, count=1)
        return ln
    p = edited("g6.gcode", shift)
    r = result(support_check.checks(raw, f3, [p], "2.9.2.62", os.path.dirname(JOB)), "G6")
    check("(z) support moved outside the box fails G6", r and not r[0][1], r)
    # no G-code: NOT CHECKED is a failure
    r = support_check.checks(raw, f3, [], "2.9.2.62")
    check("(z) no G-code: NOT CHECKED, a failure", r and not any(ok for _n, ok, _d in r), r)
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    import traceback
    traceback.print_exc()
    check("(z) ran to the end", False, "%s: %s" % (type(e).__name__, e))

try:
    # (z2) the T2 allow dict: support_t2, support_t4, support_t6 must have R43 and nothing else
    import studio_slice
    F = validate.Finding
    for job in ("support_t2", "support_t4", "support_t6"):
        ok, d = studio_slice.t2_result(job, [F("R43", "error", "plate 1", "x")])
        check("(z2) %s with R43 only: T2 passes" % job, ok, d)
        ok, d = studio_slice.t2_result(job, [])
        check("(z2) %s without R43: T2 fails" % job, not ok, d)
        ok, d = studio_slice.t2_result(job, [F("R43", "error", "plate 1", "x"), F("R42", "error", "plate 1", "y")])
        check("(z2) %s with another rule: T2 fails" % job, not ok, d)
    ok, d = studio_slice.t2_result("colors_2", [])
    check("(z2) another job with no finding: T2 passes", ok, d)
    ok, d = studio_slice.t2_result("colors_2", [F("R43", "error", "plate 1", "x")])
    check("(z2) another job with R43: T2 fails", not ok, d)
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("(z2) ran to the end", False, "%s: %s" % (type(e).__name__, e))

try:
    # (z3) NOTE-P10 1: a long interface line crosses the overhang box with both ends outside; it counts as inside (its segment)
    import support_check
    p = os.path.join(tmp, "long.gcode")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("; FEATURE: Support interface\n; LAYER_HEIGHT: 0.2\nG1 X0 Y50 Z7.8\nG1 X300 Y50 E1\nG1 X300 Y70\nG1 X0 Y70 E1\n")
    mv = support_check.parse(p)["moves"]
    box = (100.0, 40.0, 120.0, 60.0)
    check("(z3) a long interface line across the box counts as inside it", len(mv) == 2 and support_check._inside(mv[0], box), mv)
    check("(z3) a long line beside the box does not", len(mv) == 2 and not support_check._inside(mv[1], box), mv)
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("(z3) ran to the end", False, "%s: %s" % (type(e).__name__, e))

try:
    # (z4) NOTE-P10 2: the CI support probe step builds each probe job for the row's Studio (--build-version); the probe jobs have no
    # studio line, so retarget() must add one. Built for every builder version, T2 still holds (R43 only for t2, t4, t6).
    import studio_slice
    for ver, tag in (("2.8.2", "2.8.2.61"), ("2.9.1", "2.9.1.70"), ("2.9.2", "2.9.2.62")):
        for job in ("support_t2", "support_t3", "support_t4", "support_t6"):
            d = os.path.join(tmp, "z4_" + ver)
            os.makedirs(d, exist_ok=True)
            j = studio_slice.retarget(os.path.join(HERE, "jobs", job + ".toml"), ver, d)
            lj = load_job(j)
            f3 = os.path.join(d, job + ".3mf")
            package.build(lj, f3)
            ok, det = studio_slice.t2_result(job, validate.validate(f3, mode="strict", privacy=True).findings)
            check("(z4) %s built for %s: studio %s, T2 passes" % (job, ver, lj.studio), lj.studio == tag and ok, "%s %s" % (lj.studio, det))
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("(z4) ran to the end", False, "%s: %s" % (type(e).__name__, e))

try:
    # (z6) NOTE-P11 1, NOTE-P12: T14 known failure for support_t2 and support_t6 only (DECISIONS 147); every other job keeps T14
    import studio_slice
    out_box, box = (166.9, 217.6, 190.5, 243.7), (165.0, 220.7, 189.0, 244.7)
    ok, d = studio_slice.t14_result("support_t7", out_box, box)
    check("(z6) an unlisted job with the tower outside the box fails T14", not ok, d)
    for nm in ("support_t2", "support_t6"):              # NOTE-P12: support_t6 is the same case as support_t2
        ok, d = studio_slice.t14_result(nm, out_box, box)
        check("(z6) %s with the tower outside the box: T14 passes as a known failure, with the reason" % nm,
              ok and "KNOWN FAILURE" in d and "DECISIONS 147" in d, d)
        ok, d = studio_slice.t14_result(nm, out_box, None)
        check("(z6) %s with no reserved box still fails T14" % nm, not ok, d)
    ok, d = studio_slice.t14_result("colors_2", (166.0, 221.0, 188.0, 244.0), box)
    check("(z6) a tower inside the box passes T14", ok and "KNOWN" not in d, d)
    check("(z6) support_t2 and support_t6 are the only T14 allow entries, with the same reason",
          set(studio_slice.T14_KNOWN) == {"support_t2", "support_t6"} and len(set(studio_slice.T14_KNOWN.values())) == 1,
          studio_slice.T14_KNOWN)
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("(z6) ran to the end", False, "%s: %s" % (type(e).__name__, e))

try:
    # (z7) NOTE-P13 fix 1: G2 bottom gap uses only support moves that stand on the face (bottom z - height at or above the face).
    # support_t4 real G-code: a Support move at z 3.13 (layer 0.267) beside the face (it starts at the face box edge, x 138) has its
    # bottom 2.863 below the face top 3.00; the interface over the face starts at z 3.40 (height 0.20): the gap is 0.200, not -0.134
    import support_check
    p = os.path.join(tmp, "beside.gcode")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("; FEATURE: Support\n; LAYER_HEIGHT: 0.267\nG1 X138 Y126 Z3.134\nG1 X145 Y126 E1\n"
                 "; FEATURE: Support interface\n; LAYER_HEIGHT: 0.2\nG1 X126 Y124 Z3.4\nG1 X137 Y124 E1\n")
    mv = support_check.parse(p)["moves"]
    face = (125.0, 122.0, 138.0, 130.0)
    check("(z7) the beside move touches the face box (as in the real G-code)", len(mv) == 2 and support_check._inside(mv[0], face), mv)
    got = support_check.bottom_gap(mv, face, 3.00, 6.0)
    check("(z7) a support move beside the face (bottom below it) is not on it: bottom gap 0.200, not -0.134",
          got is not None and abs(got - 0.200) <= support_check.TOL, got)
    check("(z7) only the move beside the face: NOT CHECKED (None)", support_check.bottom_gap(mv[:1], face, 3.00, 6.0) is None,
          support_check.bottom_gap(mv[:1], face, 3.00, 6.0))
    # NOTE-P13 fix 2 (DECISIONS 155): bottom gap 0 with a top gap above 0 prints as the top gap on every Studio 2.8.2 to 2.9.2.65
    for v in ("2.8.2.61", "2.9.1.70", "2.9.2", "2.9.2.62", "2.9.2.65"):
        check("(z7) bottom 0 uses the top gap on %s" % v, support_check._old_bottom(v) is True, support_check._old_bottom(v))
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("(z7) ran to the end", False, "%s: %s" % (type(e).__name__, e))

try:
    # (z8) B3: Studio writes G-code positions minus the printer's extruder_offset (P1S: 0x2), so the boxes of G2 and G6 must move with it.
    # Real G-code: support_t4, CI, Studio 2.9.2.62
    import support_check
    jp = os.path.join(HERE, "jobs", "support_t4.toml")
    g4 = os.path.join(HERE, "data", "support_t4_292.gcode")
    f3 = os.path.join(tmp, "t4.3mf")
    package.build(load_job(jp), f3)
    seen, real = [], support_check.faces
    support_check.faces = lambda *a: seen.append(real(*a)) or seen[-1]          # the boxes checks() works with
    try:
        res = support_check.checks(tomllib.load(open(jp, "rb")), f3, [g4], "2.9.2.62", os.path.dirname(jp))
    finally:
        support_check.faces = real
    check("(z8) support_t4: G1 to G6 pass on the real G-code", res and all(ok for _n, ok, _d in res), res)
    (zov, box), = seen[0][0][1]
    ys = [y for m in support_check.parse(g4)["moves"] if m[0] in support_check.SUPPORT and m[4] <= zov for y in (m[3], m[7])]
    mid, want = (min(ys) + max(ys)) / 2, (box[1] + box[3]) / 2
    check("(z8) support_t4: the support below the overhang and the G2 box have the same Y centre (0.5 mm)", abs(mid - want) <= 0.5,
          "support %.3f, box %.3f" % (mid, want))
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("(z8) ran to the end", False, "%s: %s" % (type(e).__name__, e))

try:
    # (z5) NOTE-P10 3: T7 and T8 count the job's support slots as used (example support_interface: the interface slot 2)
    import harness as H
    si = tomllib.load(open(os.path.join(ROOT, "examples", "support_interface.toml"), "rb"))
    check("(z5) support_interface: support slots {2}", H.support_slots(si) == {2}, H.support_slots(si))
    t3 = tomllib.load(open(os.path.join(HERE, "jobs", "support_t3.toml"), "rb"))
    check("(z5) support_t3 (support on, no support slot): none", H.support_slots(t3) == set(), H.support_slots(t3))
    off = {"settings": {"support_interface_filament": 2}}
    check("(z5) a support slot with support off: none", H.support_slots(off) == set(), H.support_slots(off))
    both = {"filaments": [{"id": 1, "main_used_g": 5.0}, {"id": 2, "main_used_g": 0.0}]}
    ok, d = H.check_filaments_result(both, {1}, {}, {2})
    check("(z5) T7: slot 2 used for the interface only passes", ok, d)
    ok, d = H.check_filaments_result({"filaments": [{"id": 1, "main_used_g": 5.0}]}, {1}, {}, {2})
    check("(z5) T7: the interface slot unused fails", not ok, d)
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("(z5) ran to the end", False, "%s: %s" % (type(e).__name__, e))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
