#!/usr/bin/env python3
"""Summary lines of a turned object (2.0.0-alpha.3, design 6.1, 6.2; test t16): the "turned ... was" line in the console and in
summary.md, the height sentence once, and in summary.md the FEA handoff block of each turned object (file names only).
Run: python3 -I tests/test_orient_summary.py"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))         # python3 -I leaves the script's folder out of sys.path
from orient_util import check, done, run, obj, part, fil, EX, HEAD, PLA, summary
import bambu3mf
from bambu3mf.job import tomllib

BEVEL = os.path.join(EX, "bevel20.stl")
CUBE = os.path.join(EX, "cube20.stl")
TURNED = "turned X 45, Y 0, Z 0 deg (X, then Y, then Z); was 20 x 20 x 20 mm"
HEIGHT = "Height ranges and layer G-code z values count from the plate after the turn."
FEA = """[orientation."holder"]
mesh = ["bevel20.stl"]
units = "mm"
rotate_deg = [45, 0, 0]
order = "X, then Y, then Z, about the fixed plate axes (R = Rz Ry Rx)"
matrix = [1, 0, 0,  0, 0.707106781, -0.707106781,  0, 0.707106781, 0.707106781]
build_dir_in_mesh = [0, 0.707106781, 0.707106781]
size_on_plate_mm = [20, 28.284, 24.042]
layer_height = 0.2
filament = { slot = 1, type = "PLA" }
wall_loops = 2
outer_wall_line_width = 0.42
inner_wall_line_width = 0.45
top_shell_layers = 5
bottom_shell_layers = 3
sparse_infill_density = "15%%"
sparse_infill_pattern = "zig-zag"
builder = "%s"
""" % bambu3mf.__version__


def blocks(md):
    """{object name: its block}, each block read as TOML on its own."""
    out = {}
    for text in md.split("```toml\n")[1:]:
        out.update(tomllib.loads(text.split("```", 1)[0])["orientation"])
    return out

def under(text, name):
    """The turned line is there once, on the line right after the one that names the object."""
    ls = text.splitlines()
    at = [k for k, l in enumerate(ls) if TURNED in l]
    return len(at) == 1 and name in ls[at[0] - 1]


r = run(fil(PLA) + obj(BEVEL, "[45, 0, 0]", name="holder") + obj(CUBE, None, name="flat"))
check("t16 builds", r["ok"], r["text"])
if r["ok"]:
    con = summary.format_summary(r["job"], r["s"])
    md = summary.format_summary_md(r["job"], r["s"])
    check("t16 console: the turned line once, right under the holder's plate line", under(con, "plate 1: holder x1"), con)
    check("t16 console: the height sentence once", con.count(HEIGHT) == 1, con)
    obj_md = md.split("## Objects and parts", 1)[-1].split("\n## ", 1)[0]
    check("t16 summary.md: the turned line under the holder in ## Objects and parts", under(obj_md, "- holder: plate 1"), obj_md)
    check("t16 summary.md: the height sentence once", md.count(HEIGHT) == 1, md)
    ori = md.split("## Orientation", 1)[-1] if "## Orientation" in md else ""
    check("t16 summary.md: ## Orientation after ## Support or before ## Layer G-code",
          bool(ori) and md.index("## Orientation") < md.index("## Layer G-code"), md)
    check("t16 summary.md: the FEA block of 6.2 for bevel20 [45, 0, 0]", FEA in ori, ori[:1200])
    flat = blocks(md).get("flat", {})
    check("t16 the flat object gets a block with no turn, and no turned line", flat.get("rotate_deg") == [0, 0, 0] and flat.get("build_dir_in_mesh") == [0, 0, 1]
          and flat.get("matrix") == [1, 0, 0, 0, 1, 0, 0, 0, 1] and con.count("turned X") == 1, flat)
    check("t16 file names only, never full paths", os.path.dirname(BEVEL) not in md)
SHELF = os.path.join(EX, "shelf.stl")
r = run('recipe = "support-tree"\n' + fil(PLA) + obj(SHELF, "[0, 0, 90]", name="shelf"))
check("t16 support job builds", r["ok"], r["text"])
if r["ok"]:
    md = summary.format_summary_md(r["job"], r["s"])
    check("t16 summary.md with support lines: ## Support, then ## Orientation",
          "## Support" in md and "## Orientation" in md and md.index("## Support") < md.index("## Orientation"), md)
r = run(fil(PLA) + obj(CUBE, None, name="flat"))
if r["ok"]:
    con = summary.format_summary(r["job"], r["s"])
    md = summary.format_summary_md(r["job"], r["s"])
    check("t16 a job without rotate: no turned line, no height sentence, one FEA block",
          "turned X" not in con + md and HEIGHT not in con + md and list(blocks(md)) == ["flat"], md)

# ---- 2.1: the values are the object's own final ones, the modifiers have their box as drawn and only the keys they set -------------------
r = run("[settings]\nwall_loops = 4\nlayer_height = 0.16\n" + fil(PLA)
        + obj(CUBE, "[90, 0, 0]", name="arm", extra='[object.settings]\nwall_loops = 6\nlayer_height = 0.24\ntop_shell_layers = 7\nsparse_infill_density = "40%"\nsparse_infill_pattern = "gyroid"\n',
              parts=part(os.path.join(EX, "slab2.stl"), typ="modifier_part") + '[object.part.settings]\nsparse_infill_density = "100%"\nouter_wall_line_width = 0.5\n')
        + obj(CUBE, None, name="plain"))
check("fea: modifier job builds", r["ok"], r["text"])
if r["ok"]:
    b = blocks(summary.format_summary_md(r["job"], r["s"]))
    arm, plain = b.get("arm", {}), b.get("plain", {})
    want = {"wall_loops": 6, "layer_height": 0.24, "top_shell_layers": 7, "bottom_shell_layers": 3, "sparse_infill_density": "40%", "sparse_infill_pattern": "gyroid"}
    check("fea: the object's own settings win over the job's", {k: arm.get(k) for k in want} == want, arm)
    check("fea: the other object has the job's values", (plain.get("wall_loops"), plain.get("layer_height"), plain.get("sparse_infill_density")) == (4, 0.16, "15%"), plain)
    mod = arm.get("modifier") or [{}]
    lo, hi = r["s"].objects[0].parts[1].mesh.bbox0
    check("fea: one modifier, its name, its box in the mesh frame (before the turn), only the keys it sets",
          len(mod) == 1 and mod[0].get("name") == "Part 2" and mod[0].get("box_min_mm") == [round(x, 3) for x in lo] and mod[0].get("box_max_mm") == [round(x, 3) for x in hi]
          and mod[0].get("settings") == {"sparse_infill_density": "100%", "outer_wall_line_width": 0.5}, mod)
    check("fea: the turn moved the modifier (the box is not the one on the plate)", r["s"].objects[0].parts[1].mesh.bbox() != (lo, hi))
    check("fea: an object without a modifier has no modifier table", "modifier" not in plain, plain)
# ---- 2.1 C2: a part that cuts material away is named, so a strength check does not see solid material there ------------------------------
r = run(fil(PLA) + obj(CUBE, "[90, 0, 0]", name="cut", parts=part(os.path.join(EX, "slab2.stl"), typ="negative_part") + 'name = "Slot"\n'
                       + part(os.path.join(EX, "slab3.stl"), typ="modifier_part")) + obj(CUBE, None, name="plain"))
check("fea: negative part job builds", r["ok"], r["text"])
if r["ok"]:
    b = blocks(summary.format_summary_md(r["job"], r["s"]))
    cut, (lo, hi) = b.get("cut", {}), r["s"].objects[0].parts[1].mesh.bbox0
    neg = cut.get("negative_part") or []
    check("fea: a negative part has its own entry: name, box as drawn, and that it removes material",
          neg == [{"name": "Slot", "box_min_mm": [round(x, 3) for x in lo], "box_max_mm": [round(x, 3) for x in hi], "removes_material": True}], cut)
    check("fea: it is not in the modifier list, and an object without one has no such table",
          [m["name"] for m in cut.get("modifier", [])] == ["Part 3"] and "negative_part" not in b.get("plain", {}), b)
r = run(fil(PLA, "Bambu PETG HF @BBL P1S 0.4 nozzle") + obj(CUBE, None, name="a").replace("filament = 1", "filament = 2") + obj(CUBE, None, name="b"), head=HEAD + 'plate_type = "High Temp Plate"\n')
check("fea: two-filament job builds", r["ok"], r["text"])
if r["ok"]:
    b = blocks(summary.format_summary_md(r["job"], r["s"]))
    check("fea: each object names its own filament", (b.get("a", {}).get("filament"), b.get("b", {}).get("filament")) == ({"slot": 2, "type": "PETG"}, {"slot": 1, "type": "PLA"}), b)
r = run(fil(PLA) + obj(CUBE, None, name="two", extra='[[object.height_range]]\nmin_z = 5\nmax_z = 10\nlayer_height = 0.1\n[object.height_range.settings]\nwall_loops = 8\n').replace(
    "filament = 1\n", "filament = 1\n[object.part.settings]\nwall_loops = 5\n") )
check("fea: part settings and height range job builds", r["ok"], r["text"])
if r["ok"]:
    md = summary.format_summary_md(r["job"], r["s"])
    check("fea: a normal part's own setting is the object's value; a height range is named in a comment", blocks(md).get("two", {}).get("wall_loops") == 5
          and "# not in these values: height range 5 to 10 mm" in md, md[-1500:])
# a layer height on a part is not what the object prints with; names and texts that TOML must escape
r = run(fil(PLA) + "[filament.settings]\nfilament_type = 'PLA \"X\"'\n"
        + obj(CUBE, None, name="arm\\nleft", extra="").replace("filament = 1\n", "filament = 1\n[object.part.settings]\nlayer_height = 0.1\n")
        + part(os.path.join(EX, "slab1.stl")) + 'name = "low\\npart"\n[object.part.settings]\nwall_loops = 7\n'
        + part(os.path.join(EX, "slab2.stl"), typ="modifier_part") + 'name = "rib \U0001F600"\n[object.part.settings]\nwall_loops = 9\n')
check("fea: odd names job builds", r["ok"], r["text"])
if r["ok"]:
    md = summary.format_summary_md(r["job"], r["s"])
    try:
        b = blocks(md).get("arm\nleft", {})
    except ValueError as e:
        b = {"error": str(e)}
    check("fea: a part's own layer height is not the object's", b.get("layer_height") == 0.2, b)
    check("fea: line breaks, quotes and an emoji in names read back as TOML", b.get("filament", {}).get("type") == 'PLA "X"'
          and [m["name"] for m in b.get("modifier", [])] == ["rib \U0001F600"] and '# not in these values: part "low\\npart"' in md, b)
done()
