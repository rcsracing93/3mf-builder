"""Doc agreement for the support work (2.0.0-alpha.2, path (ab)): every support recipe key and every E-number text is in
references/job-format.md, and each text is also in the code that prints it (so the two cannot drift apart); lint rules 7 and 8, the
hybrid note, nozzle_material, the TPU notes; R42 and R43 in references/rules.md; the abrasive entry left the "Not lint rules" lists.
Run: python3 -I tests/test_support_docs.py"""
import glob, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from bambu3mf import recipes                    # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


jf = read("references", "job-format.md")
rules = read("references", "rules.md")
code = "\n".join(read(os.path.relpath(p, ROOT)) for p in sorted(glob.glob(os.path.join(ROOT, "scripts", "bambu3mf", "*.py"))))
code += read("scripts", "bambu3mf", "data", "support_recipes.json")

# 1. every support recipe: a section, and each of its keys and values in that section's table
for name, r in sorted(recipes.SUPPORT["recipes"].items()):
    m = re.search(r"^#### `%s`\n(.*?)(?=^#|\Z)" % re.escape(name), jf, re.S | re.M)
    check("job-format.md has a section for %s" % name, m is not None)
    sec = m.group(1) if m else ""
    for k in r["settings"]:
        check("%s: key %s in its table" % (name, k), re.search(r"^\| `%s` \|" % re.escape(k), sec, re.M) is not None)
    for k, t in r.get("notes", {}).items():
        check("%s: note %r in its section" % (name, k), t.split(" [")[0] in sec, t)

# 1b. every pair of the data: a row in job-format.md (body list, support filament; the reason for a refused pair)
for p in recipes.SUPPORT["pairs"]["allowed"] + recipes.SUPPORT["pairs"]["refuse"]:
    row = "| %s | %s |" % (", ".join(p["body"]), p["with"])
    check("job-format.md pair row %s" % row, row in jf and (p.get("why") is None or (row + " " + p["why"] + " |") in jf))

# 2. every E-number: the number and its text in job-format.md, and the same text in the code
E = {
    "E1": "unknown recipe",
    "E2": "one support recipe per job",
    "E3": "needs the interface slot",
    "E4": "also prints the part",
    "E5": "is not on the builder's P1S list",
    "E6": "the AMS cannot feed it, so the job cannot print",
    "E9": "It needs Studio",
    "E10": "other support filament",
    "E11": "is not a nozzle material",
    "E13": "is for soft TPU (filament_type TPU) only",
}
for e, text in E.items():
    check("job-format.md: %s with its text %r" % (e, text), re.search(r"\| %s \|[^\n]*%s" % (e, re.escape(text)), jf) is not None)
    check("the code prints the %s text %r" % (e, text), text in code)

# 3. lint rules 7 and 8, the hybrid note, the hint: the texts in job-format.md and in the code
LINT = ['support_bottom_z_distance = 0 prints as the top gap', 'in every Studio from 2.8.2 to 2.9.2 build 65, not as "no gap".',
        "top support gap 0 with tree support: Studio prints tree hybrid, not organic.", "needs a hardened nozzle. Set nozzle_material",
        "the job says stainless_steel. The nozzle will wear.", 'recipe "support-interface" fits']
for t in LINT:
    check("job-format.md and the code: %r" % t, t in jf and t in code, (t in jf, t in code))

# 4. nozzle_material (top level), the TPU notes, not print-tested
check("job-format.md: nozzle_material in the top-level table", re.search(r"^\| `nozzle_material` \|", jf, re.M) is not None)
for t in ("Sunlu TPU 95A", "`Generic TPU`", "TPU on TPU welds", "not print-tested", "never required"):
    check("job-format.md: %r" % t, t in jf)

# 5. the abrasive entry is no longer under "Not lint rules" (job-format.md and the lint.py docstring)
nl = re.search(r"^Not lint rules:\n(.*?)(?=^## )", jf, re.S | re.M)
check("job-format.md 'Not lint rules' has no abrasive entry", nl is not None and "brasive" not in nl.group(1), nl.group(1) if nl else None)
doc = read("scripts", "bambu3mf", "lint.py").split('"""')[1]
check("lint.py docstring: abrasive is not a dropped rule any more", "abrasive filament on a soft nozzle: the filament side exists" not in doc)

# 6. rules.md: R42 and R43 rows with their texts
for rule, texts in (("R42", ("soft TPU", "not on the builder's P1S list", "interface")),
                    ("R43", ("whole layers", "fuses", "prints as the top gap", "2.8.2 to 2.9.2 build 65"))):
    row = re.search(r"^\| %s \|([^\n]*)" % rule, rules, re.M)
    check("rules.md has an %s row" % rule, row is not None)
    for t in texts:
        check("rules.md %s: %r" % (rule, t), row is not None and t in row.group(1))

# 6b. DECISIONS 155 (NOTE-P13): no shipped text says bottom gap 0 is "no gap" in 2.9.2 build 65 or newer any more
old = ['means "no gap" only in Studio 2.9.2 build 65', "no gap only when sliced", '"no gap" only when sliced', "Studio older than 2.9.2 build 65 uses the top gap"]
for nm, txt in (("job-format.md", jf), ("rules.md", rules), ("the code", code), ("README.md", read("README.md")), ("CHANGELOG.md", read("CHANGELOG.md"))):
    check("%s: no old bottom-gap-0 text" % nm, not any(t in txt for t in old), [t for t in old if t in txt])
check("README.md and CHANGELOG.md: bottom gap 0 prints as the top gap", all("prints as the top gap" in read(f) for f in ("README.md", "CHANGELOG.md")))

# 7. every source tag the support docs and messages cite ([W6], [W8, W9], [S10]) is a key of the data file's `sources` (NOTE-P7 fix 3)
sec = re.search(r"^### Support recipes\n(.*?)(?=^## )", jf, re.S | re.M)
cited = sec.group(1) if sec else ""
cited += read("scripts", "bambu3mf", "validate.py") + read("scripts", "bambu3mf", "recipes.py") + rules
tags = sorted({t for grp in re.findall(r"\[((?:[SWAVFRO]\d+)(?:, [SWAVFRO]\d+)*)\]", cited) for t in grp.split(", ")})
missing = [t for t in tags if t not in recipes.SUPPORT["sources"]]
check("every cited source tag is in support_recipes.json sources (%d tags)" % len(tags), tags and not missing, missing)

# 8. no private file name in the shipped files: the support texts cite public source tags only, never the research file (DECISIONS 140)
shipped = sorted(glob.glob(os.path.join(ROOT, "scripts", "bambu3mf", "*.py")) + glob.glob(os.path.join(ROOT, "scripts", "bambu3mf", "data", "*.json"))
                 + glob.glob(os.path.join(ROOT, "references", "*.md")) + glob.glob(os.path.join(ROOT, "docs", "*.md")) + [os.path.join(ROOT, "CHANGELOG.md")])
hits = ["%s:%d" % (os.path.relpath(p, ROOT), i) for p in shipped for i, line in enumerate(open(p, encoding="utf-8"), 1)
        if re.search(r"(?i)\bresearch\b|SUPPORT-RESEARCH", line)]
check("no shipped file cites the research file (%d files)" % len(shipped), not hits, hits)
check("support-tpu welds note cites public tags", "TPU on TPU welds: the support is hard to remove [V2, V3]." in recipes.SUPPORT["recipes"]["support-tpu"]["notes"].values())

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
