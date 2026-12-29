"""One laptop for the team tests: the app in a process of its own, with its own data folder, driven over a pipe.

    python laptop.py <code folder> <data folder> [shared folder]        (made-up data only)
"""
import contextlib
import importlib
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path


class Laptop:
    """The test's side of the pipe: lap("expression") gives the value back."""
    def __init__(self, code, data, shared="", name=None):
        env = dict(os.environ, SOLAR_DATA=str(data), SOLAR_SHARED=str(shared), SOLAR_NO_OPEN="1", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", LAPTOP_NAME=name or "laptop")
        self.data = Path(data)
        self.p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(code)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, encoding="utf-8", env=env)

    def __call__(self, e):
        self.p.stdin.write(json.dumps(e) + "\n")
        self.p.stdin.flush()
        r = json.loads(self.p.stdout.readline())
        if isinstance(r, str) and r.startswith("ERR "):
            raise AssertionError(f"{e}: {r}")
        return r

    def sync(self):
        good, msg = self("sync()")
        assert good, msg
        return msg

    def close(self):
        self.p.stdin.close()
        self.p.wait(20)
        self.p.stdout.close()


def main(code):
    import socket
    socket.gethostname = lambda: os.environ["LAPTOP_NAME"]
    sys.path[:0] = [code, code + "/tools"]
    out, sys.stdout = sys.stdout, sys.stderr
    A = importlib.import_module("app")
    people = {}

    def cl(n="own"):
        if n not in people:
            people[n] = A.app.test_client()
        return people[n]

    def post(n, url, **f):
        r = cl(n).post(url, data=f)
        j = r.get_json(silent=True)
        return j if j is not None else [r.status_code, r.headers.get("Location")]

    def up(n, path, url="/api/upload", **f):
        p = Path(path)
        f["file"] = (io.BytesIO(p.read_bytes()), p.name)
        r = cl(n).post(url, data=f, content_type="multipart/form-data").get_json()
        while A.W.job()["running"]:
            time.sleep(0.05)
        for u in A.S.uploads(active=False):
            if u["kind"] == "swmaps" and not A.D.upx(u["id"])["released"]:
                cl(n).post(f"/api/upload/{u['id']}/release", data={"force": "1"})
        return r

    def login(n, un, pw):
        """Sign in as a new person does: the admin's first password, then their own."""
        r = post(n, "/login", username=un, password=pw)
        if r[1] == "/password":
            r = post(n, "/password", current=pw, new=pw + "-own", new2=pw + "-own")
        return r[1]

    def page(n, url):
        r = cl(n).get(url)
        return [r.status_code, r.headers.get("Location"), r.get_data(as_text=True) if r.mimetype.startswith("text") else ""]

    def sync():
        if hasattr(A, "PUB"):
            return A.team.sync(A.LIVE_S, A.LIVE_D, A.LIVE_W, A.DATA, A.LAST_WHO[0], A.VERSION, A.LAST_WHO[1], A.PUB)
        return A.team.sync(A.S, A.D, A.W, A.DATA, A.LAST_WHO[0], A.VERSION)

    def sql(q, *a):
        with A.S.lock:
            rows = [list(r) for r in A.S.db.execute(q, a)]
            A.S.db.commit()
        return rows
    g = dict(A=A, cl=cl, post=post, up=up, login=login, page=page, sync=sync, sql=sql, Path=Path, json=json, time=time, users=lambda: {u["username"]: u.get("roles", u["role"]) for u in A.U.all()})
    for line in sys.stdin:
        try:
            r = eval(json.loads(line), g)                     # the tests' own expressions, never anything from outside
        except Exception as e:                                # noqa: BLE001
            r = "ERR " + repr(e)
        out.write(json.dumps(r, default=str) + "\n")
        out.flush()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        main(sys.argv[1])
