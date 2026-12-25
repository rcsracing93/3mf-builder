---
name: 3mf-builder
description: Turn a print described in plain words into a ready-to-open Bambu Studio project 3MF, with printer, filaments, AMS colors and settings already set (no painting, no clicking through settings). Multi-color from STL, OBJ or 3MF parts (one part per color, inlays), several objects or plates, settings per object or part, pauses, height ranges, temperature towers, setting recipes, and help with Bambu Studio's own filament calibration. Also changes an existing Bambu Studio 3MF (presets, colors, settings, plate, slots) and checks any Bambu 3MF against rules from the Studio source. Use for a ready-to-slice Bambu project (also after designing a part in OpenSCAD), an AMS project, a temperature tower, calibrating a new filament, exact Bambu preset names, or removing personal data from a 3MF. Not for G-code, sending to a printer, repairing or scaling models, STEP files, general print advice, or Orca, Prusa or Cura projects. Formerly bambu-3mf-builder.
---

# Bambu 3MF builder

Builds a Bambu Studio project file (.3mf) from a TOML job file, and validates 3MF files. The rules come from the published
Bambu Studio source (tag v02.09.02.62), not from guessing. Python 3.9 or newer, standard library only.

The output opens in Studio with every setting as written. It is CI-verified (sliced in real headless Studio), not print-tested
on every printer. Say that to the user if they ask whether a print will work.

## When to use

- The user wants a Studio project file with chosen printer, process, filaments, colors, walls, infill, speeds or temperatures.
- The user wants a temperature tower, a pause at a layer, or a multi-color part built from several STL files.
- The user wants a different layer height (or walls, infill, speed, color) in a z band of one object, for example fine layers for a chamfer or a logo: `[[object.height_range]]` (see `examples/height_ranges.toml`). Heights are mm from the object's bottom.
- The user wants a ready-made calibration temperature tower and has no model: `[temperature_tower] shape = "calibration"` (see `examples/calibration_tower.toml`).
- Claude just designed a part (OpenSCAD, CadQuery) and the user wants to print it: export STL, one file per color, then build.
- The user hand-edited a 3MF or got one from someone else and wants it checked.
- The user has a Studio project (their own or from MakerWorld) and wants a change: presets, colors, settings, plate type, a pause, a filament slot. Use patch mode (below). It does not change the printer: that is done in Bambu Studio.
- The user wants to calibrate a filament. See "Calibrate a new filament" below. The builder makes only the temperature tower; Flow Dynamics, Flow Rate and Max Volumetric Speed are Studio's own tests.
- The user wants to remove personal data from a 3MF before sharing it: `scripts/sanitize_3mf.py`.
- A plate has more colors than the AMS has trays, and one color ends in height before another starts: give each color its own slot, `same_tray_as = N` on the later one, and a `[[layer_gcode]]` pause at the change (references/job-format.md, "Two colors in one AMS tray"; `examples/shared_tray.toml`). Ask for this; never pick which colors share a tray by yourself.

Do not use it to slice, to make G-code, to change a mesh inside an existing project, or for Orca Slicer, Prusa or Cura projects. STEP files are not read: export STL first.

## Steps

1. Ask only what is missing: printer model and nozzle, filament (type and color per slot), build plate, mesh files, and any setting the user cares about.
   A job without `plate_type` is for the Textured PEI plate (bed 55 to 65 C for PLA). On a Cool Plate that is too hot: set `plate_type = "Cool Plate"`.
   Use real preset names. List them with `python3 scripts/build_bambu_3mf.py --list printer|process|filament`
   (add `--printer "<printer>"` for process and filament)
   if the user is unsure (see references/job-format.md for the exact preset rules).
2. Studio version: every file is built for Studio 2.9.2; leave `studio` out. The file also opens in a newer 2.x. If the installed Studio is older or newer (2.9.2.62 and 2.9.2.65 are both supported), the builder still builds and prints a warning: read it to the user. `strict_version = true` (or `--strict-version`) turns this into a stop. The system presets come from the installed Studio (data folder, then the app), else from the bundled copy; the summary names the place. `--profiles DIR` names another folder.
3. Write the job file (references/job-format.md; examples in examples/). One `[[filament]]` per slot, one `[[object]]` per thing
   on the plate, one `[[object.part]]` per mesh. Color parts: one mesh per color, exported from the same drawing; the builder keeps them where they are to
   each other (letters drawn at height 0 end up inside a base that also starts at 0). On Windows the command is `python` or `py`, and a path is `C:/parts/a.stl` or in single quotes.
4. Build: `python3 scripts/build_bambu_3mf.py job.toml --out project.3mf`. The builder checks the job file first and prints every
   problem in it with the key and a fix; problems with the meshes, their places and the supports can come in a second round. Nothing is written until the job is clean.
5. Read the printed summary to the user: the plate type, plates, objects, filament slots, estimated prime tower, warnings.
   If the build prints a `hint:` line, read it to the user. Add the recipe only when the user says yes. Read any recipe note (for example the TPU welds note) to the user. A support recipe is not print-tested: offer one small test print. Never require it.
   Top surface: talk about it when the part is one that people will see and it has a flat top. The build prints a `top:` line for a flat top of 4 cm2 or more; judge from what the
   user said and showed (a sign, a lid, a cover, a gift: yes; a bracket behind a panel, a test piece: no). Then ask one question, one time, in plain words: "People will see the flat
   top. Do you want it smooth, ironed (smoother, but it takes longer), or as it is?" Smooth: `recipe = "smooth-top"`. Ironed: `"ironed-top"` with the user's own tested flow and speed;
   with none, say that the preset's values are used, and offer the test plate `[top_surface_test]` (references/top-surfaces.md). Do not invent values. With `visible-face`, ask only about ironing.
   If the build prints a "Swap plan", read all of it to the user, also the warnings of `--slice-check` about the swap.
   If the build prints a `hint:` line about orientation, read it to the user. Change the job only when the user says yes. The user gives the angle; never pick an angle yourself.
   Strength check: when the person says that the part holds, hangs, clamps or mounts something, or the hint about a tall part came up, and this
   session has an FEA tool, ask one question, one time: "This part carries a load. Do you want a strength check first?"
   Yes: build first if there is no summary file yet, then make the draft FEA job from the print settings (the block under "## Orientation" in `<name>.summary.md`; with an angle from the user, check
   0 deg against that angle). Ask only for what the block does not have: the STEP file, the load, where the part is held, and the limit.
   No: go on as usual (build only if it is not built yet), and do not ask again for that part. No FEA tool in the session: do not offer it; still read the hint line to the user.
   Never start a strength check by yourself. The builder never runs one.
6. Validate when the file was not made by this builder: `python3 scripts/validate_bambu_3mf.py file.3mf`. Exit 0 means no errors. A finding is an error, a warning or a note. `--privacy` adds the personal-data scan.
   Each finding names its rule (references/rules.md).
7. Tell the user to open it in Studio and slice there. Do not claim it was printed.

## Patch an existing Studio project

When the user already has a Studio project and wants a change (a colour, a preset, a setting, the plate type, a pause) and not a new build,
write a job with `patch = "file.3mf"` (references/job-format.md, "Patch mode") and run the same command. The input must be saved by
Studio 2.9.2 (or a newer 2.x, with a warning) with one nozzle. A file of an older Studio (2.8.2 or newer) works in full when that same version is installed
on this computer; else, for 2.8.2 and 2.9.1, only single settings and the plate type can be changed, and the summary says "Partial support": read that line to the user. Anything else is refused with the reason. A sliced file is accepted (its G-code is dropped, with a warning).
Geometry is never changed. A new filament slot can be added (`slot = n + 1`); the last slot can be removed if nothing uses it. The designer's credit
(title, designer, licence) stays, local ids and paths are removed. The printer is not changed (`printer = "..."` is an error): the user does that in Bambu Studio. Print-host settings are blanked and a path in a setting is warned about. A swapped preset drops the designer's changes on that slot (the summary lists them);
`keep_changes = true` keeps them. The output is always a new file; read the summary to the user, including its warnings.

## Calibrate a new filament

The builder makes the temperature tower only; Bambu Studio makes the other calibration prints. Say why a step helps, help the user run it and read the result. Keep this order. Skip a step the user has no reason for.

1. **Temperature.** Why: too hot strings and sags, too cold gives weak layers. When: a new brand or type, and before the other steps. Build `[temperature_tower] shape = "calibration"` (`examples/calibration_tower.toml`). Look at stringing, layer bond, bridges and overhangs on each band. Keep the temperature of the best band: in Studio the user sets Nozzle temperature (and the first layer) on the filament and saves it as a user preset.
2. **Flow Dynamics** (pressure advance, K). Why: without the right K, corners bulge and line starts and ends are thin. When: a filament not made by Bambu, before Flow Rate. Studio: Calibration tab > Flow Dynamics > Manual. Look for the line that is most even from end to end. Keep its K: Studio saves it on the printer, not in a preset, and the user picks it for the AMS slot on the Device page.
3. **Flow Rate.** Why: too much flow gives rough top surfaces, too little gives gaps. When: only if top surfaces look rough or have gaps after steps 1 and 2; usually not needed for Bambu filament, always for foaming filament. Studio: Calibration tab > Flow Rate > Manual, coarse then fine. Look for the smoothest block. Studio saves the result as a user preset (`filament_flow_ratio`).
4. **Max Volumetric Speed.** Why: above what the hotend can melt, walls under-extrude. When: only for fast prints or big nozzles with a filament not made by Bambu. Studio: Calibration tab > Max Volumetric Speed. Look for the height where the wall starts to fail; take 5 to 10 % off for safety. Studio saves a user preset (`filament_max_volumetric_speed`).
5. **Retraction and VFA.** Only for a problem the user can see: stringing that stays with dry filament at the right temperature (keep the shortest clean length, `filament_retraction_length`), or fine vertical ripples on smooth walls (keep a wall speed without them, in the process preset).

- The Calibration tab needs the printer connected in Studio. Retraction and VFA are in the Calibration menu, which Studio shows for a Bambu printer only with Developer mode on (Preferences). That menu saves nothing: the user types the value into the preset.
- `pressure_advance` in a filament preset has no effect on a Bambu printer. Never put a K there, and never guess a K.
- Check the result with `python3 scripts/build_bambu_3mf.py --calib-status "My PLA"` (`--high-flow` for the high-flow nozzle). It compares that one user preset with its system parent and names the next step; read it to the user. A step whose best value equals the system value, or that the user skipped, still shows as the next step. It cannot read the printer, so it only reminds about Flow Dynamics.
- Then name the user preset in the job (`preset = "My PLA"`). The calibration ledger (`spool = "name"`) is deprecated: do not start a new one.

## Rules the builder enforces for you

- Settings go in as Studio names (`wall_loops`, `sparse_infill_density`). A wrong name gets the closest matches.
- Values are checked against the Studio option table: type, range, enum. Per-extruder lists are expanded by the builder.
- Values Studio computes itself (colors, filament ids, flush volumes, preset ids) are refused in `settings`. The builder writes them.
- Parts and the prime tower are checked to be inside the printable area and clear of each other (R37).
- No part may sit on a line the start G-code draws on the plate (R41): the front load line on the P1S and P1P (X 18-240, Y 3-13; Y 3-17 with the 0.6 mm nozzle, Y 2.5-17 with the 0.8), the X1 series (Y 3-14; 3-17 with the 0.6, 2.5-14 with the 0.8) and the A1 (X 108-158, Y 0-3), and on the X1E 0.2/0.6/0.8 also the back-right line (Y 254.5 or more from X 128, or X 252.5 or more from Y 130). The brim and skirt count: give a `position` with the front edge at the back edge of the printer and nozzle's band or more (P1S 0.4: y 13; P1S 0.6: y 17) plus the brim and skirt width (y 18.1 on the P1S 0.4 with a 5 mm brim and the 0.1 mm gap), or let the builder place it; the R41 message names the number. With `auto_brim` (the Studio default) the builder only warns when Studio's brim might reach the line. Other Bambu printers draw their line off the plate: no R41.
- Height ranges are checked against Studio's own limits (R40): layer height inside the nozzle limits, no overlaps, no organic tree supports, and the same layer height and ranges for every object on a plate with a prime tower. When objects need different ones, put them on separate plates.
- With `print_sequence = "by object"` the builder leaves the print head's distance between the parts when they fit (68 mm on the P1S), else it warns. Read that warning to the user: the head can hit a finished part. Pauses and other changes at a height do not run on such a plate with more than one object.
- Support: `recipe = "support-tree"`, `"support-critical"`, `"support-interface"` (set `support_interface_filament`) or `"support-tpu"` (references/job-format.md, "Support recipes"). Soft TPU with a second used filament on a one-nozzle printer is refused (the AMS cannot feed it); print it alone. On the H3C and P3C it is a warning: tell the user to check the tools in Studio, also for a 2.85 mm TPU. The recipe stands at the top of the job, the slot under `[settings]`. Pairs that work are, for example, PLA with Support for PLA, Support for PLA/PETG or PETG; PETG with Support for PLA/PETG or PLA. The full list is in references/job-format.md. It was made for the P1S and counts for every printer; a pair off it is refused in a recipe job. For a CF or GF filament ask whether the nozzle is hardened and set `nozzle_material = "hardened_steel"`, else the build warns. Support gap findings (R42, R43) are warnings: read them to the user.
- Sparse infill is Rectilinear where the preset has Grid (another pattern of the preset, such as gyroid, stays); keep that unless the user asks for a pattern. Friendly names (`walls`, `infill`, `nozzle_temp`, `bed_temp`) are listed in references/job-format.md. With Studio installed, `--slice-check` slices the result and says whether it worked. Every build also writes `<name>.summary.md` next to the 3MF (`--no-summary` skips it); read it to check what was built.
- A job may name the user's own saved Studio preset (process or filament) by name; it is read from the local Studio data folder at run time (`--user-presets DIR`, `BAMBU_STUDIO_USER_DIR`). A process preset must have a parent system preset; a filament preset made from scratch (Studio's "Create Filament") works too. Warn the user that on another computer the file opens as a project preset. Never copy a user preset into the repo or an example.
- The builder adds no account ids, user names or local paths, and the validator warns about a file that has them (R33, with `--privacy`). Text from the job or from a user preset goes in as it is: read that warning to the user.

## Limits

- Large meshes: warning above 2 million triangles, strong warning above 5 million, stop and ask above 10 million. Say the numbers
  to the user and offer to decimate in their CAD tool first. Set `allow_large = true` in the job only after they agree.
- On a printer with two nozzles a setting such as `outer_wall_speed` has one value for both nozzles, in the project and on an object or part.
- The builder writes plates in a grid, one `position` per object if the user wants control. It does not nest.
- Printers with more than one nozzle (H2D) build and validate, but have had fewer real-slicer tests. Say so.

## Files

- `scripts/build_bambu_3mf.py` builds. `scripts/validate_bambu_3mf.py` checks. `scripts/sanitize_3mf.py` strips personal data from a 3MF.
- `references/job-format.md` every job key. `references/multicolor.md` colors, purge, prime tower, pause without AMS. `references/rules.md` every validator rule. `references/studio-format.md` how a Bambu 3MF is laid out.
- `studio/2.9.2.62/` the bundled Bambu presets (`profiles.zip`) and the option table. Do not edit.

## Privacy

Nothing leaves the machine. The scripts make no network calls. Do not paste a user's real 3MF into a public issue: run
`scripts/sanitize_3mf.py in.3mf out.3mf` first.
