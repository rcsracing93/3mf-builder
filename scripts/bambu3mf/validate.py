"""Static validator for Bambu Studio project 3MF files. Works on any 3MF, ours or Studio's.

Every finding carries a rule id from references/rules.md (R1-R43) or a guard id (G1-G6, untrusted-input limits).
Stdlib only. The file is treated as untrusted: size, entry-count and ratio limits, no DOCTYPE/ENTITY in any XML,
no path tricks, streaming mesh parse with a vertex cap. Nothing in the file is ever executed or opened by path.
"""
import io
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile

from . import privacy, wipetower
from .profiles import RANGE_EXCLUDED, ProfileError

MAX_ENTRIES = 5000
MAX_TOTAL = 6 * 1024 ** 3          # uncompressed bytes in the whole archive
MAX_XML = 64 * 1024 ** 2           # one non-mesh XML/JSON entry
MAX_RATIO = 1000                   # uncompressed / compressed, for entries above 1 MiB
MAX_RATIO_MESH = 100               # mesh models are read whole and parsed: real mesh XML compresses about 5-10:1
MAX_VERTICES = 60_000_000
NS = {"c": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
      "p": "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"}
P_PATH = "{%s}path" % NS["p"]
CT_FIXED = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
            ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
            ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
            ' <Default Extension="png" ContentType="image/png"/>\n <Default Extension="gcode" ContentType="text/x.gcode"/>\n</Types>')
REL_MODEL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
LOGICAL_PLATE_GAP = 0.2


class Finding:
    """level: error = Studio rejects or misreads the file; warning = Studio changes the value when it loads the file, or keeps it and the
    print may differ (sunk part, open mesh), or a check did not run; note = a limit of this tool."""

    def __init__(self, rule, level, where, msg, keys=None):
        self.rule, self.level, self.where, self.msg = rule, level, where, msg
        self.keys = frozenset(keys) if keys else None       # what a finding is about (setting names, or a tag the build reads)

    def __str__(self):
        return "%s %s [%s] %s" % (self.level.upper(), self.rule, self.where, self.msg)

    def as_dict(self):
        return {"rule": self.rule, "level": self.level, "where": self.where, "message": self.msg}


class Report:
    def __init__(self):
        self.findings = []
        self.studio_version = None
        self.newer = False                                   # the file is from a Studio newer than the option table
        self.tables_applied = False

    def err(self, rule, where, msg, keys=None):
        self.findings.append(Finding(rule, "error", where, msg, keys))

    def warn(self, rule, where, msg, keys=None):
        self.findings.append(Finding(rule, "warning", where, msg, keys))

    def note(self, rule, where, msg):
        self.findings.append(Finding(rule, "note", where, msg))

    @property
    def errors(self):
        return [f for f in self.findings if f.level == "error"]

    @property
    def warnings(self):
        return [f for f in self.findings if f.level == "warning"]

    @property
    def problems(self):
        return [f for f in self.findings if f.level != "note"]

    @property
    def notes(self):
        return [f for f in self.findings if f.level == "note"]

    def as_dict(self):
        return {"studio_version": self.studio_version, "tables_applied": self.tables_applied,
                "findings": [f.as_dict() for f in self.findings]}

    @property
    def ok(self):
        return not self.errors

    def errors_for(self, *rules):
        return [f for f in self.errors if f.rule in rules]

    def rules_found(self):
        return sorted({f.rule for f in self.problems}, key=lambda r: (r[0], int(re.sub(r"\D", "", r) or 0)))


# ---- guarded access ---------------------------------------------------------------------------------
class Pkg:
    """Read-only, limit-checked view of the archive."""

    def __init__(self, source, rep):
        self.rep = rep
        self.source = source
        self.z = None
        self.names = []
        self.cfg = None
        try:
            self.z = zipfile.ZipFile(source)
        except (zipfile.BadZipFile, OSError, ValueError) as e:
            rep.err("G1", "archive", "not a readable ZIP file: %s" % e)
            return
        infos = self.z.infolist()
        if len(infos) > MAX_ENTRIES:
            rep.err("G2", "archive", "%d entries; the limit is %d" % (len(infos), MAX_ENTRIES))
            self.z = None
            return
        total = 0
        seen = {}
        for i in infos:
            n = i.filename
            total += i.file_size
            if n.startswith("/") or "\\" in n or ".." in n.split("/") or re.match(r"^[A-Za-z]:", n):
                rep.err("G3", n, "unsafe entry name (absolute path, backslash or ..)")
            if n.lower() in seen:
                rep.err("G3", n, "duplicate entry name (also %s)" % seen[n.lower()])
            seen[n.lower()] = n
            cap = MAX_RATIO_MESH if n.lower().endswith(".model") else MAX_RATIO
            if i.file_size > 1024 ** 2 and i.compress_size and i.file_size / i.compress_size > cap:
                rep.err("G4", n, "compression ratio above %d:1" % cap)
            if i.flag_bits & 0x1:
                rep.err("G1", n, "encrypted entry")
        if total > MAX_TOTAL:
            rep.err("G4", "archive", "uncompressed size %.1f GiB is above the limit" % (total / 1024 ** 3))
            self.z = None
            return
        self.names = [i.filename for i in infos]
        self.index = {i.filename: i for i in infos}
        if rep.errors_for("G1", "G3", "G4"):
            self.z = None                    # an unsafe archive is not read any further

    def has(self, name):
        return self.z is not None and name in self.index

    def raw(self, name, limit=MAX_XML):
        i = self.index[name]
        if i.file_size > limit:
            self.rep.err("G5", name, "entry is %.0f MiB; the limit for this file type is %.0f MiB" % (i.file_size / 1024 ** 2, limit / 1024 ** 2))
            return None
        with self.z.open(i) as f:
            data = f.read(limit + 1)
        return data

    def text(self, name):
        d = self.raw(name)
        return None if d is None else d.decode("utf-8", "replace")

    def xml(self, name):
        d = self.raw(name)
        if d is None:
            return None
        if re.search(rb"<!\s*(DOCTYPE|ENTITY)", d, re.I):
            self.rep.err("G6", name, "DOCTYPE or ENTITY in XML is not allowed (entity expansion)")
            return None
        try:
            return ET.fromstring(d)
        except ET.ParseError as e:
            self.rep.err("R25", name, "XML is not well-formed: %s" % e)
            return None

    def json(self, name):
        d = self.raw(name)
        if d is None:
            return None
        try:
            return json.loads(d.decode("utf-8"))
        except (ValueError, RecursionError) as e:
            self.rep.err("R15", name, "not valid JSON: %s" % e)
            return None


# ---- geometry ------------------------------------------------------------------------------------------
def _xf(t, x, y, z):
    return (t[0] * x + t[3] * y + t[6] * z + t[9], t[1] * x + t[4] * y + t[7] * z + t[10], t[2] * x + t[5] * y + t[8] * z + t[11])


def _floats(s, n, default=None):
    try:
        v = [float(a) for a in s.split()]
        return v if len(v) == n else default
    except (ValueError, AttributeError):
        return default


def _mul(a, b):
    """The transform that does a first, then b."""
    return [sum(a[3 * i + k] * b[3 * k + j] for k in range(3)) + (b[9 + j] if i == 3 else 0.0) for i in range(4) for j in range(3)]


def bad_transform(s):
    """Why a transform attribute cannot be used, or None."""
    t = _floats(s, 12)
    if t is None:
        return "has no valid 12-number transform"
    if not all(math.isfinite(v) for v in t):
        return "has a transform with nan or infinity in it"
    if abs(t[0] * (t[4] * t[8] - t[5] * t[7]) - t[1] * (t[3] * t[8] - t[5] * t[6]) + t[2] * (t[3] * t[7] - t[4] * t[6])) < 1e-12:
        return "has a transform that makes it flat (no size in one direction)"
    return None


def _corners(bb):
    (x0, y0, z0), (x1, y1, z1) = bb
    return [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]


def _union(a, b):
    if a is None:
        return b
    return (tuple(min(a[0][i], b[0][i]) for i in range(3)), tuple(max(a[1][i], b[1][i]) for i in range(3)))


class _Stop(Exception):
    """Ends the mesh parse early (a finding was reported)."""


def mesh_bboxes(pkg, name, rep, paint=None):
    """{object id: (type, bbox or None)} from one sub-model file, streamed: the entry is read in 1 MiB chunks straight from the ZIP and fed to an
    expat parser, nothing of the mesh is kept. A DOCTYPE anywhere (also after a long comment) raises at once (G6). paint (a dict) gets
    {(file, object id): (painted states, has unpainted area)}."""
    from xml.parsers import expat
    out = {}
    info = pkg.index[name]
    if info.file_size > MAX_TOTAL:
        rep.err("G5", name, "entry is %.0f MiB; the limit for this file type is %.0f MiB" % (info.file_size / 1024 ** 2, MAX_TOTAL / 1024 ** 2))
        return out
    st = {"cur": None, "typ": None, "lo": None, "hi": None, "nv": 0, "acc": None}

    def start(tag, attrs):
        tag = tag.rsplit("}", 1)[-1]
        if tag == "object":
            st["cur"], st["typ"] = attrs.get("id"), attrs.get("type", "model")
            st["lo"] = [math.inf] * 3
            st["hi"] = [-math.inf] * 3
            st["acc"] = wipetower.PaintAcc()
        elif tag == "vertex" and st["lo"] is not None:
            try:
                x, y, z = float(attrs.get("x")), float(attrs.get("y")), float(attrs.get("z"))
            except (TypeError, ValueError):
                rep.err("R24", name, "vertex without numeric x, y, z")
                raise _Stop()
            if not all(math.isfinite(v) for v in (x, y, z)):
                rep.err("R24", name, "a coordinate is NaN or infinite")
                raise _Stop()
            st["nv"] += 1
            if st["nv"] > MAX_VERTICES:
                rep.err("G5", name, "more than %d vertices" % MAX_VERTICES)
                raise _Stop()
            lo, hi = st["lo"], st["hi"]
            for i, v in enumerate((x, y, z)):
                if v < lo[i]: lo[i] = v
                if v > hi[i]: hi[i] = v
        elif tag == "triangle" and st["acc"] is not None:
            st["acc"].add(attrs.get("paint_color"))

    def end(tag):
        if tag.rsplit("}", 1)[-1] == "object":
            lo, hi = st["lo"], st["hi"]
            out[st["cur"]] = (st["typ"], (tuple(lo), tuple(hi)) if lo[0] != math.inf else None)
            if paint is not None and st["acc"] is not None:
                paint[(name, st["cur"])] = st["acc"].result()
            st["cur"] = None

    def doctype(*_a):
        st["g6"] = True
        rep.err("G6", name, "DOCTYPE or ENTITY in XML is not allowed")
        raise _Stop()

    parser = expat.ParserCreate(namespace_separator="}")
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.StartDoctypeDeclHandler = doctype
    parser.EntityDeclHandler = doctype
    try:
        total = 0
        with pkg.z.open(info) as f:
            while True:
                chunk = f.read(1024 ** 2)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_TOTAL:
                    rep.err("G5", name, "entry is more than %.0f MiB" % (MAX_TOTAL / 1024 ** 2))
                    return out
                parser.Parse(chunk, False)
        parser.Parse(b"", True)
    except _Stop:
        return {} if st.get("g6") else out
    except expat.ExpatError as e:
        rep.err("R25", name, "XML is not well-formed: %s" % e)
    return out


def colum_count(count):
    value = math.sqrt(count)
    r = math.floor(value + 0.5)
    return int(r + 1) if value > r else int(r)


def bed_rect(cfg):
    pts = []
    for s in cfg.get("printable_area", []) or []:
        try:
            a, b = str(s).replace(",", "x").split("x")
            pts.append((float(a), float(b)))
        except ValueError:
            return None
    if not pts:
        return None
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _bbox_of(v):
    """AABB of a flat x,y,z array, or None if empty or not finite."""
    if not len(v):
        return None
    lo = (min(v[0::3]), min(v[1::3]), min(v[2::3]))
    hi = (max(v[0::3]), max(v[1::3]), max(v[2::3]))
    return (lo, hi) if all(math.isfinite(x) for x in lo + hi) else None


def instances(pkg, rep):
    """List of dicts {wid, idx, bbox} in world coordinates (AABB of printable parts), plus the parsed root model.
    A component without p:path is resolved in the root model itself (the non-split form)."""
    from . import rules_package as rp
    if hasattr(pkg, "_instances"):
        return pkg._instances
    pkg._instances = _instances(pkg, rep, rp)
    return pkg._instances


def _vertices(pkg, rm, rp, path, oid, cache):
    if path not in cache:
        cache[path] = rp.root_meshes(rm) if path == "" else (rp.parse_model(pkg, path, Report()) or {"objects": {}})["objects"]
    return cache[path][oid]["v"]


def _outline(pkg, rm, rp, parts, t, cache):
    """A function that gives the outline (wipetower.hull) of an instance; it reads the mesh only when it is asked."""
    def get():
        key = ("outline", id(parts), tuple(t))
        if key not in cache:
            pts = []
            for path, oid, _bb, ct in parts:
                m, v = _mul(ct, t), _vertices(pkg, rm, rp, path, oid, cache)
                pts.extend((m[0] * x + m[3] * y + m[6] * z + m[9], m[1] * x + m[4] * y + m[7] * z + m[10]) for x, y, z in zip(v[0::3], v[1::3], v[2::3]))
            cache[key] = wipetower.hull(pts)
        return cache[key]
    return get


def _moved_box(pkg, rm, rp, path, oid, bb, m, cache):
    """The box of a mesh after the transform m. The corners of its own box give it for a quarter turn; any other turn needs the vertices."""
    if all(sum(abs(v) > 1e-6 for v in m[i:i + 3]) <= 1 for i in (0, 3, 6)):
        pts = [_xf(m, *p) for p in _corners(bb)]
        return tuple(min(p[i] for p in pts) for i in range(3)), tuple(max(p[i] for p in pts) for i in range(3))
    key = (path, oid, tuple(m[:9]))
    if key not in cache:
        v = _vertices(pkg, rm, rp, path, oid, cache)
        if not len(v):                                       # R24 names the broken mesh
            return bb
        cols = [[m[j] * x + m[3 + j] * y + m[6 + j] * z for x, y, z in zip(v[0::3], v[1::3], v[2::3])] for j in range(3)]
        cache[key] = [min(c) for c in cols], [max(c) for c in cols]
    lo, hi = cache[key]
    return tuple(lo[j] + m[9 + j] for j in range(3)), tuple(hi[j] + m[9 + j] for j in range(3))


def _instances(pkg, rep, rp):
    rm = rp.root_model(pkg, rep)
    pkg._paint = {}                                          # {(model file or "", mesh object id): (painted filaments, has unpainted area)}
    if rm is None:
        return [], None
    for oid, o in rp.root_meshes(rm).items():
        pkg._paint[("", oid)] = o["paint"].result()
    subs = {}
    local = {}
    cache = {}
    for w in rp.root_wrappers(rm):
        local[w["id"]] = []
        for c in w["comps"]:
            path, oid = c["path"], c["oid"]
            if path not in subs:
                if path == "":
                    subs[path] = {i: (o["type"], _bbox_of(o["v"])) for i, o in rp.root_meshes(rm).items()}
                else:
                    subs[path] = mesh_bboxes(pkg, path, rep, pkg._paint) if pkg.has(path) else {}
            m = subs.get(path, {}).get(oid)
            if not m or m[0] != "model" or m[1] is None:
                continue
            t = _floats(c["tf"] or "1 0 0 0 1 0 0 0 1 0 0 0", 12, [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0])
            local[w["id"]].append((path, oid, m[1], t))
    out = []
    count = {}
    for it in rm["items"]:
        wid = it.get("objectid")
        t = _floats(it.get("transform", "1 0 0 0 1 0 0 0 1 0 0 0"), 12)
        idx = count.get(wid, 0)
        count[wid] = idx + 1
        if t is None or not local.get(wid):
            continue
        bb = None
        for path, oid, box, ct in local[wid]:
            bb = _union(bb, _moved_box(pkg, rm, rp, path, oid, box, _mul(ct, t), cache))
        out.append({"wid": wid, "idx": idx, "printable": it.get("printable") != "0", "bbox": bb, "outline": _outline(pkg, rm, rp, local[wid], t, cache)})
    return out, rm


def plate_of_instances(pkg):
    """{(object id, instance id): plate number} from model_settings.config."""
    res = {}
    n = 0
    if not pkg.has("Metadata/model_settings.config"):
        return res, 0
    root = pkg.xml("Metadata/model_settings.config")
    if root is None:
        return res, 0
    for pl in root.findall("plate"):
        pid = None
        for m in pl.findall("metadata"):
            if m.get("key") == "plater_id":
                try:
                    pid = int(m.get("value"))
                except (TypeError, ValueError):
                    pass
        n = max(n, pid or 0)
        for mi in pl.findall("model_instance"):
            d = {m.get("key"): m.get("value") for m in mi.findall("metadata")}
            try:
                res[(d["object_id"], int(d["instance_id"]))] = pid
            except (KeyError, ValueError):
                pass
    return res, n


def plate_print_sequences(pkg):
    """{plate number: print_sequence value} from the plate metadata of model_settings.config; a plate without the key has none
    (Studio: PrintSequence::ByDefault, the config value counts). An unknown value reads as "by layer" (bbs_3mf.cpp, from_string keeps the default)."""
    res = {}
    if not pkg.has("Metadata/model_settings.config"):
        return res
    root = pkg.xml("Metadata/model_settings.config")
    if root is None:
        return res
    for pl in root.findall("plate"):
        d = {m.get("key"): m.get("value") for m in pl.findall("metadata")}
        try:
            pid = int(d.get("plater_id"))
        except (TypeError, ValueError):
            continue
        if "print_sequence" in d:
            res[pid] = "by object" if d["print_sequence"] == "by object" else "by layer"
    return res


# ---- rules -------------------------------------------------------------------------------------------
def check_package(pkg, rep):
    for n in ("Metadata/slice_info.config", "Metadata/cut_information.xml", "Metadata/layer_config_ranges.xml"):
        if pkg.has(n):
            pkg.xml(n)                                       # G6 and R25; no other rule reads these as XML with the guard
    if not pkg.has("[Content_Types].xml"):
        rep.err("R18", "[Content_Types].xml", "missing")
    else:
        t = pkg.text("[Content_Types].xml")
        if t is not None and t.replace("\r\n", "\n").strip() != CT_FIXED.strip():
            rep.err("R18", "[Content_Types].xml", "content differs from the fixed Studio content")
    if not pkg.has("_rels/.rels"):
        rep.err("R19", "_rels/.rels", "missing")
        return
    root = pkg.xml("_rels/.rels")
    if root is None:
        return
    rels = root.findall("{http://schemas.openxmlformats.org/package/2006/relationships}Relationship")
    models = [r for r in rels if r.get("Type", "").startswith("http://schemas.microsoft.com/3dmanufacturing/") and r.get("Type", "").endswith("3dmodel")]
    if not models or models[0].get("Target") != "/3D/3dmodel.model":
        rep.err("R19", "_rels/.rels", "the first 3dmodel relationship must point to /3D/3dmodel.model")
    if len(models) > 1:
        rep.err("R20", "_rels/.rels", "sub-models belong in 3D/_rels/3dmodel.model.rels, not here")
    ids = [r.get("Id") for r in rels]
    if len(ids) != len(set(ids)):
        rep.err("R19", "_rels/.rels", "duplicate relationship ids")
    for r in rels:
        tgt = (r.get("Target") or "").lstrip("/")
        if tgt not in pkg.index:
            rep.err("R19", "_rels/.rels", "relationship %s points to %s, which is not in the archive" % (r.get("Id"), r.get("Target")))
    sub = pkg.xml("3D/_rels/3dmodel.model.rels") if pkg.has("3D/_rels/3dmodel.model.rels") else None
    listed = set()
    if sub is not None:
        for r in sub.findall("{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"):
            tgt = (r.get("Target") or "").lstrip("/")
            if (r.get("Type") or "").endswith("3dmodel"):
                listed.add(tgt)
            if tgt not in pkg.index:
                rep.err("R19", "3D/_rels/3dmodel.model.rels", "%s is not in the archive" % r.get("Target"))
    for n in pkg.names:
        if n.startswith("3D/") and n.endswith(".model") and n != "3D/3dmodel.model" and n not in listed:
            rep.err("R20", n, "sub-model is not listed as a 3D model in 3D/_rels/3dmodel.model.rels; Studio would never load it")
    order = {n: i for i, n in enumerate(pkg.names)}
    if "Metadata/filament_sequence.json" in order and "Metadata/model_settings.config" in order:
        if order["Metadata/filament_sequence.json"] < order["Metadata/model_settings.config"]:
            rep.err("R34", "Metadata/filament_sequence.json", "comes before model_settings.config in the archive; Studio 2.8.2 reads it in archive order")


def check_root_model(pkg, rep):
    from . import rules_package as rp
    rm = rp.root_model(pkg, rep)
    if rm is None:
        if not pkg.has("3D/3dmodel.model"):
            rep.err("R21", "3D/3dmodel.model", "missing")
        return
    meta = dict(rm["meta"])
    app = meta.get("Application", "")
    if not re.fullmatch(r"BambuStudio-\d+(\.\d+)+", app):
        rep.err("R1", "3D/3dmodel.model", "Application is %r; it must be BambuStudio-<version> or Studio drops every setting" % app)
    if meta.get("BambuStudio:3mfVersion") != "1":
        rep.err("R2", "3D/3dmodel.model", "BambuStudio:3mfVersion must be 1")
    return app


def check_privacy(pkg, rep, scan=True):
    """R33: no account ids, no absolute paths, no picture that is not in the archive. The personal-data scan runs only when scan is true
    (--privacy) and only warns: it never changes the exit code."""
    if pkg.z is None:
        return
    src = pkg.source
    if hasattr(src, "seek"):
        src.seek(0)
    for f in (privacy.scan_zip(src) if scan else []):
        rep.warn("R33", "privacy", f)
    if pkg.has("Metadata/model_settings.config"):
        t = pkg.text("Metadata/model_settings.config") or ""
        for m in re.finditer(r'key="(?:thumbnail_file|thumbnail_no_light_file|top_file|pick_file)" value="([^"]+)"', t):
            if m.group(1) not in pkg.index:
                rep.err("R33", "Metadata/model_settings.config", "%s is not in the archive" % m.group(1))


def _tool_changes(pkg, plate_count):
    """{plate: [filament numbers]} of the ToolChange layers (type 2) in custom_gcode_per_layer.xml. These count as used filaments
    (Print::extruders(true))."""
    out = {}
    if not pkg.has("Metadata/custom_gcode_per_layer.xml"):
        return out
    root = pkg.xml("Metadata/custom_gcode_per_layer.xml")
    if root is None:
        return out
    for pl in (root.findall("plate") or [root]):
        info = pl.find("plate_info")
        try:
            pid = int(info.get("id")) if info is not None else 1
        except (TypeError, ValueError):
            continue
        for ly in pl.findall("layer"):
            if ly.get("type") == "2":
                try:
                    out.setdefault(pid, []).append(int(ly.get("extruder", "1")))
                except ValueError:
                    pass
    return out


def _check_bed_temp(cfg, rep, plate, used, own=None):
    """R39, after Print::validate (Print.cpp, both tags): a filament the plate prints with must have a bed temperature above 0 for the plate's
    bed type, else Studio refuses to slice: "Plate %d: %s does not support filament %s". own: the plate's own bed_type; it wins over the
    project's curr_bed_type."""
    from .job import PLATE_KEY
    ptype = own if own in PLATE_KEY or own and rep.newer else cfg.get("curr_bed_type")      # a newer Studio's own new plate type: not known here
    key = PLATE_KEY.get(ptype)
    vals = cfg.get(key) if key else None
    if not isinstance(vals, list):
        return
    for f in sorted(used):
        if 1 <= f <= len(vals) and str(vals[f - 1]).strip() in ("0", "0.0"):
            rep.err("R39", "plate %d" % plate, "%s is 0 for filament %d: Studio does not slice a plate with %s on it (Print::validate: \"Plate %d: %s does not support filament %d\")" % (
                key, f, ptype, plate, ptype, f))


def check_wipe_tower(pkg, rep, cfg):
    """R37, after the per-plate rule in GLCanvas3D.cpp (2.8.2 :3906, 2.9.1 :4149; the tower is only made when the plate prints with more than one
    filament (parts, painted areas, support filaments, tool changes), or smooth timelapse, or wrapping detection) and Print::has_wipe_tower()
    (spiral mode has none). No tower on a "by object" plate (plate metadata print_sequence, else the config value) that does not have exactly
    one printable instance (GLCanvas3D.cpp 2.8.2 :3887, 2.9.1 :4130). On a plate with a tower:
    - a saved position that sticks out of the printable area is moved inside by Studio on load (a warning, PartPlate.cpp
      set_default_wipe_tower_pos_for_plate); the overlap test then uses the moved tower;
    - a part that overlaps the tower is an error (the tower is printed over it);
    - the position Studio derives itself is used only when the file has no entry for the plate."""
    if cfg is None:
        return
    from . import purgeline
    from . import rules_package as rp
    fil = cfg.get("filament_colour") or []
    n = len(fil)
    bed = bed_rect(cfg)
    if bed is None:
        rep.err("R17", "Metadata/project_settings.config", "printable_area is missing or not a list of x,y points")
        return
    insts, rm = instances(pkg, rep)
    pkg._tower_plates = set()
    plate_map, nplates = plate_of_instances(pkg)
    nplates = max(nplates, 1)
    ms = rp.parse_model_settings(pkg, rep) if pkg.has("Metadata/model_settings.config") else None
    wrappers = {w["id"]: w for w in rp.root_wrappers(rm)} if rm is not None else {}
    msobj = {o["id"]: o for o in ms["objects"]} if ms else {}
    changes = _tool_changes(pkg, nplates)
    cols = colum_count(nplates)
    sx = (bed[2] - bed[0]) * (1 + LOGICAL_PLATE_GAP)
    sy = (bed[3] - bed[1]) * (1 + LOGICAL_PLATE_GAP)
    by_plate, objs_on, n_print = {}, {}, {}                  # objs_on: every object; R39, R42 and R43 look at the printed ones only
    brims, outlines, printed, hidden = {}, {}, {}, {(it["wid"], it["idx"]) for it in insts if not it["printable"]}
    plate_seq = plate_print_sequences(pkg)
    own_type = {str(p["meta"].get("plater_id")): p["meta"].get("bed_type") for p in (ms or {}).get("plates", [])}
    corner = purgeline.excluded(cfg)
    for it in insts:
        k = plate_map.get((it["wid"], it["idx"]), 1)
        ox, oy = ((k - 1) % cols) * sx, -((k - 1) // cols) * sy
        (x0, y0, z0), (x1, y1, z1) = it["bbox"]
        if it.get("printable", True):
            by_plate.setdefault(k, []).append(((x0 - ox, y0 - oy, x1 - ox, y1 - oy), z1))
            n_print[k] = n_print.get(k, 0) + 1
            outlines.setdefault(k, []).append(it["outline"])
            meta = msobj.get(it["wid"], {}).get("meta", {})
            brims.setdefault(k, []).append(purgeline.solid_brim(lambda key, meta=meta: meta[key] if key in meta else cfg.get(key)))
    for (wid, idx), k in plate_map.items():
        o, w = msobj.get(wid), wrappers.get(wid)
        if o is None:
            continue
        parts = []
        for p in o["parts"]:
            comp = next((c for c in (w["comps"] if w else []) if c["oid"] == p["id"]), None)
            parts.append({"subtype": p["subtype"], "meta": p["meta"], "paint": getattr(pkg, "_paint", {}).get((comp["path"], comp["oid"])) if comp else None})
        ob = {"wid": wid, "meta": o["meta"], "parts": parts}
        objs_on.setdefault(k, []).append(ob)
        if (wid, idx) not in hidden:
            printed.setdefault(k, []).append(ob)
    range_fil = _range_filaments(pkg, rm, plate_map, n)    # a height range with its own filament prints with it on that plate
    range_printed = _range_filaments(pkg, rm, {i: k for i, k in plate_map.items() if i not in hidden}, n) if hidden else range_fil
    pkg._plates_view = (printed, range_printed, changes)      # R42 and R43 read the same per-plate objects
    for k in range(1, nplates + 1):
        items = by_plate.get(k, [])
        if not items:
            continue                                         # nothing is printed on this plate
        used = wipetower.plate_filaments(cfg, objs_on.get(k, []), changes.get(k, ())) | range_fil.get(k, set())
        _check_bed_temp(cfg, rep, k, wipetower.plate_filaments(cfg, printed.get(k, []), changes.get(k, ())) | range_printed.get(k, set()), own_type.get(str(k)))
        for (b, _z) in items:
            if corner and wipetower.hits(b, corner):
                rep.warn("R41", "plate %d" % k, "a part (x %.1f..%.1f, y %.1f..%.1f) %s" % (b[0], b[2], b[1], b[3], purgeline.excluded_message(corner)))
                break
        by_object = plate_seq.get(k, str(cfg.get("print_sequence", "by layer"))) == "by object" and n_print.get(k, 0) != 1
        need = _num(cfg.get("extruder_clearance_max_radius"), 68.0)
        tall = _num(cfg.get("nozzle_height"), 4.0)
        near = wipetower.too_near([(math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0)), i, j) for i, (a, za) in enumerate(items)
                                   for j, (b, zb) in enumerate(items[i + 1:], i + 1) if max(za, zb) > tall], lambda i: outlines[k][i](), need) if by_object else None
        if near:
            rep.warn("R23", "plate %d" % k, "the plate prints by object, and two parts are %.1f mm apart. The print head needs %g mm round a part that is "
                     "already printed (extruder_clearance_max_radius), so it can hit it, and Studio may refuse to slice" % (near[0], need))
        meet = purgeline.brims_meet([(b, m, o) for (b, _z), m, o in zip(items, brims[k], outlines[k])])
        if meet:
            rep.warn("R23", "plate %d" % k, purgeline.meet_text(meet, "two parts", *[(w, brims[k][i]) for w, i in zip(("one part", "another part"), meet[2:])])[0])
        if not wipetower.has_wipe_tower(cfg, used):
            continue
        if by_object:
            continue                                         # GLCanvas3D.cpp (2.8.2 :3887, 2.9.1 :4130): no tower on a by-object plate with other than one printable instance
        pkg._tower_plates.add(k)
        max_h = max([z1 for _b, z1 in items], default=0.0)
        try:
            own = wipetower.plate_cfg(cfg, [ob["meta"] for ob in objs_on.get(k, [])])
            src, raw, box = wipetower.tower_at(own, max(len(used), 1), max(max_h, 1.0), bed, k)
            support = any(wipetower.support_on(ob["meta"], cfg) for ob in objs_on.get(k, []))
            wide = wipetower.reach(cfg, wipetower.tower_at(own, max(len(used), 1), max(max_h, 1.0), bed, k, support)[2], max_h)
            w0, d0 = wipetower.estimate_size(own, max(len(used), 1), max(max_h, 1.0))
        except (KeyError, ValueError, TypeError, ZeroDivisionError) as e:
            rep.err("R37", "Metadata/project_settings.config", "cannot size the prime tower from the settings (%s: %s)" % (type(e).__name__, e))
            return
        tx0, ty0, tx1, ty1 = raw
        over = max(bed[0] - tx0, bed[1] - ty0, tx1 - bed[2], ty1 - bed[3])
        if over > 1e-6:
            msg = ("prime tower (%s position) x %.0f..%.0f, y %.0f..%.0f sticks out of the printable area (%.0f..%.0f, %.0f..%.0f) by %.2f mm; "
                   "Studio moves a saved tower inside the plate when it loads the file (PartPlate.cpp set_default_wipe_tower_pos_for_plate)" % (
                       "saved" if src == "file" else "Studio default", tx0, tx1, ty0, ty1, bed[0], bed[2], bed[1], bed[3], over))
            (rep.warn if src == "file" else rep.err)("R37", "plate %d" % k, msg)
        bx0, by0, bx1, by1 = box
        for (b, _z) in items:
            if wipetower.hits((b[0] + 0.01, b[1] + 0.01, b[2] - 0.01, b[3] - 0.01), box):       # rounding in the file is not an overlap
                rep.err("R37", "plate %d" % k, "a part (x %.0f..%.0f, y %.0f..%.0f) overlaps the prime tower (%s position x %.0f..%.0f, y %.0f..%.0f); the plate prints with %d filament(s) and has a tower" % (
                    b[0], b[2], b[1], b[3], "saved, after Studio moves it inside the plate" if src == "file" else "Studio default", bx0, bx1, by0, by1, len(used)))
                break
        else:
            for (b, _z), (m, _label) in zip(items, brims[k]):
                if wipetower.hits(purgeline.grown(b, m - 0.05), wide):      # the builder may put a part against it
                    alone = wipetower.hits(purgeline.grown(b, -0.05), wide)
                    own = "raft" if "raft" in (_label or "") else "brim"
                    rep.warn("R37", "plate %d" % k, "a part (x %.0f..%.0f, y %.0f..%.0f)%s is in the space the prime tower needs with its brim%s "
                             "(x %.0f..%.0f, y %.0f..%.0f); the first layers can print over each other. Move the part a few mm away from the tower" % (
                                 b[0], b[2], b[1], b[3], "" if alone else " with its own " + own, " and with supports" if support else "", wide[0], wide[2], wide[1], wide[3]))
                    break
        out = wipetower.beyond(bed, wipetower.reach(cfg, (bx0, by0, bx0 + w0, by0 + d0), max_h))
        if out > 1e-6:
            rep.warn("R37", "plate %d" % k, "the brim of the prime tower goes %.1f mm over the edge of the printable area" % out)


def check_load_line(pkg, rep, cfg):
    """R41 (1.5.0, every Bambu printer from 1.5.2): no printable part may reach into a line the file's machine_start_gcode draws on
    the plate before the first layer (purgeline.lines: the load line at the front, P1S X 18..240 by y 3..13 on the plate; the X1 purge and
    calibration lines; the A1 flow-calibration line; the X1E back-right line). The boxes are read from the file's own start G-code."""
    from . import purgeline
    unread = []
    lines = purgeline.lines(cfg, unread)
    name = purgeline.model(cfg)
    for u in unread:
        rep.warn("R41", "start G-code", purgeline.unread_message(u, name))
    bed = bed_rect(cfg)
    if not lines or bed is None:
        return
    insts, _rm = instances(pkg, rep)
    plate_map, nplates = plate_of_instances(pkg)
    nplates = max(nplates, 1)
    cols = colum_count(nplates)
    sx = (bed[2] - bed[0]) * (1 + LOGICAL_PLATE_GAP)
    sy = (bed[3] - bed[1]) * (1 + LOGICAL_PLATE_GAP)
    # 1.5.1: the brim and the skirt count. An object's own setting (model_settings.config) wins over the project value.
    from . import rules_package as rp
    # a scratch report: R25 (missing file) is reported by the package rules
    ms = rp.parse_model_settings(pkg, Report()) if pkg.has("Metadata/model_settings.config") else None
    meta = {o["id"]: o["meta"] for o in (ms or {}).get("objects", [])}

    def getter(wid):
        so = meta.get(wid, {})
        return lambda key: so[key] if key in so else cfg.get(key)

    plate_skirt = purgeline.skirt_margin(cfg.get) if not purgeline.per_object_skirt(cfg.get) else (0.0, None)
    done = set()
    per_plate = {}
    for it in insts:
        if not it.get("printable", True):
            continue
        k = plate_map.get((it["wid"], it["idx"]), 1)
        ox, oy = ((k - 1) % cols) * sx, -((k - 1) // cols) * sy
        (x0, y0, _z0), (x1, y1, _z1) = it["bbox"]
        box = (x0 - ox + 0.01, y0 - oy + 0.01, x1 - ox - 0.01, y1 - oy - 0.01)        # rounding in the file is not an overlap
        get = getter(it["wid"])
        grow, label = purgeline.margin(get, skirt=purgeline.object_skirt(get, cfg.get), process_get=cfg.get)
        per_plate.setdefault(k, []).append((box, grow, label, purgeline.raft_extra(get)))
        r = purgeline.raft_reached(box, lines, grow, purgeline.raft_extra(get), bed)
        full = grow + purgeline.raft_extra(get)
        over = None if r else purgeline.reached(box, lines, full + plate_skirt[0])
        if over and full > grow and (k, it["wid"]) not in done:
            band, where, what, advice = over
            done.add((k, it["wid"]))
            rep.warn("R41", "plate %d" % k, "a part (x %.1f..%.1f, y %.1f..%.1f) %s" % (box[0], box[2], box[1], box[3], purgeline.raft_message(
                box, band, label, full + plate_skirt[0], name, where, what, advice, bed, lines)))
        if r and (k, it["wid"]) not in done:
            grow = full                                      # the message names the real edge of a raft
            band, where, what, advice = r
            done.add((k, it["wid"]))
            rep.err("R41", "plate %d" % k, "a part (x %.1f..%.1f, y %.1f..%.1f) %s; the first layer is printed over that line. "
                    "Move it so %s" % (box[0], box[2], box[1], box[3], purgeline.message(box, band, label, grow, name, where, what), advice))
    # auto_brim: no finding here. Every Studio-saved Bambu file carries auto_brim, and the file does not show the width Studio will
    # choose; the builder warns instead (package.load_line_collisions).
    if plate_skirt[0] > 0:
        for k, parts in sorted(per_plate.items()):
            # each part box grown by its own brim first, then the union grown by the skirt (the skirt lies outside the brim);
            # the union box is a safe-side stand-in for Studio's convex hull round all objects
            grownb = [(purgeline.grown(b, g), b, g, lab, more) for b, g, lab, more in parts]
            union = (min(t[0][0] for t in grownb), min(t[0][1] for t in grownb), max(t[0][2] for t in grownb), max(t[0][3] for t in grownb))
            # shortcut: a plate skirt over both X1E back-right strips names the first strip only (as the builder), upgrade when a user meets it
            for band, where, what in lines:
                if not purgeline.hits(purgeline.grown(union, plate_skirt[0]), band):
                    continue
                most, key = purgeline.nearest(band, where)
                _gb, fb, fg, flab, more = max(grownb, key=lambda t: key(t[0]))
                tot = fg + more + plate_skirt[0]            # the message names the real edge of a raft
                both = " and ".join(x for x in (flab, plate_skirt[1]) if x)
                rep.err("R41", "plate %d" % k, "the skirt round all objects on the plate (x %.1f..%.1f, y %.1f..%.1f; the %s part is at "
                        "x %.1f..%.1f, y %.1f..%.1f) %s; the first layer is printed over that line. Move the %s part so %s" % (
                            union[0], union[2], union[1], union[3], most, fb[0], fb[2], fb[1], fb[3],
                            purgeline.message(fb, band, both, tot, name, where, what), most,
                            purgeline.clear_at(band, where, purgeline.raft_room(band, where, fb, fg + plate_skirt[0], tot, bed, lines))))
                break


def _num(v, default=0.0):
    try:
        return float(str(v[0] if isinstance(v, list) else v).strip())
    except (TypeError, ValueError):
        return default


def _ranges_by_wid(pkg):
    """{wrapper id: [(lo, hi, opts)]} of the height ranges. Bad files give nothing here; R40 reports them."""
    from . import ranges as rg
    from . import rules_package as rp
    if not pkg.has(rg.FILE):
        return {}
    try:
        by_obj, _p = rg.parse(pkg.text(rg.FILE))
        order = []
        for it in rp.root_model(pkg, Report())["items"]:
            if it.get("objectid") not in order:
                order.append(it.get("objectid"))
    except Exception:                                        # noqa: BLE001 - untrusted input, R40 reports it
        return {}
    return {order[i - 1]: rs for i, rs in by_obj.items() if 1 <= i <= len(order)}


def _profiled(pkg):
    """The wrapper ids of the objects with variable layer heights (Studio's tool of that name; the file counts objects as the height ranges do)."""
    # shortcut: the heights in the file are not read, so R40 (same layers on a tower plate, organic supports) does not see them; upgrade with a real save
    from . import rules_package as rp
    name = "Metadata/layer_heights_profile.txt"
    if not pkg.has(name):
        return set()
    ids = {int(i) for i in re.findall(r"object_id=(\d{1,6})\|", pkg.text(name) or "")}
    order = list(dict.fromkeys(it.get("objectid") for it in (rp.root_model(pkg, Report()) or {"items": []})["items"]))
    return {order[i - 1] for i in ids if 1 <= i <= len(order)}


def check_support(pkg, rep, cfg):
    """R42 (support materials) and R43 (support gaps), per plate, on the printed objects (design 2.0a2 sections 1.6, 3.1, 3.2, 4).
    R42 findings carry their part in `keys` (soft_tpu, pair, slot), R43 the bottom-gap line `bottom_gap`: the build reads the part, never
    the text. Material names: recipes.material (the id table, PVA, any support filament, then filament_type)."""
    # shortcut: every one-nozzle Bambu printer counts as an AMS printer for soft TPU, so a hand-swapped spool job is refused too; upgrade
    #   when a job can say it is printed without the AMS
    # shortcut: no recipe detection (the file cannot say "support-interface") and no nozzle check (the 3MF has no nozzle material field);
    #   upgrade when Studio writes either
    from . import ranges as rg
    from . import recipes
    view = getattr(pkg, "_plates_view", None)
    if view is None:
        return
    objs_on, range_fil, changes = view
    n = len(cfg.get("filament_colour") or []) or 1

    def per(key, i, default=""):
        v = cfg.get(key)
        return (v[i] if isinstance(v, list) and i < len(v) else default) if isinstance(v, list) else (v if v is not None else default)
    mats = {s: recipes.material(per("filament_ids", s - 1), per("filament_type", s - 1), str(per("filament_is_support", s - 1, "0")) in ("1", "true"))
            for s in range(1, n + 1)}
    ftype = {s: per("filament_type", s - 1) for s in range(1, n + 1)}
    one_nozzle = not (isinstance(cfg.get("nozzle_diameter"), list) and len(cfg["nozzle_diameter"]) > 1)
    off = {"enable_support": "0", "raft_layers": "0", "enforce_support_layers": "0"}
    cfg_off = dict(cfg, **off)
    ranges = _ranges_by_wid(pkg)
    # shortcut: the pair table is P1S truth for every printer: X2D and H2D pairs from Studio's printer rows get "not on the builder's
    #   P1S list"; upgrade with per-printer rows when those printers are tested
    allowed, refuse = recipes.SUPPORT["pairs"]["allowed"], recipes.SUPPORT["pairs"]["refuse"]

    def pair_ok(body, sup, as_base):
        return any(body in r["body"] and r["with"] == sup and (r["mode"] == "full" or not as_base) for r in allowed)

    for k in sorted(objs_on):
        obs = objs_on[k]
        used = wipetower.plate_filaments(cfg, obs, changes.get(k, ())) | range_fil.get(k, set())
        tpu = sorted(s for s in used if ftype.get(s) == "TPU")
        # A printer that changes tools (H3C, P3C: its variants list a TPU285 tool) feeds soft TPU from a tool of its
        # own, not through the AMS. Studio 02.09.02.65 saves and prints such a plate (soft TPU 1.75 + PLA + TPU 2.85), so it is a warning
        # with its own key there, and package.py does not stop the build for it.
        own_tools = any(str(x).endswith(" TPU285") for x in (cfg.get("printer_extruder_variant") or []))
        if one_nozzle and len(used) > 1 and tpu and own_tools:
            rep.warn("R42", "plate %d" % k, "filament %d is soft TPU (filament_type TPU) and the plate prints with %d filaments (%s): "
                    "the AMS cannot feed soft TPU. This printer changes tools, so it can print when each soft TPU is on a tool of its own; "
                    "check the tools in Studio before you print." % (tpu[0], len(used), ", ".join(str(s) for s in sorted(used))), keys=["soft_tpu_own_tool"])
        elif one_nozzle and len(used) > 1 and tpu:
            rep.warn("R42", "plate %d" % k, "filament %d is soft TPU (filament_type TPU) and the plate prints with %d filaments (%s): "
                    "the AMS cannot feed it, so the job cannot print [W8, W9]. Print soft TPU alone, from the external spool." % (
                        tpu[0], len(used), ", ".join(str(s) for s in sorted(used))), keys=["soft_tpu"])
        seen = set()
        for ob in obs:
            om = ob["meta"]
            if ob.get("wid") in seen:
                continue
            seen.add(ob.get("wid"))
            name = om.get("name") or "object %s" % ob.get("wid")
            get = lambda key, d="": om.get(key, per(key, 0, d) if isinstance(cfg.get(key), list) else cfg.get(key, d))  # noqa: E731
            if not (str(get("enable_support", "0")) in ("1", "true") or _num(get("raft_layers")) > 0 or _num(get("enforce_support_layers")) > 0):
                continue
            parts = wipetower.plate_filaments(cfg_off, [{"meta": dict(om, **off), "parts": ob["parts"]}]) | {e for e in rg.extruders(ranges.get(ob.get("wid"), [])) if e <= n}
            sif, sf = int(_num(get("support_interface_filament"))), int(_num(get("support_filament")))
            sif, sf = max(sif, 0), max(sf, 0)                    # a negative slot is no slot (plate_filaments ignores it)
            sif, sf = (sif if sif <= n else 1), (sf if sf <= n else 1)
            # (3) the interface slot is not a part filament
            if sif and sif in parts:
                rep.warn("R42", "plate %d" % k, "%s: the support interface filament %d (%s) also prints the part. Choose a support_interface_filament "
                        "the part does not use." % (name, sif, mats[sif]), keys=["slot"])
            # (2) pairs: (body, interface) and (body, base); same material is mode same (no finding)
            not_for_body = str(get("support_interface_not_for_body", "1")) in ("1", "true")
            checks = [(sif, "interface", False, "")] if sif else []
            checks += [(sf, "base (support_filament = %d)" % sf, True, " Set support_filament = 0: the base then prints in the filament that the printer has loaded at that moment, so in one of the filaments of the plate.")] if sf else []
            if sif and not not_for_body:
                checks.append((sif, "base (support_interface_not_for_body is off)", True, " Set support_interface_not_for_body = true."))
            for body in sorted(b for b in parts if b in mats):      # a part slot above n is R27's finding, not a pair
                for s, role, as_base, fix in checks:
                    if s == body or s in parts or recipes.same_material(mats[s], mats[body]) or pair_ok(mats[body], mats[s], as_base):
                        continue
                    why = next((r["why"] for r in refuse if mats[body] in r["body"] and r["with"] == mats[s]), "")
                    good = sorted({r["with"] for r in allowed if mats[body] in r["body"]})
                    if not as_base and good:
                        fix = " For %s the list has: %s." % (mats[body], ", ".join(good))
                    rep.warn("R42", "plate %d" % k, "%s: %s (filament %d) as the support %s under %s (filament %d) is not on the builder's P1S list, which it uses for every printer.%s%s" % (
                        name, mats[s], s, role, mats[body], body, (" " + why) if why else "", fix), keys=["pair"])
            # R43: gaps
            top, bottom = _num(get("support_top_z_distance")), _num(get("support_bottom_z_distance"))
            tower = k in getattr(pkg, "_tower_plates", set())
            rounds = tower or str(get("independent_support_layer_height", "1")) not in ("1", "true")
            why = "when the prime tower is on" if tower else "when independent_support_layer_height is off"
            layers = [("", _num(get("layer_height"), 0.2))]
            layers += [(" (height range %s-%s mm)" % (_g(lo), _g(hi)), _num(o.get("layer_height"), 0)) for lo, hi, o in ranges.get(ob.get("wid"), [])]
            # top gap 0: Studio prints the bottom and raft gaps at 0 too (Slicing.cpp [S10]), so only the top gap is checked
            gaps = [("top", top), ("bottom", bottom)] if top > 0 else [("top", top)]
            if top > 0 and _num(get("raft_layers")) > 0:
                gaps.append(("raft", _num(get("raft_contact_distance"))))
            for where, lh in layers:
                for g_name, g in gaps:
                    if not rounds or lh <= 0 or g <= 0:
                        continue
                    e = recipes.effective_gap(g, lh, True)
                    if abs(e - g) > 1e-6:
                        rep.warn("R43", "plate %d" % k, "%s%s: %s support gap %.2f mm prints as %.2f mm (Studio rounds support gaps to whole layers %s)." % (
                            name, where, g_name, g, e, why), keys=["gap"])
            if top == 0 and all(not sif or recipes.same_material(mats[sif], mats[b]) for b in parts if b in mats):
                rep.warn("R43", "plate %d" % k, "%s: top support gap 0 with the part's own filament: the support fuses to the part." % name,
                        keys=["gap"])
            if bottom == 0 and top > 0:
                rep.warn("R43", "plate %d" % k, "%s: support_bottom_z_distance 0 prints as the top gap (%.2f mm) in every Studio from 2.8.2 to "
                        "2.9.2 build 65, not as no gap." % (name, top), keys=["bottom_gap"])


def _g(x):
    return ("%.3f" % x).rstrip("0").rstrip(".")


def _range_filaments(pkg, rm, plate_map, n):
    """{plate: filaments the height ranges of its objects print with}. Bad files give nothing here; R40 reports them."""
    from . import ranges as rg
    if rm is None or not pkg.has(rg.FILE):
        return {}
    try:
        by_obj, _p = rg.parse(pkg.text(rg.FILE))
    except Exception:                                        # noqa: BLE001 - untrusted input, R40 reports it
        return {}
    order = []
    for it in rm["items"]:
        if it.get("objectid") not in order:
            order.append(it.get("objectid"))
    out = {}
    for idx, rs in by_obj.items():
        if 1 <= idx <= len(order):
            wid = order[idx - 1]
            fil = {e for e in rg.extruders(rs) if e <= n}
            for (w, _i), k in plate_map.items():
                if w == wid and fil:
                    out.setdefault(k, set()).update(fil)
    return out


def check_height_ranges(pkg, rep, cfg, ps):
    """R40, Metadata/layer_config_ranges.xml (height ranges). See ranges.py for the Studio source behind each check."""
    from . import ranges as rg
    from . import rules_package as rp
    W = rg.FILE
    by_obj, probs = rg.parse(pkg.text(W)) if pkg.has(W) else ({}, [])
    for pr in probs:
        rep.err("R40", W, pr)
    insts, rm = instances(pkg, rep)
    order = []                                               # model object order = first build item of each object (bbs_3mf.cpp)
    for it in (rm["items"] if rm else []):
        if it.get("objectid") not in order:
            order.append(it.get("objectid"))
    height = {}
    for it in insts:
        if it["idx"] == 0:
            height[it["wid"]] = it["bbox"][1][2] - it["bbox"][0][2]
    ms = rp.parse_model_settings(pkg, rep) if pkg.has("Metadata/model_settings.config") else None
    msobj = {o["id"]: o for o in ms["objects"]} if ms else {}
    names = {wid: (msobj.get(wid, {}).get("meta") or {}).get("name") or ("object %s" % wid) for wid in order}
    limits = rg.layer_limits(cfg)
    region = ps.region_options if ps is not None and getattr(ps, "region_options", None) else None
    sig = {}
    for idx, rs in sorted(by_obj.items()):
        if idx > len(order):
            rep.err("R40", W, "object id %d: the model has %d object(s); Studio drops these ranges" % (idx, len(order)))
            continue
        wid = order[idx - 1]
        where = "object %d (%s)" % (idx, names.get(wid))
        errs, warns = rg.check(rs, where, limits, None, height.get(wid))
        for e in errs:
            if "overlaps" in e or "outside the nozzle" in e:       # Studio trims or drops the ranges and loads the file
                rep.warn("R40", W, e, keys=["dropped"])
            else:
                rep.err("R40", W, e)
        for w_ in warns:
            rep.warn("R40", W, w_)
        if region is not None:
            for lo, hi, opts in rs:
                bad = sorted(k for k in opts if k not in ("layer_height", "extruder") and (k not in region or k in RANGE_EXCLUDED))
                if bad:
                    rep.warn("R40", W, "%s range %s-%s mm: %s cannot be set in a height range (Studio uses only layer_height and the settings a part can have)" % (
                        where, rg._g(lo), rg._g(hi), ", ".join(bad)), keys=["dropped"])
                for k, v in opts.items():
                    if k in region:
                        rp._override(k, v, ps, "%s range %s-%s mm" % (where, rg._g(lo), rg._g(hi)), rep, "R40")
        nf = len(cfg.get("filament_colour") or []) or 1
        for lo, hi, opts in rs:
            if "extruder" in opts:
                try:
                    e = int(opts["extruder"])
                except ValueError:
                    e = -1
                if not (0 <= e <= nf):
                    rep.err("R40", W, "%s range %s-%s mm: extruder %r is not 0 (the object's filament) or a filament slot 1..%d" % (
                        where, rg._g(lo), rg._g(hi), opts["extruder"], nf))
        om = (msobj.get(wid) or {}).get("meta") or {}
        def eff(key, default):
            return str(om.get(key, cfg.get(key, default)))
        if eff("enable_support", "0") in ("1", "true") and eff("support_type", "").startswith("tree") and eff("support_style", "default") == "tree_organic":
            rep.err("R40", W, "%s has height ranges and organic tree supports; Studio does not slice that (Print.cpp: \"Variable layer height is not supported with Organic supports\")" % where)
        sig[wid] = rg.signature(rs, _num(om.get("layer_height", cfg.get("layer_height")), 0.2))
    # a plate with a prime tower needs one layer z series for all its objects (Print.cpp, "The prime tower requires that all objects are sliced with the same layer heights")
    plate_map, _n = plate_of_instances(pkg)
    on_plate = {}
    hidden = {(it["wid"], it["idx"]) for it in insts if not it["printable"]}
    for (wid, i), k in plate_map.items():
        if (wid, i) not in hidden:
            on_plate.setdefault(k, set()).add(wid)
    for k in sorted(getattr(pkg, "_tower_plates", set())):
        wids = sorted(on_plate.get(k, ()))
        own = {w: _num(((msobj.get(w) or {}).get("meta") or {}).get("layer_height", cfg.get("layer_height")), 0.2) for w in wids}
        if len(set(own.values())) > 1:
            rep.err("R40", "plate %d" % k, "plate %d has a prime tower and objects with different layer heights (%s). Studio needs one layer height for every object "
                    "on a plate with a prime tower: give them the same layer_height, or put them on separate plates" % (
                        k, ", ".join("%s: %s mm" % (names.get(w, w), _g(h)) for w, h in own.items())), keys=["layer_height"])
        elif len(wids) > 1 and any(w in sig for w in wids) and len({sig.get(w, ()) for w in wids}) > 1:
            rep.err("R40", "plate %d" % k, "the plate has a prime tower and objects with different height ranges (%s). Studio needs one layer height "
                    "series for every object on a plate with a prime tower: give them the same ranges, or put them on separate plates" % ", ".join(
                        names.get(w, w) for w in wids))


def _guarded(rep, rule, fn, *a):
    """Run one rule group. A malformed file must give a finding, never a traceback."""
    try:
        return fn(*a)
    except (MemoryError, KeyboardInterrupt):
        raise
    except ProfileError as e:                                # the presets on this computer, not the file
        rep.err(rule, "validator", "this check could not run: %s" % e)
        return None
    except Exception as e:                                   # noqa: BLE001 - untrusted input
        rep.err(rule, "validator", "the file is malformed in a way this check cannot read (%s: %s)" % (type(e).__name__, str(e)[:120]))
        return None


def validate(source, *, privacy=False):
    """source: path or file object. Returns a Report. privacy: also run the personal-data scan (warnings only)."""
    rep = Report()
    try:
        pkg = Pkg(source, rep)
    except Exception as e:                                   # noqa: BLE001
        rep.err("G1", "archive", "cannot read the archive (%s: %s)" % (type(e).__name__, str(e)[:120]))
        return rep
    if pkg.z is None:
        return rep
    try:
        _guarded(rep, "R19", check_package, pkg, rep)
        check_root_model_app = _guarded(rep, "R1", check_root_model, pkg, rep)
        _validate_rest(pkg, rep, check_root_model_app, privacy)
    finally:
        pkg.z.close()                                        # Windows cannot rename or delete an open file
    return rep


def _validate_rest(pkg, rep, check_root_model_app, privacy_scan=False):
    seen = len(rep.findings)
    cfg = _guarded(rep, "R15", pkg.json, "Metadata/project_settings.config") if pkg.has("Metadata/project_settings.config") else None
    if cfg is None and not pkg.has("Metadata/project_settings.config"):
        rep.err("R15", "Metadata/project_settings.config", "missing")
    if cfg is None and pkg.has("Metadata/project_settings.config") and not rep.errors_for("R15", "G5") and len(rep.findings) == seen:
        rep.err("R15", "Metadata/project_settings.config", "must be a JSON object, found null")
    if cfg is not None and not isinstance(cfg, dict):
        rep.err("R15", "Metadata/project_settings.config", "must be a JSON object, found %s" % type(cfg).__name__)
        cfg = None
    table_ok = True
    if isinstance(cfg, dict):
        rep.studio_version = cfg["version"] if isinstance(cfg.get("version"), str) else None
        bad = [k for k, v in cfg.items() if not (isinstance(v, str) or (isinstance(v, list) and all(isinstance(x, str) for x in v)))]
        if bad:
            rep.err("R15", "Metadata/project_settings.config", "values must be strings or lists of strings: %s" % ", ".join(bad[:5]))
            table_ok = False                 # the table rules assume strings; checking them would only repeat this error
    else:
        cfg = None
    if cfg is not None and table_ok:
        from . import rules_config
        app = check_root_model_app
        ps = _guarded(rep, "R10", rules_config.load_profiles, cfg, app, rep)
        rep.tables_applied = ps is not None
        _pm, nplates = _guarded(rep, "R30", plate_of_instances, pkg) or ({}, 0)
        n_fil = len(cfg.get("filament_colour") or []) or 1
        if ps is not None:
            _guarded(rep, "R15", rules_config.check, cfg, rep, ps, nplates)
        from . import rules_package
        _guarded(rep, "R25", rules_package.check, pkg, rep, cfg, ps, n_fil)
        multi = len(cfg.get("nozzle_diameter") or []) > 1 if isinstance(cfg.get("nozzle_diameter"), list) else False
        sim = _guarded(rep, "S1", simulate_load, cfg, check_root_model_app, ps, nplates) if ps is not None and not multi else None
        if sim is not None:
            eff, lost = sim
            # each key is reported once: R3 already named the unlisted keys, R13 the missing project options
            r3 = getattr(rep, "r3_keys", set())
            lost = [l for l in lost if not (l.reason.startswith("not listed") and l.key in r3) and not l.reason.startswith("project options missing")]
            if eff is None or lost:
                grouped = {}
                for l in lost:
                    grouped.setdefault(l.reason, []).append(l)
                for reason, ls in grouped.items():
                    # an unlisted value: Studio loads the file and resets it (R3); the other reasons make it drop every setting
                    (rep.warn if reason.startswith("not listed") else rep.err)("S1", "load simulator", "%d setting(s) would not survive opening the file in the Studio app (the command-line slicer keeps them; Preset.cpp load_external_preset, 2.8.2 :2263, 2.9.1 :2331) - %s: %s%s" % (
                        len(ls), reason, ", ".join(l.key for l in ls[:8]), " ..." if len(ls) > 8 else ""), keys=[l.key for l in ls])
    _guarded(rep, "R33", check_privacy, pkg, rep, privacy_scan)
    if cfg is not None and table_ok:
        _guarded(rep, "R37", check_wipe_tower, pkg, rep, cfg)
        _guarded(rep, "R42", check_support, pkg, rep, cfg)
        _guarded(rep, "R40", check_height_ranges, pkg, rep, cfg, ps)
        _guarded(rep, "R41", check_load_line, pkg, rep, cfg)


def simulate_load(cfg, app, ps, nplates):
    from . import simulate
    return simulate.simulate(cfg, app, ps, nplates)
