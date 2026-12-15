#!/usr/bin/env python3
"""README "## Changelog" section (1.5.2, path (h) of the build). Checked: the section is there; its entries are the CHANGELOG.md
versions with the same dates, in the same order, newest first; the first entry is the version in scripts/bambu3mf/__init__.py
and .claude-plugin/plugin.json (both equal); each entry has at least one line; the section links to CHANGELOG.md.
Run: python3 -I tests/test_readme_changelog.py"""
import json, os, re, sys
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


readme, changelog = read("README.md"), read("CHANGELOG.md")
m = re.search(r"^## Changelog\n(.*?)(?=^## |\Z)", readme, re.S | re.M)
check("README has a '## Changelog' section", m is not None)
section = m.group(1) if m else ""

entries = re.findall(r"^\*\*(\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)\*\* \((\d{4}-\d{2}-\d{2})\)\n((?:- .*\n)*)", section, re.M)
logged = re.findall(r"^## (\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?) \((\d{4}-\d{2}-\d{2})\)", changelog, re.M)
check("README Changelog: the versions and dates of CHANGELOG.md, same order (%d entries)" % len(logged),
      [(v, d) for v, d, _ in entries] == logged and logged, ([(v, d) for v, d, _ in entries], logged))
check("README Changelog: every entry has at least one line", entries and all(body.strip() for _v, _d, body in entries),
      [v for v, _d, body in entries if not body.strip()])
check("README Changelog: links to CHANGELOG.md", "[CHANGELOG.md](CHANGELOG.md)" in section)

init = re.search(r'^__version__ = "([^"]+)"', read("scripts", "bambu3mf", "__init__.py"), re.M)
plugin = json.loads(read(".claude-plugin", "plugin.json")).get("version")
version = init.group(1) if init else None
check("version: scripts/bambu3mf/__init__.py and .claude-plugin/plugin.json agree (%s, %s)" % (version, plugin), version and version == plugin)
check("README Changelog: the first entry is this version (%s)" % version, entries and entries[0][0] == version,
      entries[0][0] if entries else None)
check("CHANGELOG.md: the first entry is this version (%s)" % version, logged and logged[0][0] == version, logged[0][0] if logged else None)

for f in fails:
    print("FAILED: " + f)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
