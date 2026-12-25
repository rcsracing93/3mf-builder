# Changelog

## 2.3.0 (2026-12-25)

### Added
- Two colors in one AMS tray: `same_tray_as = N` in a `[[filament]]`, with a pause at the height of the change. Each color keeps its own slot, so its purge volumes, temperature and
  flow are its own. The builder checks that the two colors do not overlap in height, writes a swap plan, and with `--slice-check` reads the sliced G-code. The 3MF does not change:
  you pick the same AMS tray for both slots in Studio's send window.
- A warning when a pause names a change of filament and no slot has `same_tray_as`.
- `[top_surface_test]`: a plate of numbered tiles (16 by default: 4 without ironing, 12 with) to find the best top surface for your printer, filament and layer height.
- Recipes `smooth-top` (one sweep over the whole top, no ironing) and `ironed-top` (the same, plus ironing of the last layer; you give the flow and speed).
- A `top:` line in the output when an object has a flat top of 4 cm2 or more and the job does not say how it must look. In Claude, the skill then asks you, if the part is one that people see.
- A page "Top surfaces" (references/top-surfaces.md).

### Changed
- The recipe `visible-face` changes jobs that use it: the top is now one sweep (`globalmonotonicline`) and it no longer irons with a spiral. To iron, write `recipe = ["visible-face", "ironed-top"]`.

## 2.2.1 (2026-12-25)

Thanks to djb-rh for these changes (pull requests #1 and #2).

### Added
- A filament preset that you made in Studio with "Create Filament" can be named in a job. The builder warns that another computer may not list it. A process preset made from scratch is still refused.
- H3C and P3C: filaments that print only with the 2.85 mm TPU tool are accepted (they were refused). The project names that tool as a real Studio save does.
  This is not yet confirmed in the Studio window, and Studio's command line slices them as if they were on the standard nozzle. The builder warns: check the tool in Studio before you print.

### Changed
- H3C and P3C: soft TPU together with another filament is a warning, not a stop, because these printers change tools.

### Fixed
- A saved user preset of Studio 2.9 holds "nil" for a value that you left alone. The builder copied it into the project, and Studio refused the file (exit 238). Now the
  value of the parent preset is written. The validator reports a "nil" in the wrong place as an error (R16).
- The validator no longer refuses Studio's own save of an H3C project with a 2.85 mm TPU (R7).

## 2.2.0 (2026-12-25)

### Changed
- **A job without `plate_type` is now for the Textured PEI plate, not the Cool Plate.** If you print on a Cool Plate, set `plate_type = "Cool Plate"`:
  else the bed is hotter than before (Bambu PLA Basic on a P1S: 35 C becomes 55 C). The summary has the line `Plate: Textured PEI (default)`. When a used
  filament or the printer does not accept that plate, the builder takes the first plate that they all accept, and warns. A job that sets only the bed
  temperature of another plate gets a warning. Patch mode keeps the plate of the file.
- A choice that the builder does not know, or a number outside its range, is a warning, not an error, when the file is from a Studio newer than the
  builder knows. So is a choice that comes from the presets of your own newer Studio. The warning names the setting, the value and the version, and patch mode keeps the
  value as it is. In a file of a supported Studio the same value stays an error, and so does an unknown setting name in a job.
- The prime tower gets its size from the filaments that print on that plate, not from all slots of the job, as in Studio. On a plate that uses
  fewer slots than the job has, the tower can stand in another place, automatic parts can move with it, and a part can stand nearer to it. Fewer jobs stop with "overlaps the prime tower".
- An object's own `layer_height` counts for the size of the tower too: thin layers make it larger, so a part that stands on that larger tower is refused.

- On a plate where no object has a `position`, objects with a brim (`outer_only`, `outer_and_inner`) or a raft stand further apart when there is room: 10.2 mm for two
  brims of 5 mm, not 5 mm. Without room, or with positions that are too near, a warning says how much room is missing; it never stops a build. The validator has the
  same warning, and counts a part's own brim at the prime tower.

### Added
- Bambu Studio 2.9.2.65 is a supported build: its settings and Bambu presets are the same as those of 2.9.2.62. No version warning, also with `strict_version`.
- A height range can set the infill and surface patterns, `ironing_type`, `fuzzy_skin` and the other choices that a part can have.
- New warnings: a setting on an object or part that Studio reads only for the whole print (`enable_prime_tower`, `spiral_mode`, ...); on a printer with two
  nozzles, a filament that prints wider than any single nozzle reaches; a pause, temperature change or G-code at a height on a plate that prints by object
  with more than one object (Studio runs none there); a 3MF mesh with a beam lattice (the struts are not read).

### Fixed
- Printers with two nozzles: the file has purge volumes for both nozzles (it had them for one only, so Studio read wrong amounts), and a setting such as
  `outer_wall_speed` on an object, part or height range counts for both. If you made a file for an H2C, H2D or X2D with an older builder, and it has more than
  one color or such a setting, build it again. The validator names a file with the wrong purge volumes, not one with such a setting.
- 0.8 mm nozzles of the P2S, H2S, H2C, H2D and X2D: the filament presets that also list another kind of nozzle are accepted (more than half were refused).
- The validator no longer warns that a pattern, `ironing_type` or `fuzzy_skin` cannot be set in a height range.
- An object with a raft has no brim in Studio, so that brim no longer stops a job at the load line. The raft itself counts now, as wide as Studio prints it: 3.5 mm
  beyond the part with the preset values. Automatic placement keeps it off the load line when there is room, and a part whose raft lies on the line gets a warning, or is refused where
  2.1.0 refused it. A pause clearly above the top layer of an object with a raft gives a warning: Studio does not pause there.
- Printers with two nozzles: the file names the type of both nozzles now. With one of them only, Studio's command line replaced the purge volumes that a job sets by hand.
- The console shows the bed temperature of each filament. A Studio folder that cannot be read no longer hides the nearest preset names.
- Clearer for printers with two nozzles: a part that is too wide for one nozzle gets a position or a width that works, a job that tries to choose the nozzle
  is told who does, and a filament of another printer brings up the same filament for yours first.
- A mesh in the wrong unit: for a very small one the warning also names meters, one that is more than twice the size of the bed is told to check the
  export, and a part that may fit the bed when it is turned gets the `rotate` line.
- Supports of another material: the refusal names the setting that causes it and the materials that do work (TPU has none), the hint names every line to write, and the
  summary says which slot prints the layers that touch the part. On a printer with two nozzles it also says that Studio chooses the nozzles.
- Patch mode for somebody who has never written a job file: the README has the whole way, a job with only the `patch` line names the printer, slots and colors
  of the file, and missing or curly quotes, a setting in the wrong place, a slot that does not exist and a pause above the model say what to write.
- Clear messages: which plate name is the smooth PEI plate; of two changes at one height, the one that Studio runs; a Windows path in double quotes (`"parts\cube.stl"`); your own presets in patch mode.
- `--help` of `validate_bambu_3mf.py` and `sanitize_3mf.py` ends with exit code 0. A name with three backticks no longer cuts off the block in the summary.

## 2.1.0 (2026-12-24)

### Added
- The FEA handoff block in `summary.md` is there for every object, not only for a turned one. New lines: walls, wall line widths, top and
  bottom layers, infill density and pattern (the object's own final values), and each modifier part with its box and the settings it sets.
  The 3MF does not change.
- The FEA handoff block names each negative part with its box and `removes_material = true`, so a strength check does not count that
  material as solid.
- Patch mode for a project of an older Studio (2.8.2 or newer), when that same version (x.y.z) is installed: it uses that Studio's own
  presets. A setting, value or plate type that the older version does not have is refused by name.
- Partial support in patch mode for a project of Studio 2.8.2 or 2.9.1 when that version is no longer installed. Works: a setting that both
  versions have, with a value that both allow, and the plate type. The file's own list of changed settings gets the new setting and nothing
  else changes; the report says "Partial support". Does not work, and is refused by name: presets, colors, slots, layer G-code, the filament of
  an object, `reset_to_preset`, and a project without such a list. For those, open the project, save it and patch the copy, as before.

### Changed
- The space kept free for the prime tower now has the tower's brim (`prime_tower_brim_width`), and 3.5 mm more width and depth when an object
  on the plate has supports (measured in real slices). Parts without a `position` move clear of it when there is room. A part in the brim
  gets a warning with the distance and, when one fits, a new `position`; it never stops a build. An automatic tower brim (the preset value
  of the H2, A2L and other printers) grows with the height of the print: 0.08 mm for each mm, 8 mm at most, as measured in real slices. New stop,
  because the tower is printed there: with one filament and smooth timelapse or wrapping detection, a part on the tower.

### Fixed
- No more false "overlaps the prime tower" stop on a plate that has no tower: one used color on that plate, by-object printing, or spiral mode.
- 3MF as a mesh: a file in inches, centimeters or another unit put its bodies in the wrong place; a mirrored body was subtracted; a body set to not
  printable was built as a solid; `units = "inch"` scaled an inch file twice. A hole, modifier or support body in such a file became a solid: now the
  builder refuses the file and says what to do. A body that is inside-out is
  turned outward, with a warning. Bodies that touch, and a model part with another file name, are read.
- STL and OBJ files that were refused without need are read: upper case, a byte order mark or a few bytes at the end (STL); tabs, comments and lines
  that go on (OBJ); collapsed triangles. A damaged mesh file is named in the error.
- A modifier part with `filament` now prints in that filament. It was written without it. A modifier without the key keeps the object's filament.
- A filament slot that does not exist is refused in every `*_filament` setting. Studio used another slot without a word. It is a warning when the
  job has one filament, or when the slot is for supports and nothing has supports (`support_*` under `[settings]` is refused, as before).
- An object whose parts together are higher than the printer is refused; so is a too large part whose mesh was first used as a modifier.
- New warnings: a filament that cannot print on the Cool Plate in a job without `plate_type`; a part in the corner that the P1 and X1 keep free.
- The validator reads the plate's own plate type for the bed temperature check, and knows the 3D Effect Plate.
- `filament_dev_*` settings (AMS drying) in a job: every value of the slot is set and listed as changed, so Studio keeps it.
- No false "no part uses this slot" for a slot that only a height range or a `*_filament` setting uses.
- Clear messages: a number that is not a whole number names its key, a control character in a name is refused, and a wrong printer or filament name
  gets suggestions for the right printer ("P1S", "X1C" and the like work as a hint).
- The builder never writes over the job file, a mesh or the ledger. A job next to a mesh `x.3mf`, itself named `x.toml`, replaced the mesh.
- `examples/temperature_tower.toml` and the text about `first_z` were one block off: the block on the plate printed at the preset's temperature.
- A percent sign on a setting in mm was dropped: `layer_height = "50%"` became 50 mm. It is refused, as are `nan`, `inf` and true/false for a number.
- `pause = false` made a pause. A temperature that is not whole, two at one height, empty G-code and a tower without steps are refused.
- New warning: a layer height outside the limits of the printer and nozzle. A layer height of 0 is refused.
- `--list` says when the printer name does not exist, refuses an unknown option, and can stand after the other options. A second file name on the
  command line is refused.
- Patch mode: `reset_to_preset` gave a filament or process made from scratch the values of another preset; a sliced file without models became an
  empty project; a project newer than the installed Studio was patched with the older presets (now with the bundled ones, and a warning);
  `bed_temp` changed the wrong plate type when the plates have their own; a part took a slot that does not exist, and settings that only an object
  or a normal part can have; `reset_to_preset` left a preset stored in the file out of date. A new slot works together with changes of old slots.
- Windows and Linux (tested with fake folders and code pages, not on those systems): names outside the console's code page, job files with a byte
  order mark or in UTF-16, an output file that is open in Studio, a backslash in a path, the privacy cleaner, damaged Studio files, empty
  `APPDATA` and `XDG_CONFIG_HOME`, the Flatpak data folder, and an AppImage of another program taken for Studio.
- The privacy scan finds `D:/...`, `/media/...` and `/run/...` paths too.
- `print_sequence = "by object"`: parts stood 5 mm apart, and the print head needs 60 to 96 mm round a part that is already printed. The builder now
  leaves that distance when the parts fit, else it warns; the validator warns too.
- Two objects with different layer heights on a plate with a prime tower are refused: Studio does not slice that. A pause or temperature change is
  checked against the object's own layer height.
- The prime tower of a plate is sized by the parts on that plate, not by the tallest part of the job. An automatic brim no longer stops a group from
  moving off the tower. Parts that touch at decimal positions are not an overlap.
- New warnings: a brim, skirt or raft over the edge of the plate, and a part in the area that the P2S and H2 keep free for the wrapping detection.
  A raft with a set expansion counts for the start G-code line: a part whose raft lies on it is refused, as with a brim.
- Validator, false errors: the box of a turned part comes from its real shape; `source_in_inches`; Windows line ends in `[Content_Types].xml`; a part
  that is not printed no longer counts as on the prime tower.
- Validator, faults it did not see: a wrong relationship type, broken XML in `slice_info.config`, a filament number that does not exist on a modifier,
  in a `*_filament` setting or in painting, a transform that makes a part flat, two meshes with one id, a plate that names a missing object, a part
  higher than the printer, two parts in the same place, `1_0` or `15%%` as a number.
- The privacy scan reads the project title, and metadata written with a tab or single quotes.
- A job that the last check refused deleted the 3MF of the build before it. The earlier file now stays, and a full disk leaves no partial file.
- The privacy cleaner said "wrote" and left the title and dates in a model with Windows line ends, and did not look at notes or at the G-code of a
  sliced file. It now removes the first and refuses the others. A damaged file or an output that is open in Studio gives a message.
- A full path in `output` no longer becomes the project title (it can hold the user's name). A path in the result of a failed slice check is gone too.
- The validator reports a damaged settings entry and does not crash. A user preset with a byte order mark is read. Studio is found from a 32-bit Python on
  Windows, and the Flatpak presets next to an old `~/.config/BambuStudio`.
- Printers with two nozzles: the room for the prime tower was too small (24 mm in place of 32 mm for two filaments). The builder places the tower, and
  both check it, with Studio's size for two nozzles.
- Validator: an object that is not printed no longer gives errors about its filament; more than 25 warnings are no error; the filament of a height range
  counts for its own object; height ranges that keep the layer height are fine on a plate with a prime tower; a pause on an object with a raft or
  variable layer heights is a warning (the builder warns about the raft too).
- Patch mode: a file with a fault that a patch can repair (a slot number, the prime tower, bed temperature 0, layer heights, the load line) is no longer
  refused before the patch. A slot number and a bed temperature must be repaired by it; one of the others that stays exactly as it was is a warning.
- Patch mode: a pause is checked against the object's own layer height, and `bed_temp` of a slot that prints only supports, walls, painted areas or a
  height range goes to the plate it prints on.
- Infill: a process preset with a pattern other than Grid (the system "High Quality" presets have gyroid, or your own preset) keeps it. The builder wrote
  Rectilinear over it without a word.
- Patch mode: several pauses or temperature changes added to a plate that has some came out in the wrong order, and one at the same height got through.
  A slot that cannot be reset keeps its list of changed settings, and the summary no longer calls a setting kept that the job replaced.
- New warnings: a setting on a part that Studio reads only per object (it does nothing there), and two different changes at one height.
- `recipe = "support-tpu"` works with a blocker or negative part without `filament`. A control character in a text setting is refused by name.
- A height range with `wall_filament`, `sparse_infill_filament` or `solid_infill_filament` counts for the prime tower: a part could be placed on it.
- An automatic part that has to move both sideways and back to clear the prime tower does so, instead of a stop.
- The validator no longer refuses some turned parts that the builder put right behind the load line (rounding).
- The build summary names the prime tower only on plates that have one, and no longer rounds heights to 0.1 mm.
- The stop messages say what works: a part too large for a place beside the tower or behind the load line, one that fits beside the line only, and a
  position too near the edge.
- Mesh files, second look: sound bodies that touch inside one 3MF, OBJ or ASCII STL are no longer refused as not closed. One separate body that is
  inside out is turned outward, with a warning (only a warning when other bodies lie within it). A support blocker or modifier of a Cura project is refused, not printed as a solid. A 3MF build item
  that names a file of its own is read from that file. A model far from the origin (maps, buildings) keeps its detail. OBJ faces with a gap (a U
  shape) are cut into triangles inside the face. The advice about inches for a part that is too large made it larger; it is gone.
- README said that the tower prints about 2 mm lower in Y. It does not: on the P1 and X1 the G-code is 2 mm lower for the tower and the model.
- Validator: no false R3 warning about the AMS drying settings when one filament of the file is a preset made from scratch.
- The FEA handoff block gave the job's layer height for an object with a layer height of its own.
- The installed Studio's version is also read from a `BambuStudio.conf` with a checksum line at its end.

## 2.0.0 (2026-12-23)

Less code: what was not used is gone. Every example that stays builds byte-identical to 2.0.0-alpha.3. The tag v2.0.0-alpha.3 keeps the
old code.

### Added
- `--calib-status "<preset>"`: shows which calibration values (nozzle temperature, flow ratio, max volumetric speed, retraction) one of your
  own Studio filament presets changed against its system parent, and the next calibration step. `--high-flow` reads the values for the
  high-flow nozzle, `--printer` also checks that the preset is made for that printer. Other settings the preset changed are listed by
  name. The Flow Dynamics K is stored on the printer, so it is never shown.
- System presets from your installed Studio: its data folder first, then the app, then the bundled copy. A new or changed Bambu preset
  works without a builder update. The summary names the place and the presets' version. `--profiles DIR` or `BAMBU_STUDIO_PROFILES` names
  another folder, for building, `--list`, `--calib-status`, patch mode and the validator. The Windows and Linux folders are tested with
  fake folders only.
- The calibration tower summary says what to do with the result (two lines, on the console and in the summary file).

- `3mf-builder-skill-slim.zip` in the release, for claude.ai: under 200 files, with all presets, the references and the examples they name. It has no docs, changelog
  or developer scripts.

### Deprecated
- The calibration ledger (`spool = "name"`). It works in this release, with a warning. Save the values in a user filament preset in Studio.
- A ledger that sets `pa` gets a warning: it never had an effect on a Bambu printer.

### Removed
- The calibration prints: `[calibration]` with `type = "flow"`, `"pa"`, `"mvs"` or `"tolerance"`, and their four examples. A job with
  `[calibration]` now stops with one error that names Bambu Studio's Calibration tab. The temperature tower stays
  (`[temperature_tower]`, also with `shape = "calibration"`).
- `--orca-lint`.
- The validator's `--strict` and its finding classes. Each finding now has one level (error, warning or note), as without `--strict`
  before, except: a list that holds only Studio's default no longer counts toward the limit of 25 list problems that turns warnings into an
  error; a support setting the check cannot read (`nan`, `inf`) is an error in every file. A script that passes `--strict` gets exit 2. The `--json` output has no `mode` and no `class` field.
- Validator checks on form only, which Studio loads the same: UUID scheme and object numbering (R22), `requiredextensions` (R21),
  coordinates with more than 9 digits (R24), a thumbnail entry without its picture (R33).
- The printer change in patch mode (`printer = "..."`). Such a job now stops with one error: change the printer in Bambu Studio.
- The developer tools `scripts/gen_version_diff.py` and `scripts/check_options_vs_project.py`.
- `docs/examples.md` and `docs/gallery/`, with the scripts that made them. `docs/support-matrix.md` stays and is edited by hand.

- The bundled profiles and option tables of Studio 2.8.2 and 2.9.1. The builder has one Studio version, 2.9.2, and builds every file for it.
  Its profiles are one file, `studio/2.9.2.62/profiles.zip`.

### Changed
- An installed Studio older than 2.9.2 is a warning, not a stop. That Studio ignores the settings that are new in 2.9.2 (seam headroom, color
  penetration, the 3D Effect Plate, purge volumes above 900 mm3); the warning names those the job sets (a job that pins
  `studio = "2.9.2"` gets no warning, as before). Way around: update Studio to 2.9.2, or keep 2.0.0-alpha.3, which stops such a job when it has
  no `studio` line.
- `--slice-check` always fails with an installed Studio 2.8.x, because its command line refuses a 2.9 file. Way around: update Studio, open the
  file in the Studio app, or keep 2.0.0-alpha.3.
- A job that pins `studio = "2.9.2"` on a computer with an older Studio takes that Studio's presets, not the 2.9.2 set, without a warning. A
  preset that is new in 2.9.2 is not found. Way around: `--profiles <skill folder>/studio/2.9.2.62/profiles.zip`.
- No file is built for exactly 2.8.2 or 2.9.1 any more: a job that pins `studio = "2.8.2"` or `"2.9.1"` builds for 2.9.2 with a
  warning (`strict_version = true`: an error). Way around: use 2.0.0-alpha.3, or open and save the project in Studio 2.9.2.
- The validator reads a file saved by an older 2.x (2.8.2 or newer) with the 2.9.2 tables. What only the version explains (a newer key that
  is missing, another preset value) is a warning.
- Patch mode needs a project saved by Studio 2.9.2 or newer. An older project is refused: open it in Studio 2.9.2, save it and patch that file.
- Patch mode checks less after writing: no byte comparison of the entries it copied and no strict comparison with the input. It still
  checks that only what you asked for changed and that the file has no error, and now also that Studio keeps the settings you asked for.
- The load-line check (R41) uses the printer's nozzle offset. On the P1 and X1 printers the line lies 2 mm further back on the plate than the
  check assumed: on a P1S with the 0.4 mm nozzle a part must now start at y 13, not y 11, and a crowded
  plate moves back 2 mm more. So the deepest grid is 2 mm shorter: 243 mm on that printer, 245 mm before. Files for other printers do not change.
  A project with a part in those 2 mm is also refused as patch input. Way around: move the part 2 mm to the back.
- A preset whose path in `BBL.json` leaves the profiles folder or zip is not read: a job that uses it stops with the reason. A preset file that cannot be read stops the build as before, and
  the message now gives the way out (start Studio once, or `--profiles` with the bundled presets).
- Python 3.9 or newer (before: 3.8).
- The validator now warns (R21) when the objects of the model and of `model_settings.config` do not match, when a component is not an object,
  and when an object has no components.
- `--list` lists the presets that a build would use; `--studio` is ignored there.
- `build_bambu_3mf.py` refuses an option it does not know when it builds or patches (exit 2) and writes no file. Before, it ignored the
  option and built the job.
- `--help` and `-h` work anywhere on the `build_bambu_3mf.py` command line: they print the help and build nothing.
- The warning for a turned part that stands on an edge or a point now says "Almost no bed contact: the print will likely fail". The old
  text said that Studio refuses the slice; real Studio slices such a part.

### Tests and CI
- Tests that only compared the wording of the docs are gone.
- CI runs Python 3.9 and the newest Python (before: 3.8 to 3.12). The real-Studio check runs 2.9.2.62 and 2.9.1.70, both on files built for 2.9.2. New: one PLA
  job each for the P2S, H2C, H3C, P3C and H2D. The mutation check runs only when the workflow is started by hand.
- The real-Studio check records two results without grading them, and prints them as RECORDED: T6 (plain against `--uptodate`) in Studio 2.9.1, and T5
  (written settings against the G-code) for those five printers.
- The support checks on sliced G-code look at the right place: they now use the printer's `extruder_offset` (2 mm in Y on the P1S).
- Two orientation probe jobs have known T7 and T16 results in the real-Studio tests. Only the exact known failure passes. One known
  Studio log line (ZFiller) is ignored in `orient_p6` only.

## 2.0.0-alpha.3 (2026-12-18)

An alpha: orientation. Built and checked by the tests; real Bambu Studio slices of turned parts run in CI. No turned part is
print-tested. A small test print is offered, never required.

### Orientation
- New key `rotate = [x, y, z]` on `[[object]]`: degrees, X first, then Y, then Z, about the plate axes. The builder turns the mesh, so
  the file holds the turned mesh and Studio shows rotation 0. All parts of the object turn together. The size check, the layout, R37,
  R41, height ranges and layer G-code use the turned object. See references/job-format.md, "Orientation (`rotate`)".
- Refused: a bad value, `rotate` on a part, `rotate` with `[temperature_tower]`, `rotate` in a patch job, a turned object that does not
  fit the printer (the message names the turn).
- Warnings (never a stop), for turned objects only: a part that stands on an edge or a point (Studio can refuse the slice, or the part can
  tip), and a turned part with overhangs while support is off.
- One `hint:` line for a tall thin part in a job without `rotate`: what a pull across layers keeps for its filament (maker tests, with
  sources in `scripts/bambu3mf/data/strength.json`), and the lay-down turn. It changes nothing. `rotate = [0, 0, 0]` silences it.
- The summary names the turn and the size before it; `summary.md` gets "## Orientation" with an FEA handoff block per turned object
  (the print Z axis in the source mesh frame). The builder never runs FEA.

### Tests and CI
- The test graders (`tests/harness.py` part ranges, `tests/support_check.py` faces) turn source meshes the same way.
- CI slices four turned jobs (`tests/jobs/orient_p1.toml`, `orient_p5.toml`, `orient_p5b.toml`, `orient_p6.toml`) on every Studio row,
  built for that row's Studio, in a RECORD-only step: the G-code is graded after the run, and a failed check there does not fail the row.

### Files
- Every 2.0.0-alpha.2 example builds byte-identical to 2.0.0-alpha.2. A job without `rotate` takes no new path.
- New example `examples/orient_bevel.toml`, with the meshes `examples/data/bevel20.stl`, `ell.stl` and `arm.stl`.

### Known limit
- In every multi-filament job the real prime tower body starts about 2 mm below the written y, and its first 6 layers are about 3 mm
  wider per side (tower brim). With supports the body can be 3 mm deeper (k = 2). The R37 box does not cover this yet. Keep parts
  about 6 mm clear of the tower until the next release.

## 2.0.0-alpha.2 (2026-12-17)

An alpha: support recipes and support checks. Built and checked by the tests and by real Bambu Studio slices in CI; no support recipe
is print-tested. A small test print is offered, never required.

### Support recipes
- Four recipes turn support on with values from Bambu's presets and Studio's own support table: `support-tree`, `support-critical`,
  `support-interface` (a second filament prints only the interface layers, zero top gap) and `support-tpu` (soft TPU alone, with the
  note that TPU on TPU welds). One support recipe per job; it goes with a setting recipe such as `visible-face`. See
  references/job-format.md, "Support recipes".
- The interface pair must be on the builder's P1S list (PLA with Support for PLA, Support for PLA/PETG or PETG; PETG with Support for
  PLA/PETG or PLA). A refused pair names its reason. Without a recipe, an unlisted pair is a warning and the file is kept.
- A `hint:` line names `support-interface` when a job with support on already has a fitting pair. It changes nothing.

### New checks
- Soft TPU (`filament_type` TPU) with a second used filament on a one-nozzle printer stops the build in every job: the AMS cannot
  feed it.
- An abrasive filament (CF, GF, or a hardened-nozzle filament) gives a lint warning unless the job says
  `nozzle_material = "hardened_steel"`. It never stops a build.
- Validator R42 (support materials) and R43 (support gaps: a gap Studio rounds to whole layers, a top gap 0 that fuses, a bottom gap 0
  that prints as the top gap). Both are warnings (class KEEP); `--strict` makes them errors.
- Lint rule 7: `support_bottom_z_distance = 0` with a top gap above 0 prints as the top gap in every Studio from 2.8.2 to 2.9.2
  build 65, not as "no gap" (measured in real G-code). A top gap 0 with tree support notes that Studio prints tree hybrid.

### Tests and CI
- A support G-code grader (`tests/support_check.py`, G1-G6) runs in the real-slicer tests, in `forward_check.py` (new `--jobs` for job
  files outside examples/) and in CI for four probe jobs; CI slices on Linux Bambu Studio 2.9.2.65 too (the slice checks; no mutation or round-trip steps).

### Files
- Every 2.0.0-alpha.1 example builds byte-identical to 2.0.0-alpha.1.
- New examples `examples/support_tree.toml` and `examples/support_interface.toml`, with the mesh `examples/data/shelf.stl`.

### Known limit
- On a job with 2 or more filaments and supports on, Studio's prime tower can be 1.5 to 6.5 mm larger than the space the builder keeps
  free for it (seen on probe support_t2). Keep parts a little away from the tower area; the fix is planned for 2.0.0-alpha.3.

## 2.0.0-alpha.1 (2026-12-15)

An alpha: a rename and bug fixes. Built and checked by the tests; nothing here is print-tested.

### Renamed to 3mf-builder
- The skill, the plugin, the marketplace, the release zips (`3mf-builder-skill.zip`, `3mf-builder-plugin.zip`) and the GitHub
  repository are now named 3mf-builder (formerly bambu-3mf-builder). The old GitHub address redirects to the new one.
- `marketplace.json` maps the old plugin name to the new one (`renames`). The skill description ends "Formerly
  bambu-3mf-builder." for one release, so a request that names the old skill still finds it.
- 1.x users: see "Upgrade from 1.x" in the README (Claude Code: remove the old marketplace, add the new one, install
  `3mf-builder@3mf-builder`; Claude app: delete the old skill and upload the new zip). The old slash name stops working.
- The Python package keeps its name (`bambu3mf`).

### Two-nozzle printers
- The builder puts every filament on nozzle 1, so a filament must now have nozzle 1's active variant. On the X2D (nozzle 1
  "Direct Drive Standard", nozzle 2 "Bowden Standard") a filament with only "Bowden Standard" built and now stops at build
  time. No vendored filament preset that built before is refused.
- The validator (R7) checks each filament against the active variant of the nozzle its `filament_map` entry names: an error on
  nozzle 1, a warning on nozzle 2 (no real Studio file with a filament on nozzle 2 is checked yet).

### Bug fixes
- R3: a filament slot whose preset has no parent (skipped) is rebuilt from another slot's preset, which may have another
  number of extruder variants. The other filaments then got a false R3; each filament's own block is now compared.

### Files
- Every 1.5.3 example builds byte-identical to 1.5.3.
- New example `examples/p1s_generic_pla.toml`: one Generic PLA on the P1S, opened and sliced in real Bambu Studio 2.9.2.

## 1.5.3 (2026-12-14)

Built and checked by the tests; the examples are sliced in a real Bambu Studio by CI. The new H2C, H2D, H2D Pro, H3C and P3C
jobs are built and checked by the validator, not sliced here. Nothing here is print-tested.

### Plain PLA on the H2C, H2D, H2D Pro, H3C and P3C
- A one-filament job with the printer's own "Bambu PLA Basic" preset stopped with "has 3 extruder variants, the printer has 7"
  (45 of the 48 printer, nozzle and Studio version pairs). Bambu's filament presets for these printers list fewer extruder
  variants than the printer. A filament now keeps its own variants when each one is a variant the printer has; a variant the
  printer does not have is an error that names it and the filament.
- So the Bambu TPU 85A, Bambu TPU 95A and Generic TPU presets for the H2D now stop at build time on the H2D 0.8 (they list the
  TPU High Flow and E3D High Flow variants). 1.5.2 built that file and its own validator rejected it.
- A filament must also have the variant the printer prints with (`extruder_type` and `nozzle_volume_type`, "Direct Drive
  Standard" in every vendored printer), and when it lists as many variants as the printer, in the printer's order; the
  builder and the validator (R7) check the same. So the TPU 2.85 mm presets for the H3C and P3C (only "Direct Drive TPU285")
  and Bambu TPU 85A for the H2D 0.4 and H2D Pro 0.4 (only "Direct Drive TPU High Flow") stop at build time: this tool writes
  the printer's Standard nozzle.
- The Generic presets with one variant (Generic PLA, PETG, ABS and others) now build on the P1S, X1 Carbon and X1E; 1.5.2
  refused them for the variant count.
- Two-nozzle printers (H2C, H2D, H2D Pro): `extruder_nozzle_stats` has one entry per nozzle, from the printer preset's
  `default_nozzle_volume_type` ("Standard" when the preset has none).
- The validator reads the same layout (R3, R6, R7), the load simulation (S1) and the flush volumes read each filament's own
  block.
- Patch mode (`patch_slots`, a printer change) still refuses a preset with another variant count.

### Bug fixes
- R41: a start G-code line whose moves cannot be read no longer drops every box of that printer. The other lines are still
  checked, and the builder and the validator warn "R41 not checked for the <line> on the <printer>"; when the job stops for
  another error, the stop message carries that warning too.
- Calibration plates on the X1E 0.2, 0.6 and 0.8 keep the back-right line, plus the brim and skirt, out of their rows (with a
  skirt round the whole plate, the whole plate stays inside the line's inner corner). They keep 1 mm beyond the brim and skirt,
  not 5.
- A part over both strips of the X1E back-right line gets one R41 message (or one auto_brim warning) with both conditions
  (back edge and right edge).
- The R6 message names each filament's own variant count.

### Files
- Every example builds byte-identical to 1.5.2.

## 1.5.2 (2026-12-13)

Built and checked by the tests; the examples are sliced in a real Bambu Studio by CI. The new printer checks and the X1 fix are
built and checked, not sliced. Nothing here is print-tested.

### Nozzle load line (rule R41): every Bambu printer that draws one on the plate
- R41 now covers the P1P, the X1, X1 Carbon and X1E, the A1, and the P1S with the 0.8 mm nozzle (1.5.1 found no line for
  the P1S 0.8). The lines are read from the vendored start G-code with fixed patterns, one per kind of line; when a pattern's
  moves are not as expected, that printer gets no box at all and no error. The P1S 0.2, 0.4 and 0.6 boxes are as in 1.5.1.
- X1, X1 Carbon, X1E: X 18 to 240, Y 1 to 12 (Y 1 to 15 with the 0.6 mm nozzle, Y 0.5 to 12 with the 0.8). The X1 and X1 Carbon
  draw a load line and a final purge line there; the X1E 0.4 too; the X1E 0.2 and 0.8 reach Y 12 with the calibration lines.
  Lines drawn only when a calibration runs count.
- X1E with the 0.2, 0.6 or 0.8 mm nozzle: also the line along the back and right edges (X 128 to 253 at Y 252.5 to 253, X 252.5
  to 253 at Y 128 to 253). A part there is an error; automatic placement does not move it.
- A1: the flow-calibration line with its wipe, X 108 to 158, Y 0 to 3.
- Not checked: the A1 mini, A2L, H2C, H2D, H2D Pro, H2S, H3C, P2S, P3C and X2D draw their line off the plate or in a firmware
  macro; the A1's in-place purge at the back is not a line.
- Messages name the printer.
- A skirt counts the larger of the object's and the process `initial_layer_line_width` (1.5.1 used the object's own).

### Bug fixes
- Every job on the plain Bambu Lab X1 (not the X1 Carbon) stopped with a Python error: its preset writes one setting as a list.
  It builds now. A preset number or yes/no value the builder cannot read, or a list where one value belongs, is an error that
  names the setting and the preset.
- An automatic group on the X1E is not moved behind the front line when that would put it on the back-right line.

### Files
- Every example builds byte-identical to 1.5.1.

## 1.5.1 (2026-12-13)

### P1S nozzle load line (rule R41)
- R41 counts the brim and skirt. A part with an outer brim (`outer_only`, `outer_and_inner`, `brim_ears`) needs
  `brim_object_gap` + `brim_width` more room; a skirt needs `skirt_distance` + `skirt_loops` x `initial_layer_line_width`.
  An object's own brim setting wins over the process value; for the skirt the larger of the object and the process value
  counts.
- With `auto_brim` (the Studio default) there is no error; the builder warns when the part plus the possible brim reaches
  the band. The validator does not report `auto_brim`.
- The P1S calibration grids start at y 16, so with `auto_brim` they show this warning. `brim_type = "no_brim"` in
  `[settings]` removes it.
- The automatic move behind the band no longer lands on a positioned part or the prime tower; R41 says so instead.
- The calibration grid with a brim on the 0.6 mm nozzle clears the band: it starts at 15 mm, or at the band plus the
  brim and skirt when that is more.

### Files
- Every example builds byte-identical to 1.5.0.

## 1.5.0 (2026-12-12)

Everything here is validated (built, checked and sliced in a real Bambu Studio), not print-tested.

### Calibration temperature tower: Bambu Studio's shape
- The tower now has the shape of Bambu Studio's own temperature tower, redrawn by the builder from measurements (no mesh is
  copied; NOTICE credits Bambu Studio and gaaZolee's tower it derives from).
- 10 mm bands (was 8 mm), 44.5 x 10 mm footprint, no base plate: band 1 stands on the bed. Up to 15 bands (was 20).
- Each band: a stepped overhang on the left (60, 45, 30 and 25 degrees from horizontal); a slot open front and back whose
  bridge runs from 30 mm at the front to 15 mm at the back under a 0.8 mm roof; a 7 mm round hole with a stringing cone in it;
  a rounded right end; 0.4 mm grooves at the band joints. The two pins and the thin fin are gone.
- The temperature numbers (our 7-segment digits) sit in the lower middle of the front face. Any range and step still works.
- Temperature changes are on the first layer of each band (z 10.2, 20.2, ... with 0.2 mm layers).
- The brim for warping materials, the scarf-seam and extra-wall settings and "your [settings] win" are as in 1.4.0.
- `rotate = 90`, `180` or `270` turns the tower counter-clockwise (seen from above); the numbers then face the right, the back
  or the left. Default 0.

### P1S nozzle load line (rule R41)
- The P1S start G-code draws a load line along the front of the bed before the first layer: X 18 to 240, Y 1 to 11 (Y 1 to 15
  with the 0.6 mm nozzle). A part that reaches into it is an error in the builder and in the validator. Automatic placement
  moves a crowded plate behind the line. The band is read from the vendored start G-code; P1S only in this release.

### CI
- The Studio workflow uploads the G-code that the Linux Studio sliced for every example (kept 14 days) next to the reports;
  upload-artifact is pinned to a commit hash.

### Files
- Tower files differ from 1.4.0. Every other example builds byte-identical to 1.4.0.

## 1.4.0 (2026-11-29)

Everything here is validated (built, checked and sliced in a real Bambu Studio), not print-tested.

### Calibration temperature tower
- The bridge in each band is 15 mm (was 10 mm).
- A third overhang step at 20 degrees from horizontal (70 degrees from vertical), after the 45 and 30 degree steps.
- A 1.5 mm thin fin in each band, beside the two stringing pins.
- The footprint is 42.2 x 20 mm (was 35.2 x 20 mm). Band height (8 mm), the labels and the temperature changes are the same.
- Scarf seam and "alternate extra wall" are turned off for the tower object.
- A 5 mm outer brim for warping filament types (ABS, ASA, PC, PA, PPA, PPS and the listed CF and GF types). The gap is 0.1 mm, and
  0.25 mm for PETG-CF. The summary names the brim.
- A setting that the job sets in `[settings]` wins.
- Tower files differ from 1.3.0. Every other example builds byte-identical to 1.3.0.

## 1.3.0 (2026-11-27)

Everything here is validated (built, checked and sliced in a real Bambu Studio), not print-tested.

### A new Studio release never stops a build
- With `studio = "auto"` and a Studio newer than the newest supported version, the file is built for the newest supported version with a
  warning. Studio opens an older 2.x project with all settings. A newer major version gets a stronger warning and an automatic slice check.
  If the installed version cannot be read, the build uses the newest supported version with a warning.
  `strict_version = true` or `--strict-version` keeps the old stop.
- Patch mode and the validator accept files from a newer 2.x, with warnings for settings they do not know.

### Bambu Studio 2.9.2
- Supported versions: 2.8.2.61, 2.9.1.70 and 2.9.2.62. Files built for 2.8.2 and 2.9.1 are byte-identical to 1.2.0.
- 2.9.2 rules: nozzle temperature minimum 165 °C, the 3D Effect Plate, the Engineering Plate for Bambu PLA Basic, Matte and Silk+.
- A setting that only a newer supported version has gives "needs Studio X or newer" on an older one.

### New 2.9.2 functions
- `seam_headroom` (Studio's embedded seam headroom; an object setting).
- `color_penetration_cross_parts`. It acts only on color painted in Studio, so it does not change jobs that use one part per color.
- Manual purge matrix: `purge = { "1>2" = 450 }`, 0 to 900 mm3 (2.8.2, 2.9.1) or 0 to 2000 mm3 (2.9.2). Other pairs keep the automatic values.
- `plate_type = "3D Effect Plate"` with its bed temperatures, in builds and in patch mode.
- `--slice-check` shows the print time per plate and the grams and metres per filament, in the console and in the summary file.

### Calibration prints
- `[calibration] type = "flow"`, `"pa"`, `"mvs"` or `"tolerance"`: the builder makes the objects, with each value engraved 0.5 mm deep on
  a top face. Flow: pads with their own flow ratio. Pressure advance: a tower with an `M900 K` line per band. Max volumetric speed: a tube
  with a faster outer wall per band. Tolerance: square pegs and holes with labelled clearances.
- Calibration ledger: a `calibration.toml` with your measured values per spool, and `[[filament]] spool = "name"` to use them. The values
  become changed settings, and the summary names them.

### Other
- Setting recipes: `recipe = "visible-face"`, `"strong"` or `"fast-draft"` set a documented group of Studio settings. Your own settings win.
- PETG brim lint: a warning when PETG prints with a brim gap under 0.2 mm.
- `--orca-lint` lists the settings of a job that OrcaSlicer drops or renames, with the place in the Orca source. It writes nothing.
- The README starts with what the skill does and a table of examples.

### Install
- The README now says: the skill is not in Anthropic's plugin directory, so a search in Claude finds nothing. The marketplace commands
  work only in Claude Code (`/plugin ...` in a session, or `claude plugin ...` in a terminal). In the Claude app, upload the skill zip.

## 1.2.0 (2026-11-21)

### Height ranges (variable layer height)
- New `[[object.height_range]]` in a job: a layer height for a band of one object, for example 0.12 mm for a chamfer at the bottom and
  0.08 mm for a logo at the top, with the process layer height everywhere else. A band can also have its own walls, infill, speeds and
  other part settings, and its own filament (a color band). This is Studio's "height range modifier".
- The builder refuses what Studio would drop or not slice: overlapping bands, a layer height outside the nozzle's limits, bands with
  organic tree supports, and different bands for objects that share a plate with a prime tower.
- New validator rule R40 checks the height ranges of any 3MF, including files saved by Studio or edited by hand.
- Patch mode keeps the height ranges of the file it changes.
- The summary lists each band.
- New example: `examples/height_ranges.toml`.

### Docs
- The guide says that filament numbers in a project do not need to match your AMS slots: Studio matches them when you print.

## 1.1.1 (2026-11-17)

### Calibration tower
- Stronger tower that does not break off the plate or snap when you take it off: base 2 mm thick and wider, body 14 mm deep (was 10), a 4 mm wall under the overhang, 1.2 mm roof.
- The two stringing pins are now side by side across the tower, so you can see the strings between them from the front. Pins are 3 mm wide.

## 1.1.0 (2026-11-16)

First public release. Supports Bambu Studio 2.8.2.61 and 2.9.1.70.

### Build
- Job file (TOML) to a Bambu Studio project 3MF. Printer, process and filament presets come from Bambu's own profiles for the pinned Studio version; every setting is checked against Studio's option table.
- Exact preset names; a near miss fails with the closest names. `--list printer|process|filament` shows the selectable names.
- Friendly setting names (`walls`, `infill`, `nozzle_temp`, `bed_temp`, ...), listed in `references/job-format.md`.
- Multi-color projects with Studio's automatic purge volumes, several plates, modifier, negative and support parts, per-object and per-part settings.
- Layer pauses, temperature changes and temperature towers. `shape = "calibration"` makes a labeled calibration tower: one band per temperature, each with an overhang, a bridge and stringing pins.
- The prime tower footprint is reserved and checked.
- Your own saved Studio presets can be used as a base. Only the named preset file is read, at run time; the 3MF records its parent preset the way Studio does.
- Sparse infill defaults to Rectilinear instead of Grid (a job can set any pattern).
- A summary file `<name>.summary.md` next to every 3MF: presets, colors, temperatures, overrides, layer G-code and warnings. `--no-summary` turns it off.
- Settings lint (warnings only): temperatures outside the filament's range, chamber temperature on a printer without chamber control, inlays thinner than one layer.
- `--slice-check` slices the built file in your installed Bambu Studio and reports print time and filament per plate (Linux and macOS).

### Validate
- 39 format rules and 6 untrusted-input guards, each traced to the Bambu Studio source (`references/rules.md`).
- Modes: default (errors only for what Studio rejects or misreads), `--strict`, and `--privacy` (personal-data scan, never an error). `--json` output.
- Reads both forms Studio writes: the normal project file and File > Export > Export Generic 3MF.

### Patch an existing project
- `patch = "file.3mf"` changes a Studio 2.8.2 or 2.9.1 project and writes a new file: process and filament presets, colors, settings (project, object, part), filament per object or part, plate type, pauses, temperature changes and custom layer G-code.
- Add a filament slot, or remove the last one when nothing uses it.
- Change the printer between printers with the same bed: X1 Carbon, X1, X1E, P1S and P1P, and A1 and P2S. Presets follow the same match Studio makes when you pick another printer.
- The designer's changes on a swapped preset are dropped and listed; `keep_changes = true` keeps them.
- The designer's credit stays (title, designer, licence, description). Only local data is removed: local user ids, print-host settings and absolute paths.
- Every entry the job does not touch keeps its exact bytes. The output is read back and checked before it replaces anything.

### Privacy
- The builder writes no account ids, user names or local paths. `scripts/sanitize_3mf.py` cleans a file before you share it.

### Tests
- Unit tests, plus real headless Bambu Studio slicing and save round trips for both versions. Sliced and checked by Studio, not print-tested on every printer (`docs/support-matrix.md`).

### Install
- Claude Code: `/plugin marketplace add rcsracing93/bambu-3mf-builder`, or download the skill or plugin zip from the release.
