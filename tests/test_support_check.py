"""The support G-code grader (tests/support_check.py) on the head's sample: tests/data/support_sample.gcode, cut from the slice of
tests/jobs/support_t7.toml (mesh examples/data/shelf.stl). G1-G6 pass on the sample; edited copies fail the right check (G2, G3, G5, G6).
Also the T2 allow dict of tests/studio_slice.py (path z2). Paths (z), (z2). Run: python3 -I tests/test_support_check.py"""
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
    # G6: the support moved outside the overhang box (X + 100 on every support move)
    def shift(ln, st):
        if st["feature"] in ("Support", "Support interface", "Support transition") and re.match(r"G[0-3] ", ln) and " X" in ln:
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
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
