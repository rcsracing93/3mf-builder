#!/usr/bin/env python3
"""Build the release zips.  Usage: python3 scripts/make_release.py [--out DIR]
  3mf-builder-skill.zip   folder 3mf-builder/ with SKILL.md at its top
  3mf-builder-skill-slim.zip   the same folder for claude.ai (under 200 files): no docs, changelog or generators, a few examples
  3mf-builder-plugin.zip  .claude-plugin/plugin.json and skills/3mf-builder/ (the content of 3mf-builder-skill.zip)
Fixed timestamps and sorted entries, so the same source gives the same zip."""
import os, sys, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INCLUDE = ["SKILL.md", "README.md", "LICENSE", "NOTICE", "CHANGELOG.md", "scripts", "references", "examples", "docs", "studio"]
# the slim zip: whole folders end in "/"
SLIM = ("SKILL.md", "LICENSE", "NOTICE", "scripts/build_bambu_3mf.py", "scripts/validate_bambu_3mf.py", "scripts/sanitize_3mf.py",
        "scripts/bambu3mf/", "references/", "studio/", "examples/single_p1s.toml", "examples/colors_4.toml", "examples/height_ranges.toml",
        "examples/calibration_tower.toml",
        # named in references/
        "examples/effect_plate.toml", "examples/inlay_no_penetration.toml", "examples/purge_matrix.toml", "examples/recipe_visible_face.toml",
        "examples/ledger_spool.toml", "examples/ledger/calibration.toml", "examples/shared_tray.toml",
        "examples/data/cube20.stl", "examples/data/slab1.stl", "examples/data/slab2.stl",
        "examples/data/slab3.stl", "examples/data/slab4.stl", "examples/data/slab5.stl")
SKIP_DIRS = {"__pycache__", ".git"}
STAMP = (2000, 1, 1, 0, 0, 0)


def files():
    out = []
    for item in INCLUDE:
        p = os.path.join(ROOT, item)
        if os.path.isfile(p):
            out.append(item)
            continue
        for d, dirs, names in os.walk(p):
            dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
            for n in sorted(names):
                # examples/_cmp_*: temporary job copies of a running test (tests/compare_release.py job_copy), never released
                if not n.endswith(".pyc") and not n.startswith("_cmp_"):
                    out.append(os.path.relpath(os.path.join(d, n), ROOT))
    return out


def slim_files():
    return [f for f in files() if any(f.replace(os.sep, "/") == s or s.endswith("/") and f.replace(os.sep, "/").startswith(s) for s in SLIM)]


def write(zpath, prefix, rels, extra=None):
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in sorted(rels, key=lambda r: r.replace(os.sep, "/")):
            i = zipfile.ZipInfo(prefix + rel.replace(os.sep, "/"), STAMP)
            i.compress_type = zipfile.ZIP_DEFLATED
            i.external_attr = (0o755 if rel.endswith(".py") and rel.startswith("scripts" + os.sep) else 0o644) << 16
            with open(os.path.join(ROOT, rel), "rb") as f:
                z.writestr(i, f.read())
        for name, path in (extra or []):
            i = zipfile.ZipInfo(name, STAMP)
            i.external_attr = 0o644 << 16
            z.writestr(i, open(path, "rb").read())


def main(argv):
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    rest = list(argv)
    if "--out" in rest:
        i = rest.index("--out")
        if i + 1 >= len(rest) or rest[i + 1].startswith("-"):
            print("make_release.py: --out needs a folder\n" + __doc__.split("\n")[0], file=sys.stderr)
            return 2
        del rest[i:i + 2]
    if rest:
        print("make_release.py: unknown argument %s\n%s" % (" ".join(rest), __doc__.split("\n")[0]), file=sys.stderr)
        return 2
    out = argv[argv.index("--out") + 1] if "--out" in argv else os.path.join(ROOT, "dist")
    os.makedirs(out, exist_ok=True)
    write(os.path.join(out, "3mf-builder-skill.zip"), "3mf-builder/", files())
    write(os.path.join(out, "3mf-builder-skill-slim.zip"), "3mf-builder/", slim_files())
    write(os.path.join(out, "3mf-builder-plugin.zip"), "skills/3mf-builder/", files(),
          [(".claude-plugin/plugin.json", os.path.join(ROOT, ".claude-plugin", "plugin.json"))])
    for n in ("3mf-builder-skill.zip", "3mf-builder-skill-slim.zip", "3mf-builder-plugin.zip"):
        print("%s  %.1f MB" % (os.path.join(out, n), os.path.getsize(os.path.join(out, n)) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
