"""The slim skill zip for claude.ai (3mf-builder-skill-slim.zip): under 200 files, and it works on its own.
Unpacks it with an empty HOME, builds and validates each example in it and runs --list. Run: python3 -I tests/test_slim_skill.py"""
import os, re, subprocess, sys, tempfile, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIMIT = 200                                                    # claude.ai refuses a skill with more files
TOP = "3mf-builder/"
fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:600]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


with tempfile.TemporaryDirectory() as tmp:
    home, out = os.path.join(tmp, "home"), os.path.join(tmp, "out")
    os.makedirs(home)
    os.makedirs(out)
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "make_release.py"), "--out", tmp], capture_output=True, text=True)
    path = os.path.join(tmp, "3mf-builder-skill-slim.zip")
    check("make_release writes the slim zip", r.returncode == 0 and os.path.exists(path), r.stdout + r.stderr)
    if fails:
        sys.exit(1)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        skill = z.read(TOP + "SKILL.md").decode("utf-8") if TOP + "SKILL.md" in names else ""
        text = skill + "".join(z.read(n).decode("utf-8") for n in names if n.startswith(TOP + "references/"))
        z.extractall(tmp, [n for n in names if n != TOP + "SKILL.md"])         # no script reads it; some sandboxes refuse to write one
    check("SKILL.md is at the top", skill.startswith("---\nname: 3mf-builder\n"))
    check("under %d files (%d)" % (LIMIT, len(names)), len(names) < LIMIT)
    bad = [n for n in names if re.search(r"/(docs|tests|evals|tools|__pycache__)/|/(make_release|gen_bambu_options|vendor_profiles)\.py$", n)]
    check("no docs, tests or generators", not bad, bad)
    # shortcut: docs/ and the generator are left out, though SKILL.md and studio-format.md name one each; both are for developers
    gone = [p for p in re.findall(r"`((?:scripts|references|examples)/[A-Za-z0-9_./-]+)`", text) if TOP + p.rstrip("/.") not in names and p != "scripts/gen_bambu_options.py"]
    check("every file that SKILL.md and the references name is in it", not gone, gone)

    R = os.path.join(tmp, "3mf-builder")
    presets = [n for n in names if n.endswith("/profiles.zip")]
    check("one profiles.zip", len(presets) == 1, presets)
    # an empty HOME: no Studio data folder. The presets are named, so an installed Studio app does not decide the result
    env = {"HOME": home, "USERPROFILE": home, "PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
           "BAMBU_STUDIO_PROFILES": os.path.join(tmp, *presets[0].split("/")) if presets else ""}

    def run(script, *args):
        return subprocess.run([sys.executable, "-I", os.path.join(R, "scripts", script)] + list(args), capture_output=True, text=True, env=env, cwd=home)

    examples = sorted(n for n in names if re.match(TOP + r"examples/[^/]+\.toml$", n))
    check("a few examples (%d)" % len(examples), 1 <= len(examples) <= 12)
    for n in examples:
        f = os.path.join(out, os.path.basename(n)[:-5] + ".3mf")
        b = run("build_bambu_3mf.py", os.path.join(tmp, *n.split("/")), "--out", f)
        check("%s builds" % os.path.basename(n), b.returncode == 0 and os.path.exists(f), b.stdout + b.stderr)
        v = run("validate_bambu_3mf.py", f)
        check("   and validates clean", "0 error(s), 0 warning(s)" in v.stdout, v.stdout + v.stderr)
        s = run("sanitize_3mf.py", f, f[:-4] + "-clean.3mf")
        check("   and goes through the sanitizer", s.returncode == 0, s.stdout + s.stderr)
    li = run("build_bambu_3mf.py", "--list", "printer")
    check("--list printer names the P1S", li.returncode == 0 and "Bambu Lab P1S 0.4 nozzle" in li.stdout, li.stdout + li.stderr)

print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
