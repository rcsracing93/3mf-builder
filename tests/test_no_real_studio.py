"""No test reads the real Studio (NOTE-P8 item 3, DECISIONS 140): tests/run_all.py starts every test through tests/stub_run.py, which
sets studio_detect.detect to return None before the test runs. A test that needs a version sets its own value. Run through run_all;
run alone on a computer with Bambu Studio installed, this test fails (that is the red case). Run: python3 tests/run_all.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from bambu3mf import studio_detect, userpresets  # noqa: E402
from bambu3mf.job import load_job              # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


v = studio_detect.detect()
check("studio_detect.detect() gives None under the test runner (the real Studio is not read)", v is None, v)
j = load_job(os.path.join(ROOT, "examples", "single_p1s.toml"))
check("a job loaded under the runner has studio_installed None", getattr(j, "studio_installed", "unset") is None, getattr(j, "studio_installed", "unset"))
check("the presets are the bundled ones (no installed Studio is read)", j.profiles.dir == os.path.join(ROOT, "studio", "2.9.2.62", "profiles.zip"), j.profiles.dir)
studio_detect.detect = lambda: "2.9.2.65"        # a test that needs a version sets its own value
j = load_job(os.path.join(ROOT, "examples", "single_p1s.toml"))
check("a test's own value wins over the runner's stub", j.studio_installed == "2.9.2.65", j.studio_installed)

path, how = userpresets.source()
check("the user preset folder is an empty one of the runner, not Studio's", how == userpresets.ENV_VAR and os.path.isdir(path) and not os.listdir(path), (path, how))

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
