"""[top_surface_test]: the plate of numbered tiles for top surfaces. Run: python3 -I tests/test_top_test.py"""
import os, shutil, sys, tempfile, zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
os.environ["BAMBU_STUDIO_PROFILES"] = os.path.join(ROOT, "studio", "2.9.2.62", "profiles.zip")      # never the Studio of this computer
os.environ["BAMBU_STUDIO_USER_DIR"] = os.path.join(HERE, "no-such-user-folder")
from bambu3mf.job import load_job, JobError      # noqa: E402
from bambu3mf import package, studio_detect, summary, validate      # noqa: E402

studio_detect.detect = lambda *a, **k: None
fails = []
tmp = tempfile.mkdtemp()


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


def job_text(table="", printer="Bambu Lab P1S 0.4 nozzle", process="0.20mm Standard @BBL X1C", preset="Bambu PLA Basic @BBL P1S 0.4 nozzle", more=""):
    return ('studio = "2.9.2"\noutput = "out.3mf"\nprinter = "%s"\nprocess = "%s"\n[[filament]]\npreset = "%s"\ncolor = "#000000"\n%s\n[top_surface_test]\n%s\n'
            % (printer, process, preset, more, table))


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


def objects(s):
    with zipfile.ZipFile(s.path) as z:
        root = ET.fromstring(z.read("Metadata/model_settings.config"))
    return [{m.get("key"): m.get("value") for m in o.findall("metadata") if m.get("key")} for o in root.findall("object")]


try:
    job, s = build(job_text(), "default")
    obs = objects(s)
    check("16 tiles", len(obs) == 16, len(obs))
    check("one plate on a 256 mm bed", s.plates == 1, s.plates)
    check("4 without ironing, 12 with", sum(o.get("ironing_type") == "topmost" for o in obs) == 12 and sum(o.get("ironing_type") == "no ironing" for o in obs) == 4,
          [o.get("ironing_type") for o in obs])
    check("tile 1 is the normal pattern, tile 2 the global one", obs[0]["top_surface_pattern"] == "monotonicline" and obs[1]["top_surface_pattern"] == "globalmonotonicline", obs[:2])
    check("tile 4 is faster", obs[3].get("top_surface_speed") == "100", obs[3])
    check("tile 5 is Studio's own ironing", obs[4].get("ironing_flow") in ("10", "10%") and obs[4].get("ironing_speed") == "30", obs[4])
    check("tile 16 is the spiral", obs[15].get("ironing_pattern") == "ironingarchimedeanspiral", obs[15])
    check("the sub-top is monotonic in every tile", all(o.get("sub_top_surface_pattern") == "monotonic" for o in obs))
    rep = validate.validate(s.path)
    check("the file validates without an error", not [f for f in rep.findings if f.level == "error"], [f.msg for f in rep.findings if f.level == "error"])
    check("no warning about the load line or the edge", not [w for w in s.warnings if "R41" in w or "edge" in w], s.warnings)
    ob = s.objects[0]
    check("a tile has a body and one cut (hole, slot, number)", [p.subtype for p in ob.parts] == ["normal_part", "negative_part"], [p.subtype for p in ob.parts])

    text = summary.format_summary(job, s)
    for needle in ("Top surface test", "side light", "process preset", " 5 ", "ironing_flow = 10", "ironing_speed = 30", 'ironing_type = "topmost"'):
        check("console has %r" % needle, needle in text, text)
    md = summary.format_summary_md(job, s)
    check("summary file has the table", "## Top surface test" in md and "ironing_flow = 30" in md)

    job, s = build(job_text("ironing_flow = [10, 15, 20]\nironing_speed = [30, 60]"), "own")
    obs = objects(s)
    pairs = [(o.get("ironing_flow", "").rstrip("%"), o.get("ironing_speed")) for o in obs if o.get("ironing_type") == "topmost"]
    check("own lists: each flow with each speed", pairs == [("10", "30"), ("10", "60"), ("15", "30"), ("15", "60"), ("20", "30"), ("20", "60")], pairs)
    check("own lists keep the 4 without ironing", len(obs) == 10, len(obs))
    job, s = build(job_text("ironing_flow = [10, 15, 20, 25]\nironing_speed = [30, 60, 90, 120]"), "full")
    check("16 own tiles leave no room for plain ones", len(objects(s)) == 16)

    refused(job_text("ironing_flow = [10, 15, 20, 25, 30]\nironing_speed = [30, 60, 90, 120]"), "16", name="more than 16 tiles")
    refused(job_text("ironing_flow = [10]"), "ironing_speed", name="one list without the other")
    refused(job_text("ironing_flow = 10\nironing_speed = [30]"), "list", name="not a list")
    refused(job_text("ironing_flow = [500]\nironing_speed = [30]"), "ironing_flow", "range", name="a value out of range")
    refused(job_text("flow = [10]"), "unknown key", name="an unknown key")
    refused(job_text() + '[[object]]\nname = "x"\n', "top_surface_test", "[[object]]", name="no objects of your own")
    refused(job_text() + "[temperature_tower]\nshape = \"calibration\"\n", "temperature_tower", name="not with the tower")
    refused(job_text(more='[[filament]]\npreset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#FFFFFF"\n'), "one filament", name="one filament only")

    job, s = build(job_text(), "lines")
    keys = [x for x in summary.format_summary(job, s).split("\n") if x.startswith("       ") and " = " in x]
    check("each setting is its own job line", len(keys) > 40 and all(x.count(" = ") == 1 for x in keys), keys[:3])

    # W8: ironing every top of a slope or a curve
    def wedge(name, rise):
        """A 40 x 40 block whose top rises by `rise` from left to right."""
        v = [(0, 0, 0), (40, 0, 0), (40, 40, 0), (0, 40, 0), (0, 0, 5), (40, 0, 5 + rise), (40, 40, 5 + rise), (0, 40, 5)]
        out = ["solid w"]
        for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            for t in ((q[0], q[1], q[2]), (q[0], q[2], q[3])):
                out.append("facet normal 0 0 0\nouter loop\n" + "".join("vertex %s %s %s\n" % v[i] for i in t) + "endloop\nendfacet")
        with open(os.path.join(tmp, name + ".stl"), "w") as f:
            f.write("\n".join(out) + "\nendsolid w\n")
        return name + ".stl"

    def plain(mesh, settings):
        return job_text().replace("[top_surface_test]\n\n", "") + '[settings]\n%s\n[[object]]\nname = "Part"\n[[object.part]]\nmesh = "%s"\n' % (settings, mesh)

    for name, mesh, st, want in (("a slope with top", wedge("slope", 8), 'ironing_type = "top"', True),
                                 ("a flat top with top", wedge("flat", 0), 'ironing_type = "top"', False),
                                 ("a slope with topmost", wedge("slope", 8), 'ironing_type = "topmost"', False),
                                 ("a steep face with top", wedge("steep", 200), 'ironing_type = "top"', False)):
        job, s = build(plain(mesh, st), "w8")
        got = [w for w in s.warnings if "topmost" in w and "slop" in w]
        check("ironing warning for %s: %s" % (name, want), bool(got) == want, s.warnings)

    job, s = build(job_text(printer="Bambu Lab A1 mini 0.4 nozzle", process="0.20mm Standard @BBL A1M", preset="Bambu PLA Basic @BBL A1M"), "mini")
    check("a small bed: all 16 tiles on more plates", len(objects(s)) == 16 and s.plates > 1, (len(objects(s)), s.plates))
    check("small bed: nothing over the edge or on a line", not [w for w in s.warnings if "R41" in w or "edge" in w], s.warnings)
    job, s = build(job_text(printer="Bambu Lab H2D 0.4 nozzle", process="0.20mm Standard @BBL H2D", preset="Bambu PLA Basic @BBL H2D"), "h2d")
    check("builds for an H2D", len(objects(s)) == 16 and not [w for w in s.warnings if "R41" in w or "no nozzle" in w], s.warnings)
    # the top: line (a flat top that people may see), one line at most, never a warning
    def box_stl(name, w, d, h, tip=False):
        c = [(x, y, z) for z in (0, h) for y in (0, d) for x in (0, w)]
        top = [(4, 5, 7), (4, 7, 6)] if not tip else [(4, 5, 8), (5, 7, 8), (7, 6, 8), (6, 4, 8)]
        c.append((w / 2.0, d / 2.0, h + 15.0))
        tri = [(0, 2, 1), (1, 2, 3), (0, 1, 5), (0, 5, 4), (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)] + top
        with open(os.path.join(tmp, name + ".stl"), "w") as f:
            f.write("solid b\n" + "".join("facet normal 0 0 0\nouter loop\n%sendloop\nendfacet\n" % "".join("vertex %g %g %g\n" % c[i] for i in x) for x in tri) + "endsolid b\n")
        return name + ".stl"
    PLAIN_JOB = ('studio = "2.9.2"\noutput = "out.3mf"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\n%s\n[[filament]]\n'
                 'preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"\ncolor = "#000000"\n[[object]]\nname = "Lid"\n%s\n[[object.part]]\nmesh = "%s"\n%s')
    big, small, roof = box_stl("big", 50, 40, 5), box_stl("small", 15, 10, 5), box_stl("roof", 50, 40, 5, tip=True)
    for name, top, st, mesh, more, want in (("a flat top of 20 cm2", "", "", big, "", "about 20 cm2"), ("a small top", "", "", small, "", None), ("a roof", "", "", roof, "", None),
                                            ("smooth-top chosen", 'recipe = "smooth-top"', "", big, "", None),
                                            ("ironing set on the object", "", '[object.settings]\nironing_type = "topmost"', big, "", None)):
        job, s = build(PLAIN_JOB % (top, st, mesh, more), "top")
        txt, md = summary.format_summary(job, s), summary.format_summary_md(job, s)
        got = [x for x in txt.splitlines() if x.startswith("top: ")]
        check("top: line, %s: %s" % (name, want or "no line"), (len(got) == 1 and want in got[0] and want in md) if want else not got and "## Top surface\n" not in md, got)
        check("   it is not a warning", not any("flat top" in w for w in s.warnings), s.warnings)
    job, s = build(job_text(), "again")
    check("top: line: none on the test plate", "\ntop: " not in summary.format_summary(job, s))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%d failed" % len(fails))
sys.exit(1 if fails else 0)
