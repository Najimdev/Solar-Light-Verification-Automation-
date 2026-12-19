"""The SW Maps template that every accepted export must match.

An SW Maps template (.swmt) is a small SQLite file: one row per layer in `feature_layers` and one row
per question in `attribute_fields`. The app keeps the approved template in `solar/templates_swmt/`
(another .swmt can be added there, or uploaded in Settings). An export is accepted only when one of
its layer CSVs carries the template's layer name and its fields: that is the gate (BRD R31).

Each field gets a ROLE (lamp number, community, farmer group, photo slot ...) found from its label,
so the rest of the app never depends on the exact wording of a label.
"""
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE_DIR = HERE / "templates_swmt"


def norm(s):
    """Label key: lower case, letters and digits only, single spaces ('Lamp  Batch_Number ' -> 'lamp batch number')."""
    return " ".join(re.findall(r"[a-z0-9]+", str(s or "").lower()))


# role -> words that must all be in the label (first match wins, in this order)
ROLE_RULES = [
    ("trainer_id", ["trainer", "id"]),
    ("captured_by", ["trainer", "name"]),
    ("captured_by", ["enumerator"]),
    ("farmer_group", ["farmer", "group"]),
    ("lamp_number", ["lamp", "number"]),
    ("lamp_number", ["batch", "number"]),
    ("community", ["community"]),
    ("condition", ["condition"]),
    ("comment", ["comment"]),
]


@dataclass
class Field:
    name: str
    data_type: str
    choices: list = field(default_factory=list)
    role: str = ""


@dataclass
class Template:
    name: str              # layer name, e.g. "MALP - Solar Light Project - 23/24"
    version: str           # from the file name, e.g. "v1.3"
    source: str
    fields: list

    @property
    def photo_fields(self):
        return [f for f in self.fields if f.data_type == "PHOTO"]

    def role(self, role):
        return next((f for f in self.fields if f.role == role), None)

    def field_keys(self):
        return {norm(f.name) for f in self.fields}

    def layer_key(self):
        return norm(self.name)

    def photo_slot(self, f):
        """Short name for a photo field: 'Full Picture (Farmer can be close)' -> 'Full picture'."""
        n = norm(f.name)
        if "up close" in n or "close up" in n or "closeup" in n:
            return "Up close"
        if "full" in n:
            return "Full picture"
        return re.sub(r"^.*? - ", "", f.name).strip() or f.name

    def summary(self):
        return {"name": self.name, "version": self.version, "source": self.source,
                "fields": [{"name": f.name, "type": f.data_type, "role": f.role, "choices": f.choices} for f in self.fields]}


def _role_of(f):
    n = set(norm(f.name).split())
    if f.data_type == "PHOTO":
        return "photo"
    for role, words in ROLE_RULES:
        if all(w in n for w in words):
            return role
    return ""


def load(path):
    path = Path(path)
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        layers = con.execute("select uuid, name, geom_type from feature_layers").fetchall()
        if not layers:
            raise ValueError("the template has no layers")
        uuid, name, _geom = layers[0]
        rows = con.execute("select field_name, data_type, field_choices from attribute_fields where layer_id = ?",
                           (uuid,)).fetchall()
    finally:
        con.close()
    fields = []
    seen = set()
    for fname, dtype, choices in rows:
        ch = [c for c in (choices or "").split("||") if c and c.strip("-")]
        f = Field(fname, (dtype or "TEXT").upper(), ch)
        f.role = _role_of(f)
        if f.role and f.role != "photo" and f.role in seen:
            f.role = ""
        seen.add(f.role)
        fields.append(f)
    m = re.search(r"v\d+(?:\.\d+)*", path.stem)
    return Template(name=name, version=m.group(0) if m else "", source=path.name, fields=fields)


def available(extra_dir=None):
    dirs = [TEMPLATE_DIR] + ([Path(extra_dir)] if extra_dir else [])
    out = []
    for d in dirs:
        if d.is_dir():
            for p in sorted(d.glob("*.swmt")):
                try:
                    out.append(load(p))
                except (sqlite3.Error, ValueError):
                    pass
    return out


def match_score(tpl, layer_name, headers):
    """0..1: how well a layer CSV (its layer name from the file name + its column headers) fits the template."""
    keys = {norm(h) for h in headers}
    wanted = tpl.field_keys()
    have = len(wanted & keys) / max(1, len(wanted))
    if layer_name and norm(layer_name).replace(" ", "") == tpl.layer_key().replace(" ", ""):
        have = min(1.0, have + 0.05)
    return have
