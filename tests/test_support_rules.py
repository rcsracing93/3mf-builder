"""R42 (support materials) and R43 (support gaps) in the validator, and the post-build check (package._check_support_output).
Paths (e4), (f4), (e5), (e6), (k4), (p), (q), (q2), (r), (s), (t), (u), (v), (w), (x), (y). Run: python3 -I tests/test_support_rules.py"""
import glob, json, os, shutil, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, HERE)
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import studio_detect             # noqa: E402
studio_detect.detect = lambda: None             # replaced per case; no test reads the real Studio
from bambu3mf import package, summary           # noqa: E402
from bambu3mf.job import load_job, JobError     # noqa: E402
from bambu3mf.validate import validate          # noqa: E402
import harness                                  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


PLA = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
PETG = "Bambu PETG HF @BBL P1S 0.4 nozzle"
SUP_PLA = "Bambu Support For PLA @BBL X1C"
PVA = "Bambu PVA @BBL X1C"
HIPS = "Generic HIPS @BBL X1C"
TPU95 = "Bambu TPU 95A HF @BBL P1S"
SHELF = os.path.join(ROOT, "examples", "data", "shelf.stl")
CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp()
n = [0]


def job(fils, settings="", top="", objects=None, extra=""):
    """TOML text: top-level lines, [settings], filaments, objects (default: the shelf on slot 1 only; TWO = a cube on slot 2 too)."""
    t = 'printer = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\nplate_type = "Textured PEI Plate"\n%s\n[settings]\n%s\n' % (top, settings)
    for f in fils:
        t += '[[filament]]\npreset = "%s"\ncolor = "#808080"\n' % f
    if objects is None:
        objects = [(SHELF, 1)]
    for i, (mesh, slot) in enumerate(objects, 1):
        t += '[[object]]\nname = "Obj%d"\n%s[[object.part]]\nmesh = "%s"\nfilament = %d\n' % (i, extra, mesh, slot)   # extra: on every object
    return t


def run(text, detected=None):
    """Load and build. Returns dict: ok, problems, warnings (build warnings plus the summary text), path, exists."""
    n[0] += 1
    p = os.path.join(tmp, "j%d.toml" % n[0])
    out = os.path.join(tmp, "j%d.3mf" % n[0])
    with open(p, "w") as fh:
        fh.write(text)
    studio_detect.detect = lambda: detected
    r = {"ok": False, "problems": [], "warnings": [], "path": out, "exists": False}
    try:
        j = load_job(p)
        s = package.build(j, out)
        r["ok"] = True
        r["warnings"] = list(s.warnings) + summary.format_summary(j, s).splitlines()
    except JobError as e:
        r["problems"] = list(e.problems)
    r["exists"] = os.path.exists(out)
    return r


def text(r):
    return " | ".join(r["problems"] + r["warnings"])


def refused_no_file(r, want=""):
    return (not r["ok"]) and not r["exists"] and want in text(r) and not any("unknown recipe" in p for p in r["problems"])


def vfind(path, rule):
    if not os.path.exists(path):
        return ["(no file)"]
    return ["%s %s" % (f.level, f.msg) for f in validate(path).findings if f.rule == rule]


def mutate(src, dst, fn):
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "Metadata/project_settings.config":
                c = json.loads(d.decode())
                fn(c)
                d = json.dumps(c, indent=4).encode()
            zo.writestr(i, d)
    return dst


TWO = [(SHELF, 1), (CUBE, 2)]                   # two used filaments: the prime tower is on
SUP_ON = "enable_support = true\n"
SI = "support_interface_filament = 2\n"
NOT_P1S = "is not on the builder's P1S list"
try:
    # (e4) PETG body + Support for PLA, support-interface: E5 with the refuse reason, no file
    r = run(job([PETG, SUP_PLA], SI, 'recipe = "support-interface"'))
    check("(e4) PETG + Support for PLA, support-interface: E5, no file", refused_no_file(r, NOT_P1S), text(r))
    check("(e4) the refuse reason is in the error", "Support for PLA is for PLA only." in text(r), text(r))
    check("(e4) ... and what does go with PETG", "For PETG the list has: PLA, Support for PLA/PETG." in text(r), text(r))
    # (f4) support-tpu with two TPU 95A filaments, both used: E6, no file
    r = run(job([TPU95, TPU95], "", 'recipe = "support-tpu"', TWO))
    check("(f4) support-tpu, two TPU 95A used: E6, no file", refused_no_file(r, "the AMS cannot feed it"), text(r))
    # (e5) the interface slot prints a part: E4 in a recipe job; a warning without a recipe
    r = run(job([PLA, PETG], SI, 'recipe = "support-interface"', TWO))
    check("(e5) object on the interface slot, support-interface: E4, no file", refused_no_file(r, "also prints the part"), text(r))
    r = run(job([PLA, PETG], SUP_ON + SI, "", TWO))
    check("(e5) same without a recipe: a warning, file kept", r["ok"] and r["exists"] and "also prints the part" in text(r), text(r))
    # (e6) an other support filament (Generic HIPS, id not in `ids`) as the interface: E10 (through E5), no file
    r = run(job([PLA, HIPS], SI, 'recipe = "support-interface"'))
    check("(e6) Generic HIPS as the interface, support-interface: E10, no file", refused_no_file(r, "other support filament"), text(r))
    # (k4) support_interface_not_for_body = false: PETG also prints the base under PLA: E5
    r = run(job([PLA, PETG], SI + "support_interface_not_for_body = false\n", 'recipe = "support-interface"'))
    check("(k4) support_interface_not_for_body false, PLA body, PETG: E5, no file", refused_no_file(r, NOT_P1S) and "base" in text(r), text(r))
    r = run(job([PLA, PETG], SI, 'recipe = "support-interface"'))
    check("(k4) the same pair as interface only builds", r["ok"], text(r))
    # (p) a built PLA + PETG file mutated to PETG + Support for PLA: R42, a warning
    r = run(job([PLA, PETG], SUP_ON + SI))
    def to_petg_suppla(c):
        c["filament_type"] = ["PETG", "PLA"]
        c["filament_ids"] = ["GFG02", "GFS02"]
        c["filament_is_support"] = ["0", "1"]
    m = mutate(r["path"], os.path.join(tmp, "p.3mf"), to_petg_suppla) if r["exists"] else r["path"]
    f = vfind(m, "R42")
    check("(p) mutated PETG + Support for PLA: R42, a warning", any(NOT_P1S in x for x in f) and all(x.startswith("warning") for x in f), f)
    # (q) TPU 95A + PLA bodies, no recipe: E6, no file; the validator warns on the file built without the check
    r = run(job([TPU95, PLA], "", "", TWO))
    check("(q) TPU 95A + PLA bodies, no recipe: E6, no file", refused_no_file(r, "the AMS cannot feed it"), text(r))
    # (q2) the same on a printer that changes tools (H3C: its variants list a TPU285 tool): a warning, and the file is built
    h3c = job(["Generic TPU @BBL H3C", "Bambu PLA Basic @BBL H3C"], "", "", TWO).replace(
        'printer = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"', 'printer = "Bambu Lab H3C 0.4 nozzle"\nprocess = "0.20mm Standard @BBL H3C"')
    r = run(h3c)
    check("(q2) H3C, TPU + PLA bodies: built, with a warning to check the tools", r["exists"] and "This printer changes tools" in text(r)
          and "the AMS cannot feed it, so the job cannot print" not in text(r), text(r))
    r = run(job([PLA, PLA], "", "", TWO))
    m = mutate(r["path"], os.path.join(tmp, "q.3mf"), lambda c: c.__setitem__("filament_type", ["TPU", "PLA"])) if r["exists"] else r["path"]
    f = vfind(m, "R42")
    check("(q) the validator on a TPU + PLA file: R42 warning", any(x.startswith("warning") and "soft TPU" in x for x in f), f)
    # (q2), (r): no finding (green by design)
    r = run(job([PLA, PVA], SUP_ON + SI + "support_filament = 2\n"))
    check("(q2) PLA + Bambu PVA set by hand: builds, no R42", r["ok"] and not vfind(r["path"], "R42"), text(r) or vfind(r["path"], "R42"))
    r = run(job([PLA, PLA], SUP_ON + "support_filament = 2\n"))
    check("(r) PLA body + PLA support slot: builds, no R42", r["ok"] and not vfind(r["path"], "R42"), text(r) or vfind(r["path"], "R42"))
    # (r2) "same material" reads a -CF / -GF type as its base material (DECISIONS 140): a CF body on its base material builds in a
    #   recipe job (no JobError, no R42); PLA + PETG is still a pair (E5)
    for body, base in (("Bambu PLA-CF @BBL X1C", PLA), ("Bambu PETG-CF @BBL X1C 0.4 nozzle", PETG)):
        r = run(job([body, base], "support_filament = 2\n", 'recipe = "support-tree"'))
        check("(r2) %s body + %s support, support-tree: builds, no R42" % (body.split(" @")[0], base.split(" @")[0]),
              r["ok"] and not vfind(r["path"], "R42"), text(r) if not r["ok"] else vfind(r["path"], "R42"))
    r = run(job([PLA, PETG], "support_filament = 2\n", 'recipe = "support-tree"'))
    check("(r2) PLA body + PETG support, support-tree: still a pair (E5, no file)", refused_no_file(r, NOT_P1S), text(r))
    # (s) 2 filaments (tower on), top 0.24 at 0.20 layers: R43 rounding, also a build warning; 1 filament: none
    r = run(job([PLA, PLA], SUP_ON + "support_top_z_distance = 0.24\n", "", TWO))
    f = vfind(r["path"], "R43")
    want = "top support gap 0.24 mm prints as 0.20 mm (Studio rounds support gaps to whole layers when the prime tower is on)."
    check("(s) 2 filaments, top 0.24: R43 'prints as 0.20 mm'", any(want in x for x in f), f)
    check("(s) the same line is a build warning", r["ok"] and any(want in w for w in r["warnings"]), text(r))
    r = run(job([PLA], SUP_ON + "support_top_z_distance = 0.24\n"))
    check("(s) 1 filament, top 0.24: no R43", r["ok"] and not vfind(r["path"], "R43"), vfind(r["path"], "R43"))
    # (t) top 0.08 with 2 filaments: rounds to one layer, no "fuses"; support-tree with a top 0 override: "fuses"
    r = run(job([PLA, PLA], SUP_ON + "support_top_z_distance = 0.08\n", "", TWO))
    f = vfind(r["path"], "R43")
    check("(t) 2 filaments, top 0.08: R43 prints as 0.20 mm, no 'fuses'", any("0.08 mm prints as 0.20 mm" in x for x in f) and not any("fuses" in x for x in f), f)
    r = run(job([PLA], "support_top_z_distance = 0\n", 'recipe = "support-tree"'))
    f = vfind(r["path"], "R43")
    check("(t) support-tree with a top 0 override: R43 'fuses'", any("top support gap 0 with the part's own filament: the support fuses to the part." in x for x in f), f)
    check("(t) the fuses line is a build warning", any("fuses" in w for w in r["warnings"]), text(r))
    # (t) top gap 0 (support-interface, rounding on): Studio prints raft and bottom gap 0, so no raft or bottom rounding line (NOTE-P7 fix 1)
    r = run(job([PLA, PETG], SI + "raft_layers = 2\nsupport_bottom_z_distance = 0.24\n", 'recipe = "support-interface"'))
    f = vfind(r["path"], "R43")
    check("(t) top 0 with a raft and bottom 0.24: no raft or bottom rounding line",
          r["ok"] and not any(("raft support gap" in x or "bottom support gap" in x) for x in f + r["warnings"]), text(r) if not r["ok"] else f)
    # (t) a foreign file: top 0, an interface slot, a part extruder (3) above the filament count (2): no crash in the fuses check
    m = os.path.join(tmp, "t3.3mf")
    if r["exists"]:
        with zipfile.ZipFile(r["path"]) as zi, zipfile.ZipFile(m, "w", zipfile.ZIP_DEFLATED) as zo:
            for i in zi.infolist():
                d = zi.read(i.filename)
                zo.writestr(i, d.replace(b'key="extruder" value="1"', b'key="extruder" value="3"') if i.filename == "Metadata/model_settings.config" else d)
    f = vfind(m, "R42")                                 # a crash in check_support is an R42 "malformed" finding (_guarded)
    check("(t) part extruder 3 of 2 filaments, top 0, interface slot: R42/R43 run (no KeyError)",
          f != ["(no file)"] and not any("malformed" in x for x in f), f)
    # (u) by-object plate, 2 objects (no tower), support-interface (independent off), top 0.24: R43 rounding
    r = run(job([PLA, PETG], SI + "support_top_z_distance = 0.24\nprint_sequence = \"by object\"\n", 'recipe = "support-interface"', [(SHELF, 1), (CUBE, 1)]))
    f = vfind(r["path"], "R43")
    check("(u) by object, support-interface, top 0.24: R43 rounding (independent off)",
          any("0.24 mm prints as 0.20 mm" in x and "independent_support_layer_height is off" in x for x in f), text(r) if not r["ok"] else f)
    # (v) tower on, top 0.12, a 0.28 height range on every object (R40: one layer series per tower plate): the range line, 0.28
    rng = "[[object.height_range]]\nmin_z = 2\nmax_z = 6\nlayer_height = 0.28\n"
    r = run(job([PLA, PLA], SUP_ON + "support_top_z_distance = 0.12\n", "", TWO, rng))
    f = vfind(r["path"], "R43")
    check("(v) tower on, 0.12 gap, 0.28 range: R43 line for the range (0.28)",
          any("(height range 2-6 mm): top support gap 0.12 mm prints as 0.28 mm" in x for x in f), text(r) if not r["ok"] else f)
    # (w) bottom 0, top 0.20: R43 in the validator, never in the build (any installed version); top 0 and bottom 0: none.
    #   DECISIONS 155 (NOTE-P13): bottom 0 prints as the top gap on every Studio 2.8.2 to 2.9.2 build 65, 2.9.2 build 65 too
    B0 = SUP_ON + "support_top_z_distance = 0.20\nsupport_bottom_z_distance = 0\n"
    R43_B0 = "support_bottom_z_distance 0 prints as the top gap (0.20 mm) in every Studio from 2.8.2 to 2.9.2 build 65"
    for det in ("2.9.2.62", "2.9.2.65", None):
        r = run(job([PLA], B0), det)
        f = vfind(r["path"], "R43")
        check("(w) bottom 0, top 0.20 (installed %s): R43 in the validator, the top gap on every Studio" % det, any(R43_B0 in x for x in f), f)
        check("(w) the old 2.9.2 build 65 text is gone", not any("no gap only" in x for x in f), f)
        check("(w) installed %s: never in the build" % det, r["ok"] and "support_bottom_z_distance 0 prints" not in text(r), text(r))
    r = run(job([PLA], SUP_ON + "support_top_z_distance = 0\nsupport_bottom_z_distance = 0\nsupport_interface_filament = 0\n"))
    check("(w) top 0 and bottom 0: no bottom-gap R43", r["ok"] and not any("support_bottom_z_distance 0" in x for x in vfind(r["path"], "R43")),
          vfind(r["path"], "R43"))
    # (x) a recipe job with an R42 pair finding: JobError and no file; without a recipe: warning and the file stays
    r = run(job([PETG, SUP_PLA], SI, 'recipe = "support-interface"'))
    check("(x) recipe job with a pair finding: JobError, no file", refused_no_file(r, NOT_P1S), text(r))
    r = run(job([PETG, SUP_PLA], SUP_ON + SI))
    check("(x) no recipe: warning, file kept", r["ok"] and r["exists"] and NOT_P1S in text(r), text(r))
    # (y) every built example and every tests/data 3MF: no R42 or R43 (green by design)
    hits, count = [], 0
    for ex in harness.list_examples(ROOT, paths=True):
        studio_detect.detect = lambda: None
        out = os.path.join(tmp, "ex_%s.3mf" % os.path.basename(ex)[:-5])
        try:
            package.build(load_job(ex), out)
        except JobError as e:
            hits.append("%s: not built (%s)" % (os.path.basename(ex), " | ".join(e.problems)[:120]))
            continue
        count += 1
        hits += ["%s: %s" % (os.path.basename(ex), x) for rule in ("R42", "R43") for x in vfind(out, rule)]
    for fx in sorted(glob.glob(os.path.join(HERE, "data", "*.3mf"))):
        count += 1
        hits += ["%s: %s" % (os.path.basename(fx), x) for rule in ("R42", "R43") for x in vfind(fx, rule)]
    check("(y) every built example and tests/data 3MF: no R42 or R43 (%d files)" % count, not hits and count > 20, hits)
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    import traceback
    traceback.print_exc()
    check("test ran to the end", False, "%s: %s" % (type(e).__name__, e))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
