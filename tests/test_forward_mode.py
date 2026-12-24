#!/usr/bin/env python3
"""1.3.0 forward-compatible mode: a new Studio release never stops a build before the builder is updated.
The installed Studio is faked (no Studio needed): same as supported, newer 2.x, newer major, older,
--strict-version and strict_version = true, and a pinned version. Also patch mode and the validator on a file saved by a newer 2.x
with unknown keys (made from the sanitized real 2.9.1 save in tests/data, never a private file).
Run: python3 -I tests/test_forward_mode.py"""
import contextlib, io, json, os, sys, tempfile, zipfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import job as jobmod, package, patch, patch_job, studio_detect, validate, versions  # noqa: E402
from bambu3mf.profiles import STUDIO_VERSIONS  # noqa: E402
import build_bambu_3mf as cli  # noqa: E402

fails = []
measured = 0


def check(name, cond, extra=""):
    global measured
    measured += 1
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:400]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


tmp = tempfile.mkdtemp()
MESH = os.path.join(H, "..", "examples", "data", "slab1.stl")
NEWEST = STUDIO_VERSIONS[-1]
OLDER = "2.9.1.70"
NEWER_2X = "2.%d.0.10" % (int(NEWEST.split(".")[1]) + 1)          # always newer than the newest supported 2.x
NEWER_3X = "3.0.0.1"


def job_file(extra=""):
    p = os.path.join(tmp, "j%d.toml" % len(os.listdir(tmp)))
    open(p, "w").write('''%s
printer = "Bambu Lab P1S 0.4 nozzle"
process = "0.20mm Standard @BBL X1C"
[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#FF0000"
[[object]]
name = "Block"
[[object.part]]
mesh = "%s"
filament = 1
''' % (extra, MESH))
    return p


@contextlib.contextmanager
def fake_studio(version, exe=None, slice_ok=True):
    old = (studio_detect.detect, studio_detect.find_cli, studio_detect.slice_details)
    studio_detect.detect = lambda: version
    studio_detect.find_cli = lambda override=None: (exe, "fake") if exe else (None, "no Bambu Studio program found (fake)")
    studio_detect.slice_details = lambda e, f, timeout=900: (slice_ok, "fake slice %s" % ("OK" if slice_ok else "failed"), [])
    try:
        yield
    finally:
        studio_detect.detect, studio_detect.find_cli, studio_detect.slice_details = old


def run_cli(args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cli.main(args)
    return rc, out.getvalue(), err.getvalue()


# ---- A. versions.choose ------------------------------------------------------------------------------------------------------
S = STUDIO_VERSIONS
c = versions.choose("auto", NEWEST, S)
check("A1 installed = newest supported: builds for it, no warning", c.version == NEWEST and c.warning is None and c.mode == "exact")
c = versions.choose("auto", NEWER_2X, S)
check("A3 newer 2.x: builds for the newest supported, with the forward warning", c.version == NEWEST and c.mode == "newer"
      and "Built for Studio %s. Your Studio is %s. Studio opens this as an older project and keeps all settings. A builder update may follow." % (NEWEST, NEWER_2X) == c.warning, c.warning)
check("A4 newer 2.x: no automatic slice check", c.auto_slice_check is False)
c = versions.choose("auto", NEWER_3X, S)
check("A5 newer major: builds for the newest supported with a stronger warning and an automatic slice check",
      c.version == NEWEST and c.mode == "newer-major" and c.auto_slice_check and "newer MAJOR" in c.warning and "geometry only" in c.warning, c.warning)
c = versions.choose("auto", OLDER, S)
check("A6 older: builds for the bundled version, with a warning that names both", c.version == NEWEST and c.mode == "older"
      and c.warning.startswith("Built for Studio %s. Your Studio is %s, which is older." % (NEWEST, OLDER)), c.warning)
c = versions.choose(NEWEST, OLDER, S)
check("A7 older installed but the job pins the bundled version: builds, no warning", c.version == NEWEST and c.mode == "pinned" and not c.warning)
for det in (NEWER_2X, NEWER_3X, OLDER):
    try:
        versions.choose("auto", det, S, strict=True); msg = None
    except versions.VersionError as e:
        msg = str(e)
    check("A8 strict mode keeps the 1.2.0 hard stop for %s" % det, msg and msg.startswith("Installed Bambu Studio is %s. Supported: " % det), msg)
c = versions.choose(NEWEST, NEWER_3X, S, strict=True)
check("A9 strict mode with a pinned version still builds", c.version == NEWEST)
c = versions.choose("auto", None, S)
check("A10 no Studio found: newest supported, a note and no warning", c.version == NEWEST and c.note and c.warning is None)
c = versions.choose("auto", "2.9.x-beta", S)
check("A15 version text that does not parse: newest supported, with a warning that quotes the text",
      c.version == NEWEST and c.mode == "unreadable" and c.warning == "Could not read the installed Studio version (2.9.x-beta). Built for Studio %s." % NEWEST, c.warning)
try:
    versions.choose("auto", "2.9.x-beta", S, strict=True); msg = None
except versions.VersionError as e:
    msg = str(e)
check("A16 version text that does not parse, strict mode: hard stop", msg and msg.startswith("Installed Bambu Studio is 2.9.x-beta. Supported: "), msg)
check("A12 file_choice: newer 2.x file uses the newest tables", versions.file_choice(NEWER_2X, S) == (NEWEST, "newer"))
check("A13 file_choice: newer major file gets no tables", versions.file_choice(NEWER_3X, S) == (None, None))
check("A14 file_choice: another build of a supported version", versions.file_choice(NEWEST.rsplit(".", 1)[0] + ".1", S) == (NEWEST, "build"))

check("A17 file_choice: an older 2.x file uses the bundled tables, from 2.8.2 on",
      versions.file_choice(OLDER, S) == (NEWEST, "older") and versions.file_choice("2.8.2.61", S) == (NEWEST, "older") and versions.file_choice("2.8.1.99", S) == (None, None))

# ---- B. load_job with a faked installed Studio -------------------------------------------------------------------------------
with fake_studio(NEWER_2X):
    j = jobmod.load_job(job_file())
    check("B1 newer 2.x: job loads for the newest supported", j.studio == NEWEST)
    check("B2 newer 2.x: the warning is in the job warnings (console and summary)", any("Built for Studio %s" % NEWEST in w for w in j.warnings), j.warnings)
    try:
        jobmod.load_job(job_file('strict_version = true')); msg = None
    except jobmod.JobError as e:
        msg = "; ".join(e.problems)
    check("B3 strict_version = true in the job: hard stop", msg and "Installed Bambu Studio is %s" % NEWER_2X in msg, msg)
    try:
        jobmod.load_job(job_file(), strict_version=True); msg = None
    except jobmod.JobError as e:
        msg = "; ".join(e.problems)
    check("B4 strict_version argument (the --strict-version flag): hard stop", msg and "Installed Bambu Studio is" in msg, msg)
    j = jobmod.load_job(job_file('studio = "%s"' % ".".join(NEWEST.split(".")[:3])))
    check("B5 pinned version builds for the pin, no warning", j.studio == NEWEST and not any("Built for Studio" in w for w in j.warnings))
    try:
        jobmod.load_job(job_file('strict_version = "yes"')); msg = None
    except jobmod.JobError as e:
        msg = "; ".join(e.problems)
    check("B6 strict_version must be a boolean", msg and "strict_version" in msg, msg)
with fake_studio(OLDER):
    j = jobmod.load_job(job_file())
    check("B7 older installed Studio: builds, with the warning", j.studio == NEWEST and any("which is older" in w for w in j.warnings), j.warnings)
    check("B7 a job with no setting that is new in 2.9.2: the warning names none", not any(" ignores: " in w for w in j.warnings), j.warnings)
NEW_KEYS = '''plate_type = "3D Effect Plate"
purge = { "1>2" = 1200, "2>1" = 300 }
printer = "Bambu Lab P1S 0.4 nozzle"
process = "0.20mm Standard @BBL X1C"
[settings]
seam_headroom = 20
[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#FF0000"
[filament.settings]
bed_temp = 60
[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#00FF00"
[[object]]
name = "Block"
[[object.part]]
mesh = "%s"
filament = 1
[object.part.settings]
color_penetration_cross_parts = false
''' % MESH
nk = os.path.join(tmp, "newkeys.toml")
with open(nk, "w") as fh:
    fh.write(NEW_KEYS)
IGNORED = (" Studio %s ignores: 3D Effect Plate, cross_part_color_penetration, effect_plate_temp, purge volumes above 900 mm3, seam_embedded_headroom.")
for installed, named in ((OLDER, True), ("2.8.2.61", True), (NEWEST.rsplit(".", 1)[0] + ".1", False), (NEWER_2X, False), (NEWEST, False)):
    with fake_studio(installed):
        w = [x for x in jobmod.load_job(nk).warnings if " ignores: " in x]
        check("B10 Studio %s: the warning %s" % (installed, "names the settings it ignores" if named else "names no ignored setting"),
              (len(w) == 1 and "which is older" in w[0] and w[0].endswith(IGNORED % installed)) if named else not w, w)
rng = os.path.join(tmp, "range.toml")
with open(rng, "w") as fh:
    fh.write(open(job_file()).read() + '[object.settings]\nseam_headroom = 5\n')
with fake_studio(OLDER):
    w = [x for x in jobmod.load_job(rng).warnings if " ignores: " in x]
    check("B11 a setting on one object is named too", len(w) == 1 and w[0].endswith("ignores: seam_embedded_headroom."), w)
j = jobmod.load_job(job_file('studio = "2.8.2"'))
check("B8 a pin to a version that is not bundled: builds for the bundled version and says so",
      j.studio == NEWEST and any('studio = "2.8.2"' in w and NEWEST in w for w in j.warnings), j.warnings)
with fake_studio(OLDER):
    j = jobmod.load_job(job_file('studio = "2.9.1"'))
    check("B8 the same pin with an older Studio installed: the older-Studio warning is there too", any("which is older" in w for w in j.warnings), j.warnings)
with fake_studio(NEWER_3X):
    j = jobmod.load_job(job_file('studio = "2.9.1"'))
    check("B8 the same pin with a newer MAJOR Studio: its warning and the slice check", j.auto_slice_check and any("newer MAJOR" in w for w in j.warnings), j.warnings)
try:
    jobmod.load_job(job_file('studio = "2.8.2"'), strict_version=True); msg = None
except jobmod.JobError as e:
    msg = "; ".join(e.problems)
check("B9 the same pin with strict_version: hard stop", msg and "is not supported" in msg, msg)

# ---- C. the command line ------------------------------------------------------------------------------------------------------
jp = job_file()
with fake_studio(NEWER_2X):
    rc, out, err = run_cli([jp, "--out", os.path.join(tmp, "c1.3mf")])
    check("C1 newer 2.x: exit 0", rc == 0, err)
    check("C2 newer 2.x: the warning is printed", "Built for Studio %s. Your Studio is %s" % (NEWEST, NEWER_2X) in out, out)
    md = open(os.path.join(tmp, "c1.summary.md")).read()
    check("C3 newer 2.x: the warning is in the summary file", "Built for Studio %s" % NEWEST in md)
    rc, out, err = run_cli([jp, "--strict-version", "--out", os.path.join(tmp, "c2.3mf")])
    check("C4 --strict-version: exit 1 with the hard stop", rc == 1 and "Installed Bambu Studio is %s" % NEWER_2X in err, (rc, err))
with fake_studio(NEWER_3X):
    rc, out, err = run_cli([jp, "--out", os.path.join(tmp, "c3.3mf")])
    check("C5 newer major, no Studio program found: exit 0, slice check reported as not run", rc == 0 and "slice check: not run" in out, (rc, out, err))
with fake_studio(NEWER_3X, exe="/fake/bambu-studio", slice_ok=True):
    rc, out, err = run_cli([jp, "--out", os.path.join(tmp, "c4.3mf")])
    check("C6 newer major with Studio: slice check runs automatically and passes", rc == 0 and "run automatically" in out and "fake slice OK" in out, (rc, out))
with fake_studio(NEWER_3X, exe="/fake/bambu-studio", slice_ok=False):
    rc, out, err = run_cli([jp, "--out", os.path.join(tmp, "c5.3mf")])
    check("C7 newer major with Studio: a failed automatic slice check is exit 1", rc == 1 and "fake slice failed" in out, (rc, out))
with fake_studio(NEWEST):
    rc, out, err = run_cli([jp, "--out", os.path.join(tmp, "c6.3mf")])
    check("C8 supported Studio: no forward warning", rc == 0 and "Built for Studio" not in out, out)
check("C9 the 3MF built under a newer 2.x is byte-identical to the one built for the newest supported version",
      open(os.path.join(tmp, "c1.3mf"), "rb").read() == open(os.path.join(tmp, "c6.3mf"), "rb").read())

# ---- D. patch mode and the validator on a file saved by a newer 2.x ---------------------------------------------------------
PS, MS, M3 = "Metadata/project_settings.config", "Metadata/model_settings.config", "3D/3dmodel.model"
src = os.path.join(H, "data", "four-color-autocalc-291.3mf")
newer = os.path.join(tmp, "saved-by-newer.3mf")
nv = versions.vtuple(NEWER_2X)
stamp = "%02d.%02d.%02d.%02d" % nv
with zipfile.ZipFile(src) as z, zipfile.ZipFile(newer, "w", zipfile.ZIP_DEFLATED) as zo:
    for i in z.infolist():
        data = z.read(i.filename)
        if i.filename == M3:
            data = data.replace(b"BambuStudio-02.09.01.70", ("BambuStudio-" + stamp).encode())
        elif i.filename == PS:
            cfg = json.loads(data.decode("utf-8"))
            cfg["version"] = stamp
            cfg["future_setting_from_newer_studio"] = "1"
            cfg = dict(sorted(cfg.items()))
            data = (json.dumps(cfg, indent=4, ensure_ascii=False) + "\n").encode("utf-8")
        elif i.filename == MS:
            data = data.replace(b'<metadata key="extruder" value="1"/>',
                                b'<metadata key="extruder" value="1"/>\n    <metadata key="future_object_key" value="1"/>', 1)
        zo.writestr(i, data)

d_def = validate.validate(newer).findings
errs = [f for f in d_def if f.level == "error"]
check("D1 validator: a newer-2.x file has no errors in default mode", not errs, ["%s %s" % (f.rule, f.msg[:120]) for f in errs])
check("D2 validator: the note says it is checked against the newest supported rules",
      any(f.rule == "R16" and "newer than the newest supported" in f.msg and NEWEST in f.msg for f in d_def), [f.msg[:100] for f in d_def if f.rule == "R16"])
check("D3 validator: the unknown project key is a warning", any("future_setting_from_newer_studio" in f.msg and f.level == "warning" for f in d_def))
check("D4 validator: the unknown object key is a warning", any("future_object_key" in f.msg and f.level == "warning" for f in d_def),
      [(f.rule, f.level, f.msg[:80]) for f in d_def])

jpp = os.path.join(tmp, "patch.toml")
outp = os.path.join(tmp, "patched.3mf")
open(jpp, "w").write('patch = "%s"\noutput = "%s"\n[settings]\nwall_loops = 5\n' % (newer, outp))
try:
    r = patch.run(patch_job.load_patch_job(jpp)); msg = None
except Exception as e:                                     # noqa: BLE001
    r, msg = None, "%s: %s" % (type(e).__name__, getattr(e, "problems", e))
check("D5 patch mode: a newer-2.x file is patched (no refusal)", r is not None, msg)
if r is not None:
    check("D6 patch mode: the summary warns that the file is from a newer Studio", any("newer than the newest supported" in w for w in r.warnings), r.warnings)
    rc, out, err = run_cli([jpp, "--out", os.path.join(tmp, "patched2.3mf")])
    check("D7 patch mode from the command line: exit 0", rc == 0, err[-400:])
    with zipfile.ZipFile(newer) as a, zipfile.ZipFile(outp) as b:
        cfg_out = json.loads(b.read(PS).decode("utf-8"))
        check("D8 the patched setting is set", cfg_out.get("wall_loops") == "5", cfg_out.get("wall_loops"))
        check("D9 the unknown key is kept as it is", cfg_out.get("future_setting_from_newer_studio") == "1")
        same = [n for n in a.namelist() if n not in (PS,) and n in b.namelist()]
        diff = [n for n in same if a.read(n) != b.read(n)]
        check("D10 every untouched entry is byte-identical (%d entries)" % len(same), same and not diff, diff)
    errs2 = validate.validate(outp).errors
    check("D11 the patched file validates with warnings only", not errs2, ["%s %s" % (f.rule, f.msg[:120]) for f in errs2])

too_new = os.path.join(tmp, "saved-by-3x.3mf")
with zipfile.ZipFile(newer) as z, zipfile.ZipFile(too_new, "w", zipfile.ZIP_DEFLATED) as zo:
    for i in z.infolist():
        data = z.read(i.filename)
        if i.filename in (M3, PS):
            data = data.replace(stamp.encode(), b"03.00.00.01")
        zo.writestr(i, data)
open(jpp, "w").write('patch = "%s"\noutput = "%s"\n[settings]\nwall_loops = 5\n' % (too_new, os.path.join(tmp, "p3.3mf")))
try:
    patch.run(patch_job.load_patch_job(jpp)); msg = None
except Exception as e:                                     # noqa: BLE001
    msg = "; ".join(getattr(e, "problems", [str(e)]))
check("D12 patch mode refuses a file from a newer MAJOR Studio, with the reason", bool(msg) and "3.0.0.1" in msg, msg)

print("\n%d checks measured, %d failed" % (measured, len(fails)))
if measured == 0:
    print("NOT CHECKED")
    sys.exit(1)
sys.exit(1 if fails else 0)
