"""Support recipe data (scripts/bambu3mf/data/support_recipes.json) and its loader. Run: python3 -I tests/test_support_recipes.py
(a) schema; keys build on each vendored version; no layer-dependent key; drift against the vendored 2.9.2.62 table; pairs resolve.
(b) recipes.names() lists the four support recipes."""
import json, os, shutil, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, HERE)
os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
from bambu3mf import studio_detect             # noqa: E402
studio_detect.detect = lambda: None             # no test reads the real Studio
from bambu3mf import recipes, package, validate  # noqa: E402
from bambu3mf.job import load_job               # noqa: E402
from bambu3mf.profiles import ProfileSet        # noqa: E402
import recipe_check                             # noqa: E402

fails = []
measured = [0]


def check(name, cond, extra=""):
    measured[0] += 1
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


DATA = os.path.join(ROOT, "scripts", "bambu3mf", "data", "support_recipes.json")
FOUR = ("support-tree", "support-critical", "support-interface", "support-tpu")
P1S = "Bambu Lab P1S 0.4 nozzle"
TAGS = {"2.8.2": "2.8.2.61", "2.9.1": "2.9.1.70", "2.9.2": "2.9.2.62"}
PLA = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
# each recipe gets a job it fits: support-interface needs an interface slot, support-tpu a TPU filament (PETG needs a textured plate)
FILS = {"support-interface": [PLA, "Bambu PETG HF @BBL P1S 0.4 nozzle"], "support-tpu": ["Generic TPU"]}
EXTRA = {"support-interface": "[settings]\nsupport_interface_filament = 2\n"}
tmp = tempfile.mkdtemp()


def job_text(name, ver):
    t = 'studio = "%s"\nprinter = "%s"\nprocess = "0.20mm Standard @BBL X1C"\nplate_type = "Textured PEI Plate"\nrecipe = "%s"\n%s' % (
        ver, P1S, name, EXTRA.get(name, ""))
    for f in FILS.get(name, [PLA]):
        t += '[[filament]]\npreset = "%s"\ncolor = "#808080"\n' % f
    return t + '[[object]]\nname = "Shelf"\n[[object.part]]\nmesh = "%s"\nfilament = 1\n' % os.path.join(ROOT, "examples", "data", "shelf.stl")


try:
    check("(a) the data file exists", os.path.exists(DATA), DATA)
    d = json.load(open(DATA, encoding="utf-8"))

    # (b) names
    check("(b) recipes.names() lists the four support recipes", all(n in recipes.names() for n in FOUR), recipes.names())
    check("(b) the data file holds exactly the four", sorted(d["recipes"]) == sorted(FOUR), sorted(d["recipes"]))

    # (a) schema
    check("(a) schema 1", d.get("schema") == 1, d.get("schema"))
    for k in ("ids", "abrasive", "recipes", "pairs", "sources"):
        check("(a) top-level %s present" % k, k in d)
    check("(a) abrasive: min_hrc 40 and the -CF / -GF suffixes", d["abrasive"] == {"min_hrc": 40, "type_suffixes": ["-CF", "-GF"]}, d["abrasive"])
    tags = set(d["sources"])
    for name, r in sorted(d["recipes"].items()):
        for f in ("purpose", "mode", "settings", "sources", "agreement", "verified"):
            check("(a) %s has %s" % (name, f), f in r)
        check("(a) %s mode is same, interface or full" % name, r.get("mode") in ("same", "interface", "full"), r.get("mode"))
        for k in ("max_bridge_length", "independent_support_layer_height"):
            check("(a) %s states %s (settings, or leaves with a reason)" % (name, k),
                  k in r["settings"] or (isinstance(r.get("leaves", {}).get(k), str) and r["leaves"][k].strip()), r.get("leaves"))
        check("(a) %s: every source tag is in sources" % name, set(r["sources"]) <= tags, set(r["sources"]) - tags)
        check("(a) %s: by_layer_height empty" % name, r.get("by_layer_height", {}) == {}, r.get("by_layer_height"))
        check("(a) %s ships unverified (no print yet)" % name, r["verified"] is False)
    check("(a) support-tpu carries the welds note", "TPU on TPU welds: the support is hard to remove [research 8.1]." in d["recipes"]["support-tpu"]["notes"].values(),
          d["recipes"]["support-tpu"]["notes"])
    check("(a) support-tpu writes the same keys and values as support-tree", d["recipes"]["support-tpu"]["settings"] == d["recipes"]["support-tree"]["settings"])
    # the loader refuses a non-empty by_layer_height
    bad = json.loads(json.dumps(d))
    bad["recipes"]["support-tree"]["by_layer_height"] = {"0.20": {"support_top_z_distance": 0.2}}
    p = os.path.join(tmp, "bad.json")
    json.dump(bad, open(p, "w"))
    try:
        recipes.load_support(p)
        check("(a) the loader refuses a non-empty by_layer_height", False, "loaded")
    except ValueError as e:
        check("(a) the loader refuses a non-empty by_layer_height", "by_layer_height" in str(e) and "support-tree" in str(e), e)

    # (a) keys: a job per recipe builds on each vendored version, every key in project_settings.config, strict 0 findings
    for name in FOUR:
        for ver in TAGS:
            out = os.path.join(tmp, "%s_%s.3mf" % (name, ver))
            jp = os.path.join(tmp, "%s_%s.toml" % (name, ver))
            open(jp, "w").write(job_text(name, ver))
            try:
                package.build(load_job(jp), out)
            except Exception as e:                      # noqa: BLE001
                check("(a) %s builds on %s" % (name, ver), False, e)
                continue
            cfg = json.loads(zipfile.ZipFile(out).read("Metadata/project_settings.config").decode())
            for k, v in d["recipes"][name]["settings"].items():
                got = cfg.get(k)
                got = got[0] if isinstance(got, list) else got
                check("(a) %s on %s: %s = %s" % (name, ver, k, v), recipe_check._norm(got) == recipe_check._norm(v), got)
            rep = validate.validate(out, mode="strict")
            check("(a) %s on %s: strict, 0 findings" % (name, ver), not rep.findings, [str(f) for f in rep.findings])

    # (a) no layer-dependent key: no threshold angle, a gap key only at 0
    for name, r in sorted(d["recipes"].items()):
        s = r["settings"]
        check("(a) %s sets no support_threshold_angle" % name, "support_threshold_angle" not in s)
        for k in ("support_top_z_distance", "support_bottom_z_distance"):
            check("(a) %s: %s only at 0" % (name, k), k not in s or s[k] == 0, s.get(k))

    # (a) drift: each zero-gap recipe equals the interface-only default rows of the vendored 2.9.2.62 table, or says why not
    table = json.load(open(os.path.join(ROOT, "studio", "2.9.2.62", "profiles", "BBL", "filament", "support_recommended_params.json")))
    rows = [c for c in table["combinations"] if "printer_models" not in c and not c.get("use_as_support_base")]
    check("(a) drift: three interface-only default rows in the 2.9.2.62 table", len(rows) == 3, rows)
    for name, r in sorted(d["recipes"].items()):
        if r["settings"].get("support_top_z_distance") != 0:
            continue
        for row in rows:
            params = {}
            for ps in row.get("inherits", []):
                params.update(table["param_sets"][ps])
            params.update(row.get("recommended_params", {}))
            for k, v in sorted(params.items()):
                ok = recipe_check._norm(r["settings"].get(k)) == recipe_check._norm(v) or k in r.get("differs_from_studio", {})
                check("(a) drift: %s %s = %s as Studio's row %s<-%s" % (name, k, v, row.get("model_material", "any"),
                                                                       row.get("support_material_list", row.get("support_material_type"))), ok, r["settings"].get(k))

    # (a) pairs: every `with` names a vendored P1S preset by the naming order; rows are complete
    ps = ProfileSet("2.9.2.62")
    names = set()
    for n in ps.compatible("filament", P1S):
        c, m = ps.resolve("filament", n)
        t = c.get("filament_type")
        s = c.get("filament_is_support")
        names.add(recipes.material(m.get("filament_id"), t[0] if isinstance(t, list) else t, (s[0] if isinstance(s, list) else s) in ("1", 1, True)))
    for kind in ("allowed", "refuse"):
        for row in d["pairs"][kind]:
            check("(a) %s row %s <- %s: the interface names a vendored P1S preset" % (kind, row["body"], row["with"]), row["with"] in names, sorted(names))
            check("(a) %s row %s <- %s: source tags known" % (kind, row["body"], row["with"]), row["sources"] and set(row["sources"]) <= tags)
    for row in d["pairs"]["allowed"]:
        check("(a) allowed row %s <- %s names a shipped recipe or none" % (row["body"], row["with"]), row["recipe"] in (None,) + FOUR, row["recipe"])
    for row in d["pairs"]["refuse"]:
        check("(a) refuse row %s <- %s gives why" % (row["body"], row["with"]), bool(row.get("why")))
    # naming order: ids, then PVA, then filament_is_support, then filament_type
    check("(a) naming: Support W (GFS00) is Support for PLA by id", recipes.material("GFS00", "PLA", True) == "Support for PLA")
    check("(a) naming: Bambu PVA (GFS04, is_support) is PVA", recipes.material("GFS04", "PVA", True) == "PVA")
    check("(a) naming: Generic HIPS (GFS98) is an other support filament", recipes.material("GFS98", "HIPS", True) == "other support filament")
    check("(a) naming: PLA Basic is PLA", recipes.material("GFA00", "PLA", False) == "PLA")
except Exception as e:                                  # noqa: BLE001  a missing file or function is a failure, not a crash
    check("(a) test ran to the end", False, "%s: %s" % (type(e).__name__, e))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

check("measured something (not 0)", measured[0] > 1, measured[0])
print("\n%d checks, %d failure(s)" % (measured[0], len(fails)))
sys.exit(1 if fails else 0)
