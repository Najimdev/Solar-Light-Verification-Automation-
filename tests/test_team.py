"""Three laptops and one OneDrive folder. Each laptop is the real app in its own process (tests/laptop.py).

Set OLD_APP to a folder with version 1.9 to also run the tests of old and new laptops together.
"""
import gzip
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(Path(__file__).resolve().parent)]
import make_demo  # noqa: E402
from laptop import Laptop  # noqa: E402

pytest.importorskip("flask")
OLD = os.environ.get("OLD_APP") or ""


@pytest.fixture()
def team(tmp_path):
    """The shared folder, the sample files, and a way to open laptops that are closed at the end."""
    class T:
        shared = tmp_path / "OneDrive - Company" / "Premium Project"
        demo = make_demo.main(tmp_path / "demo")
        laps = []

        def lap(self, name, code=ROOT, shared=None, data=None):
            x = Laptop(code, data or tmp_path / ("data-" + name), self.shared if shared is None else shared, name)
            self.laps.append(x)
            return x

        def work(self, lap="admin-laptop"):
            return json.loads(gzip.open(self.folder / "devices" / lap / "work.json.gz").read())
    t = T()
    t.shared.mkdir(parents=True)
    t.folder = t.shared / "Premium Project team"
    t.laps = []
    yield t
    for x in t.laps:
        if x.p.poll() is None:
            x.close()


def load(t, lap, who="own"):
    d = t.demo
    for f in ("1_allocation_SAMPLE.xlsx", "2_installation_SAMPLE.zip"):
        assert lap(f"up({who!r}, {str(d / f)!r})")["ok"]
    assert lap(f"up({who!r}, {str(d / '3_monitoring_template_SAMPLE.swmt')!r}, '/api/template', project='solar', purpose='monitoring')")["ok"]
    assert lap(f"up({who!r}, {str(d / '4_monitoring_3months_SAMPLE.zip')!r}, round='r1')")["ok"]


def admin(t, **kw):
    a = t.lap("admin-laptop", **kw)
    assert a("post('own', '/setup', display_name='Tola Ade', username='tola', password='pass-word-1', password2='pass-word-1')")[0] == 302
    assert a(f"post('own', '/api/team/connect', folder={str(t.shared)!r}, device='admin-laptop')")["ok"]
    return a


def add(a, un, *roles):
    r = a(f"post('own', '/api/users', action='add', display_name={un.title()!r}, username={un!r}, roles={list(roles)!r}, password='first-pass-1', password2='first-pass-1')")
    assert r["ok"], r


def open_super(lap, n):
    for _ in range(200):
        s, _, html = lap(f"page({n!r}, '/')")
        if s == 200 and 'id="p-dash"' in html:
            return html
        time.sleep(0.05)
    raise AssertionError(re.sub(r"<[^>]+>", " ", html)[-900:])


# ------------------------------------------------------------------ joining
def test_a_new_laptop_joins_by_itself_and_never_makes_an_admin(team):
    a = admin(team)
    add(a, "rev", "reviewer")
    a.sync()
    b = team.lap("laptop-2")
    assert b("page('own', '/')")[1] == "/setup"
    assert b("page('own', '/setup')")[1] == "/login"                          # not "create the first admin"
    assert b("users()") == {"rev": ["reviewer"]}
    assert b("login('rev', 'rev', 'first-pass-1')") == "/"
    b.sync()
    assert "laptop-2" in a("page('own', '/frag/page/team')")[2]


def test_while_onedrive_is_still_bringing_the_folder_the_page_waits(team):
    (team.folder / "devices").mkdir(parents=True)                             # the folder is there, its files are not
    b = team.lap("laptop-2")
    s, _, html = b("page('own', '/setup')")
    assert s == 200 and "Joining your team" in html and "Create account" not in html
    a = admin(team, shared="")
    add(a, "rev", "reviewer")
    a.sync()
    assert b("page('own', '/setup')")[1] == "/login"


def test_two_laptops_with_one_name_do_not_share_one_place(team):
    a = admin(team)
    add(a, "rev", "reviewer")
    a.sync()
    b, c = team.lap("same"), team.lap("same", data=team.shared.parent.parent / "data-other")
    for x in (b, c):
        assert x("page('own', '/setup')")[1] == "/login"
        x("login('rev', 'rev', 'first-pass-1')")
        x.sync()
    assert {d.name for d in (team.folder / "devices").iterdir()} == {"admin-laptop", "same", "same-2"}


def test_stop_sharing_stays_off_after_a_restart(team):
    a = admin(team)
    add(a, "rev", "reviewer")
    a.sync()
    b = team.lap("laptop-2")
    b("page('own', '/setup')")
    b("login('rev', 'rev', 'first-pass-1')")
    assert b("post('rev', '/api/team/leave')")["ok"]
    b.close()
    b = team.lap("laptop-2")
    b("page('rev', '/setup')")
    assert b("A.team.settings(A.LIVE_S)['folder']") == ""


# ------------------------------------------------------------------ admin never travels
def test_admin_never_travels(team):
    a = admin(team)
    add(a, "both", "admin", "manager")
    add(a, "rev", "reviewer")
    a.sync()
    raw = json.dumps(team.work())
    assert "tola" not in [u["username"] for u in team.work()["tables"]["users"]] and "both" not in [u["username"] for u in team.work()["tables"]["users"]]
    assert "publish_salt" not in raw and "signed in" not in raw
    # someone who can edit the folder writes an admin into it
    pay = team.work()
    evil = dict(pay["tables"]["users"][0], username="evil", roles='["admin"]', role="admin", changed_at="2099-01-01 00:00:00", role_at="2099-01-01 00:00:00")
    lift = dict(pay["tables"]["users"][0], roles='["admin","reviewer"]', role="admin", changed_at="2099-01-01 00:00:00", role_at="2099-01-01 00:00:00")
    mine = dict(evil, username="tola", active=0, password_hash="x")
    d = team.folder / "devices" / "other"
    d.mkdir()
    pay["tables"]["users"] = [evil, lift, mine]
    with gzip.open(d / "work.json.gz", "wt") as f:
        json.dump(pay, f)
    a.sync()
    got = a("users()")
    assert got["tola"] == ["admin"] and got["rev"] == ["reviewer"] and got["evil"] == []          # not from the admin's laptop: no access at all
    assert a("login('t2', 'tola', 'pass-word-1')") == "/"
    b = team.lap("laptop-2")
    b("page('own', '/setup')")
    assert all("admin" not in r for r in b("users()").values())


def test_roles_change_on_the_admin_laptop_only_and_reach_the_others(team):
    a = admin(team)
    add(a, "rev", "reviewer", "manager")
    a.sync()
    b = team.lap("laptop-2")
    b("page('own', '/setup')")
    time.sleep(1.1)
    assert b("login('rev', 'rev', 'first-pass-1')") == "/"                    # their own new password is made here
    time.sleep(1.1)
    a("post('own', '/api/users', action='save', username='rev', display_name='Rev', roles=['manager'])")
    b.sync()                                                                  # sends the new password, before it has seen the change
    a.sync()
    b.sync()
    assert a("users()")["rev"] == b("users()")["rev"] == ["manager"]          # neither change undid the other
    assert b("page('rev', '/')")[1] == "/login?why=role"
    assert a("login('rev', 'rev', 'first-pass-1-own')") == "/"
    time.sleep(1.1)
    a("post('own', '/api/users', action='toggle', username='rev')")
    a.sync()
    b("login('rev', 'rev', 'first-pass-1-own')")
    b.sync()
    assert b("page('rev', '/m/dashboard')")[1] == "/login"


def test_the_same_username_made_on_two_laptops_is_kept_apart(team):
    b = team.lap("laptop-2", shared="")
    b("post('own', '/setup', display_name='Other Tola', username='sam', password='pass-word-2', password2='pass-word-2')")
    time.sleep(1.1)
    a = admin(team)
    add(a, "sam", "reviewer")
    a.sync()
    assert b(f"post('own', '/api/team/connect', folder={str(team.shared)!r}, device='laptop-2')")["ok"]
    b.sync()
    assert b("users()")["sam"] == ["admin"] and "was made twice" in b("page('own', '/frag/page/users')")[2]


# ------------------------------------------------------------------ three laptops at work
def test_three_laptops_admin_reviewer_and_manager(team):
    a = admin(team)
    load(team, a)
    add(a, "rev", "reviewer")
    add(a, "max", "manager")
    add(a, "sue", "superadmin", "manager")
    a.sync()
    b, c = team.lap("laptop-2"), team.lap("laptop-3")
    for x in (b, c):
        assert x("page('own', '/setup')")[1] == "/login"
    b("login('rev', 'rev', 'first-pass-1')")
    b.sync()
    assert b("len(A.LIVE_W.items('solar')[0])") == a("len(A.LIVE_W.items('solar')[0])") == 33
    cap = b("next(L['id'] for L in A.LIVE_W.items('solar')[0] if L['st'] == 'ok')")
    assert b(f"post('rev', '/api/stage', cap={cap!r}, stage='submitted', force='1')")["ok"]
    b("post('rev', '/api/visit/1', state='dim')")
    b.sync()
    a.sync()
    assert a("sql('select stage from review where cap=?', %r)" % cap) == [["submitted"]] and a("A.LIVE_D.visit(1)['state']") == "dim"
    # the manager's laptop has nothing but people, questions and the published copy
    c("login('max', 'max', 'first-pass-1')")
    c.sync()
    assert "No figures published yet" in c("page('max', '/m/dashboard')")[2]
    assert a("post('own', '/api/publish')")["ok"]
    a.sync()
    c.sync()
    assert "Figures as of" in c("page('max', '/m/dashboard')")[2]
    assert c("page('max', '/m/installation')")[2].count("mnum") == a("page('own', '/m/installation')")[2].count("mnum")
    assert c("sql('select count(*) from uploads')") == [[0]] and not (c.data / "published" / "files").exists() and not list(c.data.glob("published/*/copy.db.gz"))
    # a question goes there and back
    c("post('max', '/api/issues', action='new', kind='question', text='When is the last lamp captured?', page='Installation', link='/m/installation')")
    c.sync()
    a.sync()
    i = a("A.BOX.all()")[0]
    a(f"post('own', '/api/issues', action='answer', id={i['id']!r}, text='Next week.')")
    a.sync()
    c.sync()
    assert "Next week." in c("page('max', '/m/questions')")[2]
    # the super admin on the same laptop: every page, from the copy, with the files that come through the folder
    c("login('sue', 'sue', 'first-pass-1')")
    c.sync()
    html = open_super(c, "sue")
    assert "Final approval" in html and str(team.folder) not in html
    assert c("cl('sue').get('/photo/%s/full').status_code" % cap) in (200, 404)
    shots = c("sum(cl('sue').get('/mphoto/%d' % v['id']).status_code == 200 for v in A.PUB.open_[A.PUB.info()['id']].D.visits('solar'))")
    assert shots == a("sum(cl('own').get('/mphoto/%d' % v['id']).status_code == 200 for v in A.LIVE_D.visits('solar'))") > 10
    # who is online, and as what
    team_page = a("page('own', '/frag/page/team')")[2]
    assert "Rev" in team_page and "Reviewer" in team_page and "Super admin" in team_page and "3 online" in team_page


def test_join_first_and_load_the_data_later(team):
    a = admin(team)
    add(a, "rev", "reviewer")
    a.sync()
    b = team.lap("laptop-2")
    b("page('own', '/setup')")
    b("login('rev', 'rev', 'first-pass-1')")
    b.sync()
    load(team, a)
    caps = a("[L['id'] for L in A.LIVE_W.items('solar')[0] if L['st'] == 'ok'][:5]")
    for x in caps:
        a(f"post('own', '/api/stage', cap={x!r}, stage='submitted', force='1')")
    a("post('own', '/api/visit/1', state='dim')")
    # the work file arrives before the files themselves, as OneDrive often does
    a.sync()
    files, away = team.folder / "devices" / "admin-laptop" / "files", team.shared.parent / "away"
    shutil.move(files, away)
    b.sync()
    b.sync()
    assert b("sql('select count(*) from uploads')") == [[0]]
    shutil.move(away, files)                                                  # the sender does nothing more
    b.sync()
    assert b("sql('select count(*) from review')") == [[5]] and b("sum(v['state'] == 'dim' for v in A.LIVE_D.visits('solar'))") == a("sum(v['state'] == 'dim' for v in A.LIVE_D.visits('solar'))")


def test_nothing_is_written_when_nothing_changed(team):
    a = admin(team)
    load(team, a)
    a.sync()
    p = team.folder / "devices" / "admin-laptop" / "work.json.gz"
    was = p.stat().st_mtime_ns
    time.sleep(1.1)
    a.sync()
    assert p.stat().st_mtime_ns == was


def test_the_admins_check_limits_reach_every_laptop(team):
    a = admin(team)
    load(team, a)
    add(a, "rev", "reviewer")
    assert a("post('own', '/api/settings', project='solar', pin_far_m='900')")["ok"]
    a.sync()
    b = team.lap("laptop-2")
    b("page('own', '/setup')")
    b("login('rev', 'rev', 'first-pass-1')")
    b.sync()
    assert b("A.LIVE_W.settings('solar')['pin_far_m']") == 900


def test_a_copy_half_arrived_is_not_opened(team):
    a = admin(team)
    load(team, a)
    add(a, "max", "manager")
    a("post('own', '/api/publish')")
    a.sync()
    p = next((team.folder / "devices" / "admin-laptop" / "published").glob("*-figures.gz"))
    whole = p.read_bytes()
    p.write_bytes(whole[: len(whole) // 2])
    c = team.lap("laptop-3")
    c("page('own', '/setup')")
    c("login('max', 'max', 'first-pass-1')")
    c.sync()
    assert "No figures published yet" in c("page('max', '/m/dashboard')")[2]
    p.write_bytes(whole)
    c.sync()
    assert "Figures as of" in c("page('max', '/m/dashboard')")[2]


def test_the_admins_laptop_put_back_on_another_computer_takes_over(team):
    a = admin(team)
    add(a, "rev", "reviewer")
    a.sync()
    assert a("post('own', '/api/backup', action='now')")["ok"]
    z = next((a.data / "backups").glob("backup_manual*.zip"))
    a.close()
    time.sleep(1.1)
    data = team.shared.parent / "new-data"
    data.mkdir()
    shutil.copy(z, data / "restore_pending.zip")
    n = team.lap("new-laptop", data=data)
    n.sync()
    assert n("A.team.is_lead(A.LIVE_S)") is True and n("login('own', 'tola', 'pass-word-1')") == "/"
    assert n("post('own', '/api/users', action='save', username='rev', display_name='Rev', roles=['viewer'])")["ok"]


# ------------------------------------------------------------------ what the reviewer of 2.0 found, each with its test
def share(team, lap, change):
    """Rewrite one laptop's share as change(payload) leaves it."""
    p = team.folder / "devices" / lap / "work.json.gz"
    pay = json.loads(gzip.open(p).read())
    change(pay)
    with gzip.open(p, "wt") as f:
        json.dump(pay, f)


def two(team, *people):
    """The admin's laptop with people on it, and laptop-2 where the first of them signed in."""
    a = admin(team)
    for un, *roles in people:
        add(a, un, *roles)
    a.sync()
    b = team.lap("laptop-2")
    assert b("page('own', '/setup')")[1] == "/login"
    b(f"login({people[0][0]!r}, {people[0][0]!r}, 'first-pass-1')")
    b.sync(), a.sync()
    return a, b


def test_an_admin_switched_off_or_no_longer_admin_stops_on_every_laptop(team):
    a, b = two(team, ("bea", "reviewer"), ("rev", "reviewer"))
    b("A.U.update('bea', roles=['admin', 'reviewer'])")                       # as after the choice: two admins, each on their own laptop
    a("A.U.update('bea', roles=['admin', 'reviewer'])")
    a.sync(), b.sync()
    assert "bea" not in [u["username"] for u in team.work()["tables"]["users"]] and b("users()")["bea"] == ["admin", "reviewer"]
    time.sleep(1.1)
    a("post('own', '/api/users', action='toggle', username='bea')")           # switched off while still admin
    a.sync(), b.sync()
    assert b("A.U.get('bea')['active']") == 0 and b("page('bea', '/')")[1] == "/login"
    line = next(u for u in team.work()["tables"]["users"] if u["username"] == "bea")
    assert "password_hash" not in line and "admin" not in json.dumps(line)
    time.sleep(1.1)
    a("post('own', '/api/users', action='toggle', username='bea')")
    a.sync(), b.sync()
    assert b("A.U.get('bea')['active']") == 1 and b("users()")["bea"] == ["admin", "reviewer"]
    time.sleep(1.1)
    assert a("post('own', '/api/users', action='save', username='bea', display_name='Bea', roles=['viewer'])")["ok"]
    a.sync(), b.sync()
    assert b("users()")["bea"] == ["viewer"]


def test_one_damaged_share_never_stops_the_others(team):
    a, b = two(team, ("rev", "reviewer"), ("max", "manager"))
    load(team, a)
    a.sync(), b.sync()

    def spoil(pay):
        pay["uploads"] += [{"name": "x"}, 7, {"sha": "../../x", "name": "x", "kind": "swmaps"}]
        pay["templates"] = {"a": 1}
        pay["tables"]["users"] += [None, {"username": ["x"]}, {"username": None}]
        pay["tables"]["review"] = {"a": 1}
        pay["tables"]["missues"] = [{"project": "solar", "lamp": [1], "round": "r1", "problem": "x"}]
        pay["tables"]["issues"] = [{"id": "i1", "username": "max", "at": "2026-01-01 10:00:00"}, {"id": "i2"}]
        pay["tables"]["issue_msgs"] = [{"id": "m1", "issue": "i1", "at": "2026-01-01 10:00:00"}, {"id": "m2", "issue": "i1"}]
    share(team, "laptop-2", spoil)
    a.sync()
    assert a("page('own', '/frag/page/issues')")[0] == 200 and a("len(A.BOX.all())") == 1
    share(team, "laptop-2", lambda pay: pay["uploads"].append({"sha": "a" * 64, "name": "x.zip", "kind": "swmaps", "active": 1}))
    # something no check foresaw: that laptop is named, everything else goes on, and this laptop's own work is still written
    a("setattr(A.team, '_was', A.team._take_one)"), a("setattr(A.team, '_take_one', lambda *k, **w: 1 / 0)")
    share(team, "laptop-2", lambda pay: pay.update(note="again"))
    a("A.LIVE_D.run(\"update projects set note='new' where key='solar'\")")
    a.sync()
    assert "laptop-2" in a("A.team.settings(A.LIVE_S)['error']") and team.work()["tables"]["projects"][0]["note"] == "new"
    a("setattr(A.team, '_take_one', A.team._was)")
    b("A.LIVE_D.run(\"update projects set note='' where key='solar'\")")
    b.sync(), a.sync()
    assert a("A.team.settings(A.LIVE_S)['error']") == ""


def test_changes_on_the_same_day_and_undone_ones_reach_everyone(team):
    a, b = two(team, ("rev", "reviewer"))
    load(team, a)
    i = a("A.LIVE_D.add_missue('solar', '7', 'r1', 'faulty', 'Lamp does not work', 'Field team', 'Tola')")
    cap, al = a("next([L['id'], L['alerts'][0]['id']] for L in A.LIVE_W.items('solar')[0] if L['alerts'])")
    a(f"A.LIVE_D.decide_flag({al!r}, {cap!r}, 'x', 'confirmed', 'Tola')")
    a("A.LIVE_D.set_install('solar', '7', A.dbm.parse_day('2026-05-05'), 'Tola')")
    a(f"A.LIVE_D.set_just({cap!r}, 'Tola', project='solar', state='waiting', asked='2026-12-01')")
    a.sync(), b.sync()
    time.sleep(1.1)
    b("A.LIVE_D.move_missue(A.LIVE_D.q(\"select id from missues where lamp='7' and problem='Lamp does not work'\")[0]['id'], 'Closed', 'Rev')")
    b(f"A.LIVE_D.decide_flag({al!r}, {cap!r}, 'x', 'undo', 'Rev')")
    b("A.LIVE_D.set_install('solar', '7', None, 'Rev')")
    b(f"A.LIVE_D.set_just({cap!r}, 'Rev', state='responded', answer='Sent again', answered='2026-12-01')")
    for _ in range(2):
        b.sync(), a.sync()
    for x in (a, b):
        assert x("sql(\"select stage from missues where lamp='7' and problem='Lamp does not work'\")") == [["Closed"]], i
        assert x(f"{al!r} in A.LIVE_D.flagdecs()") is False and x("'7' in A.LIVE_D.install_dates('solar')") is False
        assert x(f"A.LIVE_D.justs()[{cap!r}]['answer']") == "Sent again"
    time.sleep(1.1)
    a(f"A.LIVE_D.set_just({cap!r}, 'Tola', state='approved')")                 # a decision has no date of its own, and still travels
    a.sync(), b.sync()
    assert b(f"A.LIVE_D.justs()[{cap!r}]['state']") == "approved"


def test_two_changes_in_the_same_second_end_the_same_everywhere(team):
    a, b = two(team, ("rev", "reviewer"))
    load(team, a)
    a.sync(), b.sync()
    cap = a("A.LIVE_W.items('solar')[0][0]['id']")
    for x, stage in ((a, "submitted"), (b, "returned")):
        x(f"A.LIVE_D.run(\"insert or replace into review(cap,stage,by,at) values('{cap}','{stage}','x','2026-12-01T10:00:00')\")")
    for _ in range(3):
        a.sync(), b.sync()
    assert a("sql('select stage from review where cap=?', %r)" % cap) == b("sql('select stage from review where cap=?', %r)" % cap)


def test_answers_keep_their_order_when_a_clock_is_ahead(team):
    a, c = two(team, ("max", "manager"))
    c("setattr(A.issues_mod, 'datetime', type('D', (A.issues_mod.datetime,), {'now': classmethod(lambda k, tz=None: __import__('datetime').datetime.now() + __import__('datetime').timedelta(minutes=10))}))")
    assert c("post('max', '/api/issues', action='new', kind='question', text='When?', page='Dashboard')")["ok"]
    c.sync(), a.sync()
    i = a("A.BOX.all()")[0]
    a(f"post('own', '/api/issues', action='answer', id={i['id']!r}, text='Tomorrow.', close='1')")
    a.sync(), c.sync(), c.sync(), a.sync()
    assert a("A.BOX.all()[0]['state']") == c("A.BOX.all()[0]['state']") != "Open"
    assert c("A.BOX.news('max')") == 1 and [m["side"] for m in c("A.BOX.all()")[0]["msgs"]] == ["asker", "admin"]
    c("A.BOX.seen('max')")
    assert c("A.BOX.news('max')") == 0
    a(f"post('own', '/api/issues', action='answer', id={i['id']!r}, text='No, Friday.')")
    a.sync(), c.sync()
    assert c("A.BOX.news('max')") == 1


def test_a_new_password_never_switches_a_login_on_again(team, monkeypatch):
    import getpass
    a, b = two(team, ("rev", "reviewer"))
    time.sleep(1.1)
    a("post('own', '/api/users', action='toggle', username='rev')")
    a.sync(), b.sync()
    b.close()
    import reset_password
    monkeypatch.setenv("SOLAR_DATA", str(b.data))
    monkeypatch.setattr("builtins.input", lambda *_: "rev")
    monkeypatch.setattr(getpass, "getpass", lambda *_: "brand-new-pass")
    assert reset_password.main() == 0
    b = team.lap("laptop-2")
    b.sync(), a.sync(), b.sync()
    assert b("login('rev', 'rev', 'brand-new-pass')") is None and a("A.U.get('rev')['active']") == b("A.U.get('rev')['active']") == 0


def test_wiping_the_test_figures_takes_them_from_the_managers_too(team):
    a, c = two(team, ("max", "manager"))
    load(team, a)
    assert a("post('own', '/api/publish')")["ok"]
    a.sync(), c.sync()
    assert "Figures as of" in c("page('max', '/m/dashboard')")[2]
    a("A.golive.wipe(A.LIVE_S, A.DATA)")
    a.sync(), c.sync()
    assert "No figures published yet" in c("page('max', '/m/dashboard')")[2] and not list(c.data.glob("published/2*"))
    load(team, a)
    a("post('own', '/api/publish')"), a.sync(), c.sync()
    assert "Figures as of" in c("page('max', '/m/dashboard')")[2]


def test_a_new_laptop_asks_before_it_makes_an_admin(team):
    b = team.lap("laptop-2")                                                  # the app is in the folder, no team yet
    html = b("page('own', '/setup')")[2]
    assert "Did someone share this folder with you?" in html and "Create account" not in html
    assert "Joining your team" in b("page('own', '/setup?join=1')")[2] and "Create account" in b("page('own', '/setup?first=1')")[2]
    a = admin(team, shared="")
    a.sync()
    assert "there is no login for you yet" in b("page('own', '/setup?join=1')")[2]            # a team with only its admin
    add(a, "rev", "reviewer")
    a.sync()
    assert b("page('own', '/setup?join=1')")[1] == "/login"


@pytest.mark.skipif(not OLD, reason="needs OLD_APP, a folder with version 1.9")
def test_what_1_9_does_not_know_never_does_harm(team):
    a, b = team.lap("admin-laptop", code=OLD), team.lap("laptop-2", code=OLD)
    a("post('own', '/setup', display_name='Tola Ade', username='tola', password='pass-word-1', password2='pass-word-1')")
    a(f"post('own', '/api/team/connect', folder={str(team.shared)!r}, device='admin-laptop')")
    a("post('own', '/api/users', action='add', display_name='Rev', username='rev', role='reviewer', password='first-pass-1', password2='first-pass-1')")
    load(team, a)
    a.sync(), a.close()
    a = team.lap("admin-laptop")
    a("login('own', 'tola', 'pass-word-1')")
    # before the choice: a manager who picks a password on a 1.9 laptop stays a manager
    a("post('own', '/api/users', action='add', display_name='Max', username='max', roles=['manager'], password='first-pass-1', password2='first-pass-1')")
    a.sync()
    b("post('own', '/setup', display_name='Bea Two', username='bea', password='pass-word-3', password2='pass-word-3')")
    b(f"post('own', '/api/team/connect', folder={str(team.shared)!r}, device='laptop-2')")
    b.sync(), time.sleep(1.1)
    assert b("login('max', 'max', 'first-pass-1')") == "/"
    b.sync(), a.sync()
    assert a("users()")["max"] == ["manager"] and a("login('max', 'max', 'first-pass-1-own')") == "/"
    # a person with no role can do nothing on 1.9, and gets back in when a role is given
    time.sleep(1.1)
    a("A.U.update('rev', roles=[])")
    a.sync(), b.sync(), b.sync(), a.sync()
    assert b("[u['active'] for u in A.U.all() if u['username'] == 'rev']") == [0] and a("[A.U.get('rev')['roles'], A.U.get('rev')['active']]") == [[], 1]
    time.sleep(1.1)
    a("A.U.update('rev', roles=['reviewer'])")
    a.sync(), b.sync(), a.sync()
    assert b("[[u['active'], u['role']] for u in A.U.all() if u['username'] == 'rev']") == [[1, "reviewer"]] and a("users()")["rev"] == ["reviewer"]
    # an answer corrected on 1.9 brings 1.9's word "stolen" along: here the lamp stays missing
    v = a("A.LIVE_D.visits('solar')[0]")
    for x, s in ((a, "missing"), (b, "stolen")):
        x(f"{'A.LIVE_D' if x is a else 'A.D'}.run(\"update visits set state='{s}', still='gone', damage='' where lamp='{v['lamp']}' and round='{v['round']}'\")")
    b(f"A.D.update_visit(A.D.one(\"select id from visits where lamp='{v['lamp']}' and round='{v['round']}'\")['id'], 'Bea', hours=4)")
    b.sync(), a.sync()
    assert a(f"sql(\"select state, hours from visits where lamp='{v['lamp']}' and round='{v['round']}'\")")[0][0] == "missing"
    # a repair closed on 1.9 the day it was opened (1.9 writes only the date)
    a(f"A.LIVE_D.add_missue('solar', '9', 'r1', 'faulty', 'Cable cut', 'Field team', 'Tola')")
    a.sync(), b.sync()
    b("A.D.move_missue(A.D.q(\"select id from missues where problem='Cable cut'\")[0]['id'], 'Closed', 'Bea')")
    b.sync(), a.sync()
    assert a("sql(\"select stage from missues where problem='Cable cut'\")") == [["Closed"]]


def test_keep_mine_after_a_clash_holds(team):
    a, b = two(team, ("rev", "reviewer"))
    load(team, a)
    a.sync(), b.sync()
    cap = a("A.LIVE_W.items('solar')[0][0]['id']")
    time.sleep(1.1)
    a(f"A.LIVE_D.set_stage({cap!r}, 'submitted', 'Tola')")
    time.sleep(1.1)
    b(f"A.LIVE_D.set_stage({cap!r}, 'returned', 'Rev')")
    b.sync(), a.sync()
    clash = a("A.team.clashes(A.LIVE_S)")
    assert len(clash) == 1
    time.sleep(1.1)
    assert a(f"post('own', '/api/team/clash', id={clash[0]['id']}, keep='mine')")["ok"]
    b("A.LIVE_D.run(\"update projects set note='x' where key='solar'\")")     # the other laptop writes its share again before it has seen the choice
    b.sync(), a.sync(), b.sync()
    q = "sql('select stage from review where cap=?', %r)" % cap
    assert a(q) == b(q) == [["submitted"]]


def test_a_file_that_cannot_be_read_keeps_only_that_laptop_waiting(team):
    a, b = two(team, ("rev", "reviewer"))
    share(team, "laptop-2", lambda pay: pay["uploads"].append({"sha": "a" * 64, "name": "x" * 300 + ".zip", "kind": "swmaps", "active": 1}))
    a("setattr(A.team, '_was', A.team._take_one)"), a("setattr(A.team, '_take_one', lambda *k, **w: open('/no/such/file'))")
    a("A.LIVE_D.run(\"update projects set note='new' where key='solar'\")")
    a.sync()
    assert team.work()["tables"]["projects"][0]["note"] == "new" and a("A.team.settings(A.LIVE_S)['error']") == ""
    a("setattr(A.team, '_take_one', A.team._was)")
    a.sync()


def restore(team, lap, name):
    """Put the last backup made by hand back on the same laptop."""
    z = sorted((lap.data / "backups").glob("backup_manual*.zip"))[-1]
    lap.close()
    shutil.copy(z, lap.data / "restore_pending.zip")
    return team.lap(name, data=lap.data)


def test_a_backup_put_back_on_the_same_laptop(team):
    a, b = two(team, ("rev", "reviewer"), ("max", "manager"))
    load(team, a)
    a.sync(), b.sync()
    for x, who in ((a, "own"), (b, "rev")):
        assert x("A.golive.backup(A.LIVE_S, A.DATA, out=A.DATA / 'backups', prefix='backup_manual').name")
    time.sleep(1.1)
    a("post('own', '/api/publish')")
    a("post('own', '/api/users', action='save', username='rev', display_name='Rev', roles=['viewer'])")
    a.sync(), b.sync()
    pub = team.folder / "devices" / "admin-laptop" / "published"
    assert b("users()")["rev"] == ["viewer"] and list(pub.glob("2*.json"))
    b = restore(team, b, "laptop-2")                                          # a reviewer's laptop: what the team did since comes back by itself
    b.sync()
    assert b("users()")["rev"] == ["viewer"] and {d.name for d in (team.folder / "devices").iterdir()} == {"admin-laptop", "laptop-2"}
    time.sleep(1.1)
    a = restore(team, a, "admin-laptop")                                      # the admin's laptop: its list counts again, and managers keep their figures
    a.sync(), b.sync()
    assert a("A.team.is_lead(A.LIVE_S)") is True and a("users()")["rev"] == b("users()")["rev"] == ["reviewer"] and list(pub.glob("2*.json"))


# ------------------------------------------------------------------ old and new together
@pytest.mark.skipif(not OLD, reason="needs OLD_APP, a folder with version 1.9")
def test_a_team_from_1_9_moves_over_without_losing_anyone(team):
    a, b = team.lap("admin-laptop", code=OLD), team.lap("laptop-2", code=OLD)
    a("post('own', '/setup', display_name='Tola Ade', username='tola', password='pass-word-1', password2='pass-word-1')")
    a(f"post('own', '/api/team/connect', folder={str(team.shared)!r}, device='admin-laptop')")
    a("post('own', '/api/users', action='add', display_name='Rev', username='rev', role='reviewer', password='first-pass-1', password2='first-pass-1')")
    load(team, a)
    b("post('own', '/setup', display_name='Bea Two', username='bea', password='pass-word-3', password2='pass-word-3')")
    b(f"post('own', '/api/team/connect', folder={str(team.shared)!r}, device='laptop-2')")
    a.sync(), b.sync(), a.sync()
    assert a("users()") == b("users()") == {"tola": "admin", "rev": "reviewer", "bea": "admin"}
    # the admin's laptop is updated first; the other still runs 1.9
    a.close()
    a = team.lap("admin-laptop")
    a("login('own', 'tola', 'pass-word-1')")
    a.sync()
    assert a("users()") == {"tola": ["admin"], "rev": ["reviewer"], "bea": ["admin"]}             # nobody is changed before the choice
    html = a("page('own', '/frag/page/users')")[2]
    assert "Who stays admin?" in html and "Bea Two" in html and "Choose who stays admin" in a("page('own', '/')")[2]
    cap = b("next(L['id'] for L in A.W.items('solar')[0] if L['st'] == 'ok')")
    b(f"post('own', '/api/stage', cap={cap!r}, stage='submitted', force='1')")
    b.sync(), a.sync()
    assert a("sql('select stage from review where cap=?', %r)" % cap) == [["submitted"]]
    time.sleep(1.1)
    assert a("post('own', '/api/team/admins')")["ok"]                         # only the one who chooses stays
    assert a("users()") == {"tola": ["admin"], "rev": ["reviewer"], "bea": ["reviewer"]}
    a("post('own', '/api/users', action='add', display_name='Max', username='max', roles=['manager'], password='first-pass-1', password2='first-pass-1')")
    a(f"post('own', '/api/stage', cap={cap!r}, stage='approved', force='1')")
    a.sync(), b.sync()
    old = b("users()")
    assert old["max"] == "viewer" and old["bea"] == "reviewer"                 # 1.9 can only show a manager as someone who looks
    assert b("sql('select stage from review where cap=?', %r)" % cap) == [["approved"]]
    b.sync(), a.sync()
    assert a("users()")["max"] == ["manager"] and a("users()")["tola"] == ["admin"]
    # then the other laptop is updated too
    b.close()
    b = team.lap("laptop-2")
    b.sync()
    assert b("users()") == {"tola": ["reviewer"], "rev": ["reviewer"], "bea": ["reviewer"], "max": ["manager"]}
    assert "Who stays admin?" not in b("page('own', '/')")[2] and b("A.team.may_give_access(A.LIVE_S)") is False


def old_laptop(team, name):
    b = team.lap(name, code=OLD)
    b(f"post('own', '/setup', display_name='Old {name}', username='old-{name}', password='pass-word-3', password2='pass-word-3')")
    b(f"post('own', '/api/team/connect', folder={str(team.shared)!r}, device={name!r})")
    b.sync()
    return b


@pytest.mark.skipif(not OLD, reason="needs OLD_APP, a folder with version 1.9")
def test_a_repair_closed_on_1_9_stays_closed_on_both(team):
    a = admin(team)
    load(team, a)
    a.sync()
    b = old_laptop(team, "laptop-2")
    q = "sql(\"select stage from missues where problem='Cable cut'\")"
    a("A.LIVE_D.add_missue('solar', '9', 'r1', 'faulty', 'Cable cut', 'Field team', 'Tola')")
    a.sync(), b.sync()
    b("A.D.move_missue(A.D.q(\"select id from missues where problem='Cable cut'\")[0]['id'], 'Closed', 'Bea')")
    a("A.LIVE_D.add_missue('solar', '10', 'r1', 'faulty', 'Other', 'Field team', 'Tola')")
    a.sync(), b.sync(), a.sync(), b.sync()
    assert a(q) == b(q) == [["Closed"]]
    time.sleep(1.1)                                                           # opened again here the same day: 1.9's old word for it does not close it again
    a("A.LIVE_D.move_missue(A.LIVE_D.q(\"select id from missues where problem='Cable cut'\")[0]['id'], 'Open', 'Tola')")
    a.sync(), b.sync(), a.sync()
    assert a(q) == [["Open"]]


@pytest.mark.skipif(not OLD, reason="needs OLD_APP, a folder with version 1.9")
@pytest.mark.parametrize("old", ["a-first", "laptop-9"])
def test_a_new_password_and_a_new_role_from_two_laptops_come_together_and_then_rest(team, old):
    a, c = two(team, ("rev", "reviewer"))
    b = old_laptop(team, old)
    for _ in range(3):
        c.sync(), a.sync(), b.sync()
    time.sleep(1.1)
    c("A.U.set_password('rev', 'new-pass-9999')")
    time.sleep(1.1)
    a("A.U.update('rev', roles=['viewer'])")
    for _ in range(3):
        a.sync(), b.sync(), c.sync()
    for x in (a, b, c):
        assert x("A.users_mod.check_password(A.U.get('rev')['password_hash'], 'new-pass-9999')") is True
        assert x("users()")["rev"] in (["viewer"], "viewer")
    was = {d.name: (d / "work.json.gz").read_bytes() for d in (team.folder / "devices").iterdir()}
    for _ in range(2):
        a.sync(), b.sync(), c.sync()
    assert all((team.folder / "devices" / n / "work.json.gz").read_bytes() == w for n, w in was.items() if n != old)       # nothing changed: nothing is written


@pytest.mark.skipif(not OLD, reason="needs OLD_APP, a folder with version 1.9")
def test_going_back_to_1_9_and_forward_again(team):
    a = admin(team)
    load(team, a)
    add(a, "max", "manager", "superadmin")
    add(a, "rev", "reviewer")
    a("post('own', '/api/publish')")
    a.sync()
    a.close()
    o = team.lap("admin-laptop", code=OLD)
    assert o("post('own', '/login', username='tola', password='pass-word-1')")[1] == "/"
    assert o("users()") == {"tola": "admin", "max": "viewer", "rev": "reviewer"}
    cap = o("next(L['id'] for L in A.W.items('solar')[0] if L['st'] == 'ok')")
    assert o(f"post('own', '/api/stage', cap={cap!r}, stage='submitted', force='1')")["ok"]
    o.sync()
    o.close()
    a = team.lap("admin-laptop")
    a.sync()
    assert a("users()") == {"tola": ["admin"], "max": ["superadmin", "manager"], "rev": ["reviewer"]}
    assert a("sql('select stage from review where cap=?', %r)" % cap) == [["submitted"]] and a("len(A.PUB.all())") == 1
