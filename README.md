# 3mf-builder

Formerly bambu-3mf-builder (renamed in 2.0.0-alpha.1; see "Upgrade from 1.x").

You describe a print in plain words. Claude builds a Bambu Studio project file (.3mf) that is ready to open, with the printer,
the filaments, the AMS colors and the settings already set. You do not paint the model and you do not click through settings. You open
the file in Studio, check it, slice it and print it. The skill does not send anything to your printer. It slices only to check the
file (`--slice-check`). It can also check any Studio 3MF against rules taken from the Studio source.

## Examples

No painting, no clicking through settings, no more forgetting to switch away from grid infill.

| What you ask Claude | What you get | Example or test |
|---|---|---|
| "Print keychain.stl in black with the logo.stl inlay in red on my P1S with AMS." | One object, two parts, each on its own AMS slot. It opens ready to slice, with no painting. | `examples/inlay_no_penetration.toml` |
| "Take my bracket.3mf and change it to PETG-CF, 5 walls, Engineering Plate." | Your file back with only those changes. Everything else stays byte-identical (patch mode). | `tests/test_patch_core.py` |
| "Make a 4-color sign: base white, border black, text blue, icon orange. Here are the 4 STLs." | 4 parts on 4 AMS slots, with the purge volumes and the prime tower set. | `examples/colors_4.toml` |
| "Put these 6 clips on one plate: 3 in PETG black, 3 in PETG white, 4 walls, gyroid 20%." | 6 objects, a color each, with the settings stored as changed settings so that Studio keeps them. | `examples/clips_two_colors.toml` |
| "Design a phone holder for a 20 mm rail in OpenSCAD and make it print-ready for my P1S." | Claude writes the model, exports it as STL, then builds the project from it. | `examples/single_p1s.toml` |

Also: pauses at a height, temperature towers, height ranges, modifier parts, multi-plate, recipes, your own saved presets. See Use.

Works for the Bambu printers in Studio's profiles (P1S, P1P, X1C, A1 and others). Each build can test-slice in your Studio and report grams and print time.

More prompts and what to give Claude: [docs/using-in-claude.md](docs/using-in-claude.md). Without Claude: see [Install](#install), way 3, then [Use](#use).

## Formats and slicers

- 3MF is an open standard (3MF Consortium; ISO/IEC 25422:2025). The builder writes a Studio *project* 3MF: core 3MF geometry plus
  Studio's project settings.
- Files are built for Studio 2.9.2 and sliced in Studio 2.9.2 and 2.9.1 in CI (table below).
- OrcaSlicer 2.5.1 (command line, macOS): it refuses the file unless you add `--allow-newer-file`. With that flag, three examples sliced
  with the same layers, colors, tool changes and settings as Studio. The OrcaSlicer app is not tested yet. PrusaSlicer is not tested.

## What it does

- Printer, process, filament presets and colors, per-object and per-part settings, modifiers and negative parts.
- Height ranges (variable layer height): fine layers for a chamfer or a logo band, normal layers elsewhere, and other settings or a color per band.
- Orientation: `rotate = [x, y, z]` turns an object before it is placed, with a warning for a part on an edge and for overhangs with support off.
- Multi-color projects with Studio's purge volumes, several plates, pauses and temperature changes at a layer, temperature towers.
- More colors than AMS trays: two colors can share one tray, swapped at a pause, with each color's own purge volumes (`same_tray_as`).
- Top surfaces: recipes for a smooth or an ironed top, and a test plate of numbered tiles for your printer and filament (`[top_surface_test]`, references/top-surfaces.md).
- Every setting is checked against the Studio option table (name, type, range, allowed values) before anything is written.
- System presets come from your installed Studio (its data folder, then the app), else from the copy in the skill. So a new Bambu preset works
  without a builder update.
- Python 3.9 or newer, standard library only. No network calls.

### The calibration temperature tower

`[temperature_tower] shape = "calibration"` needs no model. The tower has the shape of Studio's own temperature tower, redrawn
by the builder: 10 mm bands (up to 15) with the temperature cut into the front, a stepped overhang from 60 to 25 degrees from
horizontal, a bridge that runs from 30 mm at the front to 15 mm at the back, and a stringing cone in a round hole. `rotate = 90`,
`180` or `270` turns it so the numbers face the right, the back or the left. The builder turns off the scarf seam and
"alternate extra wall" for the tower, and adds a 5 mm outer brim for warping materials (ASA, ABS, PC, PA and most CF and GF types, not PLA-CF). Your
`[settings]` win. The new geometry is validated and test-sliced, not print-tested. Details in [references/job-format.md](references/job-format.md).

### Calibrate a filament

The builder makes the temperature tower. Studio does the rest: its Calibration tab (printer connected) has Flow Dynamics, Flow Rate and
Max Volumetric Speed. The Calibration menu has more tests (retraction, VFA); for a Bambu printer Studio shows it only with Developer mode
on in Preferences. Save your values in a user filament preset in Studio, then `--calib-status` shows what the preset changed against its
system parent, and the next step:

```
$ python3 scripts/build_bambu_3mf.py --calib-status "My PLA"
Calibration status of "My PLA" (user preset)
File: user/<id>/filament/My PLA.json
Parent: Bambu PLA Basic @BBL P1S 0.4 nozzle (system)
Profiles 02.09.00.89 from the Studio data folder
Slot: Direct Drive Standard

  Temperature        nozzle_temperature                215    parent 220    CHANGED
                     nozzle_temperature_initial_layer  220    parent 220    same as system
  Flow rate          filament_flow_ratio               0.965  parent 0.98   CHANGED
  Max vol. speed     filament_max_volumetric_speed     21     parent 21     same as system
  Retraction         filament_retraction_length        nil (printer value) parent nil (printer value) same as system
  Flow Dynamics (K)  stored on the printer, not in a preset. Studio: Calibration tab > Flow Dynamics > Manage Result.

Next: Max Volumetric Speed, only for fast prints or big nozzles: Calibration tab > Max Volumetric Speed.
```

`--high-flow` reads the values for the high-flow nozzle. Of your own presets the command reads only the one you name, and it never
reads the printer. Other settings that the preset changed are listed by name ("Other changed keys"). Use the preset by name in a job. The older calibration ledger (`spool = "name"`) is deprecated.
The K value, the flow ratio and the max volumetric speed tests are Studio's own: the builder does not make them.

Built for Bambu Studio **2.9.2**. Not made by or affiliated with Bambu Lab.

| Your Studio | Build | Check a file it saved | Patch a file it saved | Real-slicer tests |
|---|---|---|---|---|
| 2.8.2, 2.9.1 | yes, for 2.9.2, with a warning | yes, with the 2.9.2 rules (what only the version explains is a warning) | yes, when that same version is the installed Studio; else single settings only (partial support, see Limits) | 2.9.1.70: Linux CI slices the 2.9.2 files |
| 2.9.2 (builds 62 and 65; another build of 2.9.2 gives a warning) | yes | yes | yes | 2.9.2.62: Linux CI |
| newer 2.x | yes, for 2.9.2, with a warning | yes, with the 2.9.2 rules (unknown settings and new values are warnings) | yes, with a warning | - |
| newer major (3.x) | yes, for 2.9.2, with a stronger warning and an automatic slice check | tables skipped, with a warning | no | - |

Studio opens a project from an older 2.x release with all its settings; only a file from a higher MAJOR version opens as geometry only.
`strict_version = true` (or `--strict-version`) stops instead of building for another version.

## Use it in Claude

Install it (below), then ask in plain words. Claude writes the job, builds, checks and hands you the 3MF and a short summary.
Other things you can ask:

- "Design a phone holder for a 20 mm tool rail in OpenSCAD and make it print-ready for my P1S in PETG Basic black."
- "Make a Studio project for bracket.stl on my P1S in Bambu PETG Basic black, 4 walls, 20% infill."
- "Make a temperature tower for Bambu PLA Silk+, 235 down to 215."
- "Print cap.stl at 0.24 mm, but use 0.12 mm layers for the bottom 1.5 mm chamfer and 0.08 mm for the logo in the top 3 mm."
- "Swap filament 2 in this 3MF to white PETG Basic and use 4 walls."
- "Check this 3MF. Is anything personal in it before I share it?"

Scenarios, what to give Claude, and everything you can ask for: [docs/using-in-claude.md](docs/using-in-claude.md).

## What "tested" means here

Every example in `examples/` is built for Studio 2.9.2, then sliced by a real headless Studio 2.9.2 and 2.9.1 (four examples of functions new in 2.9.2
only by 2.9.2), and the result is graded
(settings reach the G-code, tool changes and prime tower are right, pauses and temperatures sit on the requested layers, height ranges give the requested layer heights, a Studio
re-save still slices). See [docs/support-matrix.md](docs/support-matrix.md).

With Studio installed, `--slice-check` slices the file you just built and tells you whether Studio accepted it: `python3 scripts/build_bambu_3mf.py job.toml --slice-check`. The program is found in the usual install places; `--studio-path PATH` (the program, the app or the install folder) or the `BAMBU_STUDIO_PATH` variable overrides that. Tested on Linux (CI) and macOS (Apple silicon). Not yet run on a Windows install.

A job may name one of your own saved Studio presets (process or filament) instead of a system preset. The builder reads that one file from your Studio data folder at run time (`--user-presets DIR` or `BAMBU_STUDIO_USER_DIR` to point elsewhere). The preset needs a parent system preset. The 3MF carries the parent and the changed values and the build warns that on a computer without your preset the file opens as a project preset. Details in [references/job-format.md](references/job-format.md).

Next to every 3MF the builder writes `<name>.summary.md`: printer, process, plate type, Studio version, each filament slot with its preset, color, nozzle and bed temperatures and overrides, each object and part with its filament and overrides, layer G-code, and the warnings. With `--slice-check` it also holds Studio's print time per plate and the grams and metres of each filament slot (the console shows them too). It holds file names only, no paths. `--no-summary` turns it off.

That is **CI-verified, not print-tested**. A file that slices correctly can still print badly on your machine. Open it in Studio,
look at the preview, and slice it yourself.

## Install

Needs Python 3.9 or newer (way 3 also needs git). Nothing else to install. Pick one of three ways.

**1. Claude Code** (terminal or IDE; update Claude Code if `/plugin` is unknown)

In a Claude Code session:

```
/plugin marketplace add rcsracing93/3mf-builder
/plugin install 3mf-builder@3mf-builder
```

Or in a terminal:

```
claude plugin marketplace add rcsracing93/3mf-builder
claude plugin install 3mf-builder@3mf-builder
```

**2. claude.ai (web, desktop, mobile)**

The marketplace commands do not work there, and the skill is not in Anthropic's plugin directory. Upload the slim skill:

1. Download `3mf-builder-skill-slim.zip` from the release [v2.3.0](https://github.com/rcsracing93/3mf-builder/releases/tag/v2.3.0). Do not
   unpack it. (`3mf-builder-skill.zip` has more files and is not needed there.)
2. In Claude, open Plugins (claude.ai/plugins), click Add, then Upload plugin, and pick the zip. If your sidebar says Customize: Customize,
   Skills, Upload skill.
3. Settings, Capabilities, Code execution and file creation: on. Without it the skill cannot run its scripts.

There Claude cannot reach your computer: no installed Studio, no test slice, no presets of your own. It uses the presets in the skill.

**3. Plain command line, without Claude** (on Windows the command is `python` or `py`, not `python3`)

```
git clone --branch v2.3.0 https://github.com/rcsracing93/3mf-builder
cd 3mf-builder
python3 scripts/build_bambu_3mf.py examples/single_p1s.toml --out cube.3mf
python3 scripts/validate_bambu_3mf.py cube.3mf
```

## Upgrade from 1.x

The skill, the plugin, the marketplace and the repository are renamed from bambu-3mf-builder to 3mf-builder. The old GitHub address
redirects to the new one.

- Claude Code: remove the old marketplace and add the new one, then install:
  ```
  /plugin marketplace remove bambu-3mf-builder
  /plugin marketplace add rcsracing93/3mf-builder
  /plugin install 3mf-builder@3mf-builder
  ```
- Claude app: delete the skill bambu-3mf-builder (Plugins, or Customize, Skills), then upload `3mf-builder-skill-slim.zip` (way 2 above).
- The old slash name `/bambu-3mf-builder:bambu-3mf-builder` stops working. Use `/3mf-builder:3mf-builder`.

## Use

On Windows write `python` or `py` in place of `python3`. These commands build an example, check the file, and list preset names:

```
python3 scripts/build_bambu_3mf.py examples/single_p1s.toml --out cube.3mf
python3 scripts/validate_bambu_3mf.py cube.3mf
python3 scripts/build_bambu_3mf.py --list filament --printer "Bambu Lab P1S 0.4 nozzle" --match PETG
```

The check also takes `--privacy` (personal-data scan) and `--json`. A name after `--out` lands in the folder you are in; without `--out` the 3MF lands next to the job file.

A job without `plate_type` is built for the **Textured PEI** plate, and the summary says `Plate: Textured PEI (default)`. For another plate, write
for example `plate_type = "Cool Plate"` in the job: the bed temperature depends on it. The names are `Cool Plate`, `Engineering Plate`, `High Temp Plate`
(the smooth PEI plate), `Textured PEI Plate`, `Supertack Plate` and `3D Effect Plate`. Not every printer has every plate, and the builder does not check it: Bambu's presets for
2.9.2 list no Cool Plate for the A1 mini, the P2S and the H2 printers, and no printer with the 3D Effect Plate.

A job file is a plain text file with a name such as `sign.toml` (in Notepad, save it with the type "All files"). This one is a sign in two colors:

```toml
printer = "Bambu Lab P1S 0.4 nozzle"
process = "0.20mm Standard @BBL X1C"      # right for the P1S too: Bambu has no P1S names here

[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#FFFFFF"

[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#111111"

[[object]]
name = "Sign"
[[object.part]]
mesh = "base.stl"
filament = 1
[[object.part]]
mesh = "letters.stl"
filament = 2
```

- One mesh file per color, exported from the same drawing: the builder keeps the parts of one object where they are to each other. Letters that must stand on a
  3 mm base start at 3 mm in the drawing; at 0 they end up inside the base.
- A mesh name starts at the folder of the job file. On Windows write `C:/parts/base.stl`, or use single quotes: `'C:\parts\base.stl'`.
- For one color, keep one `[[filament]]` and one `[[object.part]]`.
- A mesh counts as mm. When it was drawn in inches, write `units = "inch"` under its `[[object.part]]`.
- For another printer change the three names. For an H2D they are `Bambu Lab H2D 0.4 nozzle`, `0.20mm Standard @BBL H2D` and `Bambu PLA Basic @BBL H2D`; for an
  A1 mini `Bambu Lab A1 mini 0.4 nozzle`, `0.20mm Standard @BBL A1M` and `Bambu PLA Basic @BBL A1M`. `--list printer` shows the names of the printers;
  `--list process` and `--list filament`, each with `--printer "<name>"`, show the rest.
- For supports, write `recipe = "support-tree"` at the top, above the first `[[filament]]`. For supports whose contact layers are of another material, write
  `recipe = "support-interface"` there, add a `[[filament]]` that no part uses, and give its number under `[settings]`: in the sign above it is the third,
  `support_interface_filament = 3`. Pairs that work are, for example, PLA with Bambu's Support for PLA or with PETG; the list is in [references/job-format.md](references/job-format.md), "Support recipes".
- Build it: `python3 scripts/build_bambu_3mf.py sign.toml --out sign.3mf` in the folder of this skill (give the full path when `sign.toml` is in another folder). Then open `sign.3mf` in Bambu Studio and slice it.

Every key is in [references/job-format.md](references/job-format.md). Working jobs are in `examples/`.
The validator rules are in [references/rules.md](references/rules.md).

## Patch an existing project

A job with `patch = "file.3mf"` changes a project that Studio saved and writes a new file: another process or filament preset, a new
colour, a setting (project, object or part), the plate type, a pause or a temperature change. The geometry is never touched and every
other entry is copied byte for byte. The result is checked after writing. It can also add a filament slot, remove the last one if nothing uses it, and patch a sliced file (its G-code is dropped). The designer's credit stays; local ids and paths are removed. It does not change the printer: do that in Bambu Studio. A file for a printer with two nozzles (H2D and the like) cannot be patched. See "Patch mode" in [references/job-format.md](references/job-format.md).

```toml
patch = "bracket.3mf"
output = "bracket-red.3mf"
[[filament]]
slot = 1
color = "#C12E1F"
[settings]
wall_loops = 4
[[layer_gcode]]
z = 5              # mm from the plate, the top of a layer
pause = true
```

- Save it as plain text, for example `change.toml`, in the folder of the 3MF (in TextEdit on a Mac: Format, Make Plain Text, and no smart quotes). Then run,
  in the folder of this skill, `python3 scripts/build_bambu_3mf.py "/full/path/to/change.toml"`. The new file lands beside it; an older file with that name is replaced.
- A line belongs to the line in brackets above it. `patch` and `output` come first. `[settings]` is there once, `[[filament]]` once for each slot that changes.
- A slot is the number of the filament in Studio's list. To see the slots, colors and walls of a file, run a job with only the `patch` line. It also says so when a file cannot be patched.
- Setting names are Studio's own, in small letters with `_`: "Wall loops" is `wall_loops`. For a wrong name the message gives the nearest ones.
- The lines under `Changes` name all that the patch set: the old and the new value for the project, the new one for an object, a part or a plate. The purge volumes follow a new color by themselves.

## No AMS?

A pause at a layer (`[[layer_gcode]]` with `pause = true`) lets you swap filament by hand. See [references/multicolor.md](references/multicolor.md)
for colors, purge cost, the prime tower and the pause.

## Limits

- Bambu Lab printers only. The presets, the option rules, the AMS slots, the prime tower, the load-line check, `--calib-status` and patch mode are all
  for them, and Studio drops the project settings of a file for another brand. For
  another brand only the geometry in the 3MF is of use.
- With a Studio older than 2.9.2:
  - It ignores the settings that are new in 2.9.2 (seam headroom, color penetration, the 3D Effect Plate, purge volumes above 900 mm3). The build
    goes on, and its warning names them; a job with `studio = "2.9.2"` gets no warning. Way around: update Studio to 2.9.2, or keep
    2.0.0-alpha.3, which stops such a job when it has no `studio` line.
  - `--slice-check` always fails with an installed Studio 2.8.x: its command line refuses a 2.9 file. Way around: update Studio, open the file
    in the Studio app (it shows a "newer version" notice), or keep 2.0.0-alpha.3.
  - A job with `studio = "2.9.2"` takes the presets of the installed Studio, not the 2.9.2 set, and gives no warning. A preset that is new in
    2.9.2 is not found. Way around: `--profiles <skill folder>/studio/2.9.2.62/profiles.zip`.
- Meshes: warning above 2 million triangles, strong warning above 5 million, stop above 10 million in total unless the job sets `allow_large = true`.
- STEP is not read. Export STL, OBJ or 3MF.
- Printers with more than one nozzle (H2C, H2D, X2D) build and validate, with fewer real-slicer tests than single-nozzle printers. Studio chooses the
  nozzle for each filament when it slices; a job cannot. The builder (not the validator) warns when the parts of one filament reach wider than any single nozzle (it does not count supports, painted colors or `wall_filament` and the like).
- Multi-color jobs: the builder keeps the prime tower and its brim (3 mm in many presets; up to 8 mm on a tall print where the preset says automatic) free, and 3.5 mm more with supports, as measured on the P1S.
  Studio 2.9.1 can make that tower 4 mm larger still when the supports use a second filament: leave more room there, or use Studio 2.9.2.
- Not supported yet:
  - patch mode for printers with more than one nozzle;
  - another value of a print setting for each nozzle (one value counts for every nozzle);
  - a `filament_dev_*` setting on a slot in patch mode (it stops with "every difference is one the job asked for"): leave it out of the patch.
- Patch mode does not change the printer. Do that in Bambu Studio.
- Patch mode needs a project saved by Studio 2.9.2 or newer. A project of an older Studio (2.8.2 or newer) works in full when your installed Studio
  is the same version (x.y.z): its presets are needed. After a Studio update they are gone. Then a project of 2.8.2 or 2.9.1 has partial support:
  - works: a setting (project, filament slot, object or part) that both versions have, with a value that both allow, and the plate type;
  - does not work: another preset, a color, a slot, a pause or other layer G-code, the filament of an object, `reset_to_preset`, and any change in a project
    where nothing was changed from the presets before (Studio then saves no list of changed settings).

  For those, open the project, save it and patch the copy.
- Objects are placed in a grid or at the `position` you give. There is no nesting. A brim that Studio adds by itself (`auto_brim`, the preset value) is not counted
  between two objects: look at the first layer in the preview.

## Privacy

The scripts read the files you give them and write the file you ask for. They also read the system presets and the version of an installed
Bambu Studio (its data folder and the app). `--profiles` names another place for the presets. They make no network calls and send nothing anywhere.
The builder writes no account IDs or user names. Text you type yourself goes into the file as you typed it (settings, G-code, and the notes of a user preset); for a user preset the builder warns when one of its values looks like a local path or an e-mail address. The validator reports a file that has them (rule R33, with `--privacy`; a warning, it never changes the exit code),
and CI scans every test fixture. Studio's own saves carry such fields (for example `DesignerUserId`), so before you attach a 3MF
to an issue run:

```
python3 scripts/sanitize_3mf.py in.3mf out.3mf --report
```

## Tests

```
python3 tests/run_all.py
```

runs the unit tests and needs only Python. The real-slicer tests (`tests/studio_slice.py`, `tests/studio_roundtrip.py`) need a
Bambu Studio AppImage and are run by `.github/workflows/studio.yml`; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Related projects

Facts below come from each project's public listing. Where a listing could not be confirmed, the entry says less.

Prior art. Ideas from these two MIT-licensed repos were read and re-implemented. No code was copied (see [NOTICE](NOTICE)).

- [alexjfalcao/bambu-3mf-skill](https://github.com/alexjfalcao/bambu-3mf-skill) - a 3MF builder for Bambu Studio. Ours takes its settings rules from Bambu Studio's own source and pins Studio versions.
- [m-esm/bambu-3mf-export](https://github.com/m-esm/bambu-3mf-export) - a 3MF builder for Bambu Studio. Ours adds option validation, towers, inlays and a validator for real Studio files.

Other tools. These are not 3MF builders. They are listed so you can find them.

- bambu-printer-mcp ([GitHub](https://github.com/offthehook-implication870/bambu-printer-mcp)) - MCP server with a slice tool for STL files. Ours writes the project file and checks it in a real Studio run in CI.
- mcp-3D-printer-server - MCP server for 3D printer control. Ours does not talk to printers.
- bambu-cli (tobiasbischoff) - agent skill for managing Bambu Lab printers. Ours does not talk to printers.
- text-to-cad "bambu-labs" skill (earthtojake) - part of a text-to-CAD tool set that goes from a prompt to a Bambu Lab print. Ours only builds and checks the 3MF.

## Changelog

**2.3.0** (2026-12-25)
- More colors than AMS trays: two colors share one tray, and you swap the spool at a pause. Each color keeps its own purge amounts. The builder checks the pause and writes a swap plan.
- Top surfaces: recipes `smooth-top` and `ironed-top`, and a test plate of numbered tiles for your printer and filament.
- The skill asks how a flat top must look when people will see it.
- The recipe `visible-face` no longer irons. Add `ironed-top` if you want that.

**2.2.1** (2026-12-25)
- Your own saved filament and process presets from Studio 2.9 work when they hold "nil" values. Studio refused the file before.
- Filaments that you made with "Create Filament" in Studio can be used by name.
- H3C and P3C: filaments for the 2.85 mm TPU tool build. Not yet confirmed in the Studio window: check the tool before you print.
- Thanks to djb-rh for these changes.

**2.2.0** (2026-12-25)
- A job that names no plate is now for the Textured PEI plate. Do you print on a Cool Plate? Set `plate_type = "Cool Plate"`, or the bed is hotter than before.
- Printers with two nozzles (H2C, H2D, X2D): the right purge volumes and settings for both nozzles. Build old files with more than one color again.
- Bambu Studio 2.9.2.65 is supported, and a file from a newer Studio is no longer refused for a new value.
- 0.8 mm nozzles of the P2S and the H2 printers: more filament presets work.
- New warnings: brims and rafts that touch, a raft on the load line, a pause that Studio would not run, a mesh in the wrong unit.

**2.1.0** (2026-12-24)
- Prints with more than one color: parts stay clear of the prime tower and its brim, also on printers with two nozzles.
- Mesh files: inches, mirrored parts, and STL and OBJ files that were refused without need.
- By object printing leaves room for the print head.
- Patch mode works for a project of an older Studio when that version is installed.
- Many small faults on Windows, on Linux and in the checks.

**2.0.0** (2026-12-23)
- System presets from your installed Studio, so a new Bambu preset works without an update.
- `--calib-status` shows what your own filament preset changed, and the next calibration step.
- A slim skill zip for claude.ai.
- The load-line check is right for the P1 and X1 printers: parts start 2 mm further back.
- One Studio version (2.9.2) and less code. Gone: the calibration prints other than the temperature tower, the printer change in patch mode, `--strict`,
  `--orca-lint`.

**2.0.0-alpha.3** (2026-12-18)
- Orientation: `rotate = [x, y, z]` per object; the builder turns the mesh. Warnings for a part on an edge and for overhangs with support off.
- One hint line for a tall thin part, with strength-across-layers data and sources; an FEA handoff block in the summary file.

**2.0.0-alpha.2** (2026-12-17)
- Support recipes: support-tree, support-critical, support-interface, support-tpu.
- Support gap checks (R42, R43) and the bottom gap 0 rule: a bottom gap 0 prints as the top gap in every Studio from 2.8.2 to 2.9.2 build 65.

**2.0.0-alpha.1** (2026-12-15)
- Renamed to 3mf-builder (formerly bambu-3mf-builder).
- Two-nozzle filament checks and bug fixes.

**1.5.3** (2026-12-14)
- Plain PLA jobs build on the H2C, H2D, H2D Pro, H3C and P3C.
- Bug fixes.

**1.5.2** (2026-12-13)
- The nozzle load-line check now covers the P1P, the X1 series, the A1 and the P1S with the 0.8 mm nozzle.
- Bug fixes.

**1.5.1** (2026-12-13)
- The P1S load-line check now counts your brim and skirt.
- Bug fixes.

**1.5.0** (2026-12-12)
- New calibration temperature tower, shaped like Bambu Studio's own.
- `rotate` turns the tower so its numbers face the printer camera - watch it and stop early if a band looks bad.
- Parts that reach the P1S nozzle load line are caught, and crowded plates move behind it.

**1.4.0** (2026-11-29)
- Temperature tower: longer bridge, a third overhang step and a thin fin.
- Automatic brim on the tower for warping filaments (ABS, ASA, PC, nylon, CF and GF types).

**1.3.0** (2026-11-27)
- Bambu Studio 2.9.2 support.
- A newer Studio no longer stops a build; you get a warning instead.
- Calibration ledger: save your measured values per spool and reuse them.
- Setting recipes: visible-face, strong and fast-draft.
- Manual purge volumes, the 3D Effect Plate, and print time and filament use per plate.

**1.2.0** (2026-11-21)
- Height ranges: a different layer height, settings or color for part of an object.

**1.1.1** (2026-11-17)
- Stronger calibration tower.
- Bug fixes.

**1.1.0** (2026-11-16)
- First public release: build Bambu Studio 3MF projects from a simple job file, check any 3MF, and patch an existing project.

Full details: [CHANGELOG.md](CHANGELOG.md).

## License

AGPL-3.0, see [LICENSE](LICENSE). The vendored Bambu profiles in `studio/` are AGPL-3.0 from Bambu Studio. Third-party notices
are in [NOTICE](NOTICE).
