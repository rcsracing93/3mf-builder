#!/usr/bin/env python3
"""rotate = [x, y, z] on [[object]] (2.0.0-alpha.3, design 1.2, 1.3, 3; tests t1 and t9).
t1: no key, [0, 0, 0], [0, 0, 360], [-360, 0, 0] and [-1e-20, 0, 0] build the same bytes (an angle that is 0 after % 360 takes no new
    path); a calibration example builds and keeps its alpha.2 content (its object dict has no rotate key).
t9: O1 (each bad form), O2 (rotate on a part), O3 (custom tower; calibration tower), O5 (patch job): each error names the key and the fix.
Run: python3 -I tests/test_orient_key.py"""
import os
import re
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import (check, done, run, obj, fil, EX, TMP, ROOT, PLA, HEAD, content_sha, load_job, JobError, package)
from bambu3mf import patch_job

CUBE = os.path.join(EX, "cube20.stl")

# ---- t1 ---------------------------------------------------------------------------------------------------------------
shas = {}
for rot in (None, "[0, 0, 0]", "[0, 0, 360]", "[-360, 0, 0]", "[-1e-20, 0, 0]"):
    r = run(fil(PLA) + obj(CUBE, rot), name="same")            # one job name: the name goes into the file
    check("t1 rotate = %s builds" % rot, r["ok"], r["text"])
    shas[rot] = open(r["path"], "rb").read() if r["ok"] else None
    if r["ok"]:
        os.remove(r["path"])
check("t1 the five cube jobs give the same bytes", len(set(shas.values())) == 1 and None not in shas.values())

# the calibration example: built from a copy of examples/calib_flow.toml; content as built by the alpha.2 tip
CALIB_SHA = "bc99856182d7f55376623ad13ed9cf050e53e867a60c76c1741766ffd9681229"   # the base build (head commit 0 on the alpha.2 tip), P0
src = os.path.join(ROOT, "examples", "calib_flow.toml")
dst = os.path.join(TMP, "calib_flow.toml")
shutil.copyfile(src, dst)
try:
    j = load_job(dst)
    s = package.build(j, os.path.join(TMP, "calib_flow.3mf"))
    got = content_sha(s.path)
    print("info calib_flow content sha256 %s" % got)
    check("t1 calib_flow builds and keeps its alpha.2 content", got == CALIB_SHA, got)
except Exception as e:                                       # noqa: BLE001
    check("t1 calib_flow builds (no KeyError)", False, "%s: %s" % (type(e).__name__, e))

# ---- t9: O1 -----------------------------------------------------------------------------------------------------------
O1 = "[[object]] #1.rotate: must be [x, y, z] in degrees, each from -360 to 360"
for bad in ('"45"', "45", "[45, 0]", "[45, 0, 0, 0]", "[true, 0, 0]", "true", "[nan, 0, 0]", "[0, inf, 0]", "[0, 0, 361]",
            "[-360.5, 0, 0]", '[45, "0", 0]', "[[45], 0, 0]"):
    r = run(fil(PLA) + obj(CUBE, bad))
    check("t9 O1 rotate = %s refused with the O1 text" % bad, not r["ok"] and any(p.startswith(O1) for p in r["problems"]), r["text"])

# O2: rotate on a part
r = run(fil(PLA) + '[[object]]\nname = "cube"\n[[object.part]]\nmesh = "%s"\nrotate = [45, 0, 0]\n' % CUBE)
check("t9 O2 rotate on a part: 'rotate is an object key: put it on the [[object]]'",
      not r["ok"] and any("rotate is an object key: put it on the [[object]]" in p for p in r["problems"])
      and not any("part #1.rotate: unknown key" in p for p in r["problems"]), r["text"])

# O3: custom tower and calibration tower
O3 = "rotate cannot be used with [temperature_tower]: the tower steps are z values of the upright model"
r = run(fil(PLA) + obj(CUBE, "[45, 0, 0]") + "[temperature_tower]\nstart = 230\nstep = -5\nstep_height = 4\nfirst_z = 4\nsteps = 2\n")
check("t9 O3 custom tower", not r["ok"] and any(O3 in p for p in r["problems"]), r["text"])
r = run(fil(PLA) + obj(CUBE, "[45, 0, 0]") + '[temperature_tower]\nshape = "calibration"\n')
check("t9 O3 calibration tower", not r["ok"] and any(O3 in p for p in r["problems"]), r["text"])
r = run(fil(PLA) + obj(CUBE, "[0, 0, 0]") + "[temperature_tower]\nstart = 230\nstep = -5\nstep_height = 4\nfirst_z = 4\nsteps = 2\n")
check("t9 O3 also for rotate = [0, 0, 0] (the key is given)", not r["ok"] and any(O3 in p for p in r["problems"]), r["text"])

# O5: patch job
jp = os.path.join(TMP, "patch.toml")
with open(jp, "w") as fh:
    fh.write('patch = "none.3mf"\n[[object]]\nname = "cube"\nrotate = [45, 0, 0]\n')
try:
    patch_job.load_patch_job(jp)
    e = ""
except JobError as ex:
    e = " | ".join(ex.problems)
check("t9 O5 patch job: rotate refused as geometry, the text names rotate",
      bool(re.search(r"\[\[object\]\] #1\.rotate: patch mode never changes geometry\. Remove it \([^)]*rotate", e)), e)

# a good key still builds (no O-line): [45, 0, 0] and floats
r = run(fil(PLA) + obj(CUBE, "[45.0, 0, 0]"))
check("t9 rotate = [45.0, 0, 0] is accepted", r["ok"], r["text"])
r = run(fil(PLA) + obj(CUBE, "[-90, 0, 0]"))
check("t9 rotate = [-90, 0, 0] is accepted (normalized to 270)", r["ok"], r["text"])
done()
