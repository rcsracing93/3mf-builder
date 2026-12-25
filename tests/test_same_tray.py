"""same_tray_as: two colors in one AMS tray, swapped at a pause. Run: python3 -I tests/test_same_tray.py"""
import os, shutil, subprocess, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
os.environ["BAMBU_STUDIO_PROFILES"] = os.path.join(ROOT, "studio", "2.9.2.62", "profiles.zip")      # never the Studio of this computer
os.environ["BAMBU_STUDIO_USER_DIR"] = os.path.join(HERE, "no-such-user-folder")
from bambu3mf.job import load_job, JobError      # noqa: E402
from bambu3mf import package, studio_detect, summary      # noqa: E402

studio_detect.detect = lambda *a, **k: None      # never the Studio of this computer
fails = []
tmp = tempfile.mkdtemp()


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def box(name, z0, z1, x=20):
    """An ascii STL box from z0 to z1."""
    v = [(a, b, c) for c in (z0, z1) for b in (0, 20) for a in (0, x)]
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    out = ["solid b"]
    for a, b, c, d in quads:
        for t in ((a, b, c), (a, c, d)):
            out.append("facet normal 0 0 0\nouter loop\n" + "".join("vertex %s %s %s\n" % v[i] for i in t) + "endloop\nendfacet")
    p = os.path.join(tmp, name + ".stl")
    with open(p, "w") as f:
        f.write("\n".join(out) + "\nendsolid b\n")
    return name + ".stl"


LOW, UP, MID = box("low", 0, 10), box("up", 10, 20), box("mid", 5, 15)


def job_text(parts, slots=("", "same_tray_as = 1"), pause=(10.2,), extra="", settings="", colors=("#FF6A13", "#000000", "#FFFFFF", "#00AE42", "#C12E1F", "#0A2989"),
             ptext="true", preset="Bambu PLA Basic @BBL P1S 0.4 nozzle"):
    t = 'studio = "2.9.2"\noutput = "out.3mf"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n[settings]\n%s\n' % settings
    for i, s in enumerate(slots):
        own = s if isinstance(s, str) else s[0]
        t += '[[filament]]\npreset = "%s"\ncolor = "%s"\n%s\n' % (preset if isinstance(s, str) else s[1], colors[i], own)
    for z in pause:
        t += "[[layer_gcode]]\nz = %s\npause = %s\n" % (z, ptext)
    t += '[[object]]\nname = "Sign"\n%s\n' % extra
    for mesh, slot in parts:
        t += '[[object.part]]\nname = "%s"\nmesh = "%s"\nfilament = %d\n' % (mesh[:-4], mesh, slot)
    return t


def build(text, name="t"):
    p = os.path.join(tmp, name + ".toml")
    with open(p, "w") as f:
        f.write(text)
    job = load_job(p)
    return job, package.build(job, os.path.join(tmp, name + ".3mf"))


def refused(text, *needles, name):
    try:
        build(text, "bad")
    except JobError as e:
        msg = " | ".join(e.problems)
        check(name, all(n in msg for n in needles), msg)
        return
    check(name, False, "built without an error")


def warned(s, *needles):
    return any(all(n in w for n in needles) for w in s.warnings)


TWO = [(LOW, 1), (UP, 2)]
try:
    # W1 load time
    refused(job_text(TWO, ("", "same_tray_as = 7")), "same_tray_as", "slot 7", name="N is not a slot")
    refused(job_text(TWO, ("", "same_tray_as = 2")), "same_tray_as", "itself", name="N is the slot itself")
    refused(job_text(TWO, ("same_tray_as = 2", "")), "same_tray_as", "lower", name="N points forward")
    refused(job_text(TWO, ("same_tray_as = 2", "same_tray_as = 1")), "loop", name="a loop")
    refused(job_text(TWO, ("", "same_tray_as = 1", "same_tray_as = 1")), "[[filament]] #3", "same_tray_as = 2", name="two slots with the same N")
    refused(job_text(TWO, ("", 'same_tray_as = "a"')), "same_tray_as", "number", name="not a number")

    # W1 build time
    job, s = build(job_text(TWO), "good")
    check("a pause at the first layer of the new color builds", os.path.isfile(s.path))
    _j, plain = build(job_text(TWO, ("", "")), "plain")
    with zipfile.ZipFile(s.path) as a, zipfile.ZipFile(plain.path) as b:
        check("the key changes nothing in the 3MF", {n: a.read(n) for n in a.namelist()} == {n: b.read(n) for n in b.namelist()})
    refused(job_text(TWO, pause=()), "no pause", "10", "z = 10.2", name="no pause: stop with the z")
    refused(job_text(TWO, pause=(10.0,)), "no pause", "z = 10.2", name="a pause one layer early: stop")
    refused(job_text(TWO, pause=(10.4,)), "no pause", "z = 10.2", name="a pause one layer late: stop")
    refused(job_text([(LOW, 1), (MID, 2)]), "overlap", "low", "mid", name="colors overlap in height")
    refused(job_text([(LOW, 2), (UP, 1)]), "below", "same_tray_as", name="the new color below the old one")
    refused(job_text([(LOW, 1), (UP, 1), (box("up2", 10, 20, 8), 2)]), "overlap", name="an old color above the new start")
    rng = "[[object.height_range]]\nmin_z = 10\nmax_z = 20\nlayer_height = 0.2\nfilament = 2\n"
    tall = box("tall", 0, 20)
    job, s = build(job_text([(tall, 1)], extra=rng), "range")
    check("a height range with its own filament takes the band", os.path.isfile(s.path))
    own = "[object.settings]\nwall_filament = 2\nsparse_infill_filament = 2\nsolid_infill_filament = 2\n"
    refused(job_text([(tall, 1)], extra=own.split("sparse")[0]), "overlap", name="an object's own wall filament counts")
    job, s = build(job_text([(LOW, 1)], pause=(), settings="enable_support = true\nsupport_filament = 2"), "sup")
    check("a support slot: a warning, no stop", warned(s, "support", "slot 2", "--slice-check"), s.warnings)
    two_obj = job_text([(LOW, 1)], pause=(), settings='print_sequence = "by object"') + '[[object]]\nname = "Top"\n[[object.part]]\nmesh = "%s"\nfilament = 2\n' % box("flat", 0, 10)
    refused(two_obj, "by object", name="by object with two objects: stop")
    job, s = build(job_text(TWO, ("", ("same_tray_as = 1", "Bambu PETG HF @BBL P1S 0.4 nozzle"))), "types")
    check("different filament types: a warning", warned(s, "PLA", "PETG"), s.warnings)
    plates = job_text([(LOW, 1)], pause=()) + '[[object]]\nname = "Second"\nplate = 2\n[[object.part]]\nmesh = "%s"\nfilament = 2\n' % LOW
    job, s = build(plates, "plates")
    check("one color per plate needs no pause", os.path.isfile(s.path))

    # review faults
    refused(job_text([(tall, 1)], extra="[object.settings]\nwall_filament = 1\n" + rng), "overlap", name="an object's wall filament beats the range's color")
    job, s = build(job_text(TWO, pause=(11.0,), settings="raft_layers = 3"), "raft")
    check("a raft: a pause above the part heights is accepted, with a warning", warned(s, "raft", "preview"), s.warnings)
    refused(job_text(TWO, pause=(10.2,), settings="raft_layers = 3"), "no pause", "raft", name="a raft: a pause at the height without the raft is too early")
    job, s = build(job_text(TWO, pause=(10.2, 11.0), settings="raft_layers = 3"), "raft2")
    check("a raft: the later pause is the swap", job.swaps == {1: [(1, 2, 11.0)]}, job.swaps)
    one = '{preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle", color = "#000000"%s}'
    refused('studio = "2.9.2"\noutput = "o.3mf"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\nfilament = ["x", %s, %s]\n'
            '[[object]]\n[[object.part]]\nmesh = "%s"\nfilament = 1\n' % (one % "", one % ", same_tray_as = 2", LOW), "table", name="a filament entry that is no table")
    from bambu3mf import tray as t2      # noqa: E402
    w = t2.check_gcode(["M620 S0A", "M400 U1", "M620 S2A", "M400 U1", "M620 S1A"], [(1, 2, None)], "M400 U1", 1)
    check("height unknown: the pause next before the new color counts", w == [], w)
    job, s = build(job_text([(LOW, 1)], pause=(), settings="enable_support = true\nsupport_filament = 2"), "sup2")
    text = "\n".join(job.swap_lines)
    check("no pause on the plate: the plan says to add one", "Add a pause" in text and "printer pauses" not in text, text)
    job, s = build(job_text([(LOW, 1)], pause=()) + '[[object]]\nname = "Second"\nplate = 2\n[[object.part]]\nmesh = "%s"\nfilament = 2\n' % LOW, "two")
    text = "\n".join(job.swap_lines)
    check("a spool never loaded is not put 'back'", "put the #000000 spool (slot 2) in tray A" in text and "back" not in text, text)
    from bambu3mf import tray as tray_mod      # noqa: E402
    check("one color per plate: the slice check says nothing about swaps", tray_mod.slice_lines(job, []) == [], tray_mod.slice_lines(job, []))
    job, s = build(job_text(TWO), "fail")
    out = tray_mod.slice_lines(job, [])
    check("no sliced file: never 'no problem found'", out and "no problem" not in out[0], out)
    g = ["M620 S0A", "M620 S2A", "; Z_HEIGHT: 10", "M400 U1", "M620 S1A", "; Z_HEIGHT: 10.4", "M400 U1", "M620 S3A"]
    w = tray_mod.check_gcode(g, [(1, 2, 10.0), (3, 4, 10.4)], "M400 U1", 1)
    check("two pauses close together: each swap is checked at its own", w == [], w)

    # W2 swap plan
    job, s = build(plates, "plates")
    text = "\n".join(job.swap_lines)
    check("the plan names the spool of each plate", "plate 1" in text.lower() and "#FF6A13" in text and "#000000" in text, text)
    check("the plan says which spool goes back", "Before plate 2" in text, text)
    job, s = build(job_text(TWO), "plan")
    out = summary.format_summary(job, s)
    for name, needle in (("trays", "Tray A: slot 1 (#FF6A13) first, then slot 2 (#000000)"), ("send window", "pick the same AMS tray for slot 1 and slot 2"),
                         ("the pause", "At z 10.2 mm the printer pauses. Take the #FF6A13 spool out, put the #000000 spool in, resume."),
                         ("not checked", "Not checked")):
        check("console: " + name, needle in out, out)
    md = summary.format_summary_md(job, s)
    check("summary file has the swap plan", "## Swap plan" in md and "At z 10.2 mm" in md, md[-1500:])
    job, s = build(job_text(TWO, ("", "")), "nokey")
    check("no key: no swap plan", "Tray A" not in summary.format_summary(job, s))
    chain = job_text([(LOW, 1), (UP, 2), (box("top", 20, 30), 3)], ("", "same_tray_as = 1", "same_tray_as = 2"), pause=(10.2, 20.2))
    job, s = build(chain, "chain")
    check("a chain of three colors in one tray", "then slot 2 (#000000), then slot 3 (#FFFFFF)" in "\n".join(job.swap_lines), job.swap_lines)
    five = job_text([(LOW, 1), (UP, 6)] + [(LOW, n) for n in (2, 3, 4, 5)], ("", "", "", "", "", "same_tray_as = 1"))
    job, s = build(five, "five")
    check("more than 4 trays: a note", "second AMS" in "\n".join(job.swap_lines), job.swap_lines)

    # W4 the hint for the old way
    job, s = build(job_text(TWO, ("", ""), ptext='"swap the spool"'), "hint")
    check("a pause that names a swap gets the hint", warned(s, "same_tray_as", "purge"), s.warnings)
    job, s = build(job_text(TWO, ("", ""), ptext='"put in the magnet"'), "nohint")
    check("another pause text: no hint", not warned(s, "same_tray_as"), s.warnings)
    job, s = build(job_text([(LOW, 1)], ("",), pause=(5.0,), ptext='"change the filament"'), "onefil")
    check("one filament on the plate: no hint", not warned(s, "same_tray_as"), s.warnings)

    # W3 the check in the slice
    from bambu3mf import tray      # noqa: E402

    def gcode(*steps):
        return "\n".join(steps).split("\n")

    z = "; Z_HEIGHT: %s"
    swaps = [(1, 2, 10.2)]
    clean = gcode("M620 S0A", z % 10, "M620 S255", "M620 S2A", z % 10.2, "M400 U1", "M620 S1A", z % 20)
    check("a clean slice: no warning", tray.check_gcode(clean, swaps, "M400 U1", 1) == [], tray.check_gcode(clean, swaps, "M400 U1", 1))
    w = " ".join(tray.check_gcode(gcode("M620 S0A", z % 10, z % 10.2, "M400 U1", "M620 S1A"), swaps, "M400 U1", 1))
    check("the colors follow each other directly", "directly" in w and "10.2" in w, w)
    check("the old color is loaded at the pause", "unload" in w.lower(), w)
    w = " ".join(tray.check_gcode(gcode("M620 S0A", "M620 S2A", z % 10.2, "M400 U1", "M620 S1A", "M620 S0A", z % 12), swaps, "M400 U1", 1))
    check("the old color after the pause", "after the pause" in w, w)
    w = " ".join(tray.check_gcode(gcode("M620 S0A", "M620 S1A", "M620 S2A", z % 10.2, "M400 U1"), swaps, "M400 U1", 1))
    check("the new color before the pause", "before the pause" in w, w)
    w = " ".join(tray.check_gcode(gcode("M620 S0A", z % 5, "M400 U1", "M620 S1A"), swaps, "M400 U1", 1))
    check("a pause that is not in the G-code at that height", "no pause" in w, w)

    # wiring: slice_details reads the G-code before it deletes the folder
    def fake_run(cmd, **kw):
        out = cmd[cmd.index("--outputdir") + 1]
        with open(os.path.join(out, "plate_1.gcode"), "w") as f:
            f.write("M620 S0A\n; Z_HEIGHT: 10.2\nM400 U1\nM620 S1A\n")
        with open(os.path.join(out, "result.json"), "w") as f:
            f.write('{"return_code": 0}')
        return subprocess.CompletedProcess(cmd, 0, b"")

    real, subprocess.run = subprocess.run, fake_run
    try:
        ok, msg, got = studio_detect.slice_details("studio", "x.3mf", read=lambda pid, path: ["plate %d read %d" % (pid, len(open(path).readlines()))])
    finally:
        subprocess.run = real
    check("slice_details hands each G-code to the reader", ok and got[0]["notes"] == ["plate 1 read 4"], (ok, msg, got))

    # patch mode
    from bambu3mf import patch_job      # noqa: E402
    p = os.path.join(tmp, "patch.toml")
    with open(p, "w") as f:
        f.write('patch = "good.3mf"\n[[filament]]\nslot = 2\nsame_tray_as = 1\n')
    try:
        patch_job.load_patch_job(p)
        check("patch mode refuses the key", False, "loaded")
    except patch_job.JobError as e:
        check("patch mode refuses the key", "same_tray_as" in " ".join(e.problems) and "new" in " ".join(e.problems), e.problems)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%d failed" % len(fails))
sys.exit(1 if fails else 0)
