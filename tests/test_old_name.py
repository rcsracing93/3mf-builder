#!/usr/bin/env python3
"""2.0.0-alpha.1 rename: the old name is left only where 1.x users need it to find the skill or to upgrade.
Allowed: CHANGELOG.md (history); README.md only in the "Formerly" line, the "Upgrade from 1.x" block and the 2.0.0-alpha.1 changelog line;
the SKILL.md description line; the `renames` key of .claude-plugin/marketplace.json. Also checks what those places must hold (path b: the
description ends with the old name, `renames` maps it to the new one). Run: python3 -I tests/test_old_name.py"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD, NEW = "bambu-3mf" + "-builder", "3mf-builder"         # two pieces, so this file does not hold the old name

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:600]) if (extra and not cond) else ""))
    if not cond: fails.append(name)


def readme_allowed(lines):
    """Line numbers (0-based) of README.md where the old name may stand."""
    ok, block, fence = set(), False, False
    for i, l in enumerate(lines):
        if l.lstrip().startswith("```"):
            fence = not fence
        elif l.startswith("#") and not fence:
            block = l.strip() == "## Upgrade from 1.x"
        if block or l == 'Formerly %s (renamed in 2.0.0-alpha.1; see "Upgrade from 1.x").' % OLD \
                or (l == "- Renamed to %s (formerly %s)." % (NEW, OLD) and i and lines[i - 1].startswith("**2.0.0-alpha.1** (")):
            ok.add(i)
    return ok


hits = []
for d, dirs, names in os.walk(ROOT):
    dirs[:] = [x for x in dirs if x not in (".git", "__pycache__", "dist", ".claude")]   # dist: ignored build output; .claude: local
    for n in names:
        p = os.path.join(d, n)
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        data = open(p, "rb").read()
        if OLD.encode() not in data or rel == "CHANGELOG.md":
            continue
        lines = data.decode("utf-8", "replace").split("\n")
        allowed = set()
        if rel == "README.md":
            allowed = readme_allowed(lines)
        elif rel == "SKILL.md":
            allowed = {i for i, l in enumerate(lines) if l.startswith("description: ")}
        elif rel == ".claude-plugin/marketplace.json":
            m = json.loads(data)
            m.pop("renames", None)
            if OLD not in json.dumps(m):
                continue
        hits += ["%s:%d" % (rel, i + 1) for i, l in enumerate(lines) if OLD in l and i not in allowed]
check("the old name is only in CHANGELOG.md, the README Formerly line / Upgrade block / changelog line, the SKILL.md description, renames", not hits, hits)

m = json.load(open(os.path.join(ROOT, ".claude-plugin", "marketplace.json")))
check("marketplace.json: renames maps the old plugin name to the new one", m.get("renames") == {OLD: NEW}, m.get("renames"))
check("marketplace.json: marketplace and plugin are named %s" % NEW, m["name"] == NEW and m["plugins"][0]["name"] == NEW, (m["name"], m["plugins"][0]["name"]))
desc = [l for l in open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read().split("\n") if l.startswith("description: ")]
check("SKILL.md: the description ends 'Formerly %s.' (path b: a job that names the old skill finds it)" % OLD,
      len(desc) == 1 and desc[0].endswith("Formerly %s." % OLD), desc)
readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
check("README.md: a 'Formerly %s' line and an 'Upgrade from 1.x' block with the three commands" % OLD,
      ("\nFormerly %s" % OLD) in readme and "\n## Upgrade from 1.x\n" in readme
      and all(c in readme for c in ("/plugin marketplace remove %s" % OLD, "/plugin marketplace add rcsracing93/%s" % NEW,
                                    "/plugin install %s@%s" % (NEW, NEW))))

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
