"""The review pack: codes instead of names, the same totals, and no pack at all when a real value is left in it."""
import csv
import io
import zipfile

import pytest

from test_quality import app, survey_form  # noqa: F401
from test_access import full  # noqa: F401


def pack(app, tmp_path):
    import review_pack
    app.c.post("/api/publish")
    return review_pack, review_pack.make(app.DATA, tmp_path / "out")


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
    for spoil in (dict(name="errors.csv", line="Record0001,See Ada,High,no"), dict(name="captures.csv", line="Record0001,1234,,,,,,,,lamp_twice"), dict(name="repairs.csv", line=",,Ring 0803 555 1234,Open,,,")):
        monkeypatch.setattr(rp, "data_files", lambda *a: (lambda f: dict(f, **{spoil["name"]: f[spoil["name"]] + spoil["line"] + "\r\n"}))(was(*a)))
        with pytest.raises(ValueError, match="No pack was made"):
            rp.make(full.DATA, tmp_path / "two")
    assert not (tmp_path / "two").exists()


def test_ordinary_names_and_other_files_do_not_matter(full, tmp_path, monkeypatch):
    full.LIVE_D.run("update farmers set farmer='Good Friday' where rowid=1")
    full.LIVE_D.run("update farmers set farmer='Open' where rowid=2")
    rp, path = pack(full, tmp_path)
    data = zipfile.ZipFile(path).read("data/lamps.csv").decode()
    assert "Friday" not in data and "Open" not in data
    extra = rp.ROOT / "docs" / "Someone Real.md"
    extra.write_text("x")
    try:
        assert "docs/Someone Real.md" not in rp.app_code()[0]
    finally:
        extra.unlink()
