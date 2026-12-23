#!/usr/bin/env python3
"""--calib-status "<preset>": what a user filament preset changed against its system parent, and the next calibration step.
Everything here uses a FAKE Studio data folder with invented names; the real Studio and its data folder are never read.
Run: python3 -I tests/test_calib_status.py"""
import contextlib, io, json, os, shutil, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(H), "scripts"))
os.environ.pop("BAMBU_STUDIO_USER_DIR", None)
import build_bambu_3mf  # noqa: E402
from bambu3mf import studio_detect  # noqa: E402
studio_detect.detect = lambda: None                      # the newest supported version, never the installed Studio

fails = []
def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:900]) if (extra and not cond) else ""))
    if not cond: fails.append(name)

tmp = tempfile.mkdtemp(prefix="calib_status.")
UID = "1234567890"
DATA = os.path.join(tmp, "BambuStudio")
FOLDER = os.path.join(DATA, "user", UID, "filament")
os.makedirs(FOLDER)
PARENT = "Bambu PLA Basic @BBL P1S 0.4 nozzle"           # 2.9.2: flow 0.98 / 0.985, speed 21 / 29, 220 C, retraction nil / 0.4


def put(name, inherits=PARENT, **keys):
    d = {"type": "filament", "name": name, "from": "User", "inherits": inherits, "version": "02.00.00.00"}
    d.update(keys)
    with open(os.path.join(FOLDER, name + ".json"), "w") as f:
        json.dump(d, f)


def run(name, *more, **kw):
    """(exit code, stdout, stderr) of the command line, in this process so that the detect() stub holds."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = build_bambu_3mf.main(["--calib-status", name, "--user-presets", kw.get("folder", DATA)] + list(more))
        except SystemExit as e:
            rc = e.code
    return rc, out.getvalue(), err.getvalue()


def row(text, key):
    """The table line of a key, with single spaces."""
    return next((" ".join(l.split()) for l in text.splitlines() if key in l.split()), "")


def next_line(text):
    return next((l for l in text.splitlines() if l.startswith("Next:")), "")


# ---- 1. changed -------------------------------------------------------------------------------------------------------
put("Calib Changed", nozzle_temperature=["215", "215"], filament_flow_ratio=["0.965", "0.985"])
rc, out, err = run("Calib Changed")
check("changed: exit 0", rc == 0, (rc, err))
check("changed: names the preset, the parent and the slot", '"Calib Changed" (user preset)' in out and PARENT in out and "Slot: Direct Drive Standard" in out, out)
check("changed: temperature 215 against 220", row(out, "nozzle_temperature").endswith("nozzle_temperature 215 parent 220 CHANGED"), out)
check("changed: the first layer is the system value", row(out, "nozzle_temperature_initial_layer").endswith("220 parent 220 same as system"), out)
check("changed: flow 0.965 against 0.98", row(out, "filament_flow_ratio").endswith("0.965 parent 0.98 CHANGED"), out)
check("changed: max volumetric speed is the system value", row(out, "filament_max_volumetric_speed").endswith("21 parent 21 same as system"), out)
check("changed: retraction nil is the printer value", "nil (printer value)" in row(out, "filament_retraction_length") and row(out, "filament_retraction_length").endswith("same as system"), out)
check("changed: the K line is the fixed text", "stored on the printer, not in a preset" in out and "Manage Result" in out, out)
check("changed: next is max volumetric speed", "Max Volumetric Speed" in next_line(out) and "Flow Rate" not in next_line(out), out)
check("changed: no pressure advance line when the file has none", "Studio ignores it" not in out, out)

# ---- 2. same ----------------------------------------------------------------------------------------------------------
put("Calib Same", filament_flow_ratio=["0.980", "0.985"])
rc, out, err = run("Calib Same")
check("same: no CHANGED (0.980 is 0.98)", rc == 0 and "CHANGED" not in out and out.count("same as system") == 5, (rc, out, err))
check("same: next is temperature", "temperature" in next_line(out).lower(), out)
put("Calib Temp Only", nozzle_temperature=["215", "215"])
nl = next_line(run("Calib Temp Only")[1])
check("temperature done: next is Flow Dynamics (a reminder), then Flow Rate", 0 < nl.find("Flow Dynamics") < nl.find("Flow Rate"), nl)
put("Calib All", nozzle_temperature=["215", "215"], filament_flow_ratio=["0.965", "0.985"], filament_max_volumetric_speed=["18", "29"])
nl = next_line(run("Calib All")[1])
check("all done: only retraction and VFA for a visible problem", "Retraction" in nl and "VFA" in nl, nl)

# ---- 2b. changed keys outside the table ----------------------------------------------------------------------------------
put("Calib Other", filament_flow_ratio=["0.965", "0.985"], filament_settings_id=["Calib Other"], textured_plate_temp=["66"], fan_min_speed=["35"],
    filament_type=["PLA"], filament_notes=[""], zz_newer_studio_key=["1"])
rc, out, err = run("Calib Other")
check("a key this Studio's tables do not know is named, not hidden", "Not filament settings of Studio 2.9.2.62, not compared: zz_newer_studio_key" in [l.strip() for l in out.splitlines()], out)
check("other changed keys: named, sorted; not the table's keys, not the preset's own name, not a same value",
      rc == 0 and "Other changed keys: fan_min_speed, textured_plate_temp" in [l.strip() for l in out.splitlines()], (rc, out, err))
check("no other changed keys: no line", "Other changed keys" not in run("Calib Changed")[1])

# ---- 3. no inherits ---------------------------------------------------------------------------------------------------
put("Calib Scratch", inherits="", filament_flow_ratio=["0.9"])
rc, out, err = run("Calib Scratch")
check("no inherits: refused with the reason", rc == 1 and "no parent" in err and not out, (rc, out, err))

# ---- 4. the pressure advance trap ---------------------------------------------------------------------------------------
for key, val in (("pressure_advance", ["0.03"]), ("enable_pressure_advance", ["1"])):
    put("Calib PA", **{key: val})
    rc, out, err = run("Calib PA")
    check("PA trap: %s in the file is named as without effect" % key,
          rc == 0 and any(key in l and "set in the preset, but Studio ignores it on Bambu printers" in l for l in out.splitlines()), (rc, out, err))

# ---- 5. the high-flow slot ------------------------------------------------------------------------------------------------
put("Calib High", filament_flow_ratio=["0.98", "0.95"])
rc, out, err = run("Calib High", "--high-flow")
check("--high-flow: the second slot", rc == 0 and "Slot: Direct Drive High Flow" in out and row(out, "filament_flow_ratio").endswith("0.95 parent 0.985 CHANGED")
      and row(out, "filament_max_volumetric_speed").endswith("29 parent 29 same as system"), (rc, out, err))
rc, out, err = run("Calib High")
check("without --high-flow the standard slot is the same", row(out, "filament_flow_ratio").endswith("0.98 parent 0.98 same as system"), out)

# ---- 6. a 1-value array -----------------------------------------------------------------------------------------------------
put("Calib One", filament_max_volumetric_speed=["17"])
for more, par in (((), "21"), (("--high-flow",), "29")):
    rc, out, err = run("Calib One", *more)
    check("1-value array: the value is used %s" % (more,), row(out, "filament_max_volumetric_speed").endswith("17 parent %s CHANGED" % par), (rc, out, err))

# ---- 7. not found ---------------------------------------------------------------------------------------------------------------
rc, out, err = run("Calib Chnged")
check("not found: the reason and the closest user preset", rc == 1 and "no file filament/Calib Chnged.json" in err and "Calib Changed" in err, (rc, err))
rc, out, err = run("Calib Same", folder=os.path.join(tmp, "nope"))
check("no user folder: the reason", rc == 1 and "was not found at" in err, (rc, err))

# ---- 8. a system preset ------------------------------------------------------------------------------------------------------------
rc, out, err = run(PARENT, folder=os.path.join(tmp, "nope"))
check("system preset: its values and the advice, no user folder needed", rc == 0 and "this is a system preset; save your own in Studio first" in out
      and row(out, "filament_flow_ratio").endswith("filament_flow_ratio 0.98") and "CHANGED" not in out, (rc, out, err))

# ---- 9. the id is masked --------------------------------------------------------------------------------------------------------------
rc, out, err = run("Calib Changed")
check("the file is named with the id masked", "user/<id>/filament/Calib Changed.json" in out and UID not in out + err, out + err)
rc, out, err = run("Calib Chnged", folder=os.path.join(DATA, "user", UID))
check("an error for one id folder masks the id too", rc == 1 and "<id>" in err and UID not in out + err, err)

shutil.copytree(os.path.join(DATA, "user", UID), os.path.join(tmp, "backup", UID))
shutil.copytree(os.path.join(DATA, "user", UID), os.path.join(tmp, "user", "user", UID))
cwd = os.getcwd()
os.chdir(DATA)
for what, folder in (("a relative path", os.path.join("user", UID)), ("an id folder outside user/", os.path.join(tmp, "backup", UID)),
                     ("a double separator", os.path.join(DATA, "user") + os.sep * 2 + UID), ("user/user", os.path.join(tmp, "user", "user", UID))):
    rc, out, err = run("Calib Chnged", folder=folder)
    check("the id is masked in an error: %s" % what, rc == 1 and "<id>" in err and "Calib Changed" in err and UID not in out + err, err)
os.chdir(cwd)
rc, out, err = run("Calib Chnged", folder=os.path.join(tmp, "gone", "user", UID))
check("the id is masked in an error: a folder that does not exist", rc == 1 and "<id>" in err and UID not in err, err)

real_listdir = os.listdir
def deny(path):
    """os.listdir that refuses one folder and everything under it."""
    def listdir(p="."):
        if os.path.abspath(p).startswith(path):
            raise PermissionError(13, "Permission denied", p)
        return real_listdir(p)
    return listdir
for what, path in (("filament", FOLDER), ("user", os.path.join(DATA, "user"))):
    os.listdir = deny(path)
    try:
        rc, out, err = run("Calib Chnged")
    except OSError as e:
        rc, err = "traceback", str(e)
    finally:
        os.listdir = real_listdir
    check("an unreadable %s folder: a plain error, no id" % what, rc == 1 and err.startswith("calibration status:") and UID not in err, (rc, err))

# ---- the slot label and the hint say only what is true ---------------------------------------------------------------------------------
rc, out, err = run("Bambu PLA Basic @BBL A1", "--high-flow")
check("--high-flow on a preset with one variant: the slot line says so", rc == 0 and "no such slot; it has: Direct Drive Standard" in out, (rc, out, err))
for args in (("Calib Scratch",), ("Calib Changed", "--printer", "Bambu Lab P1Z")):
    rc, out, err = run(*args)
    check("no closest user presets when the preset was found: %s" % (args,), rc == 1 and "Closest user presets" not in err, err)

# ---- --printer and the command line------------------------------------------------------------------------------------------------------
rc, out, err = run("Calib Changed", "--printer", "Bambu Lab P1S 0.4 nozzle")
check("--printer: the parent's printer gives no note", rc == 0 and "not made for" not in out, (rc, out, err))
rc, out, err = run("Calib Changed", "--printer", "Bambu Lab A1 0.4 nozzle")
check("--printer: another printer gives a note", rc == 0 and "is not made for 'Bambu Lab A1 0.4 nozzle'" in out, (rc, out, err))
rc, out, err = run("Calib Changed", "--printer", "Bambu Lab P1Z")
check("--printer: an unknown printer is an error", rc == 1 and "Bambu Lab P1Z" in err, (rc, out, err))
rc, out, err = run("Calib Changed", "--json")
check("an unknown option is refused (exit 2)", rc == 2 and "--json" in err and not out, (rc, out, err))

shutil.rmtree(tmp, ignore_errors=True)
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
