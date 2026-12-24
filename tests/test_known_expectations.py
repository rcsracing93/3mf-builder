#!/usr/bin/env python3
"""The known results of the orientation probe jobs in tests/studio_slice.py and tests/harness.py (no Studio needed): T16 of orient_p5b,
T7 and the ZFiller log line (T9) of orient_p6. The texts are from real Studio runs (2.8.2, 2.9.1, 2.9.2, 2.9.2.65). A known T7 or T16
result covers one job and one exact failure; the ZFiller line is ignored in orient_p6 only. Every other failure still fails. Run: python3 -I tests/test_known_expectations.py"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import check, done, TMP, package, load_job
import harness
import studio_slice
import support_check

T7 = "plate 1: slots [1, 2]; 123 layers, z 17.20: tools [0], expected [0, 1]; z 24.00: tools [1], expected [0, 1]"
ZF = ("[error]   [FillFloatingConcentric.cpp:487 detect_floating_line] ZFiller: encounter idx from clip: 7",
      "[error]   ZFiller: encounter idx from clip: 7")

# T16: the rows support_check gives for the real job (a cube on its edge has no flat overhang face), on any sliced G-code
jp = os.path.join(support_check.HERE, "jobs", "orient_p5b.toml")
f3 = os.path.join(TMP, "p5b.3mf")
package.build(load_job(jp), f3)
rows = support_check.checks(studio_slice.raw_job(jp), f3, [os.path.join(support_check.HERE, "data", "support_t4_292.gcode")], None, os.path.dirname(jp))
g26 = [(n, ok, d) for n, ok, d in rows if n.startswith(("G2", "G6"))]
good = [("G4 tool loads", True, "1 loads")]

try:
    ok, d = studio_slice.t16_result("orient_p5b", good + g26)
    check("T16 orient_p5b, G2 and G6 not checked: passes as a known failure", ok and "KNOWN FAILURE: " in d, d)
    ok, d = studio_slice.t16_result("support_t4", good + g26)
    check("T16 the same rows in another job fail", not ok and "KNOWN" not in d, d)
    ok, d = studio_slice.t16_result("orient_p5b", [("G4 tool loads", False, "0 loads")] + g26)
    check("T16 orient_p5b with one more failed row fails", not ok, d)
    ok, d = studio_slice.t16_result("orient_p5b", [])
    check("T16 orient_p5b with no row fails", not ok, d)
    ok, d = studio_slice.t16_result("support_t4", good)
    check("T16 good rows pass, no KNOWN text", ok and "KNOWN" not in d, d)
except AttributeError as e:
    check("T16 known results", False, e)

try:
    ok, d = studio_slice.t7_result("orient_p6", False, T7)
    check("T7 orient_p6, the two CI layers: passes as a known failure", ok and "KNOWN FAILURE: " in d, d)
    ok, d = studio_slice.t7_result("colors_2", False, T7)
    check("T7 the same text in another job fails", not ok and "KNOWN" not in d, d)
    ok, d = studio_slice.t7_result("orient_p6", False, T7 + "; z 24.20: tools [1], expected [0, 1]")
    check("T7 orient_p6 with one more bad layer fails", not ok, d)
    ok, d = studio_slice.t7_result("orient_p6", True, "plate 1: ok")
    check("T7 a good result passes, no KNOWN text", ok and "KNOWN" not in d, d)
except AttributeError as e:
    check("T7 known results", False, e)

other = "[error]   [FillFloatingConcentric.cpp:512 detect_floating_line] something else"
try:
    for line in ZF:
        ok, d = studio_slice.t9_result("orient_p6", harness.scan_log(line))
        check("T9 orient_p6, the ZFiller line: passes as a known failure: %s" % line, ok and "KNOWN FAILURE: " in d, d)
        ok, d = studio_slice.t9_result("colors_2", harness.scan_log(line))
        check("T9 the same line in another job fails: %s" % line, not ok and "KNOWN" not in d, d)
    ok, d = studio_slice.t9_result("orient_p6", harness.scan_log(ZF[0] + "\n" + other))
    check("T9 orient_p6 with another error line fails and shows that line", not ok and "something else" in d, d)
    ok, d = studio_slice.t9_result("orient_p6", [])
    check("T9 a clean log passes, no KNOWN text", ok and "KNOWN" not in d, d)
    tline = "[error]   [GCodeProcessor.cpp:6045 process_T] Invalid T command (T%d)."
    for job, t, want in (("friend_p2s", 65535, True), ("friend_h2d", 1001, True), ("friend_p2s", 1001, False), ("friend_h2c", 7, False),
                         ("colors_2", 65535, False)):
        ok, d = studio_slice.t9_result(job, harness.scan_log(tline % t))
        check("T9 %s with T%d: %s" % (job, t, "known" if want else "fails"), ok == want, d)
    box, brim = (165.0, 220.7, 189.0, 244.7), (161.8, 217.5, 189.2, 244.3)
    check("T14 friend_p2s: the 3 mm brim passes", studio_slice.t14_result("friend_p2s", brim, box)[0])
    check("T14 friend_p2s: 5 mm outside fails", not studio_slice.t14_result("friend_p2s", (160.0,) + brim[1:], box)[0])
    check("T14 the brim in another job fails", not studio_slice.t14_result("colors_2", brim, box)[0])
    row = {"feature_type_times": {"Prime tower": 282}, "filament_change_times": 0}
    check("T8 0 changes passes only with a nozzle for each filament", harness.check_tower(row, 2, True)[0] and not harness.check_tower(row, 2)[0])
except AttributeError as e:
    check("T9 known results", False, e)
check("T9 another error line of the same file is reported", harness.scan_log(other) == [other], harness.scan_log(other))
done()
