#!/usr/bin/env python3
"""The scripts run on the oldest Python that README.md names. Static check with any newer Python: the syntax (ast feature_version), f-strings that
only 3.12 reads, and names, arguments and regular expressions that came to the standard library later. Run: python3 -I tests/test_oldest_python.py"""
import ast, glob, io, os, re, sys, tokenize
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
fails = []

# shortcut: the additions that a script like ours could use, not the whole library; CI runs the tests on the oldest version too
NAMES = {(3, 10): "pairwise bit_count aiter anext EncodingWarning orig_argv stdlib_module_names UnionType TypeAlias ParamSpec KW_ONLY aclosing",
         (3, 11): "tomllib file_digest cbrt exp2 StrEnum UTC ExceptionGroup BaseExceptionGroup add_note NOFLAG assert_never Self LiteralString "
                  "TaskGroup getencoding",
         (3, 12): "batched sumprod binomialvariate override Buffer isjunction listdrives listmounts listvolumes",
         (3, 13): "process_cpu_count PythonFinalizationError from_uri full_match fma batch_size"}
ARGS = {(3, 10): {("zip", "strict"), ("bisect_left", "key"), ("bisect_right", "key"), ("bisect", "key"), ("insort", "key"), ("glob", "root_dir"),
                  ("iglob", "root_dir"), ("write_text", "newline"), ("dataclass", "slots"), ("dataclass", "kw_only")},
        (3, 11): {("ZipFile", "metadata_encoding"), ("glob", "include_hidden")},
        (3, 12): {("rmtree", "onexc"), ("NamedTemporaryFile", "delete_on_close"), ("walk", "walk_up"), ("relative_to", "walk_up")}}
NEW_RE = re.compile(r"\(\?>|(?<!\\)[*+?}]\+")                      # atomic groups and possessive repeats (3.11)


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:600]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def quote(s):
    s = s.lstrip("rRbBuUfF")
    return s[:3] if s[:3] in ('"""', "'''") else s[:1]


def fstrings(src):
    """Lines with an f-string that Python before 3.12 cannot read. Needs the tokens of Python 3.12; with an older Python ast.parse finds them."""
    start, end = getattr(tokenize, "FSTRING_START", None), getattr(tokenize, "FSTRING_END", None)
    out, stack = [], []
    for t in tokenize.generate_tokens(io.StringIO(src).readline) if start else ():
        if t.type == end:
            stack.pop()
            continue
        if stack and t.type != tokenize.FSTRING_MIDDLE:
            if t.type in (start, tokenize.STRING) and quote(t.string) in stack or "\\" in t.string or t.type == tokenize.COMMENT \
                    or "\n" in t.string and len(stack[-1]) == 1:
                out.append((t.start[0], "an f-string for Python 3.12"))
        if t.type == start:
            stack.append(quote(t.string))
    return out


def newer(src, oldest):
    """[(line, what)] that Python `oldest` does not have."""
    try:
        tree = ast.parse(src, feature_version=oldest)
    except SyntaxError as e:
        return [(e.lineno, "syntax: %s" % e.msg)]
    names = {n: v for v, text in NAMES.items() if v > oldest for n in text.split()}
    args = {a: v for v, some in ARGS.items() if v > oldest for a in some}
    out = fstrings(src) if oldest < (3, 12) else []
    lazy = any(isinstance(n, ast.ImportFrom) and n.module == "__future__" and any(a.name == "annotations" for a in n.names) for n in tree.body)
    # a name that is imported under "try:" with "except ImportError:" has its own way for an older Python
    safe = {id(m) for n in ast.walk(tree) if isinstance(n, ast.Try) and any("ImportError" in ast.dump(h.type) for h in n.handlers if h.type)
            for b in n.body for m in ast.walk(b)}
    safe |= {id(n) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and (n.level or (n.module or "").startswith("bambu3mf"))}      # from our own files
    own = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    for n in ast.walk(tree):
        used = [n.attr] if isinstance(n, ast.Attribute) and n.attr != "tomllib" else [n.id] if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) else \
            [a.name for a in n.names] + [getattr(n, "module", None)] if isinstance(n, (ast.Import, ast.ImportFrom)) else []
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.Attribute)) and id(n) not in safe:
            out += [(n.lineno, "%s came with Python %d.%d" % ((u,) + names[u])) for u in used if u in names and u not in own]
        elif isinstance(n, ast.Name) and n.id in ("aiter", "anext", "ExceptionGroup", "BaseExceptionGroup", "EncodingWarning") and n.id in names:
            out.append((n.lineno, "%s came with Python %d.%d" % ((n.id,) + names[n.id])))
        if isinstance(n, ast.Call):
            f = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            out += [(n.lineno, "%s(%s=) came with Python %d.%d" % (f, k.arg, *args[f, k.arg])) for k in n.keywords if (f, k.arg) in args]
            if getattr(getattr(n.func, "value", None), "id", "") == "re" and oldest < (3, 11):
                out += [(n.lineno, "a regular expression for Python 3.11") for a in n.args[:1] for c in ast.walk(a)
                        if isinstance(c, ast.Constant) and isinstance(c.value, (str, bytes)) and NEW_RE.search(re.sub(r"\\.|\[[^\]]*\]", "x", c.value if isinstance(c.value, str) else c.value.decode("latin-1")))]
            if f == "isinstance" and len(n.args) == 2 and isinstance(n.args[1], ast.BinOp) and oldest < (3, 10):
                out.append((n.lineno, "a type with | came with Python 3.10"))
        for a in ([getattr(n, "annotation", None), getattr(n, "returns", None)] if not lazy and oldest < (3, 10) else []):
            if a is not None and any(isinstance(b, ast.BinOp) and isinstance(b.op, ast.BitOr) for b in ast.walk(a)):
                out.append((a.lineno, "a type with | came with Python 3.10"))
    return out


readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
said = set(re.findall(r"Python (\d+)\.(\d+) or newer", readme))
check("README.md names one oldest Python", len(said) == 1, said)
oldest = tuple(int(x) for x in sorted(said)[0])
for f in ("SKILL.md", "CONTRIBUTING.md"):
    also = set(re.findall(r"Python (\d+)\.(\d+) or newer", open(os.path.join(ROOT, f), encoding="utf-8").read()))
    check("%s names the same" % f, also == said, also)
ci = open(os.path.join(ROOT, ".github", "workflows", "tests.yml"), encoding="utf-8").read()
check("CI runs the tests on it", '"%d.%d"' % oldest in ci, ci[:400])

# the check itself finds what it must
for what, src in (("match", "match x:\n    case 1:\n        pass\n"), ("a type with |", "def f(a: int | None):\n    pass\n"), ("pairwise", "from itertools import pairwise\n"),
                  ("zip strict", "zip(a, b, strict=True)\n"), ("tomllib without a fallback", "import tomllib\n"), ("a possessive repeat", "import re\nre.compile(r'a++')\n"),
                  ("isinstance with |", "isinstance(a, int | str)\n")) + ((("an f-string with the same quotes", "f\"{a[\"b\"]}\"\n"),) if sys.version_info >= (3, 12) else ()):
    check("found: %s" % what, newer(src, (3, 9)))
for what, src in (("tomllib with a fallback", "try:\n    import tomllib\nexcept ImportError:\n    tomllib = None\n"), ("other quotes in an f-string", "f\"{a['b']}\\n\"\n"),
                  ("an escaped plus", "import re\nre.compile(r'[+*]+ \\++')\n")):
    check("not found: %s" % what, not newer(src, (3, 9)), newer(src, (3, 9)))

files = sorted(glob.glob(os.path.join(ROOT, "scripts", "**", "*.py"), recursive=True)) + sorted(glob.glob(os.path.join(ROOT, "tests", "*.py")))
bad = ["%s:%s %s" % (os.path.relpath(p, ROOT), line, what) for p in files if os.path.abspath(p) != os.path.abspath(__file__)
       for line, what in newer(open(p, encoding="utf-8").read(), oldest)]
check("%d files run on Python %d.%d" % (len(files), *oldest), len(files) > 40 and not bad, "; ".join(bad))
print("%d failed" % len(fails))
sys.exit(1 if fails else 0)
