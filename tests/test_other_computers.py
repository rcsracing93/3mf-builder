#!/usr/bin/env python3
"""Windows and Linux ways to fail, simulated with fake folders (2.1.0, bug hunt G7): the user's files are not overwritten, open files,
code pages, damaged Studio files, paths. Run: python3 -I tests/stub_run.py tests/test_other_computers.py"""
import json, os, subprocess, sys, tempfile, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)
import harness  # noqa: E402,F401 - the bundled presets, never those of an installed Studio
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
tmp = tempfile.mkdtemp()
os.environ["BAMBU_STUDIO_USER_DIR"] = os.path.join(tmp, "no-user-presets")
os.environ["HOME"] = os.path.join(tmp, "home")
os.makedirs(os.environ["BAMBU_STUDIO_USER_DIR"])
os.makedirs(os.environ["HOME"])
from bambu3mf import package, privacy, studio_detect, userpresets  # noqa: E402
studio_detect.detect = lambda: None
from bambu3mf.job import load_job, JobError  # noqa: E402
import sanitize_3mf  # noqa: E402

fails = []
CUBE = os.path.join(HERE, "data", "cube20.stl")


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def write(name, data):
    p = os.path.join(tmp, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return p


def job(mesh=CUBE, name="Box", output=""):
    return ('%s\nstudio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n[[filament]]\n'
            'preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#111111"\n[[object]]\nname = "%s"\n[[object.part]]\nmesh = "%s"\n' % (output, name, mesh))


def build(path, out=None):
    try:
        return package.build(load_job(path), out), ""
    except JobError as e:
        return None, "\n".join(e.problems)
    except Exception as e:                                      # noqa: BLE001
        return None, "RAW %s: %s" % (type(e).__name__, e)


def patched(obj, name, value, fn):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        return fn()
    finally:
        setattr(obj, name, old)


# ---- the user's own files ----------------------------------------------------------------------------------------------
s, e = build(write("seed.toml", job()))
seed = open(s.path, "rb").read()
write("own/bracket.3mf", seed)
s, e = build(write("own/bracket.toml", job("bracket.3mf")))
check("a job without output next to its mesh of the same name: refused, the mesh is not overwritten",
      s is None and "bracket.3mf" in e and "output" in e and open(os.path.join(tmp, "own", "bracket.3mf"), "rb").read() == seed, e)
s, e = build(write("own/other.toml", job("bracket.3mf")), os.path.join(tmp, "own", "bracket.3mf"))
check("the same with --out", s is None and open(os.path.join(tmp, "own", "bracket.3mf"), "rb").read() == seed, e)

# ---- output that cannot be written -----------------------------------------------------------------------------------------
def denied(*_a, **_k):
    raise PermissionError(13, "Access is denied")


p = write("lock/x.toml", job())
s, e = patched(package.os, "replace", denied, lambda: build(p))
check("the output is open in another program (Windows): a message that says what to do, no left-over file",
      s is None and "RAW" not in e and "close" in e and os.listdir(os.path.dirname(p)) == ["x.toml"], (e, os.listdir(os.path.dirname(p))))
s, e = build(p, os.path.join(tmp, "missing", "x.3mf"))
check("the output folder does not exist: said so", s is None and "folder" in e and "does not exist" in e and ".part" not in e, e)

# ---- job files as Windows programs save them ---------------------------------------------------------------------------------
for name, data in (("bom.toml", b"\xef\xbb\xbf" + job().encode()), ("u16.toml", job().encode("utf-16"))):
    s, e = build(write("enc/" + name, data))
    check("job file %s: read" % name, bool(s), e)
raw = {"studio": "2.9.2", "printer": "Bambu Lab P1S 0.4 nozzle", "process": "0.20mm Standard @BBL X1C", "filament": [
    {"preset": "Bambu PLA Basic @BBL P1S 0.4 nozzle", "color": "#111111"}], "object": [{"part": [{"mesh": CUBE}]}]}
s, e = build(write("enc/j.json", b"\xef\xbb\xbf" + json.dumps(raw).encode()))
check("JSON job with a byte order mark: read", bool(s), e)
s, e = build(write("win/a.toml", job(r"C:\Users\anna\cube.stl")))
check(r'mesh = "C:\Users\...": the message explains the backslash', s is None and "single quotes" in e, e)
s, e = build(write("win/b.toml", job(output='output = "C:\\temp\\new.3mf"')))
check(r'output = "C:\temp\new.3mf": refused, explaining the backslash', s is None and "single quotes" in e, e)

# ---- a console with a Windows code page ----------------------------------------------------------------------------------------
env = dict(os.environ, PYTHONIOENCODING="cp1252")


def cli(script, *args):
    r = subprocess.run([sys.executable, "-B", os.path.join(HERE, "stub_run.py"), os.path.join(SCRIPTS, script)] + list(args), env=env, capture_output=True)
    return r.returncode, r.stdout.decode("cp1252", "replace"), r.stderr.decode("cp1252", "replace")


p = write("cp/x.toml", job(name="\u041a\u043e\u0440\u043e\u0431\u043a\u0430"))
rc, o, e = cli("build_bambu_3mf.py", p)
check("cp1252 output, a Cyrillic object name: the build ends well and writes its summary", rc == 0 and "Traceback" not in e and os.path.isfile(os.path.join(tmp, "cp", "x.summary.md")), (rc, e[-250:]))
dst = os.path.join(tmp, "cp", "x.3mf")
bad = os.path.join(tmp, "cp", "bad.3mf")
with zipfile.ZipFile(dst) as zi, zipfile.ZipFile(bad, "w") as zo:
    for i in zi.infolist():
        d = zi.read(i.filename)
        zo.writestr(i.filename, d.replace(b'"curr_bed_type": "Textured PEI Plate"', '"curr_bed_type": "\u041a"'.encode()) if i.filename.endswith("project_settings.config") else d)
rc, o, e = cli("validate_bambu_3mf.py", bad)
check("cp1252 output: the validator prints its findings", rc == 1 and "R17" in o and "Traceback" not in e, (rc, o[-100:], e[-250:]))

# ---- the privacy cleaner closes its files (Windows cannot rename an open file) ----------------------------------------------------
opened = []


class Seen(zipfile.ZipFile):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        opened.append(self)


real_replace, state = os.replace, []


def replace(a, b):
    state.append([z.filename for z in opened if z.fp is not None])
    real_replace(a, b)


src = write("clean/in.3mf", seed)
patched(zipfile, "ZipFile", Seen, lambda: patched(sanitize_3mf.os, "replace", replace, lambda: sanitize_3mf.sanitize(src, src)))
check("sanitize_3mf: no file is open when the result is put in place", state == [[]], state)
try:
    rc = sanitize_3mf.main([os.path.join(tmp, "nope.3mf"), os.path.join(tmp, "o.3mf")])
except Exception as x:                                          # noqa: BLE001
    rc = repr(x)
check("sanitize_3mf with a missing file: a message, exit 2", rc == 2, rc)
for t, want in (("D:/anna/secret/x.stl", 1), ("/media/anna/usb/x.stl", 1), ("/run/user/1000/x.stl", 1), ("http://schemas.bambulab.com/package/2021", 0),
                ("https://example.org/a/b", 0), (r"C:\Users\anna\x.stl", 1)):
    got = len([x for x in privacy.scan_text("t", '"%s"' % t) if "path" in x])
    check("privacy scan of %s: %d finding(s)" % (t, want), got == want, got)

# ---- damaged or unusual Studio files -----------------------------------------------------------------------------------------------
for name, text in (("list", '{"app": []}'), ("null", '{"app": null}'), ("deep", "[" * 200000)):
    try:
        got = studio_detect.from_conf(write("conf/%s.conf" % name, text))
    except (Exception, RecursionError) as x:                    # noqa: BLE001
        got = repr(x)[:80]
    check("BambuStudio.conf (%s): no version, no crash" % name, got is None, got)
got = studio_detect.from_conf(write("conf/bom.conf", b"\xef\xbb\xbf" + b'{"app": {"version": "02.09.02.62"}}'))
check("BambuStudio.conf with a byte order mark: read", got == "2.9.2.62", got)
for name, data in (("cut", b'<?xml version="1.0"?><plist version="1.0"><dict><key>CFB'), ("list", b'<?xml version="1.0"?><plist version="1.0"><array/></plist>')):
    try:
        got = studio_detect.from_plist(write("plist/%s.plist" % name, data))
    except Exception as x:                                      # noqa: BLE001
        got = repr(x)[:80]
    check("Info.plist (%s): no version, no crash" % name, got is None, got)


def on(platform, fn, **env_):
    old = {k: os.environ.get(k) for k in env_}
    os.environ.update(env_)
    try:
        return patched(studio_detect.sys, "platform", platform, fn)
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


home = os.environ["HOME"]
dirs = on("linux", lambda: list(studio_detect.data_dirs()), XDG_CONFIG_HOME="")
check("Linux, XDG_CONFIG_HOME is empty: ~/.config", dirs[0] == os.path.join(home, ".config", "BambuStudio"), dirs)
dirs = on("win32", lambda: list(studio_detect.data_dirs()), APPDATA="")
check("Windows, APPDATA is empty: the usual folder", dirs[0].startswith(home), dirs)
flat = os.path.join(home, ".var", "app", "com.bambulab.BambuStudio", "config", "BambuStudio")
os.makedirs(os.path.join(flat, "user"))
got = on("linux", lambda: patched(os, "environ", {k: v for k, v in os.environ.items() if k not in ("BAMBU_STUDIO_USER_DIR", "XDG_CONFIG_HOME")}, userpresets.source))
check("Linux, Studio from Flatpak: its data folder is used", got[0] == flat, got)

# ---- the program for the slice check -------------------------------------------------------------------------------------------------
apps = os.path.join(home, "Applications")


def app(name):
    os.chmod(write(os.path.join(apps, name), "#!/bin/sh\n"), 0o755)


app("Obsidian.AppImage")
got = on("linux", studio_detect.default_places)
check("Linux: an AppImage of another program is not taken for Studio", not [p for p in got if "Obsidian" in p], got)
app("Bambu_Studio_linux_v02.08.02.61.AppImage")
app("Bambu_Studio_linux_v02.09.02.62.AppImage")
got = [os.path.basename(p) for p in on("linux", studio_detect.default_places) if p.endswith(".AppImage")]
check("Linux: of two Studio AppImages, the newer one first", got == ["Bambu_Studio_linux_v02.09.02.62.AppImage", "Bambu_Studio_linux_v02.08.02.61.AppImage"], got)
cwd = os.getcwd()
os.chdir(apps)
got = studio_detect.find_cli("Obsidian.AppImage")[0]
os.chdir(cwd)
check("a --studio-path in the current folder is made a full path", got and os.path.isabs(got), got)

fake = write("fake[1]/studio", '#!%s\nimport sys, os\no = sys.argv[sys.argv.index("--outputdir") + 1]\n'
             'open(os.path.join(o, "result.json"), "wb").write(\'{"return_code": 0, "error_string": "\\u00c1", "sliced_plates": []}\'.encode())\n'
             'open(os.path.join(o, "plate_1.gcode"), "w").write("; x\\n")\n' % sys.executable)
os.chmod(fake, 0o755)
old_dir = tempfile.tempdir
tempfile.tempdir = os.path.dirname(fake)
ok, msg, _p = studio_detect.slice_details(fake, dst)
tempfile.tempdir = old_dir
check("slice check in a temp folder with [1] in its name: the good slice is reported as good", ok, msg)
real_open = open


def open1252(f, mode="r", *a, **k):
    if "b" not in mode and "encoding" not in k:
        k["encoding"] = "cp1252"
    return real_open(f, mode, *a, **k)


studio_detect.open = open1252
ok, msg, _p = studio_detect.slice_details(fake, dst)
del studio_detect.open
check("... and with a Windows code page", ok, msg)

# ---- second look (G9) ------------------------------------------------------------------------------------------------------------------
good = write("keep/x.3mf", seed)


def refuse(path, *_a, **_k):
    os.remove(path)
    raise JobError(["support: refused"])


two = job().replace("[[object]]", '[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#222222"\n[[object]]', 1)
p = write("keep/x.toml", two)
s, e = patched(package, "_check_support_output", refuse, lambda: build(p))
check("a job that the last check refuses: the user's earlier 3MF stays, nothing is left over",
      s is None and "refused" in e and os.path.isfile(good) and open(good, "rb").read() == seed and sorted(os.listdir(os.path.dirname(p))) == ["x.3mf", "x.toml"],
      (e, os.listdir(os.path.dirname(p))))


def full(*_a, **_k):
    raise OSError(28, "No space left on device")


p = write("full/x.toml", job())
s, e = patched(package.Writer, "stream", full, lambda: build(p))
check("a full disk: no partial file stays", s is None and "space" in e and os.listdir(os.path.dirname(p)) == ["x.toml"], (e, os.listdir(os.path.dirname(p))))
os.makedirs(os.path.join(tmp, "dir", "x.3mf"))
s, e = build(write("dir/x.toml", job()))
check("the output name is a folder: said so", s is None and "is a folder" in e and "Studio" not in e, e)
out = os.path.join(tmp, "Users", "anna", "box.3mf")
os.makedirs(os.path.dirname(out))
j = load_job(write("title/x.toml", job(output='output = "%s"' % out)))
check("a full path in output: the project title is the bare name", j.title == "box", j.title)


def zipped(name, edit, extra=()):
    f = os.path.join(tmp, "clean", name)
    with zipfile.ZipFile(dst) as zi, zipfile.ZipFile(f, "w") as zo:
        for i in zi.infolist():
            zo.writestr(i.filename, edit(i.filename, zi.read(i.filename)))
        for n, d in extra:
            zo.writestr(n, d)
    return f


def clean(f):
    o = f[:-4] + "-out.3mf"
    try:
        rc = sanitize_3mf.main([f, o])
    except Exception as x:                                      # noqa: BLE001
        rc = repr(x)
    return rc, o


def crlf(n, d):
    return d.replace(b'<metadata name="Title">x<', b'<metadata name="Title">Lamp for Anna Miller<').replace(b"\n", b"\r\n") if n == "3D/3dmodel.model" else d


f = zipped("crlf.3mf", crlf)
with zipfile.ZipFile(f) as z:
    had = b"Anna Miller" in z.read("3D/3dmodel.model")
rc, o = clean(f)
with zipfile.ZipFile(o) as z:
    root = z.read("3D/3dmodel.model")
check("sanitize_3mf, a model with Windows line ends: title and date are removed", had and rc == 0 and b"Anna" not in root and root.count(b"2000-01-01") == 2 and
      b'name="Application">BambuStudio' in root, (had, rc, root[:900]))


def notes(n, d):
    if n != "Metadata/project_settings.config":
        return d
    cfg = json.loads(d.decode())
    cfg["filament_notes"] = ["see\n/Users/anna/spools.txt or anna@example.org"]
    return json.dumps(cfg).encode()


rc, o = clean(zipped("notes.3mf", notes))
check("sanitize_3mf: a path and an e-mail address in the notes are refused", rc == 2 and not os.path.exists(o), rc)
GC = b"; HEADER_BLOCK_START\n; total layer number: 5\n; post_process = /Users/anna/fix.py\nG1 X1\n"
rc, o = clean(zipped("gcode.3mf", lambda n, d: d, [("Metadata/plate_1.gcode", GC)]))
check("sanitize_3mf: a path in the G-code of a sliced file is refused", rc == 2 and not os.path.exists(o), rc)
rc, o = clean(zipped("gcode2.3mf", lambda n, d: d, [("Metadata/plate_1.gcode", GC.replace(b"/Users/anna/fix.py", b"") + b"; machine_start_gcode = ;/Users/x\n")]))
check("... a sliced file without personal data is not", rc == 0, rc)

plain = zipped("stored.3mf", lambda n, d: d)
with open(plain, "rb") as fh:
    raw = fh.read()
hurt = write("clean/hurt.3mf", raw.replace(b'"curr_bed_type"', b'"curr_bed_typf"', 1))
rc, o, e = cli("validate_bambu_3mf.py", hurt, "--json")
try:
    json.loads(o)
    is_json = True
except ValueError:
    is_json = False
check("the validator with a damaged settings entry: a finding, exit 1, --json stays JSON", rc == 1 and is_json and "Traceback" not in e and "found null" not in o, (rc, o[-300:], e[-250:]))
import zlib  # noqa: E402
for x in (zlib.error("invalid"), RuntimeError("encrypted"), EOFError("cut")):
    def broken(*_a, **_k):
        raise x
    rc, o = patched(zipfile.ZipFile, "read", broken, lambda: clean(plain))
    check("sanitize_3mf with a damaged file (%s): a message, exit 2" % type(x).__name__, rc == 2, rc)
import contextlib, io  # noqa: E402,E401
err = io.StringIO()
with contextlib.redirect_stderr(err):
    rc, o = patched(sanitize_3mf.os, "replace", denied, lambda: clean(zipped("lock.3mf", lambda n, d: d)))
check("sanitize_3mf, the output is open in Studio: the message names it, no left-over file", rc == 2 and "lock-out.3mf" in err.getvalue() and "close" in err.getvalue()
      and not os.path.exists(o + ".part"), (rc, err.getvalue()))

pf = on("win32", studio_detect.default_places, **{"ProgramFiles": "/x86", "ProgramFiles(x86)": "/x86", "ProgramW6432": "/pf64"})
check("Windows, a 32-bit Python: the 64-bit program folder is searched", pf[0].startswith("/pf64"), pf)
os.makedirs(os.path.join(home, ".config", "BambuStudio", "log"))
got = on("linux", lambda: patched(os, "environ", {k: v for k, v in os.environ.items() if k not in ("BAMBU_STUDIO_USER_DIR", "XDG_CONFIG_HOME")}, userpresets.source))
check("Linux, an old .config/BambuStudio without presets: the Flatpak folder is used", got[0] == flat, got)
write("bom/user/1/filament/My PLA.json", b'\xef\xbb\xbf{"name": "My PLA"}')
try:
    got = userpresets.read("filament", "My PLA", os.path.join(tmp, "bom"))
except userpresets.UserPresetError as x:
    got = str(x)
check("a user preset with a byte order mark: read", got == {"name": "My PLA"}, got)
from bambu3mf import summary  # noqa: E402
j = load_job(write("name/x.toml", job()))
s = package.build(j)
j.path = os.path.join(tmp, "name", "B\udcfcgel.toml")
try:
    got = os.path.getsize(summary.write_summary_file(j, s)) > 100
except UnicodeError as x:
    got = repr(x)
check("Linux, a job file name that is not UTF-8: the summary is written", got is True, got)
bad_exe = write("anna/studio", "not a program")
ok, msg, _p = studio_detect.slice_details(bad_exe, dst)
check("a Studio program that cannot start: the result names no path", not ok and tmp not in msg and "anna" not in msg, msg)
run, studio_detect.subprocess.run = studio_detect.subprocess.run, lambda cmd, **k: subprocess.CompletedProcess(cmd, 126, b"/usr/bin/xvfb-run: 184: %s: Permission denied\n" % bad_exe.encode())
ok, msg, _p = studio_detect.slice_details(bad_exe, dst)
studio_detect.subprocess.run = run
check("... nor when xvfb-run (Linux without a screen) cannot start it", not ok and tmp not in msg and "anna" not in msg and "Permission denied" in msg, msg)
slow = write("anna/slow", "#!%s\nimport time\ntime.sleep(20)\n" % sys.executable)
os.chmod(slow, 0o755)
ok, msg, _p = studio_detect.slice_details(slow, dst, timeout=0.5)
check("... nor does one that gives no result in time", not ok and tmp not in msg and "anna" not in msg, msg)

# ---- no open file when the result is put in place or removed: Windows refuses both (review round 2) --------------------------------------------
from bambu3mf import patch, patch_job  # noqa: E402
real_remove, still = os.remove, []


def busy(p):
    still.extend(os.path.basename(z.filename) for z in opened if z.fp is not None and z.filename == p)


def replace2(a, b):
    busy(a)
    real_replace(a, b)


def remove2(p):
    busy(p)
    real_remove(p)


def watched(fn):
    del still[:], opened[:]
    r = patched(zipfile, "ZipFile", Seen, lambda: patched(os, "replace", replace2, lambda: patched(os, "remove", remove2, fn)))
    return r, list(still), len(opened)


BYOBJ = two.replace("[[filament]]", '[settings]\nprint_sequence = "by object"\n[[filament]]', 1) + '[[object]]\nname = "B"\n[[object.part]]\nmesh = "%s"\nfilament = 2\n' % CUBE
for name, text in (("two colors", two + "filament = 2\n"), ("by object", BYOBJ)):
    p = write("open/%s.toml" % name[:3], text)
    (s, e), left, n = watched(lambda: build(p))
    check("no file is open when a build is put in place (%s)" % name, s and n > 1 and not left, (e, left, n))
TPU2 = two.replace('preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#222222"', 'preset = "Generic TPU"\ncolor = "#222222"') + '[[object.part]]\nmesh = "%s"\nfilament = 2\n' % CUBE
p = write("open/tpu.toml", TPU2)
(s, e), left, n = watched(lambda: build(p))
check("... nor when a refused build is removed", s is None and "TPU" in e and n > 1 and not left, (e, left, n))
p = write("open/p.toml", 'patch = "two.3mf"\noutput = "p.3mf"\n[settings]\nwall_loops = 4\n')
r, left, n = watched(lambda: patch.run(patch_job.load_patch_job(p)))
check("... nor when a patch is put in place", os.path.isfile(r.path) and n > 1 and not left, (left, n))

line = zipped("line.3mf", lambda n, d: d.replace(b"\n", b"").replace(b"</Relationships>", b'<Relationship Target="/Metadata/plate_1.png" Id="rel-9" Type="http://x/thumbnail"/></Relationships>')
              if n == "_rels/.rels" else d)
rc, o = clean(line)
with zipfile.ZipFile(o) as z:
    rels = z.read("_rels/.rels")
check("sanitize_3mf: relationships on one line: only the thumbnail's is removed", rc == 0 and b"3dmodel.model" in rels and b"plate_1.png" not in rels and b"</Relationships>" in rels, rels)

# (last review)
far = zipped("far.3mf", lambda n, d: d.replace(b"</Relationships>", b'<Relationship Target="/Metadata/plate_1.png" Id="rel-9" Type="http://x/thumbnail"></Relationship></Relationships>')
             if n == "_rels/.rels" else d)
rc, o = clean(far)
with zipfile.ZipFile(o) as z:
    rels = z.read("_rels/.rels")
check("sanitize_3mf: a thumbnail relationship with an end tag of its own is removed too", rc == 0 and b"3dmodel.model" in rels and b"plate_1.png" not in rels and b"</Relationship>" not in rels, rels)

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
