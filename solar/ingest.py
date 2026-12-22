"""Reading SW Maps exports, whatever shape they arrive in.

Teams share exports in many ways: one zip per officer, a OneDrive zip of zips, a KMZ, or a zip with the
CSVs and a Media folder at any depth. File names follow no rule. So nothing here relies on a name:

* every upload is unpacked to any depth (zip in zip in zip), each archive kept with its fingerprint;
* an "export" is any archive or folder holding a layer CSV (a CSV with Latitude/Longitude and the
  template's questions) or a KML/KMZ with placemarks;
* the layer is checked against the approved SW Maps template (template.py) and accepted or rejected
  with a reason (BRD R31);
* facts that matter for tamper checks are kept: the modified time of each file inside the archive, the
  raw bytes of the CSV (line endings, byte-order mark, date format), and FEATURE_POINTS for a cross-check.
"""
import csv
import hashlib
import html
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from . import template as tpl_mod

IMG_EXT = (".jpg", ".jpeg", ".png", ".heic", ".webp")
MAX_DEPTH = 6
MAX_MEMBER = 60 * 1024 * 1024        # one file inside an archive: anything bigger is skipped, not read


def sha256(data):
    return hashlib.sha256(data).hexdigest()


@dataclass
class Export:
    """One SW Maps export as it was shared."""
    id: str                      # first 12 of the SHA-256 of the archive (or file) it came from
    label: str                   # what the person would call it: the archive's name without extension
    chain: list                  # where it sat: ["upload.zip", "inner.zip"]
    sha256: str
    kind: str = ""               # csv | kmz
    accepted: bool = False
    reason: str = ""             # why it was rejected, in plain words
    template: str = ""           # template name + version it matched
    score: float = 0.0
    layer_file: str = ""
    headers: list = field(default_factory=list)
    rows: list = field(default_factory=list)          # list of {header: value}, as in the file
    points: list = field(default_factory=list)        # FEATURE_POINTS rows, for the cross-check
    photos: dict = field(default_factory=dict)        # lower-case base name -> bytes
    entry_times: dict = field(default_factory=dict)   # member name -> datetime (as stored in the archive)
    csv_raw: bytes = b""
    other_layers: list = field(default_factory=list)  # other layer CSVs in the same export (names)

    def public(self):
        return {k: v for k, v in self.__dict__.items() if k not in ("rows", "points", "photos", "csv_raw")}


# ------------------------------------------------------------------ CSV helpers
def decode(data):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", "replace")


def csv_rows(data):
    text = decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        return [], []
    head = [h.strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        r = list(r) + [""] * (len(head) - len(r))
        out.append({h: (r[i] or "").strip() for i, h in enumerate(head) if h})
    return head, out


def is_layer_csv(head):
    keys = {tpl_mod.norm(h) for h in head}
    return bool({"latitude", "lat"} & keys) and bool({"longitude", "lon"} & keys)


def layer_name_from_file(fname, export_label=""):
    """'Unity FG_Alara_Solar Malp monitoring_MALP_-_Solar_Light_Project_-_23_24.csv' -> the layer part.
    SW Maps writes <project>_<layer>.csv with spaces and '/' turned into '_'."""
    stem = PurePosixPath(fname).stem
    if export_label and stem.startswith(export_label + "_"):
        return stem[len(export_label) + 1:]
    return stem


SYSTEM_SUFFIXES = ("_feature_points", "_photos", "_tracks", "_track_points")


# ------------------------------------------------------------------ KML helpers
TABLE_ROW = re.compile(r"<tr\b[^>]*>\s*<t[dh]\b[^>]*>(.*?)</t[dh]>\s*<t[dh]\b[^>]*>(.*?)</t[dh]>\s*</tr>", re.S | re.I)
EXT_DATA = re.compile(r"<Data\b[^>]*\bname\s*=\s*[\"']([^\"']*)[\"'][^>]*>.*?<value>(.*?)</value>\s*</Data>", re.S | re.I)
SIMPLE_DATA = re.compile(r"<SimpleData\b[^>]*\bname\s*=\s*[\"']([^\"']*)[\"'][^>]*>(.*?)</SimpleData>", re.S | re.I)


def _cdata(v):
    return re.sub(r"^\s*<!\[CDATA\[|\]\]>\s*$", "", (v or "").strip())


def _strip(v):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", v or ""))).strip()


def kml_rows(kml):
    """Placemarks of a SW Maps (or Google Earth / QGIS) KML as {label: value} rows, like the CSV export."""
    head, rows = [], []
    layer = ""
    m = re.search(r"<Folder>\s*<name>(.*?)</name>", kml, re.S | re.I)
    if m:
        layer = _strip(_cdata(m.group(1)))
    for pm in re.findall(r"<Placemark\b[^>]*>(.*?)</Placemark>", kml, re.S | re.I):
        desc = re.search(r"<description>(.*?)</description>", pm, re.S | re.I)
        desc = _cdata(desc.group(1) if desc else "")
        if "&lt;" in desc and not re.search(r"<t[dr]\b", desc, re.I):
            desc = html.unescape(desc)
        row = {}
        for k in ("Feature ID", "Time", "Remarks", "Fix Quality"):
            mm = re.search(re.escape(k).replace(r"\ ", r"\s*") + r"\s*:\s*([^<]*)", desc, re.I)
            if mm:
                row["ID" if k == "Feature ID" else k] = _strip(mm.group(1))
        pairs = TABLE_ROW.findall(desc) + [(n, _cdata(v)) for n, v in EXT_DATA.findall(pm) + SIMPLE_DATA.findall(pm)]
        for label, val in pairs:
            label = _strip(label)
            if not label:
                continue
            img = re.search(r"src\s*=\s*['\"]([^'\"]+)['\"]", val, re.I)
            row[label] = unquote(html.unescape(img.group(1))).split("/")[-1] if img else _strip(val)
        c = re.search(r"<coordinates>\s*([-\d.]+)\s*,\s*([-\d.]+)(?:\s*,\s*([-\d.]+))?", pm, re.I)
        if c:
            row["Longitude"], row["Latitude"] = c.group(1), c.group(2)
            if c.group(3):
                row.setdefault("Elevation", c.group(3))
        for k in row:
            if k not in head:
                head.append(k)
        rows.append(row)
    return layer, head, rows


# ------------------------------------------------------------------ unpacking
@dataclass
class _Node:
    """An archive (or the upload itself) with the files directly inside it."""
    name: str
    chain: list
    data: bytes
    files: dict = field(default_factory=dict)    # member path -> bytes
    times: dict = field(default_factory=dict)    # member path -> datetime


class _Member:
    """A photo still inside its zip: read only when a check asks for it, so big exports don't sit in memory twice."""
    __slots__ = ("z", "info")

    def __init__(self, z, info):
        self.z, self.info = z, info

    def read(self):
        return self.z.read(self.info)


class LazyPhotos(dict):
    """name -> photo bytes; photos still in the zip are read on each look-up and never kept."""
    def __getitem__(self, k):
        v = dict.__getitem__(self, k)
        return v.read() if isinstance(v, _Member) else v

    def get(self, k, default=None):
        return self[k] if k in self else default

    def values(self):
        return [self[k] for k in self]

    def items(self):
        return [(k, self[k]) for k in self]


def _open_zip(data):
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return None


def _walk(name, data, chain, depth, out, problems):
    z = _open_zip(data)
    if z is None:
        out.append(_Node(name, chain, data, {name: data}, {}))
        return
    node = _Node(name, chain, data)
    for info in z.infolist():
        if info.is_dir() or info.file_size > MAX_MEMBER:
            if info.file_size > MAX_MEMBER:
                problems.append(f"{' > '.join(chain)} > {info.filename}: skipped, larger than 60 MB")
            continue
        member = info.filename.replace("\\", "/")
        if member.startswith("__MACOSX/") or PurePosixPath(member).name.startswith("._"):
            continue
        if member.lower().endswith(IMG_EXT):            # photos stay in the zip until a check reads them
            node.files[member] = _Member(z, info)
            try:
                node.times[member] = datetime(*info.date_time)
            except ValueError:
                pass
            continue
        try:
            b = z.read(info)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
            problems.append(f"{' > '.join(chain)} > {member}: could not be read ({e})")
            continue
        low = member.lower()
        if low.endswith(".zip") and depth < MAX_DEPTH:
            _walk(PurePosixPath(member).name, b, chain + [PurePosixPath(member).name], depth + 1, out, problems)
            continue
        node.files[member] = b
        try:
            node.times[member] = datetime(*info.date_time)
        except ValueError:
            pass
    if node.files:
        out.append(node)


def _groups(node):
    """Split one archive into exports: each folder holding a layer CSV (or a KML) is one export.
    Photos are looked up in that folder first, then anywhere in the same archive."""
    folders = {}
    for member, b in node.files.items():
        p = PurePosixPath(member)
        low = p.name.lower()
        if low.endswith(".csv"):
            folders.setdefault(str(p.parent), {"csv": [], "kml": []})["csv"].append(member)
        elif low.endswith(".kml") or low.endswith(".kmz"):
            folders.setdefault(str(p.parent), {"csv": [], "kml": []})["kml"].append(member)
    return folders


def read_upload(name, data, templates):
    """All exports found in one uploaded file, accepted or rejected. Returns (exports, problems)."""
    nodes, problems = [], []
    _walk(name, data, [name], 0, nodes, problems)
    exports = []
    for node in nodes:
        photos_all = LazyPhotos((PurePosixPath(m).name.lower(), b) for m, b in node.files.items() if m.lower().endswith(IMG_EXT))
        groups = _groups(node)
        if not groups:
            if node.files and not photos_all:
                problems.append(f"{' > '.join(node.chain)}: no SW Maps data inside (no CSV, KML or KMZ)")
            continue
        for folder, g in groups.items():
            exports += _exports_in(node, folder, g, photos_all, templates, problems)
    return exports, problems


def _under(member, folder):
    """True when `member` sits in `folder` or below it ('.' is the archive root, which holds everything)."""
    return folder in ("", ".") or member == folder or member.startswith(folder.rstrip("/") + "/")


def _label(node, folder):
    base = PurePosixPath(node.name).stem
    if folder not in ("", ".") and len(node.chain) == 1 and node.name == PurePosixPath(node.name).name:
        return PurePosixPath(folder).name or base
    return base


def _exports_in(node, folder, g, photos_all, templates, problems):
    out = []
    label = _label(node, folder)
    in_folder = {PurePosixPath(m).name.lower(): b for m, b in node.files.items()
                 if _under(m, folder) and m.lower().endswith(IMG_EXT)}
    photos = LazyPhotos(dict.items(photos_all))
    photos.update(in_folder)
    times = {m: t for m, t in node.times.items() if _under(m, folder)}
    digest = sha256(node.data)

    # CSV exports: one export per folder, its layer = the best-matching layer CSV
    layers, points = [], []
    for m in g["csv"]:
        head, rows = csv_rows(node.files[m])
        stem = PurePosixPath(m).stem.lower()
        if stem.endswith("_feature_points"):
            points = rows
            continue
        if stem.endswith(SYSTEM_SUFFIXES) or not is_layer_csv(head):
            continue
        layers.append((m, head, rows))
    if layers:
        best = None
        for m, head, rows in layers:
            lname = layer_name_from_file(PurePosixPath(m).name, label)
            for t in templates:
                s = tpl_mod.match_score(t, lname, head)
                if best is None or s > best[0]:
                    best = (s, t, m, head, rows)
        s, t, m, head, rows = best
        ex = Export(id=(digest[:8] + sha256(m.encode())[:4]), label=label, chain=node.chain + ([folder] if folder not in ("", ".") else []),
                    sha256=digest, kind="csv", layer_file=PurePosixPath(m).name, headers=head, rows=rows, points=points,
                    photos=photos, entry_times={k: v for k, v in times.items()}, csv_raw=node.files[m],
                    other_layers=[PurePosixPath(x[0]).name for x in layers if x[0] != m])
        _gate(ex, s, t)
        out.append(ex)
    # KML / KMZ exports
    for m in g["kml"]:
        b = node.files[m]
        kml_photos = LazyPhotos(dict.items(photos))
        if m.lower().endswith(".kmz"):
            z = _open_zip(b)
            if z is None:
                problems.append(f"{' > '.join(node.chain)} > {m}: not a readable KMZ")
                continue
            names = z.namelist()
            kmls = [n for n in names if n.strip().lower().endswith(".kml")]
            if not kmls:
                problems.append(f"{' > '.join(node.chain)} > {m}: no KML inside")
                continue
            kml = decode(z.read(next((n for n in kmls if PurePosixPath(n.strip()).name.lower() == "doc.kml"), kmls[0])))
            for info in z.infolist():
                if info.filename.lower().endswith(IMG_EXT):
                    kml_photos[PurePosixPath(info.filename).name.lower()] = _Member(z, info)
            ktimes = {}
            for info in z.infolist():
                try:
                    ktimes[info.filename] = datetime(*info.date_time)
                except ValueError:
                    pass
            digest_k = sha256(b)
        else:
            kml, ktimes, digest_k = decode(b), {m: times.get(m)} if times.get(m) else {}, sha256(b)
        layer, head, rows = kml_rows(kml)
        if not rows:
            continue
        best = max(((tpl_mod.match_score(t, layer, head), t) for t in templates), key=lambda x: x[0], default=(0, None))
        ex = Export(id=digest_k[:12], label=PurePosixPath(m).stem if len(g["kml"]) > 1 or not g["csv"] else label,
                    chain=node.chain + [PurePosixPath(m).name], sha256=digest_k, kind="kmz", layer_file=PurePosixPath(m).name,
                    headers=head, rows=rows, photos=kml_photos, entry_times=ktimes)
        _gate(ex, best[0], best[1])
        out.append(ex)
    return out


ACCEPT_SCORE = 0.85


def _gate(ex, score, t):
    ex.score = round(score, 2)
    if t is None:
        ex.reason = "no approved SW Maps template is loaded"
        return
    ex.template = f"{t.name} {t.version}".strip()
    if score >= ACCEPT_SCORE and ex.rows:
        ex.accepted = True
        return
    if not ex.rows:
        ex.reason = "the layer has no points"
    else:
        missing = sorted(t.field_keys() - {tpl_mod.norm(h) for h in ex.headers})
        names = [f.name for f in t.fields if tpl_mod.norm(f.name) in missing]
        ex.reason = (f"not the approved template ({t.name} {t.version}): "
                     + (f"{len(names)} of its {len(t.fields)} questions are missing, e.g. " + "; ".join(names[:3])
                        if names else "different layer"))
