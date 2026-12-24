#!/usr/bin/env python3
"""CI (no Studio needed): what the workflows run exists, the job files for the printers no one here owns build, a file built for 2.9.2 is
graded fairly in Studio 2.9.1, a slice run that checked nothing fails, and the tracked tree holds no Studio output.
GitHub itself reports a workflow it cannot parse. Run: python3 -I tests/test_ci_workflows.py"""
import contextlib, io, os, re, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, H)
import harness, studio_slice  # noqa: E402
from bambu3mf import package, validate, versions  # noqa: E402
from bambu3mf.job import load_job  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


# ---- the workflows
friends = set()
for fn in ("tests.yml", "studio.yml"):
    with open(os.path.join(ROOT, ".github", "workflows", fn), encoding="utf-8") as fh:
        text = fh.read()
    named = set(re.findall(r"tests/[A-Za-z0-9_/]+\.(?:py|toml)", text))
    gone = sorted(n for n in named if not os.path.exists(os.path.join(ROOT, n)))
    check("%s: every script and job it runs exists (%d)" % (fn, len(named)), named and not gone, gone)
    friends |= {n for n in named if "/friend_" in n}
    loose = [ln for ln in text.split("\n") if "actions/upload-artifact" in ln and not re.search(r"@[0-9a-f]{40} # v\d", ln)]
    check("%s: upload-artifact is pinned to a commit" % fn, not loose, loose)

# ---- one PLA job for each printer no one here owns
check("the P2S, H2C, H3C, P3C and H2D have a job", {f[len("tests/jobs/friend_"):-5] for f in friends} == {"p2s", "h2c", "h3c", "p3c", "h2d"}, friends)
with tempfile.TemporaryDirectory() as tmp:
    for f in sorted(friends):
        name = os.path.basename(f)[:-5]
        out = os.path.join(tmp, name + ".3mf")
        package.build(load_job(os.path.join(ROOT, f)), out)
        ok, detail = studio_slice.t2_result(name, validate.validate(out, privacy=True).findings)
        check("%s builds, and the validator finds only what is expected" % name, ok, detail)

    # ---- the older row
    written = dict({k: "1" for k in harness.NEW_IN_292}, wall_loops="2")
    check("Studio 2.9.1 does not print the options that are new in 2.9.2: not a failure", harness.compare_config(written, {"wall_loops": "2"}, {}, 1, "2.9.1") == ([], []))
    check("Studio 2.9.2 must print them", set(harness.compare_config(written, {"wall_loops": "2"}, {}, 1, "2.9.2")[1]) == harness.NEW_IN_292)
    check("the builder's warning and the grader know the same new options", versions.NEW_IN_292 == harness.NEW_IN_292)
    check("T6 is graded in Studio 2.9.2, recorded in 2.9.1", studio_slice.is_graded("T6", "single_p1s", "2.9.2") and not studio_slice.is_graded("T6", "single_p1s", "2.9.1"))
    check("T5 is recorded for the five friend jobs, graded for every other job",
          studio_slice.T5_RECORD == {os.path.basename(f)[:-5] for f in friends} and not studio_slice.is_graded("T5", "friend_h2c", "2.9.2")
          and studio_slice.is_graded("T5", "single_p1s", "2.9.1"))
    check("every other check of a friend job is graded", all(studio_slice.is_graded(t, "friend_h2c", "2.9.2") for t in ("T1", "T2", "T3", "T4", "T6", "T7", "T8")))
    rep, said = studio_slice.Report("2.9.1"), io.StringIO()
    with contextlib.redirect_stdout(said):
        rep.add("friend_h2c", "T5", False, "3 differ")
        rep.add("single_p1s", "T6", True, "0 keys")
    check("a recorded result says RECORDED, never PASS or FAIL", said.getvalue().count("RECORDED") == 2 and "PASS" not in said.getvalue() and "FAIL" not in said.getvalue(), said.getvalue())
    check("the report marks it", all(r["recorded"] for r in rep.rows), rep.rows)
    check("a recorded result alone does not fail the run, and is not a check that passed", rep.failed() == [] and rep.graded() == [])
    with contextlib.redirect_stdout(said):
        rep.add("j", "T3", False)
    check("a graded failure still fails the run", [r["test"] for r in rep.failed()] == ["T3"] and len(rep.graded()) == 1)
    check("the examples the older row skips exist", studio_slice.NEEDS_292 <= {e[:-5] for e in harness.list_examples()})
    r = subprocess.run([sys.executable, "-I", os.path.join(H, "studio_slice.py"), "--studio-dir", tmp, "--version", "2.9.1", "--work", tmp,
                        "--jobs", os.path.join(ROOT, "examples", "effect_plate.toml")], capture_output=True, text=True)
    check("a slice run that checked nothing exits 1", r.returncode == 1 and "skipped" in r.stdout and "0 checks" in r.stdout, r.stdout + r.stderr)

# ---- the repository tree
TOP = {".claude-plugin", ".github", ".gitignore", "CHANGELOG.md", "CONTRIBUTING.md", "docs", "evals", "examples", "LICENSE",
       "NOTICE", "README.md", "references", "scripts", "SKILL.md", "studio", "tests", "tools"}
try:
    r = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True, timeout=60)
    files = [f for f in r.stdout.split("\n") if f] if r.returncode == 0 else []
except (OSError, subprocess.SubprocessError):
    files = []
if not files:
    print("skip tree check: not a git checkout")
else:
    top = {f.split("/")[0] for f in files}
    check("tracked top level: only the known entries", top <= TOP, sorted(top - TOP))
    stray = [f for f in files if os.path.basename(f) == "result.json" or ("/" not in f and f.endswith((".3mf", ".gcode", ".json")))]
    check("no Studio output tracked", not stray, stray)

print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
