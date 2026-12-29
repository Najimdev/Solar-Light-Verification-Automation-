"""Sets a new password for a login on this laptop (use it if the admin password is forgotten).

Close the app first, then double-click reset_password.bat (or run:  python reset_password.py).
Uploads, reviews and the audit trail are kept; the reset itself is written in the audit trail.
"""
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from solar import store  # noqa: E402
from premium import team, users as users_mod  # noqa: E402


def data_dir():
    if os.environ.get("SOLAR_DATA"):
        return Path(os.environ["SOLAR_DATA"])
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "SolarLampVerification" / "data"


def main():
    d = data_dir()
    if not (d / "solar.db").exists():
        print("The app has not been set up on this laptop yet. Start it to create the first admin.")
        return 1
    S = store.Store(d)
    U = users_mod.Users(S)
    people = U.all()
    if not people:
        print("No logins yet. Start the app to create the first admin.")
        return 1
    print("Logins:", ", ".join(f"{u['username']} ({', '.join(u['roles']) or 'no role'}{', off' if not u['active'] else ''})" for u in people))
    name = input("Username to reset: ").strip().lower()
    if not U.get(name):
        print("There is no login with that username.")
        return 1
    pw = getpass.getpass(f"New password ({users_mod.MIN_LEN} or more characters): ")
    if pw != getpass.getpass("Again: "):
        print("The two passwords are not the same. Nothing was changed.")
        return 1
    try:
        U.set_password(name, pw)
    except ValueError as e:
        print(e, "Nothing was changed.")
        return 1
    if not U.get(name)["active"]:
        if team.may_give_access(S):
            U.update(name, active=1)
        else:                                        # switched off by the admin: only the admin's laptop switches it on again
            print(f"This login is switched off. Ask the admin to switch it on, on the admin's laptop, {team.lead(S)}.")
    if not U.count(active_admins=True):              # there must always be one admin, or nobody can get in
        if team.may_give_access(S):
            U.update(name, roles=["admin", *U.get(name)["roles"]])
            S.audit("reset_password.py", "made admin, because no admin was left", name)
            print(f"No admin was left, so {name} is now an admin.")
        else:
            print(f"This laptop has no admin. That is right: access is given on the admin's laptop, {team.lead(S)}.")
    S.audit("reset_password.py", "password reset on this laptop", name)
    print(f"Done. {name} can sign in with the new password." if U.get(name)["active"] else "The new password is saved, for when the login is switched on again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
