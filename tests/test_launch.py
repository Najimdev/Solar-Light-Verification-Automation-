"""Starting from the shared folder: the laptop's own copy, updates, going back, half an update, no folder (launch.py).

What only Windows can show (start.bat, the icon, the .vbs) is started by the "windows" job in .github/workflows/ci.yml.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import launch  # noqa: E402
import make_files_list  # noqa: E402

pytest.importorskip("flask")


@pytest.fixture()
def pc(tmp_path, monkeypatch):
    """A laptop with the app in a shared folder; start() does what the icon does, without opening the app."""
    class PC:
        shared, root = tmp_path / "OneDrive" / "Premium Project", tmp_path / "local" / "SolarLampVerification"

        def start(self, where=None):
            env = dict(os.environ, SOLAR_ROOT=str(self.root), SOLAR_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1", OneDrive=str(tmp_path / "OneDrive"))
            r = subprocess.run([sys.executable, str(Path(where or self.shared) / "launch.py"), "--check"], capture_output=True, text=True, env=env, timeout=300)
            try:
                return json.loads(r.stdout.strip().splitlines()[-1])
            except ValueError:
                return dict(app="", version="", note=r.stdout.strip(), error=r.stderr[-300:])

        def release(self, version, **changes):
            (self.shared / "VERSION").write_text(version + "\n")
            for rel, text in changes.items():
                (self.shared / rel.replace("__", "/")).write_text(text)
            (self.shared / "FILES.json").write_text(json.dumps(launch.app_files(self.shared)))
    p = PC()
    files = launch.app_files(ROOT)
    for rel in files:
        (p.shared / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, p.shared / rel)
    p.release("2.0")
    return p


def test_the_file_list_is_up_to_date():
    assert (ROOT / "FILES.json").read_text(encoding="utf-8") == make_files_list.text(), "run: python tools/make_files_list.py"
    assert (ROOT / "tools" / "review_files.json").read_text(encoding="utf-8") == make_files_list.review_text(), "run: python tools/make_files_list.py"


def test_the_laptop_runs_its_own_copy_never_the_shared_one(pc):
    (pc.shared / "Premium Project team").mkdir()
    (pc.shared / "Premium Project team" / "PremiumProject-team.json").write_text("{}")
    r = pc.start()
    assert r["version"] == "2.0" and Path(r["app"]).parent == pc.root / "versions" and r["shared"] == str(pc.shared.resolve())
    assert not (Path(r["app"]) / "Premium Project team").exists()             # the team's work is never copied into the app
    for n in launch.ENTRY:
        assert (pc.root / "start" / n).is_file(), n
    assert pc.start(pc.root / "start")["app"] == r["app"]                      # from the desktop icon: the same


def test_update_and_going_back(pc):
    one = pc.start()
    old = {n: (pc.shared / n).read_bytes() for n in ("VERSION", "FILES.json")}
    pc.release("2.1", **{"premium__extra.py": "x = 1\n"})
    two = pc.start(pc.root / "start")
    assert two["version"] == "2.1" and (Path(two["app"]) / "premium" / "extra.py").exists()
    (pc.shared / "premium" / "extra.py").unlink()
    for n, b in old.items():
        (pc.shared / n).write_bytes(b)
    back = pc.start(pc.root / "start")
    assert back["version"] == "2.0" and back["app"] == one["app"] and not (Path(back["app"]) / "premium" / "extra.py").exists()


def test_a_version_that_does_not_open_is_not_used(pc):
    one = pc.start()
    pc.release("2.1", **{"premium__view.py": "this is not python\n"})
    r = pc.start()
    assert r["version"] == "2.0" and r["app"] == one["app"] and "could not be used" in r["note"]
    assert not list((pc.root / "versions").glob("*.part"))


def test_half_an_update_waits(pc):
    one = pc.start()
    shutil.copytree(pc.shared, pc.shared.parent / "whole")
    pc.release("2.1", **{"premium__extra.py": "x = 1\n"})
    done = (pc.shared / "premium" / "extra.py").read_bytes()
    (pc.shared / "premium" / "extra.py").unlink()                             # one file is still on its way
    r = pc.start()
    assert r["version"] == "2.0" and "not complete yet" in r["note"]
    (pc.shared / "premium" / "extra.py").write_bytes(b"y = 2\n")               # an older version of it
    assert pc.start()["app"] == one["app"]
    (pc.shared / "premium" / "extra.py").write_bytes(done)
    assert pc.start()["version"] == "2.1"


def test_a_change_made_by_hand_is_used_once_the_folder_has_settled(pc):
    one = pc.start()
    with open(pc.shared / "static" / "premium" / "access.css", "a") as f:
        f.write("/* changed by hand */\n")
    assert pc.start()["app"] == one["app"]
    w = pc.root / "waiting.txt"
    w.write_text(w.read_text().split("|")[0] + f"|{int(time.time()) - launch.SETTLE - 5}")
    assert pc.start()["app"] != one["app"]


def test_with_no_shared_folder_or_no_internet_the_laptop_uses_what_it_has(pc):
    one = pc.start()
    away = pc.shared.parent / "away"
    pc.shared.rename(away)
    (away / "app.py").unlink()
    r = pc.start(pc.root / "start")
    assert r["app"] == one["app"] and r["shared"] == ""


def test_the_shared_folder_was_moved_or_renamed(pc):
    (pc.shared / "Premium Project team").mkdir()
    pc.start()
    new = pc.shared.parent / "Work" / "Solar app"
    new.parent.mkdir()
    pc.shared.rename(new)
    r = pc.start(pc.root / "start")
    assert r["shared"] == str(new) and r["version"] == "2.0"


def test_a_copy_that_was_cut_off_is_made_again(pc):
    bid = Path(pc.start()["app"]).name
    v = pc.root / "versions"
    shutil.rmtree(v / bid)
    (v / (bid + ".part")).mkdir()                                             # the laptop was switched off while copying
    r = pc.start()
    assert r["version"] == "2.0" and Path(r["app"]).name == bid and (Path(r["app"]) / "ok").exists() and not (v / (bid + ".part")).exists()


def test_windows_line_ends_are_the_same_version(pc):
    one = pc.start()
    for p in [x for x in pc.shared.rglob("*") if x.is_file()]:               # as Git on Windows writes them: every text file
        data = p.read_bytes()
        if b"\0" not in data:
            p.write_bytes(data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert pc.start()["app"] == one["app"]


def test_old_copies_are_cleared(pc):
    for n in range(5):
        pc.release(f"2.{n + 1}")
        r = pc.start()
        time.sleep(0.02)
    assert r["version"] == "2.5" and len([d for d in (pc.root / "versions").iterdir() if d.is_dir()]) == launch.KEEP


def test_a_file_someone_keeps_in_the_folder_is_never_part_of_the_app(pc):
    one = pc.start()
    (pc.shared / "Farmer payments 2026.xlsx").write_bytes(b"x")
    (pc.shared / "exports").mkdir()
    (pc.shared / "exports" / "all.zip").write_bytes(b"x")
    (pc.shared / "premium" / "list.xlsx").write_bytes(b"x")
    two = pc.start(pc.root / "start")
    assert two["build"] == one["build"] and not two["note"] and not list((pc.root / "versions").rglob("*.xlsx")) and not list((pc.root / "versions").rglob("*.zip"))


def test_a_folder_windows_holds_on_to_does_not_stop_the_start(pc, monkeypatch):
    one = pc.start()
    pc.release("2.1")
    monkeypatch.setenv("SOLAR_PYTHON", sys.executable)
    real, tries = os.replace, []

    def held(src, dst):
        if str(src).endswith(".part"):
            tries.append(1)
            raise PermissionError("Access is denied")
        return real(src, dst)
    monkeypatch.setattr(launch.os, "replace", held)
    monkeypatch.setattr(launch.time, "sleep", lambda s: None)
    app, bid, note = launch.ready(pc.root, str(pc.shared))
    assert bid == one["build"] and "Access is denied" in note and len(tries) == 10
    monkeypatch.setattr(launch.os, "replace", real)
    assert launch.ready(pc.root, str(pc.shared))[1].startswith("2.1-")


def test_a_folder_name_with_any_letters_is_read_back(pc, tmp_path):
    assert launch.read(pc.root / "shared.txt") == ""
    launch.write(pc.root / "shared.txt", "C:\\Users\\Adébáyọ̀\\OneDrive\\Premium Project", "utf-16")
    assert launch.read(pc.root / "shared.txt").endswith("Premium Project") and "ọ̀" in launch.read(pc.root / "shared.txt")
    assert (pc.root / "shared.txt").read_bytes()[:2] == b"\xff\xfe"         # what the .vbs opens as Unicode
