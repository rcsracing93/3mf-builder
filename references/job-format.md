# Job file format

TOML (JSON with the same keys also works). Paths are relative to the job file. Write a Windows path with `/` or in single quotes (`'C:\parts\cube.stl'`): in double quotes a backslash starts a code. The builder reads the whole file, collects every
problem in it with its key name, and builds nothing until the file is clean. Problems with the meshes, their places and the supports can come in a second round.

## Top level

| Key | Required | Meaning |
|---|---|---|
| `studio` | no | `"auto"` (default) or `"2.9.2"` (the full tags `"2.9.2.62"` and `"2.9.2.65"` also work: the two builds have the same settings and Bambu presets). The builder has the tables of one Studio version, 2.9.2, and always builds for it. With `"auto"` it looks at the Studio installed on this computer: a newer or an older one gives a warning in the console and the summary file, not a stop. Studio opens an older 2.x project with all its settings; an older Studio ignores settings it does not know, and the warning names those the job sets that are new in 2.9.2 (`"2.9.2"` gives no warning). A newer MAJOR version (3.x) gets a stronger warning, and `--slice-check` runs by itself when the Studio program is found. A pin to another version (`"2.9.1"`, `"2.8.2"`) builds for 2.9.2 with a warning. `strict_version = true` turns each of these warnings into an error. The system presets come from the installed Studio when there is one (see [studio-format.md](studio-format.md)); `--profiles DIR` names another folder. |
| `strict_version` | no | `true` keeps the old hard stop: with `"auto"`, any installed Studio that is not a supported version exactly is an error, and so is a pin to another version. The `--strict-version` flag does the same. Default `false`. |
| `output` | no | Output file name. `--out` on the command line wins. |
| `title` | no | Project title shown by Studio. |
| `printer` | yes | Printer preset, e.g. `"Bambu Lab P1S 0.4 nozzle"`. |
| `process` | yes | Process preset made for that printer, e.g. `"0.20mm Standard @BBL X1C"`. |
| `plate_type` | no | Bed type, e.g. `"Textured PEI Plate"`. The builder refuses a type the filaments do not support (bed temperature 0 in the preset). Without this key the file is for the `"Textured PEI Plate"` (from 2.2.0; before, the `"Cool Plate"`), and the summary says `Plate: Textured PEI (default)`. When a used filament has bed temperature 0 there, or the printer does not have that plate, the builder takes the first plate that they all accept and warns. If you print on a Cool Plate, set `plate_type = "Cool Plate"`: the bed is cooler there (PLA: 35 to 45 °C, on Textured PEI 55 to 65 °C). `"3D Effect Plate"` needs Studio 2.9.2; its bed temperature keys are `effect_plate_temp` and `effect_plate_temp_initial_layer`. In 2.9.2 the Bambu PLA Basic, Matte and Silk+ presets also support the Engineering Plate (55 °C). |
| `allow_large` | no | `true` lets a build go on above 10 million triangles in total (default `false`). Use it only after the user agreed. |
| `purge` | no | `"auto"` (default: Studio's color-based purge volumes) or `"default"` (140 + 140 mm3 for every pair), or a table of hand-set volumes, e.g. `{ "1>2" = 450, "2>1" = 300 }` (see "Manual purge matrix" below). |
| `settings` | no | Table of Studio process settings, applied to the whole project. |
| `recipe` | no | A recipe name (or a list of names) that sets a group of process settings. Keys in `[settings]` win. See "Recipes" below. |
| `nozzle_material` | no | `"hardened_steel"` or `"stainless_steel"` (Studio's names): the nozzle on your printer. No Studio preset holds it, so the job states it. Only lint rule 8 reads it (an abrasive filament without `"hardened_steel"` gets a warning, see "Lint"). It is not written to the 3MF; the summary file shows it. Another value is refused (E11). |
| `ledger` | no | Path of a calibration ledger, used by `[[filament]]` tables that have `spool` (see "Calibration ledger"). |

List real preset names with `python3 scripts/build_bambu_3mf.py --list printer|process|filament [--printer NAME] [--match text]`.
Base templates (names starting with `fdm_`) are not selectable presets and are refused.

### Your own Studio presets (user presets)

`process` and a filament `preset` may name one of your own saved Studio presets in place of a system preset. The builder reads that one preset file from your Bambu Studio data folder when it runs (macOS `~/Library/Application Support/BambuStudio`, Windows `%APPDATA%\BambuStudio`, Linux `~/.config/BambuStudio`; the file is `user/<id>/filament/<name>.json` or `user/<id>/process/<name>.json`). None of your other presets is read, and a job that names only system presets reads none of your presets.

- Where to look: `--user-presets DIR`, else the `BAMBU_STUDIO_USER_DIR` variable, else the data folder above. DIR may be the data folder, its `user` folder or one id folder. A missing folder or file is an error that says where it looked.
- A preset saved from a Bambu system preset is used with its parent. Where its file says `"nil"` in a list (Studio 2.9 writes that for an entry you left alone: "my parent's value here"), the parent's value is written; `nil` stays only in the filament override keys (`filament_retraction_length` and the like), where it means "the printer's value".
- A FILAMENT preset made from scratch (Studio: Create Filament; empty `inherits`, its own `filament_id`, file `user/<id>/filament/base/<name>.json`) can be named too. Its slot has no parent in `inherits_group`, and the 3MF holds all of its values. A process preset made from scratch is refused: save it from a Bambu system preset. A printer (machine) user preset is not supported; name the system printer.
- The 3MF holds the preset's name in `filament_settings_id` / `print_settings_id`, the parent system preset in `inherits_group`, and every key that differs from the parent (your preset's values plus any job override) in `different_settings_to_system`. This is the form Studio writes.
- Warning in the console and the summary file: the 3MF holds the preset's name and changed values, not the preset. On a computer without a user preset of that name, Studio opens the slot as the parent system preset with those values applied as edits (a project preset). The file also carries the name of your preset, so check it before you share the file.
- Presets and values from your data folder are never copied into the repo, a fixture or an example. The tests use a generated fake folder.

## `[[filament]]` (one per slot, up to 16)

| Key | Required | Meaning |
|---|---|---|
| `preset` | yes (no, with `spool`) | Filament preset made for the printer. With `spool`, it may be left out: the spool's preset is used. |
| `color` | yes | `"#RRGGBB"`. |
| `settings` | no | Table of Studio filament settings for this slot, e.g. `nozzle_temperature = "225"`. |
| `spool` | no | Name of a spool in the calibration ledger. Its measured values become settings of this slot (see "Calibration ledger"). |
| `same_tray_as` | no | The number of an earlier slot whose AMS tray this slot uses after a pause (see "Two colors in one AMS tray"). |

Slots are numbered 1, 2, 3 in file order. A slot no part uses stays in the project (warning); nothing is printed or purged with it.

### Two colors in one AMS tray (`same_tray_as`)

For a print with more colors than the AMS has trays, where one color ends before another starts in height: the printer pauses, you swap the spool, you resume.

```toml
[[filament]]                 # slot 3
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#FF6A13"

[[filament]]                 # slot 4
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#000000"
same_tray_as = 3             # after the pause, black goes into the tray of the orange

[[layer_gcode]]
z = 38.6                     # the pause runs before the layer whose top is z
pause = true
```

- Each color keeps its own slot, so Studio uses the right purge volumes, temperature and flow for it. The 3MF does not say which tray a slot uses: in Studio's send window you pick the same tray for both slots. The builder writes the steps in the console and in the summary file ("Swap plan").
- The old color may print only in layers below the pause, the new color only in layers at the pause or above. The builder stops when there is no such pause, when the colors overlap in height, or when the plate prints by object with more than one object. A third color in the same tray names the second (`same_tray_as = 4`), with a second pause.
- Name a lower slot number: the color that prints first comes first in the job.
- A slot that prints support or a support interface has no height before the slice: the builder warns. A color that is a band of one part is a `[[object.height_range]]` with `filament`, not a modifier part. With a raft the pause height is not checked. `--slice-check` reads the sliced G-code and warns when the two colors follow each other directly (the printer may see no change of tray), when the old color is loaded at the pause (unload it first), or when a color prints on the wrong side of the pause.
- Filaments of different types (PLA and PETG) in one tray give a warning.
- Patch mode does not take `same_tray_as`: build the project new.

### Calibration ledger

**Deprecated.** The ledger still works in this release and every use prints a warning. Save the values in a user filament preset in Studio instead, name that preset in the job, and check it with `python3 scripts/build_bambu_3mf.py --calib-status "My PLA"`.

A ledger is a TOML file that holds the values you measured for each spool. A job names a spool, and the builder applies those values.
Ledger values are filament settings. The builder writes them and lists them in `different_settings_to_system`, the same as `[filament.settings]`.

```toml
[[spool]]
name = "PLA Basic red, spool 1"          # required, unique in the file
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"   # required: the preset the values were measured with
flow = 0.97                              # filament_flow_ratio
pa = 0.032                               # pressure_advance (K)
max_volumetric_speed = 18.5              # filament_max_volumetric_speed, mm3/s
nozzle_temp = 215                        # nozzle_temperature, C
nozzle_temp_first_layer = 220            # nozzle_temperature_initial_layer, C
bed_temp = 58                            # bed temperature of the job's plate_type, C
bed_temp_first_layer = 60                # the first-layer form
date = "2026-01-15"                      # YYYY-MM-DD
source = "flow calibration print, 2026-01-15"   # free text: the print that proved it
```

Every key except `name` and `preset` is optional. The builder applies only the keys you give. Example: `examples/ledger/calibration.toml`.

Where the builder looks for the ledger, in this order. It reads the ledger only when a `[[filament]]` has `spool`.

1. The top-level job key `ledger = "path"`. A relative path starts at the job file's folder. If the file is missing, that is an error (the builder does not go on to the next rule).
2. A file named `calibration.toml` in the same folder as the job file.
3. The environment variable `BAMBU_CALIBRATION_LEDGER` (a file path).

There is no default path in your home folder. If none of the three finds a file, the builder names all three and stops.

Rules for `spool = "name"`:

- The spool's `preset` must equal the slot's `preset`. If the slot has no `preset`, the builder uses the spool's.
- A value in `[filament.settings]` wins over the ledger value for the same Studio key. The builder prints a warning when both are set.
- `pa` sets `pressure_advance` and also sets `enable_pressure_advance` to true (it is a true/false setting). If the job sets `enable_pressure_advance` itself, the job value wins. `pa` has no effect on Bambu printers (Studio ignores the key there; the Flow Dynamics K is stored on the printer), so the builder prints a warning.
- `bed_temp` and `bed_temp_first_layer` set the bed temperature key of the job's `plate_type` (for example `textured_plate_temp`). If the job has no `plate_type` and the spool has a bed temperature, the builder refuses and says so. It does not guess a plate.
- Each value must be in the range Studio allows for that setting in the job's Studio version. Otherwise the builder names the spool and the key.
- Errors: an unknown spool (the message names the ledger file and the closest spool names), a missing ledger file, a duplicate spool name, a wrong key, a value that is not a number, a bad date.
- The summary file names the spool, the ledger file name (no folder), the date, the source and each value applied.

Example job: `examples/ledger_spool.toml`.

### Manual purge matrix

`purge` can be a table. Each key is `"N>M"`: the purge volume in mm3 when the print changes from slot N to slot M. Each value is a number.

```toml
purge = { "1>2" = 450, "2>1" = 300 }
```

- Pairs you do not list keep the same values as `purge = "auto"`.
- Both slots must exist, and N must differ from M.
- The value must be 0 or more, and at most 2000 mm3 (Studio's own limit for a manual value).
  Studio 2.9.2 raised the limit for hand-typed values. Its own auto calculation still stops at 900 mm3.
- The builder refuses a bad entry and names the pair, the value and the limit.
- The builder writes the values in `flush_volumes_matrix`: row = from slot, column = to slot. Studio needs no extra flag. It keeps the
  matrix when it opens the file, and it recalculates a matrix only when the user changes a filament color in the GUI.
- Patch mode does not take this table. It keeps the existing matrix and calculates the new slot's row and column itself.
- The result is validated, not print-tested.

## `[[object]]`

| Key | Meaning |
|---|---|
| `name` | Object name. Must not contain `< > : / \ ? * "` or a pipe character; the builder refuses it (R31). |
| `plate` | Plate number, from 1. Default 1. |
| `position` | `[x, y]` in mm: the center of the object's box on the plate. Default: the builder places objects in a grid. R37 checks the result. No part may reach into a line the printer's start G-code draws on the plate (R41; the boxes per printer and nozzle are in [rules.md](rules.md)): on the P1S and P1P the nozzle load line at the front of the bed, X 18 to 240, Y 3 to 13 (Y 3 to 17 with the 0.6 mm nozzle, Y 2.5 to 17 with the 0.8); on the X1, X1 Carbon and X1E Y 3 to 14 (Y 3 to 17 with the 0.6, Y 2.5 to 14 with the 0.8), and on the X1E 0.2, 0.6 and 0.8 also the back-right line (X 128 to 253 at Y 254.5 to 255, and X 252.5 to 253 at Y 130 to 255); on the A1 X 108 to 158, Y 0 to 3. A `position` there is an error. When the automatic grid reaches into the front line, it moves back behind it if it still fits on the bed; if it does not fit, the build stops with R41. A part on the X1E back-right line is never moved: R41 says how far to move it. From 1.5.1 R41 counts the brim and skirt: the front edge of the part must be at the back edge of the front line (y 13 on the P1S 0.4) plus the brim/skirt margin, for example y 18.1 on the P1S 0.4 with a 5 mm brim and the 0.1 mm gap. With `auto_brim` the builder gives a warning only. |
| `copies` | Number of identical instances. Default 1. |
| `rotate` | `[x, y, z]` in degrees: the builder turns the object's mesh before it places it. See "Orientation (`rotate`)" below. Default: as drawn. |
| `settings` | Per-object process settings (same names and checks as top-level `settings`). |
| `height_range` | Height ranges, see `[[object.height_range]]` below. |

Each object needs at least one `[[object.part]]`.

## `[[object.part]]`

| Key | Meaning |
|---|---|
| `mesh` | Path to `.stl`, `.obj` or `.3mf`. STEP is not supported. A `.3mf` gives its printable bodies as one part; one that holds a hole, modifier or support body is refused: export each body separately and set its `type`. |
| `name` | Part name. Same character rule as the object name. |
| `filament` | Filament slot number for this part (default 1). A modifier without this key keeps the object's filament. |
| `type` | `normal_part` (default), `modifier_part`, `negative_part`, `support_blocker`, `support_enforcer`. Needs a normal part in the same object (R29). |
| `units` | `"mm"` (default) or `"inch"`. A `.3mf` that names a unit other than mm is converted without this key; `"inch"` is then ignored with a warning. |
| `settings` | Per-part process settings. |

Mesh limits, counted over all parts together and per part: warning above 2 million triangles, strong warning above 5 million, refused
above 10 million unless the job sets `allow_large = true` (decimate in the CAD tool first). Parts must be closed surfaces (R24). A mesh that is inside
out is turned outward, with a warning; so is a separate body in it (in a mesh of up to 2 million triangles), except inside the box round another body, where it counts as a cavity. When other bodies lie inside its own box the builder leaves it and warns.
Measured on a Mac (Apple silicon, 32 GB, `tests/machine_check.py`): 10 million triangles build in 26 s and validate in 54 s with 4 GB peak memory; 2 million take 5 s and 10 s.

## Orientation (`rotate`)

From 2.0.0-alpha.3. The builder turns the mesh; the file holds the turned mesh and Studio shows rotation 0.

```toml
[[object]]
name   = "holder"
rotate = [45, 0, 0]        # degrees about the plate X, Y and Z axes; X first, then Y, then Z
[[object.part]]
mesh = "holder.stl"
```

- Three numbers, whole or decimal, each from -360 to 360. X first, then Y, then Z, each about the fixed plate axis (the order Studio
  uses, R = Rz Ry Rx). Positive is counter-clockwise seen from the positive end of the axis.
- All parts of the object turn together, about the one source origin: normal parts, modifiers, negative parts, blockers and enforcers.
  To turn one part of an assembly, turn it in your CAD tool.
- After the turn the lowest point of the object sits on the plate. `position` is the center of the turned box. `copies` all get the
  same turn. The size check, the layout, R37 and R41 use the turned box.
- Height ranges (`min_z`, `max_z`) and `[[layer_gcode]]` z values count from the plate after the turn.
- `rotate = [0, 0, 0]` (or any angle that is a whole turn) leaves the mesh as drawn: the file is the same as without the key. It also
  silences the orientation hint below.
- Studio's "Reload from disk" brings back the mesh as drawn. The angle is only in the summary.

Refusals (errors) and warnings:

| # | Case | What the builder prints |
|---|---|---|
| O1 | `rotate` is not 3 numbers from -360 to 360 | error: `[[object]] #1.rotate: must be [x, y, z] in degrees, each from -360 to 360 (X first, then Y, then Z, about the plate axes)` |
| O2 | `rotate` on an `[[object.part]]` | error: `rotate is an object key: put it on the [[object]] (all parts of an object turn together)` |
| O3 | `rotate` with `[temperature_tower]` | error: `rotate cannot be used with [temperature_tower]: the tower steps are z values of the upright model. Remove rotate, or turn the model in your CAD tool` (the calibration tower takes no `[[object]]` at all) |
| O4 | The turned object does not fit the printer | error: the size text, then `after rotate = [x, y, z]` |
| O5 | `rotate` in a patch job | error: `patch mode never changes geometry. Remove it (mesh, position, rotate, copies and part type are fixed by the file).` |
| O6 | A height range or a layer G-code z above the turned height | the existing errors (R40 and the layer G-code check): heights count from the plate after the turn |
| O7 | A turned object touches the plate with under 20 mm2 | warning: `object "cube": after the turn it stands on an edge or a point: about 0 mm2 lies on the plate (under 20 mm2). Almost no bed contact: the print will likely fail. Use support, a brim, or a flat face (a bevel) in the model.` |
| O8 | A turned object has 25 mm2 or more of faces that point down at less than the support threshold angle, and support is off | warning: `object "ell": after the turn about 400 mm2 of faces point down at less than 30 deg, and support is off. Add recipe = "support-tree" or turn on support. Not applied.` |

O7 and O8 never stop the build and check turned objects only. O8 is quiet when support is on (`enable_support`, `raft_layers` or
`enforce_support_layers`), with a support recipe, or when the object has a `support_enforcer` part. The angle is the object's
`support_threshold_angle`, else the process value; 0 ("auto" in Studio) is read as 30. The 20 mm2 and 25 mm2 limits are the builder's
choice, checked on a few shapes in real Studio, not taken from Studio's code.

Known limits of these checks:
- The plate is set by the normal parts only. A modifier (or other non-normal part) that reaches below the body after the turn is not on
  the plate.
- O7 measures the faces in the first layer. A curved bottom drawn with few, coarse facets can get an O7 warning that Studio would not
  agree with.
- O8 counts every face that points down, also the top of a hole that Studio bridges without support, so a bridged hole can give an
  O8 warning.
- Angles are written as 0 to 360: `rotate = [-90, 0, 0]` shows as `270` in the O4 text and the summary.

Summary: the console and `summary.md` show, under a turned object,
`turned X 45, Y 0, Z 0 deg (X, then Y, then Z); was 20 x 20 x 20 mm`, and once per job:
"Height ranges and layer G-code z values count from the plate after the turn."

Orientation hint: in a job with no `rotate` key and no `[temperature_tower]`, a part that stands 20 mm or taller and 4
or more times its smaller base side gets one line (one per job, the slimmest part), for example:

`hint: object "arm" stands 80 mm tall on a 10 x 12 mm base. A pull or bend along its length loads the layer bonds: across layers PLA keeps about 55 to 67 % of its in-plane strength in maker tests [C1, C2]. If it carries load, lay it down with rotate = [0, 90, 0]. Not applied.`

The hint changes nothing; it never suggests 45 deg (that needs the load case). The numbers come from
`scripts/bambu3mf/data/strength.json` (source tags and links there). A filament with no maker data uses the range of all maker tests
and says so; carbon and glass fibre filaments add "Fibres do not help across layers." Add `rotate = [0, 0, 0]` to silence it. It reads
the box, not the load, and speaks of pull strength only (impact across layers is worse).

FEA handoff: `summary.md` has a section "## Orientation" with, per object, a block for an FEA tool (not for the calibration tower). The
builder never runs FEA. `build_dir_in_mesh` is the print Z axis in the frame of the source mesh (the third row of `matrix`); an object
with no turn has `[0, 0, 1]`. The print settings are the final ones of the object: its own settings, and those of its tallest normal part,
win over the job's. A normal part with other settings and each height range is named in a comment line. Each modifier part has its box in
mm, in the frame of the source mesh, and only the settings it sets. Each negative part has its box too: it cuts material away, so there is
a hole (in the shape of that part) where the body mesh is solid. `units` is the unit of the mesh file; all lengths here are mm:

```toml
[orientation."holder"]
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
sparse_infill_density = "15%"
sparse_infill_pattern = "zig-zag"
builder = "2.2.0"
[[orientation."holder".modifier]]
name = "Boss"
box_min_mm = [0, 0, 0]
box_max_mm = [10, 10, 5]
settings = {sparse_infill_density = "100%"}
[[orientation."holder".negative_part]]
name = "Screw hole"
box_min_mm = [8, 8, 0]
box_max_mm = [12, 12, 20]
removes_material = true
```

## `[[object.height_range]]` (height ranges: a layer height, and other settings, for a band of one object)

Studio's "height range modifier" (Objects list > right click > Height range Modifier). Stored in `Metadata/layer_config_ranges.xml`.

| Key | Meaning |
|---|---|
| `min_z`, `max_z` | The band, in mm from the bottom of the object. `0 <= min_z < max_z`. |
| `layer_height` | Layer height in the band, in mm. Required. Must be inside the nozzle's limits (`min_layer_height` / `max_layer_height` of the printer; 0.08-0.28 mm for a P1S 0.4 nozzle), or Studio drops every range of the object. |
| `filament` | Optional filament slot for the band (a color band). Default: the object's own filament. |
| `settings` | Optional `[object.height_range.settings]`: the settings a part can have (walls, infill density and pattern, ironing, fuzzy skin, speeds, ...). Settings that only an object can have (supports, seam, brim, ...) are refused. |

```toml
[[object.height_range]]          # fine layers for a chamfer at the bottom
min_z = 0
max_z = 1.5
layer_height = 0.12

[[object.height_range]]          # fine layers and 4 walls for a logo at the top
min_z = 22
max_z = 25.4
layer_height = 0.08
[object.height_range.settings]
walls = 4
```

Outside the ranges the object uses the process layer height. The first layer keeps `initial_layer_print_height`.

The builder refuses:
- ranges that overlap (Studio would trim them), or a range that starts above the object;
- a layer height outside the nozzle's limits;
- height ranges together with organic tree supports (`support_style = "tree_organic"`; Studio does not slice that);
- on a plate with a prime tower (more than one filament, including a range `filament`): objects with different ranges or different layer heights. Studio needs one
  layer height series for every object on such a plate. Give them the same ranges, or put them on separate plates.

A range that ends above the top of the object is a warning (Studio stops it at the top). Rule R40 checks all of this in any 3MF.

## `[[layer_gcode]]` (pause, temperature change, custom G-code at a height)

| Key | Meaning |
|---|---|
| `z` | Top of the layer where it applies, in mm. Must be a real layer top (first layer, then each layer height). R32 checks it. |
| `plate` | Plate number. Default 1. |
| exactly one of | `temperature = 215` (nozzle, a whole number, checked against the option range), `pause = true` or a text to show, or `gcode = "M117 hello"`. |

- One change per layer: of two changes at the same height Studio runs only the first in the job (the builder warns). Put both in one `gcode` text.
- On a plate that prints by object (`print_sequence = "by object"`) with more than one object, Studio runs no change at all (a warning).
- On an object with a raft the height counts from the plate, raft included. Studio runs the change at the nearest layer, and none above the top layer (a warning).

## `[top_surface_test]` (a plate of numbered tiles for top surfaces)

```toml
[top_surface_test]
# default: 16 tiles, 4 without ironing and 12 with. Or your own ironing tiles, each flow with each speed:
# ironing_flow = [10, 15, 20]     # percent
# ironing_speed = [30, 60]        # mm/s
```

The builder makes the tiles itself: each has a hole, a slot and a lower lip with its number. It takes the job's printer, filament (one) and process (its layer
height), and no `[[object]]`. With your own lists you give both; the most is 16 tiles. The 4 plain tiles are added when they still fit in 16. A small bed gets
more plates. The summary lists each tile's settings. See [top-surfaces.md](top-surfaces.md).

## `[temperature_tower]` (shortcut that writes one temperature change per step)

| Key | Meaning |
|---|---|
| `shape` | `"custom"` (default, your mesh) or `"calibration"` (see below). |
| `start` | Temperature of the first change (the second block of a tower that stands on the plate). |
| `step` | Change per block (negative to go down). |
| `step_height` | Height of one block in mm. |
| `first_z` | Where the first change comes: the top of the first layer printed at `start`, in mm. |
| `steps` | Number of changes. |
| `plate` | Plate number. Default 1. |

With the default shape the tower geometry is your mesh. The builder only writes the temperature changes at the heights you give.
A temperature change at layer top `z` is printed from that layer on, so `first_z` is the top of the first layer printed at `start`.
Everything below it prints at the filament's own temperature. So for blocks of 4 mm with 0.2 mm layers: set `nozzle_temperature` and
`nozzle_temperature_initial_layer` of the filament to the temperature of the block on the plate, `start` to that of the second block, and
`first_z = 4.2`.

### `shape = "calibration"` (the builder makes the tower)

No `[[object]]` is needed (giving one is an error). One `[[filament]]` only.

```toml
[temperature_tower]
shape = "calibration"
# range 1: center +- plus_minus (defaults: the filament's nozzle_temperature, 10)
# center = 220
# plus_minus = 10
# range 2: start and end (either order; the hotter one is the bottom band)
# start = 240
# end = 220
step = 5          # default 5; the range must be a whole number of steps; 1 to 15 bands
# rotate = 90     # default 0; 0, 90, 180 or 270 degrees, counter-clockwise seen from above
```

| Key | Meaning |
|---|---|
| `shape` | `"calibration"`. Any other value than `"custom"` (the default) is an error. |
| `center`, `plus_minus` | Range `center - plus_minus` to `center + plus_minus`. `center` defaults to the filament's `nozzle_temperature` (a `[filament.settings]` value wins over the preset), `plus_minus` to 10. |
| `start`, `end` | The other way to give the range. Not together with `center` / `plus_minus`. |
| `step` | Degrees between bands, default 5. |
| `rotate` | Turns the tower about the vertical axis: `0` (default), `90`, `180` or `270` degrees, counter-clockwise seen from above. The numbers then face the front, the right, the back or the left of the plate. A whole number; other values are an error. Only for `shape = "calibration"`. |
| `plate` | Must be 1. |

The default range is five bands (preset temperature +10, +5, 0, -5, -10), highest at the bottom. The first band's temperature is also the
first-layer temperature: the builder sets `nozzle_temperature` and `nozzle_temperature_initial_layer` to it (a warning says so if your job set
other values). Each later band starts with a temperature change on its first layer.

The tower has the shape of Bambu Studio's own temperature tower, redrawn by the builder (no mesh is copied). Each band is 10 mm
high, 44.5 mm wide and 10 mm deep; band 1 stands on the bed (no base plate). At most 15 bands (150 mm). A band has:

- the temperature number, 3.6 mm high, 0.6 mm deep in the front face (7-segment digits, negative parts), in the lower middle;
- an overhang on the left: the underside rises at 30 degrees for 0.6 mm, then at 60, 45, 30 and 25 degrees from the horizontal
  (angles from the horizontal plane), out to the band's full width; the band top is a flat ledge over it;
- a slot, open front and back, with a 0.8 mm roof: the bridge is 30 mm long at the front, 22.5 mm in the middle and 15 mm at the back;
- a 7 mm round hole through the band on the right, over a narrow neck, with a stringing cone (2.4 mm wide at the base, 7.7 mm tall)
  standing in the neck. Strings show between the cone and the walls of the neck;
- a rounded right end, and 0.4 mm V-grooves on the front and back at every band joint. Nothing needs support.

The builder also writes these object settings on the tower:

| Setting | Value | When |
| :-- | :-- | :-- |
| `override_filament_scarf_seam_setting`, `seam_slope_type` | `true`, `"none"` | Always. No scarf seam. Studio reads `seam_slope_type` only when the override is on. |
| `alternate_extra_wall` | `false` | Always. |
| `brim_type`, `brim_width`, `brim_object_gap` | `"outer_only"`, 5 mm, 0.1 mm (`PETG-CF`: 0.25 mm) | Only for a warping filament type: `ABS`, `ABS-GF`, `ASA`, `ASA-AERO`, `ASA-CF`, `PC`, `PA`, `PA-CF`, `PA-GF`, `PA6-CF`, `PPA-CF`, `PPA-GF`, `PPS`, `PPS-CF`, `PET-CF`, `PETG-CF`. |

A key that your job sets in `[settings]` (or through a recipe) wins: the builder does not write that key on the object.
`brim_type = "no_brim"` removes the whole brim. A scarf key in the job (or `filament_scarf_seam_type` in `[filament.settings]`) turns off
both scarf keys of the builder. Bambu Studio has no "reverse on overhang" setting, so there is none to turn off.

For a tower that survives removal from the plate, use at least 3 walls and 15% infill; silk filaments in particular have weak layer bonds.

The body is one normal part; every number is a negative part. All parts are closed manifold meshes. The tower prints in about 25 minutes at 0.2 mm
(layer-cooling slowdown is part of that; a temperature test needs it).

## Settings

Use Studio's own setting names (`wall_loops`, `sparse_infill_density`, `outer_wall_speed`, `nozzle_temperature`). The builder:

- refuses a name Studio does not have in that version and suggests the closest ones,
- refuses a value of the wrong type, outside the range, or not in the enum list,
- refuses a filament key in a process table and the reverse,
- takes one value for per-extruder keys and writes every extruder variant itself,
- refuses keys it writes itself: `filament_colour`, `filament_ids`, `filament_settings_id`, `print_settings_id`,
  `printer_settings_id`, `inherits`, `inherits_group`, `different_settings_to_system`, `filament_self_index`, `flush_volumes_*`,
  `flush_multiplier*`, `filament_map*`, `filament_volume_map`, `filament_nozzle_map`, `compatible_printers*`,
  `print_compatible_printers`, `extruder`.

On a printer with two nozzles a setting such as `outer_wall_speed` has one value for both nozzles, in the project and on an object or part.

`seam_headroom` (Studio's `seam_embedded_headroom`, mm, 0 to 100) needs Studio 2.9.2 or newer. It is an object setting: use it in `[settings]`
or `[object.settings]`. The builder refuses it on a part and in a height range. Without it, the preset value applies (10 for the P1S
presets). See [multicolor.md](multicolor.md).

## Recipes

`recipe = "name"` sets a named group of process settings in one line. A list works too: `recipe = ["visible-face", "strong"]`.

- A key in your `[settings]` always wins over the recipe. Per-object and per-part settings are not touched.
- The recipe values go through the same checks as your own settings.
- A recipe is refused when Studio (the version of the job) lacks one of its keys, or does not accept one of its values. The message names the key.
- An unknown name is refused, and the message lists the recipes.
- Two recipes in a list that set one key to two values are refused. Set that key in `[settings]` to choose.
- A value that equals the preset's value is not a change, so it is not in `different_settings_to_system`. It is still in the project settings.
- Nothing here is print-tested. The values are choices, not measurements.

### `visible-face`

Best look on faces people see.

| Key | Value | Why |
|---|---|---|
| `wall_generator` | `"arachne"` | Variable-width walls fill thin features without gaps. The Bambu presets use `classic`. |
| `wall_loops` | `3` | The wall order below needs at least 3 walls (PerimeterGenerator.cpp). |
| `wall_sequence` | `"inner-outer-inner wall"` | The outer wall is printed between two inner walls, so it has a printed wall on both sides. This is a common choice for a clean outer face. Studio (PerimeterGenerator.cpp) needs at least 3 walls for this order, so the recipe also sets `wall_loops = 3`. |
| `override_filament_scarf_seam_setting` | `true` | Studio reads the process scarf seam keys only when this is on (GCode.cpp). Otherwise it uses the filament preset. |
| `seam_slope_type` | `"external"` | A scarf seam on the outer contour (Studio calls it "Contour"). It hides the seam. |
| `top_surface_pattern` | `"globalmonotonicline"` | One sweep over the whole top, around holes and slots, instead of one region after another. The presets use `monotonicline`. |
| `sub_top_surface_pattern` | `"monotonic"` | The solid layer under a top surface can print through. Studio's tooltip says a monotonic pattern gives the smoothest result. This equals Studio's default, so it is not listed as a change. |

This recipe does not iron (2.2.x ironed with a spiral). To iron, write `recipe = ["visible-face", "ironed-top"]`.

Left out on purpose:

- `periodic_modifier` (and its `apply` and `skip` layer counts). It belongs to a modifier part, not to a process, so a job cannot set it as a process setting.
- `spiral_mode` (spiral vase). It prints one wall and no infill, so it is a different kind of print and not a surface setting.

### `smooth-top`

A smooth top without ironing. For every printer and filament.

| Key | Value | Why |
|---|---|---|
| `top_surface_pattern` | `"globalmonotonicline"` | One sweep over the whole top. |
| `sub_top_surface_pattern` | `"monotonic"` | The layer under the top does not print through. |
| `ironing_type` | `"no ironing"` | No ironing. |

### `ironed-top`

`smooth-top` with ironing of the last layer of each object. It sets no flow, speed or spacing: those stay the preset's, or yours under `[settings]`
(`ironing_flow`, `ironing_speed`, `ironing_spacing`). Without them the build warns that they are not tuned: print the test plate first (see
[top-surfaces.md](top-surfaces.md)).

| Key | Value | Why |
|---|---|---|
| `top_surface_pattern` | `"globalmonotonicline"` | One sweep over the whole top. |
| `sub_top_surface_pattern` | `"monotonic"` | The layer under the top does not print through. |
| `ironing_type` | `"topmost"` | Irons the last layer of the object only, not each step of a slope. |

### `strong`

A stronger part, with more material in the walls and infill.

| Key | Value | Why |
|---|---|---|
| `wall_loops` | `4` | Walls carry most of the load. The presets use 2. |
| `sparse_infill_pattern` | `"gyroid"` | Strong in every direction, and no infill line crosses itself. |
| `sparse_infill_density` | `"30%"` | The presets use 15%. |
| `bottom_shell_layers` | `5` | A thicker floor. The presets use 3. |

### `fast-draft`

A quick look at fit or shape. Not for a final part.

| Key | Value | Why |
|---|---|---|
| `layer_height` | `0.28` | Thick layers. The 0.4 mm nozzle of the P1S allows up to 0.28 mm. |
| `sparse_infill_density` | `"8%"` | Little infill. |
| `top_shell_layers` | `4` | One layer fewer than the 0.20 mm Standard preset. |
| `bottom_shell_layers` | `2` | One layer fewer than the preset. |

The example `examples/recipe_visible_face.toml` uses `visible-face` and changes one key.

### Support recipes

Four recipes turn support on. Their data is in `scripts/bambu3mf/data/support_recipes.json`, with the sources of each value. One support
recipe per job; a support recipe and a setting recipe go together, for example `recipe = ["support-interface", "visible-face"]`.

- No support recipe is print-tested. The summary says so ("not print-tested. A small test print is offered, never required."); a test
  print is offered, never required.
- A support recipe applies to the whole job. Objects that need other support settings get them by hand in `[object.settings]`.
- A key in `[settings]` wins over the recipe, as for every recipe. The validator rules R42 and R43 read the final values in the built file
  and report what an override does (a gap that rounds, a top gap 0 that fuses).
- Sunlu TPU 95A: use the `Generic TPU` preset (Studio has no Sunlu TPU preset).
- Hint: with support on and no support recipe, when the interface slot (or a slot no part uses) and a part filament are a pair on the
  list below, the summary prints one line and changes nothing, for example:
  `hint: recipe "support-interface" fits PLA (slot 1) with PETG (slot 2): Bambu's zero-gap interface. To use it, add recipe = "support-interface" at the top of the job.`

Support pairs (body, support filament) on the builder's P1S list. It was made for the P1S, and the builder uses it for every printer. A pair with no recipe is allowed by hand (`[settings]`), with no finding.
The same material as body and support is always allowed; a `-CF` or `-GF` type counts as its base material (PLA-CF and PLA, PETG-CF
and PETG are the same material; PLA and PETG are a pair). Material names: the Bambu support filaments by `filament_id`
(Support for PLA, also the older Support W; Support for PLA/PETG; Support for ABS; Support for PA/PET, also the older Support G), then PVA, then any other support filament ("other support
filament", for example Generic HIPS), then the `filament_type`.

| Body | Support filament | As | Recipe |
|---|---|---|---|
| PLA, PLA-CF | Support for PLA | interface | `support-interface` |
| PLA, PLA-CF | Support for PLA/PETG | interface | `support-interface` |
| PLA | PETG | interface | `support-interface` (note: "If the printer has a door, open it while it prints [W6].") |
| PETG, PETG-CF | Support for PLA/PETG | interface | `support-interface` |
| PETG | PLA | interface | `support-interface` (note: "If the printer has a door, open it while it prints [W6]. Large flat interface areas can stick less [W6].") |
| PLA, PLA-CF | PVA | interface and base | by hand |
| ABS | Support for ABS | interface | by hand |
| PA-CF, PA-GF, PA6-CF | Support for PA/PET | interface | by hand |
| TPU-AMS | PLA | interface and base | by hand |

Refused pairs, with the reason the message gives:

| Body | Support filament | Why |
|---|---|---|
| ABS, ASA, PC, PA-CF | Support for PLA | A PLA-based support filament under this body can clog the extruder or nozzle. |
| ABS, ASA, PC, PA-CF | Support for PLA/PETG | A PLA-based support filament under this body can clog the extruder or nozzle. |
| PLA, PETG | Support for PA/PET | Support for PA/PET under PLA or PETG can clog the extruder or nozzle. |
| PETG, PETG-CF | Support for PLA | Support for PLA is for PLA only. |
| PETG | PVA | Sources disagree on PVA under PETG. |

"As interface" means the pair may print only the interface layers. With `support_interface_not_for_body = false` the interface filament
also prints the support body, so the pair must be allowed as the base too (PETG as the base under PLA is refused).

Refused jobs. "Build" means: R42 on the built file; the file is removed. E4, E5 and E10 stop only a job with a support recipe; without one
they are warnings in the summary and the file is kept. E6 stops every job.

| # | Case | When | Message text |
|---|---|---|---|
| E1 | An unknown recipe name (the list shows the support recipes too) | load | `unknown recipe 'name'. Recipes: ...` |
| E2 | Two support recipes in one job | load | `one support recipe per job; this job names support-tree and support-interface. Keep one.` |
| E3 | `support-interface` without `support_interface_filament`, or with 0 | load | `recipe support-interface needs the interface slot. Set support_interface_filament = <slot> in [settings]` |
| E4 | The interface slot also prints a part | build | `Obj1: the support interface filament 2 (PETG) also prints the part. Choose a support_interface_filament the part does not use.` |
| E5 | A (body, interface) or (body, base) pair that is not on the list above; the reason when the pair is refused | build | `Shelf: Support for PLA (filament 2) as the support interface under PETG (filament 1) is not on the builder's P1S list, which it uses for every printer. Support for PLA is for PLA only. For PETG the list has: PLA, Support for PLA/PETG.` |
| E6 | Every job: 2 or more used filaments on a plate of a one-nozzle printer that does not change tools (on the H3C and P3C it is a warning), and one is soft TPU (`filament_type` TPU: 95A, 90A, 85A, Generic TPU; TPU for AMS is `TPU-AMS`) | build | `filament 1 is soft TPU (filament_type TPU) and the plate prints with 2 filaments (1, 2): the AMS cannot feed it, so the job cannot print [W8, W9]. Print soft TPU alone, from the external spool.` |
| E9 | A recipe key the job's Studio does not have or accept | load | `recipe NAME sets KEY, which Studio 2.9.2.62 does not have. The recipe cannot be used.` |
| E10 | An other support filament (a support filament that is not a Bambu one, for example Generic HIPS) in a pair: not on the list (through E5) | build | `Obj1: other support filament (filament 2) as the support interface under PLA (filament 1) is not on the builder's P1S list, ...` |
| E11 | `nozzle_material` is not `"hardened_steel"` or `"stainless_steel"` | load | `'brass' is not a nozzle material. Use "hardened_steel" or "stainless_steel".` |
| E13 | `support-tpu` with a used filament that is not soft TPU | load | `support-tpu is for soft TPU (filament_type TPU) only, and slot 2 is PLA. Use support-tree for other materials.` |

Every one-nozzle Bambu printer counts as an AMS printer for E6: a one-nozzle job that you print by swapping spools by hand is refused too.

#### `support-tree`

Bambu's P1S tree support, one material. The interface and gap keys stay at the preset values.

| Key | Value | Why |
|---|---|---|
| `enable_support` | `true` | Support on. |
| `support_type` | `"tree(auto)"` | The P1S preset value. |
| `support_style` | `"default"` | Studio picks the tree style. An explicit organic style with height ranges is a slice error (Print.cpp). |
| `max_bridge_length` | `0` | The preset value: tree support under every bridge. |
| `independent_support_layer_height` | `true` | The preset value. Studio turns it off itself while the prime tower is on. |

#### `support-critical`

Tree support only under critical overhangs, one material. Studio allows this for tree(auto) only.

| Key | Value | Why |
|---|---|---|
| `enable_support` | `true` | Support on. |
| `support_type` | `"tree(auto)"` | `support_critical_regions_only` works with tree(auto) only (ConfigManipulation.cpp). |
| `support_critical_regions_only` | `true` | Support only where the part cannot print without it. |
| `max_bridge_length` | `0` | As `support-tree`. |
| `independent_support_layer_height` | `true` | As `support-tree`. |

#### `support-interface`

Bambu's zero-gap interface: a second filament prints only the interface layers. Set the interface slot in `[settings]`:
`support_interface_filament = 2`. The pair must be on the list above. Notes the summary prints: PLA body with PETG interface: "If the
printer has a door, open it while it prints [W6]."; PETG body with PLA interface: the same, and "Large flat interface areas can stick less [W6]." A code
such as [W6] is a page of the Bambu wiki; `support_recipes.json` has its address.

| Key | Value | Why |
|---|---|---|
| `enable_support` | `true` | Support on. |
| `support_type` | `"tree(auto)"` | As Studio's support table. |
| `support_style` | `"tree_hybrid"` | Studio prints hybrid anyway with top gap 0; written so it shows in the G-code. |
| `support_filament` | `0` | The base prints in the filament that is loaded at that moment: the part's, or another one of the plate. |
| `support_interface_not_for_body` | `true` | The interface filament prints only the interface. |
| `support_top_z_distance` | `0` | No gap: the two materials do not bond. |
| `support_interface_spacing` | `0` | A closed interface face. |
| `support_interface_pattern` | `"rectilinear_interlaced"` | As Studio's support table. |
| `thick_bridges` | `false` | Thin bridges over the interface. |
| `independent_support_layer_height` | `false` | As Studio's support table. |
| `max_bridge_length` | `0` | As `support-tree`. |

#### `support-tpu`

Soft TPU (95A and softer) as the one filament, on the external spool. The keys and values are those of `support-tree`: no source gives
other support values for TPU. The summary reads: "TPU on TPU welds: the support is hard to remove [V2, V3]." Sunlu TPU 95A: use the
`Generic TPU` preset. A second used filament with soft TPU is refused in every job (E6), and `support-tpu` with a filament that is not
soft TPU is refused when the job loads (E13).

| Key | Value | Why |
|---|---|---|
| `enable_support` | `true` | Support on. |
| `support_type` | `"tree(auto)"` | As `support-tree`. |
| `support_style` | `"default"` | As `support-tree`. |
| `max_bridge_length` | `0` | As `support-tree`. |
| `independent_support_layer_height` | `true` | As `support-tree`. |

## Defaults that differ from Bambu's presets

One: sparse infill is **Rectilinear** where the preset has Grid. Grid crosses itself on every layer, so the nozzle drags over infill it just printed.
Another pattern of the preset stays (the "High Quality" presets have gyroid).
Set `infill_pattern` (or `sparse_infill_pattern`) in `[settings]` or per object to use another pattern, for example `infill_pattern = "grid"`.
Patterns can be written by the name Studio shows: `rectilinear` and `aligned_rectilinear` are stored as Studio's `zig-zag` and `alignedrectilinear`.

## Friendly names

Settings can be written under a second spelling. It is only a name: the job is built with the real Studio key. Setting both an alias and its real key is an error.

<!-- aliases:begin (generated by tests/gen_aliases.py; do not edit) -->

| You write | Studio key | Where |
|---|---|---|
| `walls` | `wall_loops` | process |
| `infill` | `sparse_infill_density` | process |
| `infill_pattern` | `sparse_infill_pattern` | process |
| `top_layers` | `top_shell_layers` | process |
| `bottom_layers` | `bottom_shell_layers` | process |
| `supports` | `enable_support` | process |
| `brim_size` | `brim_width` | process |
| `color_penetration_cross_parts` | `cross_part_color_penetration` | process |
| `seam_headroom` | `seam_embedded_headroom` | process |
| `nozzle_temp` | `nozzle_temperature` | filament |
| `nozzle_temp_first_layer` | `nozzle_temperature_initial_layer` | filament |
| `flow` | `filament_flow_ratio` | filament |
| `bed_temp` | the bed temperature key of the job's `plate_type` (for example `textured_plate_temp`); `plate_type` must be set | filament |
| `bed_temp_first_layer` | the same key with `_initial_layer` | filament |

Many more names work: every print and filament setting can also be written as the label Studio shows for it, lowercased with underscores (the label "Arc fitting" is `arc_fitting` for `enable_arc_fitting`; "Elephant foot compensation" is `elephant_foot_compensation` for `elefant_foot_compensation`). Labels that are the same as the real key add nothing and are left out. The full generated list is in [aliases.md](aliases.md). An alias that would mean two different keys is not offered.

<!-- aliases:end -->

Any other unknown name fails with the three closest real names.

## 3D Effect Plate

`plate_type = "3D Effect Plate"` needs Studio 2.9.2 or newer. An older Studio ignores it; when one is installed and the job has no `studio = "2.9.2"` line, the build warning says so.

- The bed temperature keys are `effect_plate_temp` and `effect_plate_temp_initial_layer` (whole degrees, 0 to 120). A filament with 0 does not support the plate, and the builder refuses it.
- With this plate type, `bed_temp` and `bed_temp_first_layer` set those two keys. You can also write the keys under `[filament.settings]`. Either way the value is a changed setting in the file.
- Patch mode: `plate_type = "3D Effect Plate"` (top level or in a `[[plate]]`) works on a file from Studio 2.9.2 or newer. The 0 check for the used filaments applies as for the other plates.

See `examples/effect_plate.toml`.

## Lint

After the config is built, the builder checks the settings against fields of the Studio presets and prints a warning for each finding. Lint warnings start with `lint:`, appear in the console summary and in the summary file, and never stop a build. Every rule uses a Studio field; a check without a field is not a rule.

| Check | Fields (Studio source) |
|---|---|
| Nozzle temperature or first layer temperature outside the filament's recommended range | `nozzle_temperature`, `nozzle_temperature_initial_layer` against `nozzle_temperature_range_low` / `nozzle_temperature_range_high` (Studio shows the same warning, `ConfigManipulation.cpp`) |
| Chamber temperature of 40 C or more on a printer that cannot control the chamber | filament `chamber_temperatures` (40 C is Studio's "high temperature" limit, `SelectMachine.cpp`), printer `support_chamber_temp_control = 0` |
| Inlay thinner than one layer: a normal part of another filament than the tallest normal part of its object, lower than `layer_height` (object or part override, else the process value) | geometry and `layer_height` |
| PETG fuses to a tight brim: a PETG or PETG-CF filament on the first layer of an object, a brim, and `brim_object_gap` below 0.2 mm. The warning says to set `brim_object_gap = 0.25`. | `filament_type` (PETG, PETG-CF), `brim_type`, `brim_width`, `brim_object_gap` (an object setting overrides the process value) |
| Rule 7, bottom support gap 0: `support_bottom_z_distance = 0` with a top gap above 0. Every Studio from 2.8.2 to 2.9.2 build 65 prints the top gap there (measured in the sliced G-code of all four versions), so the warning does not depend on the Studio installed. The text: `lint: support_bottom_z_distance = 0 prints as the top gap (0.20 mm) in every Studio from 2.8.2 to 2.9.2 build 65, not as "no gap".` A negative bottom gap gives no warning. | `support_bottom_z_distance`, `support_top_z_distance` |
| Rule 7, hybrid note: top gap 0 with a tree support type, `support_style` default and no support recipe: `lint: top support gap 0 with tree support: Studio prints tree hybrid, not organic.` | `support_top_z_distance`, `support_type`, `support_style` (SupportParameters.hpp) |
| Rule 8, abrasive filament: a filament slot (used or not) with `required_nozzle_HRC` 40 or more, or a type ending `-CF` or `-GF`, and no `nozzle_material = "hardened_steel"`. Without the key: `lint: filament 2 (PLA-CF) needs a hardened nozzle. Set nozzle_material = "hardened_steel" if your nozzle is hardened.`; with `"stainless_steel"`: `lint: filament 2 (PLA-CF) needs a hardened nozzle; the job says stainless_steel. The nozzle will wear.` Every job, a warning only. | filament `required_nozzle_HRC`, `filament_type`; the job key `nozzle_material` (no preset holds the nozzle) |

The brim rule counts a brim when `brim_type` is `outer_only`, `inner_only` or `outer_and_inner` and `brim_width` is above 0. `no_brim` and `brim_ears` give no warning. With `auto_brim` (the Studio default) Studio computes a brim width per object from its height, area and adhesion, and makes no brim when that width is under 5 mm (Brim.cpp), so many objects get none. The rule warns only when your job sets `brim_object_gap` itself, and the text says "if Studio adds a brim". The default preset gap of 0.1 mm gives no warning alone. The filament is the one of each normal part that touches the bottom of the object.

Not lint rules:

- **Bed temperature 0 on the selected plate** is an error. Studio refuses to slice it (`Print::validate`: "Plate %d: %s does not support filament %s"). The builder stops with a message when the job sets `plate_type`; without it the builder picks a plate that every used filament accepts, or warns when there is none. The validator reports rule R39.
- **Bed temperature outside a range:** no filament preset has a bed range, so there is no rule.
- **Enclosure needed on an open printer:** Studio's own warning reads the connected printer's chamber and door. The preset-side check is the chamber temperature rule above.

## Patch mode (`patch = "file.3mf"`)

A job with `patch` changes an existing Bambu Studio project and writes a new file. The input is never touched. Geometry is never
changed: `mesh`, `position`, `copies` and part `type` are refused. The Studio version comes from the file, so `studio`, `title`,
`purge`, `allow_large` and `printer` are refused too. To change the printer, open the project in Bambu Studio, pick the printer there and save.

The input must be saved by a supported Bambu Studio version (any build; a build of 2.9.2 other than 62 and 65 gives a warning), with one nozzle,
and must validate with 0 errors, except faults that a patch can repair: a slot number (R27), bed temperature 0 (R39), and on a plate
the prime tower (R37), different layer heights (R40) or the load line (R41). The patch must repair the first two. One of the others that stays exactly as
it was is a warning. A file saved by a newer 2.x Studio is accepted with a warning: it is patched with the
rules of the newest supported version, and a setting or a value that version does not know is a warning and is kept as it is. A file from a newer MAJOR version (3.x) is refused.
A file saved by an older Studio (2.8.2 or newer) is accepted when the presets in use belong to an installed Studio of the same version (x.y.z):
its data folder, or on a Mac also the app. The lists of changed settings are made with those presets, and a setting, value or plate type that
the older version does not have is refused by name. Without those presets a 2.8.2 or 2.9.1 file has partial support: only settings that both
versions have, with a value that both allow, and the plate type can change. The changed setting is added to the file's own
`different_settings_to_system` (it stays there also when the value is the preset's own); a file without that list is refused. Files of Orca Slicer, PrusaSlicer and other older versions are refused, with the advice to save them in Bambu Studio 2.9.2 first. A file for a printer with more than one nozzle (H2C, H2D, X2D) is refused too: make the change in Bambu Studio, or build it again from its job file. A sliced file (it holds G-code) is accepted: the G-code and
everything that belongs to it is dropped and a warning says so (see "Sliced input" below).
A project that already holds user presets (a slot with a name that is not a system preset) is accepted.

```toml
patch  = "in.3mf"                        # required; the output must be another file
output = "out.3mf"                       # --out on the command line wins
process = "0.16mm Optimal @BBL X1C"     # optional: swap the process preset
keep_changes = false                     # optional: with process, keep the designer's process changes
plate_type = "Textured PEI Plate"       # optional: every plate
reset_to_preset = false                  # optional: drop the designer's project-level changes (process and filament slots)

[settings]                               # project level, process settings
sparse_infill_density = "15%"

[[filament]]                             # only the listed slots change; slot numbers count from 1
slot = 2
preset = "Bambu PETG HF @BBL P1S 0.4 nozzle"   # optional
color = "#FF8800"                        # optional
keep_changes = false                     # optional, with preset: keep this slot's designer changes
[filament.settings]
nozzle_temperature = 250

[[filament]]                             # slot = n + 1 adds a slot at the end (preset and color are both required)
slot = 5
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#000000"

# [[filament]]                           # remove = true removes the LAST slot, if nothing uses it (not in a job that also adds one, as this one)
# slot = 4
# remove = true

[[object]]                               # select by name, by plate, or both
name = "Body"
plate = 3
filament = 2                             # the object and its parts that carry a filament
[object.settings]
wall_loops = 4
[[object.part]]
name = "Logo"
filament = 3
[object.part.settings]
sparse_infill_density = "30%"

[[plate]]                                # bed type of one plate
id = 2
plate_type = "High Temp Plate"

[[layer_gcode]]                          # added to the file's own layer G-code; same form as the builder
plate = 1
z = 10.12                                # the top of a layer: here 0.2 mm for the first one, then 0.16 mm each
pause = "change to red"
```

What happens:

- **Presets.** Preset names must match exactly and be made for the file's printer (a refusal lists the closest names). Only Bambu's presets
  work in patch mode, not your own saved presets: name a Bambu preset and set your values beside it. A swapped
  slot or process takes all its values from the new preset. The designer's own changes on that slot are dropped (Studio's "Discard")
  and listed in the summary; `keep_changes = true` keeps them. `reset_to_preset = true` drops them for the process and every slot.
  `keep_changes` and `reset_to_preset` together are refused.
- **Settings** you list are changed in the named place only. Every other value stays as it is. The diff lists
  (`different_settings_to_system`, `inherits_group`) are updated so Studio keeps your values when it opens the file.
- **Colour.** The slot's colour changes. Studio's purge volumes for that slot (its row and column) are recalculated when the file's
  values are Studio's automatic ones; if the designer edited them, they stay and a warning says so. A slot that holds a
  multi-colour or mixed filament is refused.
- **Selection.** A name that matches no object or more than one is refused with the matches listed (add `plate`). A plate selects
  every object that has an instance on it. An object on several plates gets a warning: the change applies to every instance.
- **Object `filament`** sets the object and each of its parts that already carry a filament; a part listed with its own `filament` keeps that one.
- **Plate type** is refused if a filament in use has bed temperature 0 for it (Studio would refuse to slice).
- **Layer G-code** is added to the file's `custom_gcode_per_layer.xml` (a new one if there is none). A layer at a z that already has one is refused.
  A colour change of a slot also recolours that slot's colour-change and tool-change layers.
- **New slot.** `slot = n + 1` (then `n + 2` and so on, no gaps) adds a slot at the end with the preset and colour you give. Every
  per-slot list of the project settings gets the new slot's values (the same ones the builder writes: the output of a job that adds
  slot 5 to a 4-filament file equals the builder's own 5-filament config, apart from the prime tower position), the purge matrix
  grows to the new size with Studio's automatic values in the new row and column (old cells stay), each plate's `filament_maps` and
  `filament_volume_maps` get one more entry, and the diff lists get a new entry before the printer entry. Settings you list for the new slot
  are applied to it. Objects and parts of the same job may use the new slot. A plate's `first_layer_print_sequence` and `other_layers_print_sequence`
  (the print order of the filaments, when the file has them) follow Studio's own rule: the new slot is appended to each order list; on removal the
  removed slot leaves it (`PartPlate.cpp` `update_first_layer_print_sequence` and `..._when_delete_filament`, both Studio versions). A list that is not in Studio's form is left as it is, with a warning.
- **Removing a slot.** Only the last slot, and only if nothing names it: a part or object with that filament (modifiers count; negative
  parts, enforcers and blockers do not), a painted area, a per-object or per-part filament key (`wall_filament`, `sparse_infill_filament`,
  `solid_infill_filament`, `support_filament`, `support_interface_filament`) or the same key at project level, a colour-change or
  tool-change layer, a height range with that filament, a sequence in `filament_sequence.json`. Slots are never renumbered, so
  a slot in the middle cannot be removed; the refusal lists what uses the last slot. To free it, move those parts and settings in a first patch.
- **Designer credit (rule 5).** The root model's metadata block is the only part of that entry that can change: Title, Designer,
  License, Origin, Description, Copyright, the designer and profile ids that name a person (`ProfileUserId`, `ProfileUserName`,
  `DesignerUserId` when a designer is named), the 3MF version, dates and any key the patcher does not know stay as they are. Removed:
  `DesignerUserId` when `Designer` is empty (then Studio put the local user's id in it), `Region` (the local app's country code), and
  any value that holds an absolute path in a key that is not the designer's credit (a path inside Title, Description, License, Origin or another credit key stays, with a warning that names the key). A `source_file` that holds a path is cut to its file name. Every byte of the entry
  from `<resources` on (the meshes) is copied unchanged; the summary lists what was removed (key names only) and what was kept.
- **Sliced input.** A file with G-code is patched as an unsliced project: `Metadata/plate_N.gcode`, its `.md5`,
  `Metadata/_rels/model_settings.config.rels`, the `gcode_file` key of each plate, the plate entries of `slice_info.config` and the
  sequence lists of `filament_sequence.json` are removed or emptied. A warning says to slice the output again in Studio.
- **Print-host settings (rule 5).** The keys `print_host`, `printhost_apikey`, `printhost_user`, `printhost_password`, `printhost_port`,
  `printhost_cafile` and `print_host_webui` are blanked when they hold a value (they belong to the
  designer's own printer). The summary names the keys, never the values. A setting whose value holds an absolute path is not changed;
  a warning names the key so you can clear it in Studio before sharing the file.
- **Plate pictures, thumbnails and plate JSON** are copied as they are and may show the old colours until Studio saves the project again.

Every other entry of the 3MF is copied as it is. After writing, the patcher checks the output file: it validates with 0 errors, the
entries are the input's, the settings, plates and layers that differ are exactly the ones the job asked for, and Studio keeps the
settings you asked for when it opens the file. If a check fails, nothing is written.
The summary file `<output name>.summary.md` names the source file and lists every change, the dropped or kept designer changes and the warnings.

## Summary file

Every build writes `<output name>.summary.md` next to the 3MF: plain Markdown with printer, process, plate (with "(default)" when the job names none), Studio version, the filament slots (preset, color, nozzle and bed temperature, overrides), the objects and parts (filament, type, overrides), the layer G-code and the warnings (including lint warnings). With `--slice-check` it adds Studio's print time and grams per plate. File names only, no paths. `--no-summary` on the command line turns it off.

## Minimal job

```toml
printer = "Bambu Lab P1S 0.4 nozzle"
process = "0.20mm Standard @BBL X1C"

[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#C12E1F"

[[object]]
name = "Cube"
[[object.part]]
mesh = "cube.stl"
filament = 1
```

More in `examples/`.
