"""The trimmed release behaves like the repo. Run: python3 -I tests/test_release_roundtrip.py [-j N]
Unpacks the skill zip into a temp folder and:
  - builds every example from there, validates each (strict), and requires the same bytes as a build from the repo,
  - runs patch mode from there (one key changed), validates it (strict), and requires the same bytes as the repo's patch,
  - compares --list output.
The builds and patches run N at a time (default: the CPU count)."""
import os, subprocess, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
ENV = dict(os.environ, SOURCE_DATE_EPOCH="1700000000")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from compare_release import job_copy, needs, list_examples  # noqa: E402
from bambu3mf.profiles import STUDIO_VERSIONS as VERS_FULL  # noqa: E402
import pool  # noqa: E402
VERS = [".".join(v.split(".")[:3]) for v in VERS_FULL]
N = pool.jobs(sys.argv[1:])
fails = []


def run(*a):
    tree = os.path.dirname(os.path.dirname(a[0]))                    # each tree with its own presets: the release must carry them
    env = dict(ENV, BAMBU_STUDIO_PROFILES=os.path.join(tree, "studio", VERS_FULL[-1], "profiles.zip"))
    return subprocess.run([sys.executable, "-I", *a], capture_output=True, text=True, env=env, cwd=tempfile.gettempdir())


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:600]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


with tempfile.TemporaryDirectory() as tmp:
    rel = os.path.join(tmp, "rel"); un = os.path.join(tmp, "un"); outd = os.path.join(tmp, "out")
    for d in (rel, un, outd):
        os.makedirs(d)
    r = run(os.path.join(ROOT, "scripts", "make_release.py"), "--out", rel)
    check("release builds", r.returncode == 0, r.stderr)
    R = os.path.join(un, "3mf-builder")
    with zipfile.ZipFile(os.path.join(rel, "3mf-builder-skill.zip")) as z:
        names = z.namelist()
        check("SKILL.md at top", "3mf-builder/SKILL.md" in names)
        check("the presets are in the release", "3mf-builder/studio/%s/profiles.zip" % VERS_FULL[-1] in names)
        z.extractall(un, [n for n in names if not n.endswith("/SKILL.md")])     # no script reads it; some sandboxes refuse to write one
    examples = list_examples()
    check("examples found", len(examples) >= 10)

    def build_pair(item):
        ver, ex = item
        a = os.path.join(outd, "repo_%s_%s.3mf" % (ver, ex[:-5])); b = os.path.join(outd, "rel_%s_%s.3mf" % (ver, ex[:-5]))
        # both builds run from a job copy inside their own tree so relative mesh paths resolve the same way
        ja, jb = job_copy(ROOT, ex, ver), job_copy(R, ex, ver)
        try:
            ra = run(os.path.join(ROOT, "scripts", "build_bambu_3mf.py"), ja, "--out", a, "--no-summary")
            rb = run(os.path.join(R, "scripts", "build_bambu_3mf.py"), jb, "--out", b, "--no-summary")
        finally:
            os.remove(ja); os.remove(jb)
        v = run(os.path.join(R, "scripts", "validate_bambu_3mf.py"), b) if rb.returncode == 0 and os.path.exists(b) else None
        return ver, ex, a, b, ra, rb, v

    pairs = [(ver, ex) for ver in VERS for ex in examples if needs(os.path.join(ROOT, "examples", ex), ver)]
    check("build pairs: %d" % len(pairs), len(pairs) >= len(examples))
    for ver, ex, a, b, ra, rb, v in pool.run(build_pair, pairs, N):
        name = "%s %s" % (ex, ver)
        check("%s builds from release" % name, ra.returncode == 0 and rb.returncode == 0, ra.stderr + rb.stderr + rb.stdout)
        if v is not None:
            check("%s validation (release): no error, no warning" % name, "0 error(s), 0 warning(s)" in v.stdout, v.stdout + v.stderr)
            check("%s same bytes as repo build" % name, ra.returncode == 0 and open(a, "rb").read() == open(b, "rb").read())

    # patch mode from the release, per version: the input is the repo build of colors_4 for that version
    def patch_pair(ver):
        src = os.path.join(outd, "repo_%s_colors_4.3mf" % ver)
        res = []
        for side, tree in (("repo", ROOT), ("rel", R)):
            d = os.path.join(tmp, "patch_%s_%s" % (side, ver))
            os.makedirs(d)
            pj, out = os.path.join(d, "patch.toml"), os.path.join(d, "patched.3mf")      # same names on both sides
            with open(pj, "w") as fh:
                fh.write('patch = "%s"\noutput = "%s"\n[settings]\nwall_loops = 4\n' % (src, out))
            res.append((run(os.path.join(tree, "scripts", "build_bambu_3mf.py"), pj, "--no-summary"), out))
        v = run(os.path.join(R, "scripts", "validate_bambu_3mf.py"), res[1][1]) if os.path.exists(res[1][1]) else None
        return ver, res, v

    for ver, ((ra, a), (rb, b)), v in pool.run(patch_pair, VERS, N):
        check("patch %s runs from the release and from the repo" % ver, ra.returncode == 0 and rb.returncode == 0 and os.path.exists(b),
              (ra.stdout + ra.stderr + rb.stdout + rb.stderr)[-600:])
        if v is not None:
            check("patch %s validation (release): no error, no warning" % ver, "0 error(s), 0 warning(s)" in v.stdout, v.stdout + v.stderr)
            check("patch %s same bytes as the repo patch" % ver, os.path.exists(a) and open(a, "rb").read() == open(b, "rb").read())

    for kind in ("printer", "process", "filament"):
        for ver in VERS:
            args = ["--list", kind] + (["--printer", "Bambu Lab P1S 0.4 nozzle"] if kind != "printer" else [])
            ra = run(os.path.join(ROOT, "scripts", "build_bambu_3mf.py"), *args)
            rb = run(os.path.join(R, "scripts", "build_bambu_3mf.py"), *args)
            check("--list %s %s same" % (kind, ver), ra.returncode == 0 and ra.stdout == rb.stdout and len(ra.stdout) > 50, rb.stderr)

sys.exit(1 if fails else 0)
