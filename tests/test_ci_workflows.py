#!/usr/bin/env python3
"""CI workflows (1.5.0) and the repository tree. Stdlib only, so the workflows are read with a small parser for the YAML they
use (block mappings and lists, plain and quoted scalars, flow lists, | blocks, comments); a file it cannot read fails the test.
Checked: both workflows parse and every step has `uses` or `run`; every actions/upload-artifact is pinned to a full commit hash
with the version in a comment and has a retention time; the Studio workflow uploads the G-code that the Linux Studio sliced
(slice-work/**/*.gcode) for every matrix version, also when a step failed; the workflows run on a push to any branch (so on
release-1.5.0); the tracked top level holds only the known entries and no Studio output (result.json, *.3mf, *.gcode).
Run: python3 -I tests/test_ci_workflows.py"""
import os, re, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
WF = os.path.join(ROOT, ".github", "workflows")

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond: fails.append(name)


class YamlError(Exception):
    pass


def _strip_comment(s):
    out, q = [], None
    for i, ch in enumerate(s):
        if q:
            if ch == q:
                q = None
        elif ch in "'\"":
            q = ch
        elif ch == "#" and (i == 0 or s[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _scalar(s):
    s = s.strip()
    if s == "":
        return None
    if s[0] == "[" and s[-1] == "]":
        inner = s[1:-1].strip()
        return [_scalar(p) for p in re.split(r"\s*,\s*", inner)] if inner else []
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        return s[1:-1]
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if s in ("true", "false"):
        return s == "true"
    return s


def parse_yaml(text):
    """The subset the workflows use. Returns nested dicts and lists."""
    if "\t" in text:
        raise YamlError("tab character")
    raw = text.split("\n")
    lines = []                                               # (indent, text, raw index)
    for i, l in enumerate(raw):
        c = _strip_comment(l)
        if c.strip():
            lines.append((len(c) - len(c.lstrip(" ")), c.strip(), i))
    pos = [0]

    def block_scalar(indent_parent, start_raw):
        body, ind = [], None
        j = start_raw + 1
        while j < len(raw):
            l = raw[j]
            if l.strip() == "":
                body.append("")
                j += 1
                continue
            li = len(l) - len(l.lstrip(" "))
            if li <= indent_parent:
                break
            ind = li if ind is None else ind
            body.append(l[ind:])
            j += 1
        while pos[0] < len(lines) and lines[pos[0]][2] < j:
            pos[0] += 1
        return "\n".join(body).rstrip("\n") + "\n"

    def node(indent):
        if pos[0] >= len(lines):
            return None
        ind, t, _r = lines[pos[0]]
        if ind < indent:
            return None
        if t.startswith("- ") or t == "-":
            return seq(ind)
        return mapping(ind)

    def mapping(indent, first=None):
        out = {}
        while pos[0] < len(lines):
            ind, t, r = lines[pos[0]]
            if first is not None:
                ind, t, r = first
                first = None
            elif ind != indent:
                if ind > indent:
                    raise YamlError("line %d: unexpected indent" % (r + 1))
                break
            else:
                pos[0] += 1
            if t.startswith("- "):
                raise YamlError("line %d: list item in a mapping" % (r + 1))
            m = re.match(r"""^("[^"]*"|'[^']*'|[^:]+?):(?:\s+(.*))?$""", t)
            if not m:
                raise YamlError("line %d: not a key: %r" % (r + 1, t))
            k, v = _scalar(m.group(1)), (m.group(2) or "").strip()
            if k in out:
                raise YamlError("line %d: key %r twice" % (r + 1, k))
            if v in ("|", "|-", ">", ">-"):
                out[k] = block_scalar(ind, r)
            elif v == "":
                nxt = lines[pos[0]] if pos[0] < len(lines) else None
                if nxt and nxt[0] == ind and nxt[1].startswith("- "):
                    out[k] = seq(ind)                       # a list at the same indent as its key
                else:
                    out[k] = node(ind + 1) if nxt and nxt[0] > ind else None
            else:
                out[k] = _scalar(v)
        return out

    def seq(indent):
        out = []
        while pos[0] < len(lines):
            ind, t, r = lines[pos[0]]
            if ind != indent or not (t.startswith("- ") or t == "-"):
                if ind > indent:
                    raise YamlError("line %d: unexpected indent" % (r + 1))
                break
            pos[0] += 1
            rest = t[2:].strip() if t != "-" else ""
            if rest == "":
                out.append(node(ind + 1))
            elif re.match(r"""^("[^"]*"|'[^']*'|[^:\s][^:]*?):(\s|$)""", rest) and not rest.startswith(("'", '"')) or \
                    re.match(r"""^("[^"]*"|'[^']*'):(\s|$)""", rest):
                out.append(mapping(ind + 2, first=(ind + 2, rest, r)))
            else:
                out.append(_scalar(rest))
        return out

    doc = node(0)
    if pos[0] != len(lines):
        raise YamlError("line %d: not read" % (lines[pos[0]][2] + 1))
    return doc


# ---- the parser reads what it should, and refuses what it cannot read --------------------------------
sample = parse_yaml('a: 1\nb:\n  - x: "y"\n    z: [p, q]\n  - run: |\n      echo 1\n      echo 2\nc: d # note\n')
check("parser: mappings, lists, flow lists, | blocks, comments",
      sample == {"a": 1, "b": [{"x": "y", "z": ["p", "q"]}, {"run": "echo 1\necho 2\n"}], "c": "d"}, sample)
same = parse_yaml("steps:\n- uses: x\n  with:\n    k: 1\n- run: y\nafter: z\n")
check("parser: a list at the same indent as its key", same == {"steps": [{"uses": "x", "with": {"k": 1}}, {"run": "y"}], "after": "z"}, same)
for bad in ("a: 1\n\tb: 2\n", "a: 1\n   b: 2\n", "a: 1\na: 2\n", "- a\nb: 1\n"):
    try:
        parse_yaml(bad)
        ok = False
    except YamlError:
        ok = True
    check("parser: refuses %r" % bad, ok)

# ---- the workflows -------------------------------------------------------------------------------------
HASH = re.compile(r"^actions/upload-artifact@[0-9a-f]{40}$")
docs = {}
for fn in sorted(os.listdir(WF)):
    if not fn.endswith((".yml", ".yaml")):
        continue
    text = open(os.path.join(WF, fn), encoding="utf-8").read()
    try:
        d = parse_yaml(text)
        err = ""
    except YamlError as e:
        d, err = None, str(e)
    check("%s parses" % fn, isinstance(d, dict) and "jobs" in d, err)
    if not isinstance(d, dict):
        continue
    docs[fn] = (d, text)
    on = d.get("on", d.get(True))
    pushes = on == "push" or (isinstance(on, list) and "push" in on) or (isinstance(on, dict) and "push" in on)
    filt = on.get("push") if isinstance(on, dict) else None
    branches = (filt or {}).get("branches") if isinstance(filt, dict) else None
    check("%s runs on a push to any branch, so on release-1.5.0 (on: %s)" % (fn, on),
          pushes and (branches is None or any(b in ("release-1.5.0", "release-*", "**", "*") for b in branches)), on)
    for jn, job in d["jobs"].items():
        steps = job.get("steps") or []
        check("%s job %s: %d steps, each with uses or run" % (fn, jn, len(steps)),
              steps and all(isinstance(s, dict) and ("uses" in s or "run" in s) for s in steps))
        for s in steps:
            u = s.get("uses", "")
            if u.startswith("actions/upload-artifact"):
                w = s.get("with") or {}
                check("%s job %s: %s pinned to a commit hash" % (fn, jn, u), bool(HASH.match(u)), u)
                rd = w.get("retention-days")
                check("%s job %s: artifact %s keeps %s days (1 to 90)" % (fn, jn, w.get("name"), rd), isinstance(rd, int) and 1 <= rd <= 90, rd)

    for n, line in enumerate(text.split("\n"), 1):
        if "actions/upload-artifact@" in line:
            check("%s line %d: the pinned upload-artifact names its version in a comment" % (fn, n),
                  re.search(r"@[0-9a-f]{40}\s+#\s*v\d+\.\d+\.\d+\s*$", line) is not None, line)

st = docs.get("studio.yml", (None, ""))[0]
gsteps = []
if st:
    for s in st["jobs"]["studio"]["steps"]:
        w = s.get("with") or {}
        if str(s.get("uses", "")).startswith("actions/upload-artifact") and "slice-work/**/*.gcode" in str(w.get("path", "")):
            gsteps.append((s, w))
check("studio.yml: one step uploads the G-code the Linux Studio sliced (slice-work/**/*.gcode)", len(gsteps) == 1, len(gsteps))
if gsteps:
    s, w = gsteps[0]
    check("studio.yml: the G-code artifact is named per Studio version", "${{ matrix.version }}" in str(w.get("name", "")), w.get("name"))
    sl = [x for x in st["jobs"]["studio"]["steps"] if "--work slice-work" in str(x.get("run", ""))]
    check("studio.yml: slice-work is written by one grading step (--work slice-work), with id: slice",
          len(sl) == 1 and sl[0].get("id") == "slice", [x.get("id") for x in sl])
    check("studio.yml: the G-code is uploaded when the grading step ran, also when a check failed, and not after an earlier "
          "failure (if: always() && steps.slice.outcome != 'skipped')",
          s.get("if") == "always() && steps.slice.outcome != 'skipped'", s.get("if"))
    check("studio.yml: a missing G-code folder after a grading run is an error (if-no-files-found: error)",
          w.get("if-no-files-found") == "error", w.get("if-no-files-found"))
if st:
    # NOTE-P10 2: the support probe jobs (no studio line) are built for each row's Studio, as the --build-version steps do; a file built
    # for a newer Studio is refused by 2.8.2 and misses keys in 2.9.1. Every row's build version must be one the builder supports.
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from bambu3mf.job import STUDIO_ALIASES
    probe = [x for x in st["jobs"]["studio"]["steps"] if "tests/jobs/support_t" in str(x.get("run", ""))]
    check("studio.yml: one support probe step, built for the row's Studio (--build-version ${{ matrix.build || matrix.version }})",
          len(probe) == 1 and "--build-version ${{ matrix.build || matrix.version }}" in probe[0]["run"], [x.get("run") for x in probe])
    # NOTE-P11 2: the support probe G-code (support-work) is uploaded as a second G-code artifact, also when a check failed
    check("studio.yml: the support probe step has id: support", len(probe) == 1 and probe[0].get("id") == "support", [x.get("id") for x in probe])
    sup_up = [s for s in st["jobs"]["studio"]["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact")
              and "support-work/**/*.gcode" in str((s.get("with") or {}).get("path", ""))]
    w2 = (sup_up[0].get("with") or {}) if len(sup_up) == 1 else {}
    check("studio.yml: one step uploads the support probe G-code (support-work/**/*.gcode)", len(sup_up) == 1, len(sup_up))
    check("studio.yml: the support G-code artifact is named per Studio version, apart from the examples' G-code",
          "${{ matrix.version }}" in str(w2.get("name", "")) and "support" in str(w2.get("name", "")), w2.get("name"))
    check("studio.yml: the support G-code is uploaded when the probe step ran (if: always() && steps.support.outcome != 'skipped'), "
          "an empty folder is an error", sup_up and sup_up[0].get("if") == "always() && steps.support.outcome != 'skipped'"
          and w2.get("if-no-files-found") == "error", sup_up and sup_up[0].get("if"))
    rows = st["jobs"]["studio"]["strategy"]["matrix"]["include"]
    bv = [str(r.get("build") or r.get("version")) for r in rows]
    check("studio.yml: every matrix row builds for a supported Studio version (%s)" % ", ".join(bv),
          rows and all(v in STUDIO_ALIASES and v.count(".") == 2 for v in bv), bv)
    # NOTE-N1b M1: the orientation jobs run in their own RECORD-only step (the head grades their G-code, design 2.0a3 10.5); a failed
    # check there never fails the row, the support step keeps the four support_t jobs only, and the orient jobs run on every row.
    orient = [x for x in st["jobs"]["studio"]["steps"] if "tests/jobs/orient_p" in str(x.get("run", ""))]
    check("studio.yml: exactly one step runs the orient_p jobs", len(orient) == 1, [x.get("name") for x in orient])
    o = orient[0] if len(orient) == 1 else {}
    check("studio.yml: the orient step is RECORD only (continue-on-error: true)", o.get("continue-on-error") is True,
          o.get("continue-on-error"))
    check("studio.yml: the orient step builds for the row's Studio and writes its G-code to support-work",
          "--build-version ${{ matrix.build || matrix.version }}" in str(o.get("run", "")) and "--work support-work" in str(o.get("run", "")),
          o.get("run"))
    check("studio.yml: the support_t step runs no orient_p job", len(probe) == 1 and "orient_p" not in probe[0]["run"],
          [x.get("run") for x in probe])
jdir = os.path.join(ROOT, "tests", "jobs")
pinned = []
for fn in sorted(os.listdir(jdir)) if os.path.isdir(jdir) else []:
    if fn.startswith("orient_p") and fn.endswith(".toml"):
        with open(os.path.join(jdir, fn), encoding="utf-8") as f:
            if any(ln.startswith("studio") for ln in f.read().split("\n")):
                pinned.append(fn)
check("no tests/jobs/orient_p*.toml pins a Studio version (each CI row builds for its own Studio)", not pinned, pinned)

# ---- the repository tree ------------------------------------------------------------------------------------
TOP = {".claude-plugin", ".github", ".gitignore", "CHANGELOG.md", "CONTRIBUTING.md", "docs", "evals", "examples", "LICENSE",
       "NOTICE", "README.md", "references", "scripts", "SKILL.md", "studio", "tests", "tools"}
try:
    r = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True, timeout=60)
    files = r.stdout.split("\n") if r.returncode == 0 else None
except (OSError, subprocess.SubprocessError):
    files = None
if not files or files == [""]:
    print("skip tree check: not a git checkout")
else:
    files = [f for f in files if f]
    top = sorted({f.split("/")[0] for f in files})
    check("tracked top level: only the known entries (%d)" % len(top), set(top) <= TOP, sorted(set(top) - TOP))
    stray = [f for f in files if os.path.basename(f) == "result.json" or ("/" not in f and f.endswith((".3mf", ".gcode", ".json")))]
    check("no Studio output tracked (result.json, a top-level .3mf, .gcode or .json)", not stray, stray)

print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
