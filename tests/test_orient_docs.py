#!/usr/bin/env python3
"""Doc agreement for rotate (2.0.0-alpha.3, design 9 t20): references/job-format.md names the key, O1 to O8 (with the texts the builder
prints), the height sentence and the hint. The texts are read from the code, so a changed message fails here.
Run: python3 -I tests/test_orient_docs.py"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import check, done, ROOT

jf = open(os.path.join(ROOT, "references", "job-format.md"), encoding="utf-8").read()
need = {
    "the key": "rotate = [",
    "the order": "X first, then Y, then Z",
    "O1": "must be [x, y, z] in degrees, each from -360 to 360",
    "O2": "rotate is an object key: put it on the [[object]]",
    "O3": "rotate cannot be used with [temperature_tower]",
    "O4": "after rotate = [",
    "O5": "patch mode never changes geometry",
    "O6": "count from the plate after the turn",
    "O7": "stands on an edge or a point",
    "O8": "of faces point down at less than",
    "the hint": "hint: object",
    "the FEA block": "[orientation.",
    "the height sentence": "Height ranges and layer G-code z values count from the plate after the turn.",
}
for what, text in need.items():
    check("t20 job-format.md names %s (%r)" % (what, text), text in jf)
for k in ("O%d" % i for i in range(1, 9)):
    check("t20 job-format.md lists %s" % k, "| %s |" % k in jf)
done()
