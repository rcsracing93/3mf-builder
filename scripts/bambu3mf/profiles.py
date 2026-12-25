"""Profile resolver for Bambu's system presets: the installed Studio's, else the bundled copy (use()). One place per run, never mixed.
Two numbers: the option table (STUDIO_VERSIONS) decides the keys and the 3MF version; the version in BBL.json only names the presets.

Follows PresetBundle::load_vendor_configs_from_json (Studio 2.8.2 to 2.9.2):
  1. start from the parent preset (`inherits`), fully resolved; no parent = nothing (defaults are
     filled in later by the config builder from options.json),
  2. apply each `include` template, only the keys whose value differs from the default,
  3. apply the preset's own keys (whole-value replace; a "nil" slot stays "nil").
Keys that are not Studio options are dropped (Preset::remove_invalid_keys).
"""
import collections
import difflib
import json
import os
import re
import unicodedata
import zipfile
import zlib

from . import studio_detect, userpresets
from .serialize import nil_allowed

STUDIO_VERSIONS = ("2.9.2.62",)          # one bundled option table and profile set; a new Studio release replaces it
KINDS = ("machine", "process", "filament")
# Studio 2.9.2 Tab.cpp TabPrintLayer: the height-range tab shows layer_height and PrintRegionConfig less cross_part_color_penetration.
RANGE_EXCLUDED = {"cross_part_color_penetration"}
# Studio 2.9.2 Tab.cpp TabPrintPart::toggle_options: shown only when every selected volume is a model part (not a modifier).
MODEL_PART_ONLY = {"cross_part_color_penetration"}
# Studio 2.9.2 PrintConfig.hpp (PrintObjectConfig, not PrintRegionConfig): Studio reads these per object. A part or a height range cannot set them.
OBJECT_ONLY = {"seam_embedded_headroom"}


META_KEYS = {"type", "name", "inherits", "include", "from", "instantiation", "setting_id",
             "filament_id", "description", "version", "alias", "renamed_from"}


# Keys every root preset file holds that are not settings of its own kind; not reported as ignored
ROOT_FILE_KEYS = {"filament_settings_id", "print_settings_id", "compatible_prints", "compatible_prints_condition"}


class ProfileError(Exception):
    pass


def studio_root():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "studio"))


_ZIPS = {}


def read_profile(where, rel):
    """The bytes of one profile file. where: a profiles folder, or a zip with the same layout (the bundled copy)."""
    if "\\" in rel or ":" in rel or ".." in rel.split("/"):          # rel comes from BBL.json; "\\" and ":" lead out on Windows
        raise ValueError("path leaves the profiles folder: %r" % rel)
    if not where.lower().endswith(".zip"):
        with open(os.path.join(where, *rel.split("/")), "rb") as f:
            return f.read()
    if where not in _ZIPS:
        _ZIPS[where] = zipfile.ZipFile(where)
    return _ZIPS[where].read(rel)


# what a missing or damaged folder, zip or file raises
BROKEN = (OSError, ValueError, KeyError, EOFError, NotImplementedError, zipfile.BadZipFile, zlib.error)


def _read_table(where, rel):
    d = json.loads(read_profile(where, rel).decode("utf-8"))
    if not isinstance(d, dict):
        raise ValueError("it does not hold a JSON object")
    return d


ENV_VAR = "BAMBU_STUDIO_PROFILES"
BUNDLED = "the bundled copy"
# keys in Bambu's own 2.9.2 presets that Studio 2.9.2 has no option for (it drops them too)
KNOWN_DROPPED = {"deretract_speed_extruder_change", "extruder_clearance_radius", "extruder_height_gap", "unprintable_filament_types",
                 "filament_extruder_id", "filament_support_printable", "adaptive_layer_height", "filament_contact_safe", "filament_emission_safe",
                 "filament_ingredients_safe", "filament_long_retractions_when_ec", "filament_retraction_distances_when_ec",
                 "layer_time_smoothing", "layer_time_smoothing_threshold", "only_one_wall_top", "wall_infill_order"}
Source = collections.namedtuple("Source", "path version label")
_source = None


def _works(path, label):
    """The Source for this place, or None: BBL.json must list presets, and the first printer's file must be there (a copy that stopped halfway)."""
    try:
        d = _read_table(path, "BBL.json")
        for kind in KINDS:
            lst = d.get(kind + "_list")
            if not isinstance(lst, list) or not all(isinstance(i, dict) and isinstance(i.get("name"), str) and isinstance(i.get("sub_path"), str) for i in lst):
                return None
        if not d["machine_list"]:
            return None
        _read_table(path, "BBL/" + d["machine_list"][0]["sub_path"])
    except BROKEN:
        return None
    return Source(path, str(d.get("version", "?")), label)


def use(given=None):
    """Choose the presets for this run: `given` (--profiles), BAMBU_STUDIO_PROFILES, the installed Studio, the bundled copy. A place the user
    named must work; an installed one that does not is skipped."""
    global _source
    for path, label in ((given, "--profiles"), (os.environ.get(ENV_VAR) or None, ENV_VAR)):
        if path is not None:
            _source = _works(os.path.abspath(os.path.expanduser(path)), label) if path else None
            if _source is None:
                raise ProfileError("%s %r holds no Bambu system presets (a folder or zip with BBL.json, which lists the printers, and BBL/)" % (label, path))
            return _source
    for path, label in studio_detect.profile_roots():
        _source = _works(path, label)
        if _source:
            return _source
    return use_bundled()


def use_bundled():
    global _source
    path = os.path.join(studio_root(), STUDIO_VERSIONS[-1], "profiles.zip")
    _source = _works(path, BUNDLED)
    if _source is None:
        raise ProfileError("the bundled presets cannot be read: %s" % path)
    return _source


def source():
    """The presets of this run."""
    return _source or use()


def use_argv(argv):
    """Take --profiles DIR out of a command line and choose the presets. Returns the other arguments."""
    given = None
    if "--profiles" in argv:
        i = argv.index("--profiles")
        if i + 1 >= len(argv):
            raise ProfileError("--profiles needs a folder with Bambu system presets")
        given, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    use(given)
    return argv


class ProfileSet:
    def __init__(self, version, root=None):
        if version not in STUDIO_VERSIONS:
            raise ProfileError("Studio version %r is not supported. Supported: %s" % (version, ", ".join(STUDIO_VERSIONS)))
        self.version = version
        base = os.path.join(root or studio_root(), version)
        self.source = source()
        self.dir = self.source.path
        with open(os.path.join(base, "options.json"), encoding="utf-8") as f:
            opts = json.load(f)
        self.options = {o["key"]: o for o in opts["options"]}
        self.project_options = set(opts["project_options"])
        self.region_options = set(opts.get("region_options") or [])   # PrintRegionConfig: what a part or a height range may set
        self.object_options = set(opts.get("object_options") or [])   # PrintObjectConfig: what an object may set and a part may not
        self.range_options = self.region_options - RANGE_EXCLUDED      # a height range: PrintRegionConfig less the excluded keys
        self.tag_version = opts["studio_tag"].lstrip("v")
        self.defaults = {o["key"]: o["default"] for o in opts["options"]}
        self.valid_keys = set(self.defaults)
        self._index = {k: {} for k in KINDS}      # kind -> name -> relative path
        root_json = json.loads(read_profile(self.dir, "BBL.json").decode("utf-8"))
        for kind in KINDS:
            for item in root_json.get("%s_list" % kind, []):
                self._index[kind][item["name"]] = item["sub_path"]
        self._file_cache = {}
        self._cache = {}
        self.user_enabled = False        # off unless the builder turns it on: the validator never reads the Studio data folder
        self.user_override = None
        self.printer = None              # the job's printer, once it is known to exist: suggest() names its presets first

    def misplaced(self, keys, part):
        """Texts for the settings that an object (part False) or a part may carry and that Studio does not read there."""
        whole = sorted(k for k in keys if k not in self.region_options and k not in self.object_options)
        alone = sorted(k for k in keys if part and k in self.object_options and k not in OBJECT_ONLY)      # OBJECT_ONLY is an error of its own
        return ["Studio reads %s %s, so it changes nothing here. Set it in %s[settings]" % (", ".join(ks), how, at) for ks, how, at in (
            (whole, "for the whole print, not per %s" % ("part" if part else "object"), ""),
            (alone, "per object, not per part", "[object.settings] or ")) if ks]

    def source_line(self):
        return "Profiles %s from %s" % (self.source.version, self.source.label)

    def left_out(self, names):
        """A warning for what these (kind, name) presets hold that the option table does not know (a newer Studio's presets), or None."""
        gone, odd = set(), set()
        for kind, name in names:
            cfg, meta = self.resolve(kind, name)
            if meta.get("root"):                             # No system parent to look at
                continue
            if meta.get("user"):
                cfg, meta = self.resolve(kind, meta["parent"])
            gone |= set(meta["dropped"])
            for k, v in cfg.items():
                o = self.options[k]                          # a number setting can have a list too (suggestions; other numbers are fine)
                known = (o.get("enum_keys") or o.get("enum_values")) if o["type"] in ("coEnum", "coEnums") else None
                odd |= {"%s = %s" % (k, x) for x in (v if isinstance(v, list) else [v]) if known and x not in known and x != "nil"}
        gone, out = sorted(gone - KNOWN_DROPPED), []
        if gone:
            out.append("%d setting(s) of the system presets were left out, because this builder does not know them: %s." % (len(gone), ", ".join(gone)))
        if odd:
            out.append("%d value(s) of the system presets are not known to this builder: %s." % (len(odd), ", ".join(sorted(odd))))
        return " ".join(out + ["(%s) A builder update may follow." % self.source_line()]) if out else None

    # ---- lookup -------------------------------------------------------------------------
    def names(self, kind, instantiated_only=True):
        out = []
        for name in self._index[kind]:
            if not instantiated_only or self._load_file(kind, name).get("instantiation") == "true":
                out.append(name)
        return sorted(out)

    @property
    def bed_types(self):
        o = self.options["curr_bed_type"]
        return list(o.get("enum_values") or o.get("enum_keys") or [])

    def missing_plates(self, printer):
        """The plate types that this printer does not have (not_support_bed_type in the file of its model, by the names Studio shows). None: not known."""
        try:
            model = self.resolve("machine", printer)[0].get("printer_model")
            sub = next(m["sub_path"] for m in _read_table(self.dir, "BBL.json").get("machine_model_list", []) if m.get("name") == model)
            names = _read_table(self.dir, "BBL/" + sub).get("not_support_bed_type") or ""
            return {x.split(" / ")[-1].strip() for x in names.split(";")} & set(self.bed_types)       # "Smooth PEI Plate / High Temp Plate"
        except BROKEN + (ProfileError, StopIteration, AttributeError, TypeError):
            return None

    def compatible(self, kind, printer, like=None):
        """Names of selectable presets made for this printer (optionally close to a given name)."""
        out = []
        for n in self.names(kind):
            cfg, _m = self.resolve(kind, n)
            cp = cfg.get("compatible_printers")
            if cp and printer in cp:
                out.append(n)
        if like:
            ranked = sorted(((self._near(like, x), x) for x in out), reverse=True)
            return [x for (material, _whole), x in ranked if material >= 0.4][:8] or difflib.get_close_matches(like, out, n=8, cutoff=0.4) or out
        return out

    @staticmethod
    def _near(name, x):
        """How near two preset names are: the material first ("Bambu PLA Basic" of "... @BBL H2D"), then the whole name."""
        return difflib.SequenceMatcher(None, name.split(" @")[0], x.split(" @")[0]).ratio(), difflib.SequenceMatcher(None, name, x).ratio()

    def user_compat_note(self, kind, name, printer):
        """Extra text for a "not made for" error on a user preset: Studio judges a user preset by its parent's list
        (Preset.cpp is_compatible_with_printer; the file stores compatible_printers only if the user changed it)."""
        try:
            _cfg, meta = self.resolve(kind, name)
        except ProfileError:
            return ""
        if not meta.get("user"):
            return ""
        if meta.get("root"):                                   # No parent, the file's own list decides
            return (" %r is your user preset, made from scratch: its own compatible_printers list decides, and %r is not in it. "
                    "In Studio, edit the preset and tick this printer, or make the filament again for it." % (name, printer))
        parent = meta.get("parent", "")
        pcfg, _m = self.resolve(kind, parent)
        made = [x for x in self.compatible(kind, printer) if x != parent]
        same = [x for x in made if x.split(" @")[0] == parent.split(" @")[0]]
        return (" %r is your user preset. Its parent %r is made for %s in Studio %s, so Studio also hides it when %r is selected. "
                "A preset saved in an older Studio can have a parent that no longer covers your printer. "
                "Fix: in Studio select %r, pick %s, set your values, and Save As a new preset name." % (
                    name, parent, ", ".join(pcfg.get("compatible_printers") or []) or "no printer", self.version, printer,
                    printer, repr(same[0]) if same else "a system preset made for it"))

    @staticmethod
    def _squash(name):
        """Name with case, spaces and invisible characters removed. Used only to explain a miss, never to match."""
        s = unicodedata.normalize("NFKC", name)
        return "".join(c for c in s.casefold() if not c.isspace() and unicodedata.category(c) != "Cf")

    def suggest(self, kind, name, n=3):
        """The n closest selectable preset names. A name that differs only in case or spaces comes first, then the presets made for the job's
        printer. A printer can be asked for by its short name: P1S, X1C, "P2S 0.6"."""
        if not isinstance(name, str):
            return []
        names = self.names(kind)
        sq = self._squash(name)
        same = [x for x in names if self._squash(x) == sq]
        if kind == "machine":
            name = re.sub(r"(?i)\bX1C\b", "X1 Carbon", name.strip())
            name = name if name.lower().startswith("bambu") else "Bambu Lab " + name
            if "nozzle" not in name.lower():
                name += " nozzle" if re.search(r"\d\.\d$", name) else " 0.4 nozzle"
            same += [x for x in names if self._squash(x) == self._squash(name) and x not in same]
        elif self.printer:
            made = sorted(((self._near(name, x), x) for x in self.compatible(kind, self.printer) if x not in same), reverse=True)
            same += [x for (material, _whole), x in made[:n] if material >= 0.6]
        rest = difflib.get_close_matches(name, [x for x in names if x not in same], n=n, cutoff=0.5)
        return (same + rest)[:n]

    def _miss_note(self, kind, name, hint):
        if hint and self._squash(hint[0]) == self._squash(name):
            why = "only case, spaces or hidden characters differ" if name.isascii() else "only case, spaces or non-ASCII characters differ"
            return " Names are exact, including case and spaces (%s from %r)." % (why, hint[0])
        return " Names must match exactly, including case and spaces." if hint else ""

    def _load_file(self, kind, name):
        key = (kind, name)
        if key not in self._file_cache:
            sub = self._index[kind].get(name)
            if sub is None:
                hint = self.suggest(kind, name) if kind in self._index else []
                raise ProfileError("No %s preset named %r in Studio %s%s.%s%s" % (
                    kind, name, self.version, "" if self.source.label == BUNDLED else " (%s)" % self.source_line(), self._miss_note(kind, name, hint),
                    (" Closest: " + "; ".join(hint)) if hint else ""))
            try:
                data = _read_table(self.dir, "BBL/" + sub)
            except BROKEN as e:
                way_out = "" if self.source.label == BUNDLED else ". %s --profiles \"%s\" to use the bundled presets" % (
                    "Start Bambu Studio once to repair it, or pass" if self.source.label == "the Studio data folder" else "Pass",
                    os.path.join(studio_root(), self.version, "profiles.zip"))
                raise ProfileError("The %s preset %r is listed in the presets of %s (%s), but its file cannot be read: %s%s" % (
                    kind, name, self.source.label, self.dir, e, way_out))
            self._file_cache[key] = self._aux_fan_fallback(data)
        return self._file_cache[key]

    # Studio 2.9.1 and newer (Config.cpp, s_aux_fan_standard_to_optional_keys, applied to every config level as it loads):
    # the optional auxiliary fan has no entry in any profile, so a level that sets the standard fan key and not the
    # optional one gets the optional key with the same value.
    AUX_FAN_KEYS = (("additional_cooling_fan_speed", "optional_cooling_fan_speed"),
                    ("close_additional_fan_first_x_layers", "close_optional_fan_first_x_layers"),
                    ("first_x_layer_fan_speed", "first_x_layer_optional_fan_speed"),
                    ("additional_fan_full_speed_layer", "optional_fan_full_speed_layer"))

    def _aux_fan_fallback(self, data):
        for std, opt in self.AUX_FAN_KEYS:
            if opt in self.defaults and std in data and opt not in data:
                data = dict(data)
                data[opt] = data[std]
        return data

    # ---- user presets ----------------------------------------------------------
    def enable_user_presets(self, override=None):
        """Let resolve() fall back to the user's own Studio preset file when a name is not a system preset."""
        self.user_enabled = True
        self.user_override = override

    USER_KINDS = {"filament": "filament", "process": "print"}      # kind -> option owner

    def _resolve_user(self, kind, name, sys_err):
        """A user preset: its parent system preset fully resolved, the file's own keys on top (PresetCollection::load_presets).
        meta gets user = True and parent = the system preset named by the file's "inherits"."""
        def fail(why):
            raise ProfileError("%s. As a user preset it cannot be used: %s" % (str(sys_err).rstrip("."), why))
        if kind not in self.USER_KINDS:
            fail("user printer presets are not supported in this version. Use the system printer preset.")
        try:
            raw = userpresets.read(kind, name, self.user_override)
        except userpresets.UserPresetError as e:
            fail(str(e))
        parent = raw.get("inherits") if isinstance(raw.get("inherits"), str) else ""
        root = not parent
        if root:
            # A preset made from scratch (empty "inherits"). Studio's tool / AMS filament selector lists
            # only these, so a project has to be able to name one. The file holds every key and its own filament_id; there is no parent, so
            # the slot is written with "" in inherits_group and in different_settings_to_system and its own id in filament_ids.
            # Only filaments: a root process preset is still refused (not tried in Studio).
            if kind != "filament":
                fail("the preset has no parent (\"inherits\" is empty, it was made from scratch). Only a filament preset made from scratch is "
                     "supported; save the process preset in Studio from a Bambu system preset first.")
            fid = raw.get("filament_id")
            if not isinstance(fid, str) or not fid:
                fail("the preset has no parent (\"inherits\" is empty) and no filament_id of its own, so Studio could not tell which filament it is")
            pcfg, pmeta = {}, {"filament_id": fid, "chain": []}
        else:
            if parent not in self._index[kind]:
                fail("its parent %r is not a Bambu system preset of Studio %s" % (parent, self.version))
            pcfg, pmeta = self._resolve(kind, parent, ())
        cfg = dict(pcfg)
        owner = self.USER_KINDS[kind]
        dropped = []
        for k, v in self._aux_fan_fallback(raw).items():
            if k in META_KEYS:
                continue
            o = self.options.get(k)
            if o is None or o["preset"] != owner:
                # The two printer-compatibility keys belong to every preset kind (options.json files them
                # under print). A root preset has no parent to take them from, and the job check needs them.
                if root and k in ("compatible_printers", "compatible_printers_condition"):
                    cfg[k] = v
                elif not (root and k in ROOT_FILE_KEYS):
                    dropped.append(k)
                continue
            if not root:
                v = self._nil_from_parent(kind, raw, pcfg, o, v)
            # What is still nil here has no parent value to stand for. Fine in a filament override key, an error anywhere
            # else (Studio refuses the 3MF, or slices a float list with NaN in it).
            if "nil" in (v if isinstance(v, list) else [v]) and not nil_allowed(o):
                fail("its %s is %s: \"nil\" means \"my parent's value\" and %s. Set the value in Studio and save the preset again." % (
                    k, json.dumps(raw.get(k)), "a preset made from scratch has no parent" if root else
                    "the parent %r has no value for that nozzle type" % parent))
            cfg[k] = v
        meta = {"name": name, "kind": kind, "setting_id": "", "filament_id": pmeta.get("filament_id", ""),
                "chain": [name] + pmeta["chain"], "instantiation": "true", "from": "User", "dropped": sorted(dropped),
                "user": True, "parent": parent}
        if root:
            meta["root"] = True
        return cfg, meta

    # The lists that name a preset's nozzle types (and, for a process, the extruder each belongs to)
    VARIANT_LISTS = {"process": ("print_extruder_variant", "print_extruder_id"), "filament": ("filament_extruder_variant", None)}

    def _nil_from_parent(self, kind, raw, pcfg, o, v):
        """Studio 2.9 saves a user preset's per-variant list with "nil" in every entry the user left alone
        (default_acceleration ["nil", "nil", "5000"] = only the third nozzle type changed), and on load puts the parent's value there.
        Each nil entry becomes the parent's entry at the same position. Seen in a
        project Studio 02.09.02.65 saved with a user filament preset (nozzle_temperature ["240", "nil"] over Generic TPU @BBL H3C): the
        project holds 240 and the parent's High Flow value. When the file lists its own nozzle types (print_extruder_variant with
        print_extruder_id, filament_extruder_variant) and they are not the parent's list, entries are paired by nozzle type instead of
        position; that case is a reading of the format, not seen in a real preset. A parent that holds one value for all
        types gives that value. A nil the parent also has stays nil (a filament override key the parent leaves to the printer); a nil
        with no parent entry stays nil and the caller refuses it outside the override keys."""
        if not isinstance(v, list) or "nil" not in v:
            return v
        k = o["key"]
        pv = pcfg.get(k)
        if pv is None:
            pv = self.defaults.get(k)
        if pv is None:
            return v
        pv = pv if isinstance(pv, list) else [pv]
        stride = o.get("variant_stride") or 1
        slots = (len(v) + stride - 1) // stride
        index = list(range(slots))
        vkey, ikey = self.VARIANT_LISTS[kind]
        if o.get("variant"):
            def pairs(c):
                names = c.get(vkey)
                if not isinstance(names, list) or not names:
                    return None
                ids = c.get(ikey) if ikey else None
                ids = [str(x) for x in ids] if isinstance(ids, list) and len(ids) == len(names) else [""] * len(names)
                return list(zip(names, ids))
            mine, theirs = pairs(raw), pairs(pcfg)
            if mine and theirs and mine != theirs:
                index = [theirs.index(m) if m in theirs else None for m in mine] + [None] * max(0, slots - len(mine))
        out = []
        for i, x in enumerate(v):
            if x != "nil":
                out.append(x)
                continue
            j = index[i // stride] if i // stride < len(index) else None
            src = None if j is None else j * stride + i % stride
            if src is not None and src < len(pv):
                out.append(pv[src])
            elif src is not None and len(pv) == stride:
                out.append(pv[i % stride])
            else:
                out.append("nil")
        return out

    # ---- resolve ------------------------------------------------------------------------
    def resolve(self, kind, name):
        """Return (config, meta). config: key -> str | list[str]. meta: name, setting_id, filament_id,
        chain (list of names child first), instantiation, dropped (keys removed)."""
        if not isinstance(name, str):
            raise ProfileError("%s preset name must be a string, found %r" % (kind, name))
        key = (kind, name)
        if key in self._cache:
            cfg, meta = self._cache[key]
            return dict(cfg), dict(meta)
        if self.user_enabled and name not in self._index.get(kind, {}):
            try:
                cfg, meta = self._resolve(kind, name, ())
            except ProfileError as e:
                cfg, meta = self._resolve_user(kind, name, str(e))
        else:
            cfg, meta = self._resolve(kind, name, ())
        self._cache[key] = (cfg, meta)
        return dict(cfg), dict(meta)

    def _resolve(self, kind, name, stack):
        if name in stack:
            raise ProfileError("Preset loop: %s" % " -> ".join(stack + (name,)))
        raw = self._load_file(kind, name)
        parent = raw.get("inherits") or ""
        if parent:
            cfg, pmeta = self._resolve(kind, parent, stack + (name,))
            cfg = dict(cfg)
            filament_id = pmeta.get("filament_id", "")
            chain, dropped = [name] + pmeta["chain"], set(pmeta["dropped"])
        else:
            cfg, filament_id, chain, dropped = {}, "", [name], set()
        includes = raw.get("include") or []
        if isinstance(includes, str):
            includes = [includes]
        for inc in includes:
            inc_raw = self._load_file(kind, inc)
            for k, v in inc_raw.items():
                if k in META_KEYS:
                    continue
                if k in self.defaults and self.defaults[k] == v:
                    continue
                cfg[k] = v
        for k, v in raw.items():
            if k in META_KEYS:
                continue
            cfg[k] = v
        if raw.get("filament_id"):
            filament_id = raw["filament_id"]
        for k in [k for k in cfg if k not in self.valid_keys]:
            del cfg[k]
            dropped.add(k)
        meta = {"name": name, "kind": kind, "setting_id": raw.get("setting_id", ""), "filament_id": filament_id,
                "chain": chain, "instantiation": raw.get("instantiation", ""), "from": raw.get("from", ""),
                "dropped": sorted(dropped)}
        return cfg, meta
