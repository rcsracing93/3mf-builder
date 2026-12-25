"""Studio version policy: which supported version a job builds for, and what to tell the user (1.3.0 forward-compatible mode).

A new Studio release must never stop a user's build before the builder is updated. Studio opens a project saved by an older 2.x
release with its full config; only a file with a HIGHER MAJOR version than the app loads as geometry only (Plater.cpp, load_files,
Studio 2.9.2: "file_version.maj() > app_version.maj()"). So a file built for the newest supported 2.x opens in any newer 2.x with
every setting.

choose(requested, detected, supported, strict) -> Choice
  requested  "auto" or a supported tag (already resolved from the aliases)
  detected   installed Studio version text ("2.9.2.62") or None
  supported  the supported tags, oldest first
  strict     True keeps the 1.2.0 hard stop for any installed version that is not supported exactly
"""

NEWER_2X = ("Built for Studio {built}. Your Studio is {installed}. Studio opens this as an older project and keeps all settings. "
            "A builder update may follow.")
NEWER_MAJOR = ("Built for Studio {built}. Your Studio is {installed}, a newer MAJOR version. Studio {major}.x may open a {built_major}.x "
               "project as geometry only and drop its settings. Check the settings after you open the file. A builder update is needed "
               "for full support.")
OLDER = ("Built for Studio {built}. Your Studio is {installed}, which is older. It can warn about a newer file and ignore settings it does "
         "not know. Update Studio if a setting is missing after you open the file.")
IGNORES = " Studio {installed} ignores: {names}."
# Options that came with 2.9.2 (tests/harness.py has its own copy, tests/test_ci_workflows.py compares the two)
NEW_IN_292 = {"cross_part_color_penetration", "effect_plate_temp", "effect_plate_temp_initial_layer", "filament_dev_value_count",
              "process_nozzle_diameter_mode", "project_support_bottom_z_distance", "project_support_top_z_distance", "seam_embedded_headroom"}
OLDEST_FILE = (2, 8, 2)
# Builds whose option table and Bambu presets were compared with a bundled version and are the same: supported, with that version's tables
SAME_TABLES = {"2.9.2.65": "2.9.2.62"}
UNREADABLE = "Could not read the installed Studio version ({text}). Built for Studio {built}."

# Limits that were wider before 2.9.2 (from the option tables of 2.8.2 and 2.9.1): a value inside them is right in an older file.
_T = (0, 1500)
OLDER_RANGES = {"nozzle_temperature": _T, "nozzle_temperature_initial_layer": _T, "nozzle_temperature_range_low": _T,
                "nozzle_temperature_range_high": _T, "filament_flush_temp": _T, "filament_flush_temp_fast": _T,
                "standby_temperature_delta": (-1500, 1500)}

# What a version brought, from the option tables of 2.8.2.61, 2.9.1.70 and 2.9.2.62: settings, and values of settings that were there before.
# shortcut: a version between two of these counts as the older one, so patch mode can refuse a setting that it has
ADDED_IN = {(2, 9, 1): frozenset("""
ams_nozzle_idx aux_fan_independent_control aux_fan_standard_side close_optional_fan_first_x_layers conformal_hub_radius conformal_infill
conformal_link_flip_layers conformal_link_keep_layers conformal_pole conformal_ray_count conformal_stagger default_wipe_tower_pos
extruder_nozzle_diameter extruder_nozzle_slot filament_diameter_map filament_idle_travel_cooling_enabled filament_pre_heating_enabled
filament_prime_tower_speed_factor_curve filament_retract_length_toolchange filament_retract_restart_extra_toolchange fins_extrude_safe_temp
first_x_layer_optional_fan_speed handle_hotend_as_extruder hotend_cooling_rate_on_rack initial_layer_infill_line_width min_temperature_when_ec
modifier_ignore_infill multi_nozzle_diameter_mode optional_cooling_fan_speed optional_fan_full_speed_layer periodic_modifier
periodic_modifier_apply_layers periodic_modifier_skip_layers prime_tower_acceleration prime_tower_feedrate_factor prime_tower_ironing_speed
prime_tower_line_ironing prime_tower_line_width prime_tower_ramming_line_width prime_tower_side_scrape prime_tower_side_scrape_along_length
prime_tower_side_scrape_face prime_tower_side_scrape_height prime_tower_side_scrape_length prime_tower_side_scrape_point_spacing
prime_tower_side_scrape_speed prime_tower_side_scrape_wall_gap prime_tower_tail_slowdown_volume prime_tower_tail_speed_factor
prime_tower_wipe_distance prime_tower_wipe_speed printer_nozzle_diameter_mode sub_top_surface_pattern sync_auxiliary_fan_to_second_fan
tree_support_tip_diameter
""".split()), (2, 9, 2): frozenset("""
cross_part_color_penetration effect_plate_temp effect_plate_temp_initial_layer filament_dev_value_count process_nozzle_diameter_mode
project_support_bottom_z_distance project_support_top_z_distance seam_embedded_headroom
""".split())}
TABLES_READ = {(2, 8, 2), (2, 9, 1)}                        # the older versions whose own option table was read for the lists here
VALUES_ADDED_IN = {(2, 9, 1): {"globalmonotonicline", "ironingarchimedeanspiral", "TPU285"}, (2, 9, 2): {"3D Effect Plate"}}


def not_in_older(v, key, value):
    """Why Studio v (x, y, z) has no such setting or does not allow this value of it (text), or None. The value has passed today's table."""
    name = "Studio %s does not" % ".".join(str(x) for x in v)
    for new in sorted(ADDED_IN):
        if v < new:
            if key in ADDED_IN[new]:
                return "%s have the setting %s (it came with %s)." % (name, key, ".".join(str(x) for x in new))
            if value in VALUES_ADDED_IN[new]:
                return "%s know the value %r of %s (it came with %s)." % (name, value, key, ".".join(str(x) for x in new))
    if v < (2, 9, 1) and ((key == "line_width" and not value.endswith("%") and float(value) > 10) or (key == "top_solid_infill_flow_ratio" and value == "nil")):
        return "%s allow %s for %s%s." % (name, value, key, " (its highest value is 10)" if key == "line_width" else "")
    return None


class VersionError(Exception):
    pass


class Choice:
    def __init__(self, version, note=None, warning=None, auto_slice_check=False, mode="exact"):
        self.version = version                    # the supported tag the build uses
        self.note = note                          # plain information ("no Studio found")
        self.warning = warning                    # shown in the console and the summary file
        self.auto_slice_check = auto_slice_check  # newer major: run --slice-check when Studio is found
        self.mode = mode                          # exact | none | newer | newer-major | older | pinned | unreadable


def vtuple(text):
    """'2.9.2.62' -> (2, 9, 2, 62); None for anything that is not 4 dotted numbers."""
    try:
        parts = tuple(int(x) for x in str(text).strip().split("."))
    except (ValueError, AttributeError):
        return None
    return parts if len(parts) == 4 else None


def builds(supported):
    """The supported builds as text, with those that have the same tables."""
    return ", ".join(sorted({*supported, *SAME_TABLES}))


def _strict_stop(detected, supported):
    return VersionError("Installed Bambu Studio is %s. Supported: %s. Set studio = \"%s\" in the job, or update an older Studio." % (
        detected, builds(supported), "\" or \"".join(".".join(s.split(".")[:3]) for s in supported)))


def choose(requested, detected, supported, strict=False):
    supported = tuple(supported)
    newest = supported[-1]
    if requested != "auto":
        # a pinned version always builds; the installed Studio does not matter
        return Choice(requested, mode="pinned")
    if not detected:
        return Choice(newest, note="No Bambu Studio found on this computer; building for the newest supported version (%s)." % newest,
                      mode="none")
    same = SAME_TABLES.get(detected, detected)
    if same in supported:
        return Choice(same)
    d = vtuple(detected)
    if strict:
        raise _strict_stop(detected, supported)
    if d is None:
        return Choice(newest, warning=UNREADABLE.format(text=detected, built=newest), mode="unreadable")
    n = vtuple(newest)
    if d[0] > n[0]:
        return Choice(newest, warning=NEWER_MAJOR.format(built=newest, installed=detected, major=d[0], built_major=n[0]),
                      auto_slice_check=True, mode="newer-major")
    if d > n:
        return Choice(newest, warning=NEWER_2X.format(built=newest, installed=detected), mode="newer")
    return Choice(newest, warning=OLDER.format(built=newest, installed=detected), mode="older")


def file_choice(file_version, supported):
    """The validator: the supported tag whose tables apply to a file saved by Studio file_version.
    Returns (tag, kind) with kind exact | build (same x.y.z, other build) | newer (newer 2.x) | older (2.8.2 or later) | None when no
    tables apply. 2.8.2 is the oldest file format this builder was checked against (tests/data)."""
    supported = tuple(supported)
    same = SAME_TABLES.get(file_version, file_version)
    if same in supported:
        return same, "exact"
    v = vtuple(file_version)
    if v is None:
        return None, None
    same = [s for s in supported if vtuple(s)[:3] == v[:3]]
    if same:
        return same[0], "build"
    newest = vtuple(supported[-1])
    if v[0] == newest[0] and v > newest:
        return supported[-1], "newer"
    if v[0] == newest[0] and v[:3] >= OLDEST_FILE:
        return supported[-1], "older"
    return None, None
