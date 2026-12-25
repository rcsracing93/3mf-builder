"""Support recipes in a job: load-time cases (E2, E3, E11, E13), the hint line, lint rule 8 (abrasive filament) and the summary lines.
Paths (c), (d), (f), (f2), (g), (g2), (h), (i), (j). Run: python3 -I tests/test_support_load.py"""
import json, os, shutil, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import studio_detect             # noqa: E402
studio_detect.detect = lambda: None             # no test reads the real Studio
from bambu3mf import package, summary           # noqa: E402
from bambu3mf.job import load_job, JobError     # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


PLA = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
PETG = "Bambu PETG HF @BBL P1S 0.4 nozzle"
PLACF = "Bambu PLA-CF @BBL X1C"
SUP_PP = "Bambu Support For PLA/PETG @BBL X1C"
TPU = "Generic TPU"
TPU95 = "Bambu TPU 95A HF @BBL P1S"
SHELF = os.path.join(ROOT, "examples", "data", "shelf.stl")
CUBE = os.path.join(ROOT, "examples", "data", "cube20.stl")
tmp = tempfile.mkdtemp()
n = [0]


def job(fils, top="", settings="", slots=(1,)):
    """Top-level lines, [settings], the filaments, one object per slot in `slots` (the shelf first, then cubes)."""
    t = 'studio = "2.9.2"\nprinter = "Bambu Lab P1S 0.4 nozzle"\nprocess = "0.20mm Standard @BBL X1C"\nplate_type = "Textured PEI Plate"\n%s\n[settings]\n%s\n' % (top, settings)
    for f in fils:
        t += '[[filament]]\npreset = "%s"\ncolor = "#808080"\n' % f
    for i, s in enumerate(slots):
        t += '[[object]]\nname = "Obj%d"\n[[object.part]]\nmesh = "%s"\nfilament = %d\n' % (i + 1, SHELF if i == 0 else CUBE, s)
    return t


def run(text):
    """(problems or None, summary text, project config, summary.md text)."""
    n[0] += 1
    p = os.path.join(tmp, "j%d.toml" % n[0])
    open(p, "w").write(text)
    try:
        j = load_job(p)
        s = package.build(j, os.path.join(tmp, "j%d.3mf" % n[0]))
    except JobError as e:
        return " | ".join(e.problems), "", {}, ""
    cfg = json.loads(zipfile.ZipFile(s.path).read("Metadata/project_settings.config").decode())
    return None, summary.format_summary(j, s), cfg, summary.format_summary_md(j, s)


def first(v):
    return v[0] if isinstance(v, list) else v


SI = "support_interface_filament = 2\n"
try:
    # (c) support-interface, PLA + PETG, interface slot 2: builds with every recipe key and the slot
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = "support-interface"', SI))
    check("(c) support-interface PLA + PETG builds", err is None, err)
    want = {"enable_support": "1", "support_type": "tree(auto)", "support_style": "tree_hybrid", "support_filament": "0",
            "support_interface_not_for_body": "1", "support_top_z_distance": "0", "support_interface_spacing": "0",
            "support_interface_pattern": "rectilinear_interlaced", "thick_bridges": "0", "independent_support_layer_height": "0",
            "max_bridge_length": "0", "support_interface_filament": "2"}
    for k, v in sorted(want.items()):
        check("(c) project_settings.config %s = %s" % (k, v), str(first(cfg.get(k))) == v, first(cfg.get(k)))
    check("(c) summary says the recipe is not print-tested", "not print-tested" in txt, txt[-600:])
    check("(c) summary.md says the recipe is not print-tested", "not print-tested" in md)
    check("(c) the PLA <- PETG note (door) is in the summary", "has a door, open it" in txt, txt[-600:])
    check("(c) no hint line in a recipe job", "hint:" not in txt)
    # (d) without support_interface_filament: E3
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = "support-interface"'))
    check("(d) support-interface without support_interface_filament: E3", err is not None and "support_interface_filament" in err
          and "support-interface" in err, err)
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = "support-interface"', "support_interface_filament = 0\n"))
    check("(d) support_interface_filament = 0: E3", err is not None and "support_interface_filament" in err, err)

    # (f) Generic TPU with support-tpu: builds, the keys and the welds note in the output
    err, txt, cfg, md = run(job([TPU], 'recipe = "support-tpu"'))
    check("(f) Generic TPU with support-tpu builds", err is None, err)
    for k, v in (("enable_support", "1"), ("support_type", "tree(auto)"), ("support_style", "default"), ("max_bridge_length", "0"),
                 ("independent_support_layer_height", "1")):
        check("(f) project_settings.config %s = %s" % (k, v), str(first(cfg.get(k))) == v, first(cfg.get(k)))
    check("(f) the welds note is in the summary", "TPU on TPU welds: the support is hard to remove" in txt, txt[-600:])
    check("(f) the welds note is in summary.md", "TPU on TPU welds" in md)
    # (f2) support-tpu with a non-TPU used filament: E13
    err, txt, cfg, md = run(job([PLA], 'recipe = "support-tpu"'))
    check("(f2) support-tpu with one PLA filament: E13", err is not None and "support-tpu" in err and "TPU" in err and "PLA" in err, err)
    err, txt, cfg, md = run(job([TPU95, PLA], 'recipe = "support-tpu"', slots=(1, 2)))
    check("(f2) support-tpu with TPU 95A + PLA, both used: E13 at load", err is not None and "support-tpu" in err and "slot 2" in err, err)

    # (g) PLA-CF + Support for PLA/PETG with support-interface: the abrasive line by nozzle_material
    ab1 = 'lint: filament 1 (PLA-CF) needs a hardened nozzle. Set nozzle_material = "hardened_steel" if your nozzle is hardened.'
    ab2 = "lint: filament 1 (PLA-CF) needs a hardened nozzle; the job says stainless_steel. The nozzle will wear."
    err, txt, cfg, md = run(job([PLACF, SUP_PP], 'recipe = "support-interface"', SI))
    check("(g) no nozzle_material: builds", err is None, err)
    check("(g) no nozzle_material: the abrasive line, once", txt.count(ab1) == 1, txt[-800:])
    err, txt, cfg, md = run(job([PLACF, SUP_PP], 'recipe = "support-interface"\nnozzle_material = "stainless_steel"', SI))
    check("(g) stainless_steel: builds", err is None, err)
    check("(g) stainless_steel: the other text", ab2 in txt and ab1 not in txt, txt[-800:])
    check("(g) stainless_steel: the summary shows the nozzle material", "stainless_steel" in md and "Nozzle material" in txt, md[-600:])
    err, txt, cfg, md = run(job([PLACF, SUP_PP], 'recipe = "support-interface"\nnozzle_material = "hardened_steel"', SI))
    check("(g) hardened_steel: builds", err is None, err)
    check("(g) hardened_steel: no abrasive line", "needs a hardened nozzle" not in txt, txt[-800:])
    check("(g) hardened_steel: not written to the 3MF", "hardened_steel" not in json.dumps(cfg))
    # (g2) another value: E11
    err, txt, cfg, md = run(job([PLA], 'nozzle_material = "brass"'))
    check("(g2) nozzle_material = brass: E11", err is not None and "nozzle_material" in err and "brass" in err and "hardened_steel" in err, err)
    # (h) PLA-CF, no recipe, no key: builds with the abrasive line (every job)
    err, txt, cfg, md = run(job([PLACF]))
    check("(h) PLA-CF, no recipe: builds", err is None, err)
    check("(h) PLA-CF, no recipe: the abrasive line", ab1 in txt, txt[-800:])
    err, txt, cfg, md = run(job([PLA]))
    check("(h) PLA: no abrasive line", "needs a hardened nozzle" not in txt)

    # (i) two support recipes: E2; a support recipe with a setting recipe builds
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = ["support-interface", "support-tree"]', SI))
    check("(i) two support recipes: E2", err is not None and "one support recipe" in err, err)
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = ["support-interface", "visible-face"]', SI))
    check("(i) support-interface + visible-face builds", err is None, err)
    check("(i) both recipes applied", str(first(cfg.get("support_style"))) == "tree_hybrid" and str(first(cfg.get("wall_generator"))) == "arachne",
          (first(cfg.get("support_style")), first(cfg.get("wall_generator"))))

    # (j) support on, an interface slot, no recipe: one hint line naming support-interface; one filament: none
    hint = 'hint: recipe "support-interface" fits PLA (slot 1) with PETG (slot 2): Bambu\'s zero-gap interface. To use it, add recipe = "support-interface" at the top of the job.'
    err, txt, cfg, md = run(job([PLA, PETG], "", "enable_support = true\n" + SI))
    check("(j) support on, interface slot 2, no recipe: builds", err is None, err)
    check("(j) exactly one hint line, the design text", txt.count("hint:") == 1 and hint in txt, txt[-800:])
    check("(j) the hint is in summary.md", hint in md)
    check("(j) the hint changes nothing: the job's settings only", str(first(cfg.get("support_top_z_distance"))) != "0", first(cfg.get("support_top_z_distance")))
    err, txt, cfg, md = run(job([PLA, PETG], "", "enable_support = true\n"))
    check("(j) no interface slot, slot 2 unused by any part: the hint names slot 2", err is None and txt.count("hint:") == 1 and "PETG (slot 2)" in txt, err or txt[-800:])
    check("(j) ... and the interface slot to set", "support_interface_filament = 2 under [settings]" in txt, txt[-800:])
    err, txt, cfg, md = run(job([PLA, PETG], "", "enable_support = true\nsupport_filament = 2\n"))
    check("(j) the whole support in PETG: the hint says to remove support_filament", "hint:" in txt and "remove support_filament" in txt, err or txt[-800:])
    # W12: what a user with another support material reads
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = "support-interface"', SI))
    check("(c) the summary says what prints the contact layers, and that gap 0 is meant", "slot 2 (PETG)" in txt and "gap of 0 mm is meant" in txt, txt[-800:])
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = "support-interface"', SI + "support_filament = 2\n"))
    check("the whole support in PETG with the recipe: the refusal names support_filament", err and "support_filament = 0" in err and "not_for_body" not in err, err)
    err, txt, cfg, md = run(job([PLA, PLA], 'recipe = "support-interface"', SI))
    check("PLA support on a PLA part: the summary does not say that they do not bond", err is None and "slot 2 (PLA)" in txt and "do not bond" not in txt, err or txt[-800:])
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = "support-interface"', SI + "enable_support = false\n"))
    check("supports switched off beside the recipe: no line that support is on", err is None and "Support is on" not in txt, err or txt[-800:])
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = "support-interface"', SI, slots=(1, 1)) + "[object.settings]\nsupport_top_z_distance = 0.2\n")
    check("an object with its own gap: a line of its own", "Support is on for Obj1." in txt and "Support is on for Obj2." in txt and txt.count("gap of 0 mm is meant") == 1, err or txt[-800:])
    err, txt, cfg, md = run(job([PLA, PETG], 'recipe = "strong"', "enable_support = true\nsupport_interface_not_for_body = false\n" + SI))
    check("the hint in a job with another recipe: one list, and the line to remove", 'write recipe = ["strong", "support-interface"]' in txt and "remove support_interface_not_for_body" in txt, err or txt[-800:])
    ON = "enable_support = true\n"
    err, txt, cfg, md = run(job([PLA, PETG], "", ON + SI) + "[object.settings]\nsupport_interface_not_for_body = false\nsupport_filament = 2\n")
    check("the hint names what stands on an object too", "remove support_filament, and remove support_interface_not_for_body" in txt, err or txt[-800:])
    err, txt, cfg, md = run(job([PLA, PETG], "", ON + SI, slots=(1, 2)))
    check("the interface slot also prints a part: no hint, the recipe would be refused", err is None and "hint:" not in txt, err or txt[-800:])
    err, txt, cfg, md = run(job([PLA, PETG, SUP_PP.replace("PLA/PETG", "PLA")], "", ON + "support_interface_filament = 3\n", slots=(1, 2)))
    check("the interface material fits one of two parts only: no hint", err is None and "hint:" not in txt, err or txt[-800:])
    err, txt, cfg, md = run(job([PLA, PLA, PETG], 'recipe = "support-interface"', "support_interface_filament = 3\n", slots=(1, 2)))
    check("two filaments on the parts: the rest of the support prints in the loaded one", "The rest: the filament that is loaded at that moment" in txt, err or txt[-800:])
    err, txt, cfg, md = run(job([PLA], "", "filament = 2\n"))
    check("filament under [settings]: a table of its own", err and "a line [[filament]] (double brackets)" in err, err)
    err, txt, cfg, md = run(job([PLA, PETG], "", 'recipe = "support-interface"\n' + SI))
    check("recipe under [settings]: the message says where it goes", err and "at the top of the file" in err, err)
    err, txt, cfg, md = run(job([PLA], "", "enable_support = true\n"))
    check("(j) one filament: no hint", err is None and "hint:" not in txt, err or txt[-800:])
    err, txt, cfg, md = run(job([PLA, PETG], "", SI))
    check("(j) support off: no hint", err is None and "hint:" not in txt, err or txt[-800:])
except Exception as e:                                  # noqa: BLE001  a crash is a failure
    check("test ran to the end", False, "%s: %s" % (type(e).__name__, e))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
