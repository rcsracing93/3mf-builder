#!/usr/bin/env python3
"""Where the system presets come from (2.0.0): --profiles / BAMBU_STUDIO_PROFILES, the Studio data folder, the installed app, the bundled
copy. One place per run, never mixed. Every folder here is a fake one in a temp folder, made from a few bundled presets with changed values.
Checked: the places per system (Mac, Windows, Linux: paths only), the order, a place that does not work, a build and its validation with
changed presets, a preset file that is missing, a user preset's parent, a key the option table does not know, the summary line, the command
lines. Run: python3 -I tests/stub_run.py tests/test_profile_roots.py"""
import json, os, shutil, subprocess, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(H)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import package, patch, patch_job, profiles, studio_detect, summary, validate  # noqa: E402
from bambu3mf.job import load_job, JobError  # noqa: E402

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

tmp = tempfile.mkdtemp(prefix="roots.")
BUNDLED = os.path.join(ROOT, "studio", "2.9.2.62", "profiles.zip")
P1S, PROC, PLA = "Bambu Lab P1S 0.4 nozzle", "0.20mm Standard @BBL X1C", "Bambu PLA Basic @BBL P1S 0.4 nozzle"
with zipfile.ZipFile(BUNDLED) as z:
    INDEX = json.loads(z.read("BBL.json").decode())
    FILES = {}
    for kind, name in (("machine", P1S), ("process", PROC), ("filament", PLA)):
        sub, todo = {i["name"]: i["sub_path"] for i in INDEX[kind + "_list"]}, [name]
        while todo:
            n = todo.pop()
            d = json.loads(z.read("BBL/" + sub[n]).decode())
            FILES[(kind, n)] = (sub[n], d)
            inc = d.get("include") or []
            todo += [x for x in [d.get("inherits")] + (inc if isinstance(inc, list) else [inc]) if x]


def make(where, version, loops="2", extra=None, leave_out=None):
    """A small profiles folder: the three presets and their parents, the process preset with its own wall_loops."""
    idx = {"name": "Bambulab", "version": version, "machine_list": [], "process_list": [], "filament_list": []}
    for (kind, n), (sub, d) in FILES.items():
        idx[kind + "_list"].append({"name": n, "sub_path": sub})
        if n == leave_out:
            continue
        if n == PROC:
            d = dict(d, wall_loops=loops, **(extra or {}))
        p = os.path.join(where, "BBL", *sub.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            json.dump(d, fh)
    with open(os.path.join(where, "BBL.json"), "w") as fh:
        json.dump(idx, fh)
    return where


# ---- the places per system ------------------------------------------------------------------------------------------------
real_platform, real_env = sys.platform, dict(os.environ)
home = os.path.join(tmp, "home")
for plat, env, want in (
        ("darwin", {}, [os.path.join(home, "Library", "Application Support", "BambuStudio", "system"),
                        os.path.join(home, "Applications", "BambuStudio.app", "Contents", "Resources", "profiles")]),
        ("win32", {"APPDATA": os.path.join(tmp, "AD"), "ProgramFiles": os.path.join(tmp, "PF")},
         [os.path.join(tmp, "AD", "BambuStudio", "system"), os.path.join(tmp, "PF", "Bambu Studio", "resources", "profiles")]),
        ("linux", {"XDG_CONFIG_HOME": os.path.join(tmp, "xdg")},
         [os.path.join(tmp, "xdg", "BambuStudio", "system"), os.path.join(home, "Applications", "squashfs-root", "resources", "profiles")])):
    os.makedirs(os.path.join(home, "Applications", "squashfs-root"), exist_ok=True)
    try:
        sys.platform = plat
        os.environ.update(env, HOME=home)
        got = list(studio_detect.profile_roots())
    finally:
        sys.platform = real_platform
        os.environ.clear(); os.environ.update(real_env)
    paths = [p for p, _l in got]
    check("%s: the Studio data folder comes first, then the installed app" % plat, paths and paths[0] == want[0] and want[1] in paths, paths)
    check("%s: each place has its name" % plat, got and all(l == ("the Studio data folder" if os.path.basename(p) == "system" else "the installed Studio app") for p, l in got), got)

# ---- the order --------------------------------------------------------------------------------------------------------------
DATA, APP, GIVEN = (make(os.path.join(tmp, n), v, w) for n, v, w in (("data", "02.09.00.95", "5"), ("app", "02.09.00.91", "6"), ("given", "02.08.00.10", "7")))
real_roots = studio_detect.profile_roots
os.environ.pop("BAMBU_STUDIO_PROFILES", None)


def pick(roots, given=None, env=None):
    studio_detect.profile_roots = lambda: iter(roots)
    os.environ.pop("BAMBU_STUDIO_PROFILES", None)
    if env:
        os.environ["BAMBU_STUDIO_PROFILES"] = env
    try:
        s = profiles.use(given)
        return s.path, s.version, s.label
    except profiles.ProfileError as e:
        return "ERROR", str(e), None


D, A = (DATA, "the Studio data folder"), (APP, "the installed Studio app")
check("order 1: --profiles wins", pick([D, A], given=GIVEN, env=APP) == (GIVEN, "02.08.00.10", "--profiles"), pick([D, A], given=GIVEN, env=APP))
check("order 2: then BAMBU_STUDIO_PROFILES", pick([D, A], env=GIVEN) == (GIVEN, "02.08.00.10", "BAMBU_STUDIO_PROFILES"), pick([D, A], env=GIVEN))
check("order 3: then the Studio data folder", pick([D, A]) == (DATA, "02.09.00.95", "the Studio data folder"), pick([D, A]))
check("order 4: then the app", pick([(os.path.join(tmp, "none"), D[1]), A]) == (APP, "02.09.00.91", "the installed Studio app"))
check("order 5: then the bundled copy", pick([])[:2] == (BUNDLED, INDEX["version"]) and pick([])[2] == "the bundled copy", pick([]))
for what, text in (("is not JSON", "{"), ("has no machine_list", '{"version": "1"}'), ("is a list", "[]")):
    bad = os.path.join(tmp, "bad")
    os.makedirs(bad, exist_ok=True)
    with open(os.path.join(bad, "BBL.json"), "w") as fh:
        fh.write(text)
    check("a data folder whose BBL.json %s is skipped" % what, pick([(bad, D[1]), A])[0] == APP, pick([(bad, D[1]), A]))
    r = pick([D, A], given=bad)
    check("--profiles with a BBL.json that %s is an error that names the folder" % what, r[0] == "ERROR" and "--profiles" in r[1] and bad in r[1], r)
BAD = os.path.join(tmp, "bad")
P1S_FILE = FILES[("machine", P1S)][0]
for what, change in (("lists a preset without a name", lambda i: i["process_list"].append({"sub_path": "x"})), ("lists something that is not a table", lambda i: i["filament_list"].append(5)),
                     ("has no process list", lambda i: i.__setitem__("process_list", None))):
    shutil.rmtree(BAD)
    make(BAD, "1")
    with open(os.path.join(BAD, "BBL.json")) as fh:
        idx = json.load(fh)
    change(idx)
    with open(os.path.join(BAD, "BBL.json"), "w") as fh:
        json.dump(idx, fh)
    check("a data folder whose BBL.json %s is skipped" % what, pick([(BAD, D[1]), A])[0] == APP, pick([(BAD, D[1]), A]))
shutil.rmtree(BAD)
make(BAD, "1")
shutil.rmtree(os.path.join(BAD, "BBL"))
check("a data folder with BBL.json and no preset files is skipped", pick([(BAD, D[1]), A])[0] == APP, pick([(BAD, D[1]), A]))
ZIP = os.path.join(tmp, "damaged.zip")
with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("BBL.json", json.dumps(INDEX))
with open(ZIP, "rb") as fh:
    raw = bytearray(fh.read())
raw[60:90] = b"\xff" * 30
with open(ZIP, "wb") as fh:
    fh.write(raw)
r = pick([D], given=ZIP)
check("--profiles with a damaged zip is an error, not a crash", r[0] == "ERROR" and ZIP in r[1], r)
check("--profiles with an empty name is an error, never replaced", pick([D, A], given="")[0] == "ERROR", pick([D, A], given=""))
r = pick([D, A], env=os.path.join(tmp, "nope"))
check("BAMBU_STUDIO_PROFILES with a missing folder is an error, never replaced", r[0] == "ERROR" and "BAMBU_STUDIO_PROFILES" in r[1], r)

# ---- a build from the data folder, validated in the same run ----------------------------------------------------------------
JOB = os.path.join(tmp, "job.toml")
def write_job(fil=PLA):
    with open(JOB, "w") as fh:
        fh.write('output = "o.3mf"\nprinter = "%s"\nprocess = "%s"\n[[filament]]\npreset = "%s"\ncolor = "#FF0000"\n[[object]]\nname = "Cube"\n'
                 '[[object.part]]\nmesh = "%s"\n' % (P1S, PROC, fil, os.path.join(ROOT, "examples", "data", "cube20.stl")))
    return JOB


def cfg_of(p):
    with zipfile.ZipFile(p) as z_:
        return json.loads(z_.read("Metadata/project_settings.config").decode())


write_job()
pick([D, A])
job = load_job(JOB)
s = package.build(job)
cfg = cfg_of(s.path)
check("build: the data folder's value is in the file", cfg["wall_loops"] == "5", cfg["wall_loops"])
check("build: the file version is the option table's, not the profiles' version", cfg["version"] == "02.09.02.62", cfg["version"])
check("build: wall_loops is no change against the system preset", "wall_loops" not in ";".join(cfg.get("different_settings_to_system") or []))
rep = validate.validate(s.path)
check("validate, same place: strict, no finding", not rep.findings, [str(f) for f in rep.findings][:3])
line = "Profiles 02.09.00.95 from the Studio data folder"
check("console summary names the profiles' version and place", line in summary.format_summary(job, s), summary.format_summary(job, s)[:300])
md = summary.format_summary_md(job, s)
check("summary file names them too, without a path", "from the Studio data folder" in md and tmp not in md, md[:400])
pick([])
rep = validate.validate(s.path)
check("validate with other presets: R3 names wall_loops (the validator reads the chosen place)", any(f.rule == "R3" and "wall_loops" in f.msg for f in rep.findings), [str(f) for f in rep.findings][:3])

# ---- a listed preset file is missing: an error that names the place, no other place is used -----------------------------------
HOLE = make(os.path.join(tmp, "hole"), "02.09.00.95", leave_out=PROC)
pick([(HOLE, D[1]), A])
try:
    load_job(JOB); msg = None
except JobError as e:
    msg = " | ".join(e.problems)
check("a listed preset file that is missing: an error naming the preset and the folder", msg and PROC in msg and HOLE in msg, msg)

errs = [str(f) for f in validate.validate(s.path).errors]
check("the validator with that folder: an error that names the folder and does not blame the file", any("could not run" in x and HOLE in x for x in errs)
      and not any("malformed" in x for x in errs), errs[:3])

PJ = os.path.join(tmp, "p.toml")
def patch_run():
    with open(PJ, "w") as fh:
        fh.write('patch = "%s"\noutput = "p.3mf"\n[settings]\nsparse_infill_density = "31%%"\n' % s.path)
    try:
        return patch.run(patch_job.load_patch_job(PJ)), None
    except JobError as e:
        return None, " | ".join(e.problems)
msg = patch_run()[1]
check("patch mode with that folder: names the folder, does not send the user to repair the file", msg and HOLE in msg and "save it first" not in msg, msg)
with open(os.path.join(HOLE, "BBL", *FILES[("process", PROC)][0].split("/")), "w") as fh:
    fh.write("[]")
pick([(HOLE, D[1])])
try:
    load_job(JOB); msg = None
except JobError as e:
    msg = " | ".join(e.problems)
check("a preset file that holds a list: the same clear error", msg and PROC in msg and "cannot be read" in msg, msg)

check("a preset file that cannot be read: the message gives the way out", msg and "Start Bambu Studio once to repair it, or pass --profiles" in msg and BUNDLED in msg, msg)
pick([], given=HOLE)
try:
    load_job(JOB); msg = None
except JobError as e:
    msg = " | ".join(e.problems)
check("the same with a folder from --profiles: only the bundled copy is named", msg and "Start Bambu Studio" not in msg and "--profiles" in msg and BUNDLED in msg, msg)

# ---- a path in BBL.json that leaves the profiles folder ------------------------------------------------------------------------
SECRET = os.path.join(tmp, "secret.json")
with open(SECRET, "w") as fh:
    json.dump({"type": "filament", "name": "Evil", "instantiation": "true"}, fh)
ESC = make(os.path.join(tmp, "escape"), "02.09.00.95")
ESCZIP = os.path.join(tmp, "escape.zip")
with zipfile.ZipFile(ESCZIP, "w") as z:
    z.writestr("BBL.json", "{}")
    z.writestr("BBL/../../secret.json", "{}")
for rel in ("../../secret.json", "filament/../../../secret.json", "..\\..\\secret.json", "\\secret.json", "C:secret.json"):
    for where in (ESC, ESCZIP):
        try:
            profiles.read_profile(where, "BBL/" + rel); err = "read"
        except ValueError as e:
            err = str(e)
        except (OSError, KeyError) as e:
            err = type(e).__name__
        check("%r in a %s is refused" % (rel, "zip" if where == ESCZIP else "folder"), "leaves the profiles folder" in err, err)
with open(os.path.join(ESC, "BBL.json")) as fh:
    idx = json.load(fh)
idx["filament_list"].append({"name": "Evil", "sub_path": "../../secret.json"})
with open(os.path.join(ESC, "BBL.json"), "w") as fh:
    json.dump(idx, fh)
pick([(ESC, D[1])])
try:
    load_job(write_job("Evil")); msg = None
except JobError as e:
    msg = " | ".join(e.problems)
check("a job that names such a preset stops with that reason", msg and "leaves the profiles folder" in msg, msg)
write_job()

# ---- a key the option table does not know -----------------------------------------------------------------------------------
NEWK = make(os.path.join(tmp, "newkey"), "02.10.00.01", extra={"zz_new_setting": "1"})
pick([(NEWK, D[1])])
job = load_job(JOB)
s = package.build(job)
check("a preset key the option table does not know is left out, with a warning that names it", "zz_new_setting" not in cfg_of(s.path)
      and any("zz_new_setting" in w for w in s.warnings), s.warnings)
def user_slot(c):
    c["filament_settings_id"][0] = "My own PLA"
    c["inherits_group"] = ["", PLA, ""]
    c["different_settings_to_system"] = ["", "", ""]
mine = os.path.join(tmp, "mine.3mf")
with zipfile.ZipFile(s.path) as zi, zipfile.ZipFile(mine, "w", zipfile.ZIP_DEFLATED) as zo:
    for i in zi.infolist():
        d = zi.read(i.filename)
        if i.filename == "Metadata/project_settings.config":
            c = json.loads(d.decode()); user_slot(c); d = json.dumps(c, indent=4).encode() + b"\n"
        zo.writestr(i.filename, d)
s.path = mine
pr, msg = patch_run()
check("patch mode gives the same warning, also when a slot holds a user preset", pr and any("zz_new_setting" in w for w in pr.warnings), msg or pr.warnings)
check("the patch summary file names the profiles", pr and "from the Studio data folder" in patch.format_summary_md(pr), msg)
PARENT = FILES[("process", PROC)][1]["inherits"]
p = os.path.join(DATA, "BBL", *FILES[("process", PARENT)][0].split("/"))
PNEW = os.path.join(tmp, "parentkey")
shutil.copytree(DATA, PNEW)
with open(p.replace(DATA, PNEW), "w") as fh:
    json.dump(dict(FILES[("process", PARENT)][1], zz_parent_setting="1", ironing_type="zz_new_value"), fh)
pick([(PNEW, D[1])])
w = " ".join(load_job(JOB).warnings)
check("an unknown key in a parent preset is named too", "zz_parent_setting" in w, w)
check("an unknown value of a known setting is named", "ironing_type = zz_new_value" in w, w)
pick([])
ps = profiles.ProfileSet("2.9.2.62")
check("the bundled presets give no such warning (every selectable preset)", ps.left_out([(k, n) for k in profiles.KINDS for n in ps.names(k)]) is None,
      ps.left_out([(k, n) for k in profiles.KINDS for n in ps.names(k)]))
pick([D])
check("no such warning without one", not any("left out" in w for w in load_job(JOB).warnings), load_job(JOB).warnings)

# ---- a user preset takes its parent from the same place ----------------------------------------------------------------------
UDATA = os.path.join(tmp, "udata")
os.makedirs(os.path.join(UDATA, "user", "1234567890", "filament"))
PLA2 = make(os.path.join(tmp, "pla2"), "02.09.00.95")
p = os.path.join(PLA2, "BBL", *FILES[("filament", PLA)][0].split("/"))
with open(p, "w") as fh:
    json.dump(dict(FILES[("filament", PLA)][1], filament_density=["1.99"]), fh)
with open(os.path.join(UDATA, "user", "1234567890", "filament", "Test Root PLA.json"), "w") as fh:
    json.dump({"type": "filament", "name": "Test Root PLA", "from": "User", "inherits": PLA, "version": "02.00.00.00", "filament_flow_ratio": ["0.91"]}, fh)
pick([(PLA2, D[1])])
c = cfg_of(package.build(load_job(write_job("Test Root PLA"), user_presets=UDATA)).path)
check("a user preset's parent comes from the same place", c["filament_density"] == ["1.99"] and "0.91" in c["filament_flow_ratio"], (c["filament_density"], c["filament_flow_ratio"]))
write_job()
studio_detect.profile_roots = real_roots
os.environ.clear(); os.environ.update(real_env)

# ---- the command lines -------------------------------------------------------------------------------------------------------
def cli(script, *a):
    r_ = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", script)] + list(a), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        universal_newlines=True, env=dict(os.environ, BAMBU_STUDIO_PROFILES=BUNDLED))
    return r_.returncode, r_.stdout, r_.stderr


out = os.path.join(tmp, "cli.3mf")
rc, o, e = cli("build_bambu_3mf.py", JOB, "--profiles", GIVEN, "--out", out)
check("command line: --profiles builds from that folder", rc == 0 and cfg_of(out)["wall_loops"] == "7" and "Profiles 02.08.00.10 from --profiles" in o, (rc, o[-300:], e))
rc, o, e = cli("validate_bambu_3mf.py", out, "--profiles", GIVEN)
check("command line: the validator takes --profiles", rc == 0, (rc, o, e))
rc, o, e = cli("build_bambu_3mf.py", "--list", "process", "--profiles", GIVEN)
check("command line: --list takes --profiles", rc == 0 and o.split("\n")[:-1] == [PROC], (rc, o, e))
rc, o, e = cli("build_bambu_3mf.py", "--calib-status", PLA, "--profiles", GIVEN)
check("command line: --calib-status takes --profiles", rc == 0 and "Calibration status" in o, (rc, o, e))
patchjob = os.path.join(tmp, "patch.toml")
with open(patchjob, "w") as fh:
    fh.write('patch = "%s"\noutput = "patched.3mf"\n[settings]\nwall_loops = 3\n' % out)
rc, o, e = cli("build_bambu_3mf.py", patchjob, "--profiles", GIVEN)
check("command line: patch mode takes --profiles", rc == 0 and cfg_of(os.path.join(tmp, "patched.3mf"))["wall_loops"] == "3", (rc, o, e))
for script, a in (("build_bambu_3mf.py", [JOB]), ("build_bambu_3mf.py", ["--list", "printer"]), ("validate_bambu_3mf.py", [out])):
    rc, o, e = cli(script, *(a + ["--profiles", os.path.join(tmp, "nope")]))
    check("command line: %s %s with a folder that does not work: exit 2, one clear line" % (script, os.path.basename(a[0])), rc == 2 and "--profiles" in e and "Traceback" not in e, (rc, o, e))
rc, o, e = cli("build_bambu_3mf.py", JOB, "--profiles")
check("command line: --profiles without a value", rc == 2 and "--profiles needs" in e, (rc, e))

shutil.rmtree(tmp, ignore_errors=True)
print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
