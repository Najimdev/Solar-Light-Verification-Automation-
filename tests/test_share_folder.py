"""Setting up the shared folder from the folder where the owner pulls (tools/share_folder.py, "Set up shared folder.bat")."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402

TEAM = "Premium Project team"


@pytest.fixture()
def pc(tmp_path):
    """The owner's laptop: the folder where they pull, one OneDrive, and private files beside the app."""
    class PC:
        pull, cloud, local = tmp_path / "git" / "solar", tmp_path / "OneDrive - Company", tmp_path / "local"
        env = {}

        def run(self, answers="\n"):
            clean = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ONEDRIVE", "SOLAR_"))}
            env = dict(clean, SOLAR_ROOT=str(self.local), SOLAR_NO_BROWSER="1", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                       **{"SOLAR_PORT": "5999", "OneDriveCommercial": str(self.cloud), **self.env})
            r = subprocess.run([sys.executable, str(self.pull / "tools" / "share_folder.py")], input=answers, capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
            assert "Traceback" not in r.stderr, r.stderr
            return r.returncode, r.stdout

        def release(self, version, gone=()):
            (self.pull / "VERSION").write_text(version + "\n")
            for g in gone:
                (self.pull / g).unlink()
            (self.pull / "FILES.json").write_text(json.dumps({k: v for k, v in launch.app_files(self.pull, listed={}).items() if k != "my notes.py"}))

        def shares_in(self, folder):
            (folder / TEAM).mkdir(parents=True)
            (self.local / "data").mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.local / "data" / "solar.db")
            db.execute("create table settings(key text primary key, value text)")
            db.execute("insert into settings values('team_folder',?)", (json.dumps(str(folder / TEAM)),))
            db.commit()
            db.close()
    p = PC()
    p.cloud.mkdir()
    for rel in [*launch.file_list(ROOT), "FILES.json"]:
        (p.pull / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, p.pull / rel)
    for private in (".git/config", "data/solar.db", "Farmers.xlsx", "backup.zip", "my notes.py", "premium/list.xlsx"):
        (p.pull / private).parent.mkdir(parents=True, exist_ok=True)
        (p.pull / private).write_text("private")
    return p


def files_in(folder):
    return {f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()}


def test_the_first_time_only_the_apps_own_files_go_in_and_it_starts_from_there(pc):
    code, out = pc.run()
    to = pc.cloud / "Premium Project"
    assert code == 0 and files_in(to) == {*launch.file_list(ROOT), "FILES.json"}, out
    assert "press Start sharing" in out and "Can edit" in out and "Stop sharing" not in out
    assert Path(launch.read(pc.local / "shared.txt")) == to.resolve()             # the desktop icon looks there from now on
    r = subprocess.run([sys.executable, str(to / "launch.py"), "--check"], capture_output=True, text=True, timeout=300,
                       env=dict(os.environ, SOLAR_ROOT=str(pc.local), SOLAR_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1"))
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert got["app"] and Path(got["shared"]) == to.resolve() and not got["note"]


def test_after_a_pull_the_same_folder_is_updated_and_other_files_stay(pc):
    pc.run()
    to = (pc.cloud / "Premium Project").rename(pc.cloud / "Solar lamps")          # renamed, and the team's work is in it
    (to / TEAM).mkdir()
    (to / "Team rota.xlsx").write_text("ours")
    pc.release("2.1", gone=["premium/people.py"])
    code, out = pc.run()
    assert code == 0 and "2 files copied" in out and (to / "VERSION").read_text().strip() == "2.1", out
    assert not (to / "premium" / "people.py").exists() and (to / "Team rota.xlsx").read_text() == "ours" and (to / TEAM).is_dir()
    assert not (pc.cloud / "Premium Project").exists() and "Start sharing" not in out
    assert "already had this version" in pc.run()[1]


def test_the_folder_the_laptop_already_shares_is_used_wherever_it_is(pc, tmp_path):
    pc.shares_in(tmp_path / "Company" / "Lamps - Documents")                      # a synced SharePoint library is not under OneDrive
    code, out = pc.run()
    assert code == 0 and (tmp_path / "Company" / "Lamps - Documents" / "app.py").is_file() and not any(pc.cloud.iterdir()), out


def test_a_team_folder_made_where_you_pull_is_moved_to_onedrive(pc):
    pc.shares_in(pc.pull)
    code, out = pc.run()
    assert code == 0 and (pc.cloud / "Premium Project" / "app.py").is_file() and "press Stop sharing on this laptop" in out
    assert not (pc.cloud / "Premium Project" / TEAM).exists()


def test_with_two_onedrives_it_asks(pc, tmp_path):
    (tmp_path / "OneDrive").mkdir()
    pc.env = {"OneDriveConsumer": str(tmp_path / "OneDrive")}
    code, out = pc.run("x\n2\n\n")
    assert code == 0 and "more than one OneDrive" in out and (tmp_path / "OneDrive" / "Premium Project" / "app.py").is_file() and not any(pc.cloud.iterdir())


def test_another_apps_folder_with_the_same_name_is_left_alone(pc):
    other = pc.cloud / "Premium Project"
    other.mkdir()
    (other / "app.py").write_text("another app")
    code, out = pc.run()
    assert code == 0 and files_in(other) == {"app.py"} and (pc.cloud / "Premium Project app" / "launch.py").is_file(), out


def test_it_stops_and_copies_nothing(pc):
    assert pc.run("")[0] == 1 and not any(pc.cloud.iterdir())                     # the window was closed before Enter
    (pc.pull / "premium" / "view.py").write_text("half a pull")
    code, out = pc.run()
    assert code == 1 and "Pull again" in out and not any(pc.cloud.iterdir())
    shutil.copyfile(ROOT / "premium" / "view.py", pc.pull / "premium" / "view.py")
    pc.env = {"OneDriveCommercial": ""}
    assert "OneDrive is not set up" in pc.run()[1]


def test_an_older_version_goes_in_only_when_asked_for(pc):
    pc.release("2.1")
    pc.run()
    pc.release("2.0")
    code, out = pc.run("\n")
    v = pc.cloud / "Premium Project" / "VERSION"
    assert code == 1 and "NEWER" in out and v.read_text().strip() == "2.1"
    assert pc.run("back\n")[0] == 0 and v.read_text().strip() == "2.0"


def test_an_open_app_is_closed_so_the_next_start_is_from_the_shared_folder(pc):
    asked = []

    class App(BaseHTTPRequestHandler):
        def answer(self):
            asked.append(f"{self.command} {self.path}")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"version": "2.0", "build": "2.0-x"}')
        do_GET = do_POST = answer

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    pc.env = {"SOLAR_PORT": str(srv.server_port)}
    assert pc.run("")[0] == 1 and not asked                                       # nothing is closed before Enter
    assert pc.run()[0] == 0 and asked == ["GET /health", "POST /api/quit"]
    srv.shutdown()
