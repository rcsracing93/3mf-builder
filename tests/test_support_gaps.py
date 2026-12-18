"""Support gaps at load level: recipes.effective_gap (the gap table below), lint rule 7 (bottom gap 0 prints as the top gap on every Studio,
DECISIONS 155; the hybrid note) and job.studio_installed. Paths (l), (m), (n). Run: python3 -I tests/test_support_gaps.py"""
import math, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import studio_detect             # noqa: E402
studio_detect.detect = lambda: None             # replaced per case below; no test reads the real Studio
from bambu3mf import package, recipes, summary  # noqa: E402
from bambu3mf.job import load_job, JobError     # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


# (l) the gap table from Slicing.cpp [S10], std::round(gap / layer + 0.0001) x layer: rows = gap set, columns = layer height, cell =
# printed gap with rounding.
# DECISIONS 137 (measured, T6): a gap above 0 never rounds below one layer. So each 0.00 cell of the table (gap above 0) is read as the
# layer height: 42 of the 120 cells change; every other cell is as in the table (REVIEW-P0 fix 4).
COLS = (0.12, 0.16, 0.20, 0.24, 0.28, 0.30, 0.32, 0.36, 0.40, 0.42, 0.48, 0.56)
TABLE = {
    0.08: (0.12, 0.16, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    0.10: (0.12, 0.16, 0.20, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    0.12: (0.12, 0.16, 0.20, 0.24, 0, 0, 0, 0, 0, 0, 0, 0),
    0.15: (0.12, 0.16, 0.20, 0.24, 0.28, 0.30, 0, 0, 0, 0, 0, 0),
    0.16: (0.12, 0.16, 0.20, 0.24, 0.28, 0.30, 0.32, 0, 0, 0, 0, 0),
    0.20: (0.24, 0.16, 0.20, 0.24, 0.28, 0.30, 0.32, 0.36, 0.40, 0, 0, 0),
    0.24: (0.24, 0.32, 0.20, 0.24, 0.28, 0.30, 0.32, 0.36, 0.40, 0.42, 0.48, 0),
    0.28: (0.24, 0.32, 0.20, 0.24, 0.28, 0.30, 0.32, 0.36, 0.40, 0.42, 0.48, 0.56),
    0.30: (0.36, 0.32, 0.40, 0.24, 0.28, 0.30, 0.32, 0.36, 0.40, 0.42, 0.48, 0.56),
    0.34: (0.36, 0.32, 0.40, 0.24, 0.28, 0.30, 0.32, 0.36, 0.40, 0.42, 0.48, 0.56),
}
changed = 0
cells = 0
for gap, row in sorted(TABLE.items()):
    for layer, cell in zip(COLS, row):
        want = cell if cell else layer                  # DECISIONS 137: at least one layer
        changed += 0 if cell else 1
        cells += 1
        got = recipes.effective_gap(gap, layer, True) if hasattr(recipes, "effective_gap") else None
        check("(l) gap %.2f at layer %.2f prints as %.2f" % (gap, layer, want), got is not None and abs(got - want) < 1e-9, got)
check("(l) 120 cells, 42 read as one layer (DECISIONS 137)", cells == 120 and changed == 42, (cells, changed))
if hasattr(recipes, "effective_gap"):
    for gap, layer in ((0.24, 0.20), (0.08, 0.20), (0.30, 0.12), (0, 0.20)):
        check("(l) rounds false: %.2f at %.2f stays %.2f" % (gap, layer, gap), recipes.effective_gap(gap, layer, False) == gap)
    check("(l) tie 0.30 at 0.20 -> 0.40 (floor(x + 0.5); Python round() gives 0.20)", abs(recipes.effective_gap(0.30, 0.20, True) - 0.40) < 1e-9
          and abs(round(0.30 / 0.20) * 0.20 - 0.20) < 1e-9)
    check("(l) tie 0.30 at 0.12 -> 0.36 (round() gives 0.24)", abs(recipes.effective_gap(0.30, 0.12, True) - 0.36) < 1e-9)
    # real ties after the 0.0001 epsilon (x + eps is exactly k + 0.5; found by H/find_tie.py): std::round and floor(x + 0.5) go up,
    # Python round(x + 0.0001) goes to the even number below, so an implementation with round() fails these two
    for gap, layer, up, even in ((0.199992, 0.08, 0.24, 0.16), (0.299988, 0.12, 0.36, 0.24)):
        x = gap / layer + 0.0001
        check("(l) exact tie %g at %.2f -> %.2f, not %.2f" % (gap, layer, up, even),
              abs(recipes.effective_gap(gap, layer, True) - up) < 1e-9 and abs(round(x) * layer - even) < 1e-9, recipes.effective_gap(gap, layer, True))
    check("(l) gap 0 stays 0 with rounds true", recipes.effective_gap(0, 0.20, True) == 0)
else:
    check("(l) recipes.effective_gap exists", False)

# (m), (n): jobs
SHELF = os.path.join(ROOT, "examples", "data", "shelf.stl")
tmp = tempfile.mkdtemp()
n = [0]


def run(top, settings, detected, recipe=""):
    """Build a one-PLA shelf job with detect() stubbed to `detected`. Returns (problems or None, summary text, job)."""
    n[0] += 1
    p = os.path.join(tmp, "j%d.toml" % n[0])
    open(p, "w").write('%sprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n%s\n[settings]\n%s\n'
                       '[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#808080"\n'
                       '[[object]]\nname = "Shelf"\n[[object.part]]\nmesh = "%s"\n' % (top, recipe, settings, SHELF))
    calls = []
    studio_detect.detect = lambda: calls.append(1) or detected
    try:
        j = load_job(p)
        s = package.build(j, os.path.join(tmp, "j%d.3mf" % n[0]))
    except JobError as e:
        return " | ".join(e.problems), "", None, len(calls)
    return None, summary.format_summary(j, s), j, len(calls)


def bottom_lines(txt):
    return [ln for ln in txt.splitlines() if "support_bottom_z_distance = 0" in ln]


B0 = "enable_support = true\nsupport_top_z_distance = 0.20\nsupport_bottom_z_distance = 0\n"
# DECISIONS 155 (NOTE-P13): bottom 0 with a top gap above 0 prints as the top gap on every Studio 2.8.2 to 2.9.2 build 65 (real G-code),
# so the line is the same whatever Studio is installed
LINE = 'lint: support_bottom_z_distance = 0 prints as the top gap (0.20 mm) in every Studio from 2.8.2 to 2.9.2 build 65, not as "no gap".'
try:
    err, txt, j, calls = run("", B0, "2.9.2.62")
    check("(m) installed 2.9.2.62: builds", err is None, err)
    check("(m) installed 2.9.2.62: the top gap line", LINE in txt and len(bottom_lines(txt)) == 1, bottom_lines(txt) or txt[-600:])
    check("(m) job.studio_installed is the detected version", j is not None and getattr(j, "studio_installed", None) == "2.9.2.62",
          getattr(j, "studio_installed", None))
    check("(m) detect() is called once", calls == 1, calls)
    err, txt, j, calls = run("", B0, "2.9.2.65")
    check("(m) installed 2.9.2.65: the same line (DECISIONS 155)", err is None and LINE in txt and len(bottom_lines(txt)) == 1, err or bottom_lines(txt))
    err, txt, j, calls = run("", B0, None)
    check("(m) no Studio found: the same line", err is None and LINE in txt and len(bottom_lines(txt)) == 1, err or bottom_lines(txt))
    err, txt, j, calls = run("", B0, "2.8.2.61")
    check("(m) installed 2.8.2.61: the same line", err is None and LINE in txt and len(bottom_lines(txt)) == 1, err or bottom_lines(txt))
    err, txt, j, calls = run('studio = "2.9.2"\n', B0, "2.9.2.65")
    check("(m) pinned studio = 2.9.2, installed 2.9.2.65: the same line", err is None and LINE in txt, err or bottom_lines(txt))
    check("(m) pinned job: detect() still called once", calls == 1 and getattr(j, "studio_installed", None) == "2.9.2.65",
          (calls, getattr(j, "studio_installed", None)))
    err, txt, j, calls = run('studio = "2.9.2"\n', B0, "2.9.2.62")
    check("(m) pinned studio = 2.9.2, installed 2.9.2.62: the same line", err is None and LINE in txt, err or bottom_lines(txt))
    err, txt, j, calls = run("", "enable_support = true\nsupport_top_z_distance = 0.20\nsupport_bottom_z_distance = -0.1\n", "2.9.2.65")
    check("(m) negative bottom gap: no bottom-0 line (kept as it is)", not bottom_lines(txt), bottom_lines(txt))
    err, txt, j, calls = run("", "enable_support = true\nsupport_top_z_distance = 0\nsupport_bottom_z_distance = 0\n", "2.9.2.62")
    check("(m) top 0 and bottom 0: no line", err is None and not bottom_lines(txt), err or bottom_lines(txt))
    err, txt, j, calls = run("", B0.replace("enable_support = true", "enable_support = false"), "2.9.2.62")
    check("(m) support off: no line", err is None and not bottom_lines(txt), err or bottom_lines(txt))
    check("(m) no 4-part version number in the line (privacy scan reads it as an IP address)", "2.9.2.6" not in "\n".join(bottom_lines(txt) + [LINE]))

    # (n) the hybrid note
    HYB = "lint: top support gap 0 with tree support: Studio prints tree hybrid, not organic."
    err, txt, j, calls = run("", 'enable_support = true\nsupport_type = "tree(auto)"\nsupport_style = "default"\nsupport_top_z_distance = 0\n', "2.9.2.62")
    check("(n) no recipe, tree, top Z 0, style default: the hybrid note", err is None and txt.count(HYB) == 1, err or txt[-600:])
    err, txt, j, calls = run("", 'enable_support = true\nsupport_type = "tree(auto)"\nsupport_style = "tree_organic"\nsupport_top_z_distance = 0\n', "2.9.2.62")
    check("(n) style tree_organic set: no note", err is None and HYB not in txt, err)
    err, txt, j, calls = run("", 'enable_support = true\nsupport_type = "normal(auto)"\nsupport_top_z_distance = 0\n', "2.9.2.62")
    check("(n) normal support: no note", err is None and HYB not in txt, err)
    err, txt, j, calls = run("", "support_top_z_distance = 0\n", "2.9.2.62", 'recipe = "support-tree"\n')
    check("(n) support-tree with a top 0 override: no note (a recipe job)", err is None and HYB not in txt, err)
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("test ran to the end", False, "%s: %s" % (type(e).__name__, e))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
