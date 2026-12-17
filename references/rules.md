# Validator rules

`python3 scripts/validate_bambu_3mf.py file.3mf [--json] [--strict] [--privacy]` exits 0 when there are no errors, 1 when there are, 2 on bad usage.
The flags may come before or after the file.
Every finding names its rule. Rules were derived from the Bambu Studio source and checked against real Studio saves.
The rules that depend on a table (R3 to R17) use the vendored option table of the Studio version in the file.

## Modes

Every finding has a class. The mode decides the level of each class. A finding never gets a higher level than its rule gives it below.

| Class | Meaning | default | `--strict` |
|---|---|---|---|
| LOAD | Studio rejects the file or misreads it | error | error |
| CHANGE | Studio accepts the file and changes a value when it loads it | warning | error |
| KEEP | Studio uses it as it is, but the print may differ (sunk part, open mesh) | warning | error |
| FORM | Not what Studio writes, but it loads the same | not reported | error |
| PRIVACY | Personal data in the file (rule R33) | only with `--privacy`: warning | only with `--privacy`: warning |
| SKIPPED | A rule group did not run (unsupported Studio version, multi-nozzle printer) | warning | warning |
| TOOL | A limit of this tool | note | note |

`--strict` is the v1.0 behaviour: every class except PRIVACY, SKIPPED and TOOL is an error. PRIVACY findings never change the exit code.
A finding that is not listed in `scripts/bambu3mf/modes.py` is LOAD. `--json` prints one object:
`{"mode", "studio_version", "tables_applied", "findings": [{"rule", "class", "level", "where", "message"}]}`.
`tables_applied` is false when the Studio version in the file has no option table, so the table rules did not run.
The Level column below is the strict level.

| Rule | What is checked | Level |
|---|---|---|
| R1 | Application is BambuStudio-<version> | error |
| R2 | BambuStudio:3mfVersion is 1 | error |
| R3 | Every setting that differs from the system preset is listed in different_settings_to_system. A slot with a user preset is compared with the parent that `inherits_group` names for it; a slot with no parent is skipped (R10 note), never the whole file. A key is reported once (S1 does not repeat it) | error (warning in default mode, class CHANGE: the Studio app resets it) |
| R4 | filament_colour is a list of #RRGGBB, at least one | error |
| R5 | Per-filament lists have exactly n entries (the mixed-color lazy lists `filament_mixed_*` may have 1..n; real Studio saves write them that way). A short list gives the missing filaments filament 1's value | error |
| R6 | Per-filament, per-extruder lists have one entry for each filament's own variants: as many entries as `filament_extruder_variant` (n x the printer's variants up to 1.5.2; from 1.5.3 a filament may have fewer, H2D 0.4 PLA: 3 of 7) | error |
| R7 | `filament_self_index` holds, in order, one block per filament as long as its own variants in `filament_extruder_variant`; each variant is one the printer has (`printer_extruder_variant`), in the printer's order when there are as many, and one of them is the variant the printer prints with (`extruder_type` + `nozzle_volume_type`, e.g. "Direct Drive Standard"; not checked in a file without `extruder_type`) (1.5.3), on the nozzle `filament_map` names (2.0.0-alpha.1; nozzle 2 or later: a warning, not proven against a real Studio file) | error / warning |
| R8 | Variant-stride lists have the right length | error |
| R9 | printer_model is a Bambu printer | error |
| R10 | Preset names exist, are not base templates, and are made for the printer | error / warning |
| R11 | `different_settings_to_system` and `inherits_group` each may be absent (Studio writes a list only if one entry is not empty; absent = all entries empty). A list that is present has n + 2 entries; Studio pads or cuts a wrong length with "", which loses the printer entry | error |
| R12 | filament_ids has n entries and matches the presets | error |
| R13 | All project options of this Studio version are present | error |
| R14 | flush_volumes_matrix and flush_volumes_vector have the right size, diagonal 0 | error |
| R15 | project_settings is a JSON object of strings and lists of strings, `from` is `project`, name is `project_settings`, version matches the Application; every setting of this Studio version is present (a missing one gets the system preset value in the Studio app and the built-in default in the command-line slicer; the keys real saves leave out are allowed) | error (warning in default mode, class CHANGE) |
| R16 | Every key exists in the version's option table with the right shape, enum value and range. Another build of a covered version (same major.minor.patch, for example 2.8.2.60) uses the tables of the covered build, with one warning, and a key those tables do not know is a warning. A file from a newer 2.x than the newest supported version is checked against the rules of the newest supported version, with one note; a key those tables do not know (in the project settings or as an object or part override) is a warning. Any other version skips the table rules with one warning (`tables_applied` false). A printer with several nozzles skips the list-size, preset-difference and load-simulation rules with one warning | error / warning |
| R17 | Bed type exists, printable_area is a point list, per-plate wipe tower lists have one entry per plate | error |
| R18 | [Content_Types].xml is complete | error |
| R19 | _rels/.rels points to existing parts | error |
| R20 | Every sub-model is listed in `3D/_rels/3dmodel.model.rels`, none in the root `.rels`; every component path exists in the archive | error |
| R21 | Root model has the Production Extension namespace and `requiredextensions="p"`; each object has components whose ids match `model_settings.config` | error |
| R22 | Object ids are unique; UUIDs and counters follow Studio's scheme | error / warning |
| R23 | Build items refer to objects, carry a 12-number transform and printable flag, lie on the plate | error |
| R24 | Meshes: numeric finite vertices, integer triangle indices in range, closed manifold surface, positive volume, mesh type matches the part subtype; more than 9 significant digits is a warning | error / warning |
| R25 | XML is well-formed; model_settings.config is present | error |
| R26 | Part ids match mesh ids; subtypes are valid | error |
| R27 | Extruder numbers are filament slots 1..n | error |
| R28 | Per-object and per-part overrides are valid settings. A numeric vector is written with `,` between the slots (`200,nil`; `nil` is legal for a nullable option), a string vector with `;`; each slot is checked | error |
| R29 | Modifier, negative and support parts have a normal part to act on | error |
| R30 | Plates are numbered 1, 2, 3 in order; `filament_maps` has n entries; each instance has its ids; `identify_id` is a unique positive integer; instances match the build items | error |
| R31 | Object, part and plate names contain none of `< > : / \ ? * "` or the pipe character | error |
| R32 | custom_gcode_per_layer.xml: every layer has a valid `type` (0-5), `extra`, `extruder` and `color`; `top_z` is finite, on a real layer top and below the model top; `mode` is valid; `plate_info id` is a real plate | error |
| R33 | No account ids, user names, e-mail addresses, IP addresses, absolute paths, print host fields or ZIP extra fields; no reference to a file outside the archive. A version number such as 99.0.0.0 is not an IP address | error |
| R34 | `filament_sequence.json` comes after `model_settings.config` in the archive (both versions read it in ZIP order when opening a project) | error |
| R35 | Variant lists are never written short (1 entry where more are needed). Both versions resize a short variant vector by copying the first value. In a key that is not in different_settings_to_system the Studio app replaces the whole key with the system preset value (class CHANGE, as for R5, R6, R8) | error |
| R36 | Multi-extruder lists have one entry per nozzle: `extruder_type`, `extruder_nozzle_stats`, `filament_map`. **Known gap:** the tower reach box per nozzle is not checked (needs H2D evidence). The checks above run, and are tested with a two-nozzle config | error |
| R37 | Only a plate that has a prime tower (GLCanvas3D.cpp 2.8.2 :3906, 2.9.1 :4149: more than one used filament - parts, painted areas, support and support-interface filaments, tool changes - or smooth timelapse or wrapping detection, even with an empty exclude area; no tower in spiral mode, `Print::has_wipe_tower`; no tower on a "by object" plate, plate metadata `print_sequence` else the config value, with other than one printable instance, GLCanvas3D.cpp 2.8.2 :3887, 2.9.1 :4130). On such a plate the tower must be clear of every part. The saved position is used (Studio moves it inside the plate on load: a saved tower that sticks out is class CHANGE, and the overlap test uses the moved tower); the position Studio derives itself is used only when the file has no entry for the plate. A saved position that overruns by 1 mm or less is a warning in strict mode | error / warning |
| R38 | `print_extruder_variant`, `print_extruder_id`, `printer_extruder_variant`, `printer_extruder_id` and `filament_extruder_variant` equal the system preset values; otherwise Studio resets the listed per-extruder overrides in the slots that differ | error |
| R39 | a filament the plate prints with has a bed temperature above 0 for the file's `curr_bed_type` (`cool_plate_temp`, `textured_plate_temp`, ...); otherwise Studio refuses to slice (`Print::validate`: "Plate %d: %s does not support filament %s") | error |
| R40 | `layer_config_ranges.xml` (height ranges) is Studio's form: `<objects><object id><range min_z max_z><option opt_key>`; `id` is the object's 1-based place in the model (build order, bbs_3mf.cpp); every range has `layer_height` (Slicing.cpp reads it unchecked); options are `layer_height`, `extruder` (0..n) or a part setting (PrintRegionConfig), with valid values; ranges do not overlap (CHANGE: Studio trims them) and start below the object top (a range past the top is a warning); the layer height is inside the nozzle limits (CHANGE: Studio drops the object's ranges, `nozzle_range_reset`); no ranges with organic tree supports (Print.cpp); on a plate with a prime tower every object has the same ranges (Print.cpp, "same layer heights"); a range filament counts as a used filament for R37 | error / warning |
| R41 | No printable part reaches into a line the printer's start G-code draws on the plate before the first layer (1.5.0 P1S; from 1.5.2 every Bambu printer that draws one). The boxes are read from the file's `machine_start_gcode` by fixed patterns, each anchored to its start move (the load line, the X1 final purge line, the X1 calibration lines, the X1E back-right line, the A1 flow-calibration line); when an anchor is there but its moves do not match exactly (a line that goes on after its last move, a relative or arc move in a calibration block), that line gets no box and the other lines keep theirs (1.5.3; 1.5.2 dropped every box of that printer); the builder and the validator warn "R41 not checked for the <line> on the <printer>". Lines drawn only when a calibration runs count; in a calibration block every X and Y of a straight move counts, travel moves too. Boxes (X, Y in mm): P1S and P1P: X 18..240, Y 1..11 (0.2, 0.4 mm nozzle), Y 1..15 (0.6), Y 0.5..15 (0.8; 1.5.1 had none); X1, X1 Carbon, X1E 0.4: X 18..240, Y 1..12 (0.2, 0.4), Y 1..15 (0.6), Y 0.5..12 (0.8); X1E 0.2, 0.6, 0.8: the same front box (Y 1..12, 1..15, 0.5..12; on the 0.2 and 0.8 the Y 12 comes from the calibration lines, as they have no final purge line) plus the back-right line X 128..253, Y 252.5..253 and X 252.5..253, Y 128..253; A1 (every nozzle): the flow-calibration line X 108..158, Y 0..3 (to X 153, then its wipe to X 158; centre Y 1 plus its 4 mm width). Not checked, no R41: A1 mini, A2L, H2C, H2D, H2D Pro, H2S, H3C, P2S, P3C, X2D - the start G-code draws the line off the plate or in a firmware macro; also not checked: the A1's in-place purge at nominal X 128, Y 254 (not a line, and Y is not homed when it runs). Messages name the printer. The builder refuses such a part. Automatic placement moves only behind the front box, and not when that would put the group on the X1E back-right line; a part on the X1E back-right line is an error, never moved; a part over both of its strips gets one message with both conditions (back edge and right edge, 1.5.3). From 1.5.1 a part counts with its brim and skirt: an outer brim (`outer_only`, `outer_and_inner`, `brim_ears`) adds `brim_object_gap` + `brim_width`; `inner_only` and `no_brim` add 0; a skirt (`skirt_loops` above 0) adds `skirt_distance` + `skirt_loops` x `initial_layer_line_width`; a skirt round the whole plate (`skirt_per_object` 0) lies outside the brims and uses the process values; an object's own `skirt_per_object` 0 does not remove that object's skirt. An object's own brim setting wins over the process value; for the skirt the larger of the object and the process value of `skirt_loops`, `skirt_distance` and (from 1.5.2) `initial_layer_line_width` counts (0 counts as 2 x the nozzle diameter). A skirt round the whole plate is named after the part nearest the line: the front-most for the front box, the back-most or the right-most for the X1E back-right line. With `auto_brim` (the Studio default) there is no error: the builder warns when the part plus the possible brim (`brim_object_gap` + `brim_width`) reaches the band, and the validator does not report `auto_brim`. Automatic placement moves a crowded plate behind the band plus the brim and skirt when it fits, but not onto a positioned part or the prime tower (R41 then says so). Calibration grids start at 15 mm, or at the band plus the brim and skirt when that is more; from 1.5.3 they also keep the X1E back-right line plus the brim and skirt out of their rows. A part that only touches the band is fine | error |
| R42 | Support materials, per plate, on the objects R37 counts (2.0.0-alpha.2). (1) On a printer with one nozzle, a plate that prints with 2 or more filaments may not use soft TPU (`filament_type` TPU; TPU for AMS is `TPU-AMS`): the AMS cannot feed it [W8, W9]. Every one-nozzle printer counts as an AMS printer. (2) For each object with support (`enable_support`, raft or enforced layers; the object's own value wins): the support interface filament does not also print a part of the object. (3) Each (part filament, support interface filament) pair and each (part filament, support base filament) pair is on the builder's P1S list in `support_recipes.json` (references/job-format.md, "Support recipes"); a pair that is not on the builder's P1S list is a finding; with `support_interface_not_for_body` off the interface filament is checked as a base too. Same material is always allowed (a `-CF` or `-GF` type counts as its base: PLA-CF and PLA are the same); a refused pair names the reason. Materials: Bambu support filaments by `filament_ids`, then PVA, then any other support filament (`filament_is_support`), then `filament_type`. The file holds no recipe name and no nozzle material, so neither is checked | warning (class KEEP); the builder refuses the build for a support recipe job and for soft TPU in every job |
| R43 | Support gaps, per object with support (2.0.0-alpha.2). (1) When Studio rounds support gaps to whole layers (the prime tower is on, which turns `independent_support_layer_height` off, PrintConfig.cpp `normalize_fdm_2`; or that key is off; the rounding is in Slicing.cpp), a top, bottom or raft contact gap above 0 that is not a whole number of layers of the object's `layer_height` (and of each height range's) gets the gap it prints as. With a top gap of 0 Studio prints the bottom and raft gaps at 0 too, so only the top gap is checked then. (2) Top gap 0 when the support interface is the part's own material (or there is none): the support fuses to the part. (3) `support_bottom_z_distance` 0 with a top gap above 0 is "no gap" only when sliced in Studio 2.9.2 build 65 or newer; older versions use the top gap (Slicing.cpp, `<= 0` up to 2.9.2.62) | warning (class KEEP); the builder prints (1) and (2) as warnings and leaves (3) to lint rule 7 |

## Guards (untrusted input)

The validator opens files from strangers, so it limits what it will read.

| Guard | What is checked |
|---|---|
| G1 | Archive is a readable ZIP, no encrypted entries |
| G2 | Entry count is within the limit |
| G3 | Entry names are safe (no absolute path, backslash, .. or duplicates) |
| G4 | Compression ratio above 1000:1 for an entry over 1 MiB, or total uncompressed size above 6 GiB. The validator stops reading the archive when G1, G3 or G4 fires |
| G5 | Entry size and vertex count are within limits |
| G6 | No DOCTYPE or ENTITY anywhere in any XML entry, sub-models included |
