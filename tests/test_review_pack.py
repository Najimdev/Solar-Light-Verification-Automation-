"""The review pack: codes instead of names, the same totals, and no pack at all when a real value is left in it."""
import csv
import io
import zipfile

import pytest

from test_quality import app, survey_form  # noqa: F401
from test_access import full  # noqa: F401


MADE_UP = "Field Person, Same Phone, fc@example.com, fd@example.com"          # names these tests use themselves


def pack(app, tmp_path):
    import review_pack
    app.c.post("/api/publish")
    return review_pack, review_pack.make(app.DATA, tmp_path / "out", MADE_UP)


def rows(z, name):
    return list(csv.DictReader(io.StringIO(z.read("data/" + name).decode("utf-8-sig"))))


def test_the_review_pack_has_codes_and_the_same_totals(full, tmp_path):
    app = full
    rp, path = pack(app, tmp_path)
    z = zipfile.ZipFile(path)
    names = z.namelist()
    assert "code/app.py" in names and "code/docs/START-HERE-for-reviewers.md" in names and "code/tests/test_team.py" in names
    assert not [n for n in names if n.endswith((".swmt", ".db", ".zip", ".xlsx", ".jpg")) or "templates_swmt" in n]
    items = app.LIVE_W.items("solar")[0]
    data = "\n".join(z.read(n).decode() for n in names if n.startswith("data/"))
    for L in items:
        for v in (L["farmer"], L["comm"], L["group"], L["fa"], L["id"]):
            assert not v or v not in data, v
    caps, lamps, tot = rows(z, "captures.csv"), rows(z, "lamps.csv"), {r["total"]: int(r["to_date"]) for r in rows(z, "totals.csv")}
    assert len(caps) == len(items) and len(lamps) == tot["Captured"] == app.view_ctx()["kp"]["lamps"]
    assert sum(r["stage"] == "approved" for r in lamps) == tot["Final approved"] and len(rows(z, "repairs.csv")) == tot["Repairs"]
    assert len({r["lamp"] for r in caps}) == len({L["num"] for L in items})      # a lamp captured twice still shows as the same lamp twice


def test_no_pack_when_a_real_value_is_left(full, tmp_path, monkeypatch):
    rp, _ = pack(full, tmp_path)
    was = rp.data_files

    def spoiled(*a):
        files, c = was(*a)
        return dict(files, **{"errors.csv": files["errors.csv"] + "x,See " + next(iter(c.maps["Farmer"])) + ",High,no\r\n"}), c
    monkeypatch.setattr(rp, "data_files", spoiled)
    with pytest.raises(ValueError, match="errors.csv still holds a real value"):
        rp.make(full.DATA, tmp_path / "two")
    assert not (tmp_path / "two").exists()
