#!/usr/bin/env python3
"""Validator levels: each finding has one level (error, warning, note), whatever flags are given. One broken file per finding that is not a
plain error, the personal-data scan never changes the exit code, flags in any order, the JSON object.
Run: python3 -I tests/test_levels.py"""
import json, os, re, subprocess, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import validate, package, rules_package  # noqa: E402
from bambu3mf.job import load_job  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


tmp = tempfile.mkdtemp()
PS, M3, MS, OBJ = "Metadata/project_settings.config", "3D/3dmodel.model", "Metadata/model_settings.config", "3D/Objects/object_1.model"
CLI = os.path.join(H, "..", "scripts", "validate_bambu_3mf.py")


def built(folder, job):
    p = os.path.join(tmp, job + ".3mf")
    package.build(load_job(os.path.join(H, folder, job + ".toml")), p)
    return p


GOOD, LISTS, TOWER, TWO = built("jobs", "four_color_282"), built("data", "mutation_base"), built("jobs", "four_color_tower_282"), built("jobs", "p1s_two_color")
count = [0]


def make(src, entry, fn):
    count[0] += 1
    p = os.path.join(tmp, "f%d.3mf" % count[0])
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            new = fn(d) if i.filename == entry else d
            assert i.filename != entry or new != d, "the fixture changed nothing: %s" % entry
            zo.writestr(i.filename, new)
    return p


def cfg(fn):
    def go(b):
        c = json.loads(b)
        fn(c)
        return json.dumps(c, indent=4).encode()
    return go


def sub(pat, rep, flags=0):
    return lambda b: re.sub(pat, rep, b.decode(), count=1, flags=flags).encode()


def dup_triangle(b):
    t = b.decode()
    tr = re.findall(r"<triangle [^>]*/>", t)
    return t.replace(tr[1], tr[0], 1).encode()


# rule, text of the finding, level, file. Studio opens every file here (it changes the value, or keeps it and the print may differ)
CASES = [
    ("R3", "not in different_settings_to_system", "warning", make(LISTS, PS, cfg(lambda c: c.__setitem__("line_width", "0.5")))),
    ("R10", "is not a system preset of this Studio version", "note", make(LISTS, PS, cfg(lambda c: c.__setitem__("print_settings_id", "My own process")))),
    ("R13", "project options missing", "warning", make(LISTS, PS, cfg(lambda c: c.pop("flush_multiplier_fast")))),
    ("R15", "are missing from the config", "warning", make(LISTS, PS, cfg(lambda c: c.pop("wall_loops")))),
    ("R16", "is not supported (supported", "warning", make(GOOD, PS, cfg(lambda c: c.__setitem__("version", "99.0.0.0")))),
    ("R21", "is not an object in", "warning", make(GOOD, M3, sub(r'<component ([^>]*)objectid="\d+"', r'<component \1objectid="99"'))),
    ("R21", "do not match the objects in the root model", "warning", make(GOOD, MS, sub(r'<object id="\d+"', '<object id="55"'))),
    ("R21", "has no components", "warning", make(LISTS, M3, sub(r"<components>.*?</components>", "<components></components>", re.S))),
    ("R23", "below the plate", "warning", make(GOOD, M3, sub(r'(transform="1 0 0 0 1 0 0 0 1 128 128 )[^"]+', r"\g<1>-1"))),
    ("R24", "an edge is used twice", "warning", make(GOOD, OBJ, dup_triangle)),
    ("R24", "the surface is not closed", "warning", make(GOOD, OBJ, sub(r"<triangle [^>]*/>\s*", ""))),
    ("R37", "sticks out of the printable area", "warning", make(TOWER, PS, cfg(lambda c: c.__setitem__("wipe_tower_x", ["250"])))),
    ("R42", "soft TPU", "warning", make(TWO, PS, cfg(lambda c: c.update(filament_type=["TPU", "TPU"], enable_support="1", support_filament="2")))),
    ("R43", "top support gap", "warning", make(TOWER, PS, cfg(lambda c: c.update(enable_support="1", support_top_z_distance="0.24")))),
    ("S1", "would not survive opening", "warning", make(GOOD, PS, cfg(lambda c: c["filament_type"].pop()))),
    ("S1", "would not survive opening", "error", make(GOOD, M3, sub("BambuStudio-02", "Slicer-02"))),
    ("R1", "or Studio drops every setting", "error", make(GOOD, M3, sub("BambuStudio-02", "Slicer-02"))),
]
for rule, text, level, path in CASES:
    r = validate.validate(path)
    hit = [f for f in r.findings if f.rule == rule and text in f.msg]
    check("%s '%s': %s" % (rule, text, level), bool(hit) and {f.level for f in hit} == {level}, [str(f)[:90] for f in r.findings])
    if level != "error" and rule != "R21":                   # R21: another rule finds the error (below)
        check("   the file passes", r.ok, [str(f)[:90] for f in r.errors])

# the component of a missing object, and an object with no component while model_settings lists its parts: R26 refuses both
for what, path in (("a component of a missing object", CASES[5][3]), ("an object without components", CASES[7][3])):
    r = validate.validate(path)
    check("%s: R26 is an error" % what, bool(r.errors_for("R26")), [str(f)[:90] for f in r.findings])

limit, rules_package.MESH_CLOSED_LIMIT = rules_package.MESH_CLOSED_LIMIT, 1
try:
    r = validate.validate(GOOD)
finally:
    rules_package.MESH_CLOSED_LIMIT = limit
check("R24 closed-surface check skipped (big mesh): a note", [(f.rule, f.level) for f in r.findings] == [("R24", "note")], [str(f)[:90] for f in r.findings])

# a difference of form only, which Studio loads the same: nothing is reported
for what, src, entry, fn in (
        ("object UUID", GOOD, M3, sub(r'(<object id="2" p:UUID=")[^"]+', r"\g<1>11111111-2222-3333-4444-555555555555")),
        ("requiredextensions missing", GOOD, M3, sub(' requiredextensions="p"', "")),
        ("coordinate with 10 digits", GOOD, OBJ, sub('x="-10"', 'x="-10.00000001"')),
        ("thumbnail that is not in the archive", GOOD, M3, sub(" <resources>", ' <metadata name="Thumbnail_Middle">/Metadata/nothere.png</metadata>\n <resources>'))):
    r = validate.validate(make(src, entry, fn))
    check("%s: no finding" % what, r.findings == [], [str(f)[:90] for f in r.findings])


# ---- the personal-data scan and the command ----------------------------------------------------------------------------------------
def cli(*args):
    r = subprocess.run([sys.executable, "-I", CLI] + list(args), capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


priv = make(GOOD, M3, lambda d: d.replace(b'<metadata name="DesignerUserId"></metadata>', b'<metadata name="DesignerUserId">12505641</metadata>'))
check("personal data: not looked for without --privacy", validate.validate(priv).findings == [])
r = validate.validate(priv, privacy=True)
check("personal data: a warning with --privacy", {(f.rule, f.level) for f in r.findings} == {("R33", "warning")}, [str(f)[:90] for f in r.findings])
check("personal data never changes the exit code", cli(priv)[0] == 0 and cli("--privacy", priv)[0] == 0)
bad = CASES[-1][3]
check("a real error: exit 1 with and without --privacy", cli(bad)[0] == 1 and cli(bad, "--privacy")[0] == 1)
a, b = cli(GOOD, "--json", "--privacy"), cli("--privacy", "--json", GOOD)
check("flags in any position give the same output", a == b and a[0] == 0, (a, b))
for args, what in (((GOOD, "--bogus"), "unknown flag"), ((GOOD, "--strict"), "--strict (gone in 2.0.0)"), ((GOOD, GOOD), "two files"), (("--json",), "no file")):
    check("%s: exit 2" % what, cli(*args)[0] == 2)
try:
    validate.validate(GOOD, "strict")
    check("an old call with a mode is refused", False)
except TypeError:
    check("an old call with a mode is refused", True)
text = cli(GOOD)[1]
check("plain output ends with the counts", re.search(r"^ok: 0 error\(s\), 0 warning\(s\), 0 note\(s\)$", text, re.M) is not None, text[-120:])

j = json.loads(cli(CASES[0][3], "--json")[1])
check("json fields", set(j) == {"studio_version", "tables_applied", "findings"}, sorted(j))
check("json: version and tables", j["studio_version"] == "02.09.02.62" and j["tables_applied"] is True, j)
check("json: each finding has rule, level, where, message", j["findings"] and all(set(f) == {"rule", "level", "where", "message"} for f in j["findings"]), j["findings"][:1])
j = json.loads(cli(CASES[4][3], "--json")[1])
check("json: tables_applied is false for a version that is not supported", j["tables_applied"] is False and j["studio_version"] == "99.0.0.0", j)
check("json of a clean file: no findings", json.loads(cli(GOOD, "--json")[1])["findings"] == [])

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
