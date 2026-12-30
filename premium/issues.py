"""The Issue box: questions, problems and requests from managers and super admins, and the admin's answers.

Kept in the live database, never in a published copy, so an answer shows as soon as it has travelled through the team
folder. An issue goes Open > Answered > Closed. Any reply from the person who asked opens it again.

With each one go the page they were on, the filters, the number, the record, the date of the figures, who and when. The
link back is checked here: only this app's own pages, never an address from somewhere else.
"""
import re
import secrets
from datetime import datetime, timedelta

KINDS = {"question": "Question", "problem": "Flag a problem", "request": "Request"}
STATES = ("Open", "Answered", "Closed")
MAX_TEXT = 2000
LINK = re.compile(r"/(?:m/[a-z]+(?:/[\w.%-]+)?(?:\?[\w=&%+.:-]*)?|#[\w/.:%-]*)")

SCHEMA = """
create table if not exists issues(id text primary key, kind text, title text, page text, link text, filters text, numbers text,
    record text, figures text, copy text, username text, name text, role text, at text, state text, updated text);
create table if not exists issue_msgs(id text primary key, issue text, username text, name text, side text, text text, at text);
create table if not exists issue_seen(username text, issue text, at text, primary key(username, issue));
"""
# how the two shared tables travel (premium/team.py): the later change of an issue wins, a message is only ever added
SHARED = [("issues", ("id",), ("updated",), (), True), ("issue_msgs", ("id",), None, (), True)]


def now():
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def after(*times):
    """Now, or one second after the latest of these times: another laptop's clock may be ahead, and an answer must still
    come after the question it answers."""
    best = datetime.now().replace(microsecond=0)
    for t in times:
        try:
            best = max(best, datetime.fromisoformat(str(t)) + timedelta(seconds=1))
        except ValueError:
            pass
    return best.isoformat(sep=" ")


def safe_link(link):
    link = (link or "").strip()
    return link if len(link) <= 400 and LINK.fullmatch(link) else ""


class Issues:
    def __init__(self, store):
        self.S = store
        with store.lock:
            store.db.executescript(SCHEMA)
            store.db.commit()

    def _q(self, sql, a=()):
        with self.S.lock:
            return [dict(r) for r in self.S.db.execute(sql, a)]

    def _x(self, sql, a=()):
        with self.S.lock:
            self.S.db.execute(sql, a)
            self.S.db.commit()

    def _say(self, iid, u, side, text):
        self._x("insert into issue_msgs(id,issue,username,name,side,text,at) values(?,?,?,?,?,?,?)",
                (secrets.token_hex(8), iid, u["username"], u.get("display_name") or u["username"], side, text, after(*[m["at"] for m in self._q("select at from issue_msgs where issue=?", (iid,))])))

    @staticmethod
    def _text(t):
        t = (t or "").strip()
        if not t:
            raise ValueError("Write a few words first.")
        if len(t) > MAX_TEXT:
            raise ValueError(f"That is too long. Keep it under {MAX_TEXT} letters.")
        return t

    def get(self, iid):
        r = self._q("select * from issues where id=?", (iid or "",))
        return r[0] if r else None

    def new(self, u, role_name, kind, text, **about):
        if kind not in KINDS:
            raise ValueError("Pick Question, Flag a problem or Request.")
        text = self._text(text)
        a = {k: " ".join(str(about.get(k) or "").split())[:200] for k in ("title", "page", "filters", "numbers", "record", "figures", "copy")}
        title = a["title"] or re.split(r"(?<=[.?!])\s|\n", text)[0][:90]
        iid = secrets.token_hex(8)
        self._x("insert into issues(id,kind,title,page,link,filters,numbers,record,figures,copy,username,name,role,at,state,updated) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (iid, kind, title, a["page"], safe_link(about.get("link")), a["filters"], a["numbers"], a["record"], a["figures"], a["copy"],
                 u["username"], u.get("display_name") or u["username"], role_name, now(), "Open", now()))
        self._say(iid, u, "asker", text)
        return iid

    def _state(self, iid, state):
        self._x("update issues set state=?, updated=? where id=?", (state, after(*[r["updated"] for r in self._q("select updated from issues where id=?", (iid,))]), iid))

    def reply(self, iid, u, text):
        self._say(iid, u, "asker", self._text(text))
        self._state(iid, "Open")

    def reopen(self, iid):
        self._state(iid, "Open")

    def answer(self, iid, u, text, close=False):
        self._say(iid, u, "admin", self._text(text))
        self._state(iid, "Closed" if close else "Answered")

    def close(self, iid):
        self._state(iid, "Closed")

    # ---- what the pages show
    def all(self, username=None):
        """Newest first, each with its messages. username limits it to what that person asked."""
        rows = self._q("select * from issues" + (" where username=?" if username else "") + " order by at desc, rowid desc", (username,) if username else ())
        msgs = {}
        for m in self._q("select * from issue_msgs order by at, rowid"):
            msgs.setdefault(m["issue"], []).append(m)
        for r in rows:
            r.update({k: str(v or "") for k, v in r.items()})      # it may have come from another laptop: a missing part is empty, never an error
            r["msgs"] = [{k: str(v or "") for k, v in m.items()} for m in msgs.get(r["id"], [])]
            r["kind_name"] = KINDS.get(r["kind"], r["kind"])
            r["link"] = safe_link(r["link"])                       # checked again: it may have come from another laptop
            r["back"] = r["link"] + (("&" if "?" in r["link"] else "?") + "copy=" + r["copy"] if r["link"].startswith("/m/") and re.fullmatch(r"[\d-]+", r["copy"] or "") and "copy=" not in r["link"] else "")
            r["state"] = r["state"] if r["state"] in STATES else "Open"
        return rows

    def open_count(self):
        return self._q("select count(*) n from issues where state='Open'")[0]["n"]

    def news(self, username):
        """How many of this person's issues have an answer they have not opened yet."""
        return self._q("select count(*) n from issues i where username=? and state!='Open' and exists(select 1 from issue_msgs m where m.issue=i.id and m.side='admin' "
                       "and m.at > coalesce((select s.at from issue_seen s where s.username=i.username and s.issue=i.id),''))", (username,))[0]["n"]

    def seen(self, username):
        # seen up to the newest message that is here, not up to this laptop's clock
        self._x("insert or replace into issue_seen(username,issue,at) select ?, i.id, coalesce((select max(m.at) from issue_msgs m where m.issue=i.id),'') from issues i where username=?", (username, username))
