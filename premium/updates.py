"""App updates through the team folder, signed by the admin's laptop (like the card app's release.py).

The admin's laptop publishes a copy of the app's code into <team folder>/app/ and signs it. Every other laptop
checks the signature against the key it trusted when it joined the team, and only then copies the new code in.
Its data folder is never touched. Signing matters because everyone in the team folder can write to it: without
the admin's key, nobody can push changed code to the other laptops.

The signature is Ed25519 (RFC 8032), written out below in plain Python so no extra package is needed.
"""
import hashlib
import io
import json
import os
import secrets
import zipfile
from datetime import datetime
from pathlib import Path

# ------------------------------------------------------------------ Ed25519 (RFC 8032, section 6)
_p = 2 ** 255 - 19
_q = 2 ** 252 + 27742317777372353535851937790883648493
_d = -121665 * pow(121666, _p - 2, _p) % _p
_I = pow(2, (_p - 1) // 4, _p)


def _H(m):
    return hashlib.sha512(m).digest()


def _xrecover(y):
    xx = (y * y - 1) * pow(_d * y * y + 1, _p - 2, _p)
    x = pow(xx, (_p + 3) // 8, _p)
    if (x * x - xx) % _p:
        x = x * _I % _p
    if (x * x - xx) % _p:
        raise ValueError("not a point")
    return _p - x if x % 2 else x


_By = 4 * pow(5, _p - 2, _p) % _p
_Bx = _xrecover(_By)
_B = (_Bx, _By, 1, _Bx * _By % _p)


def _add(P, Q):
    A = (P[1] - P[0]) * (Q[1] - Q[0]) % _p
    B = (P[1] + P[0]) * (Q[1] + Q[0]) % _p
    C = 2 * P[3] * Q[3] * _d % _p
    D = 2 * P[2] * Q[2] % _p
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _p, G * H % _p, F * G % _p, E * H % _p)


def _mul(s, P):
    Q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    return Q


def _enc(P):
    zi = pow(P[2], _p - 2, _p)
    x, y = P[0] * zi % _p, P[1] * zi % _p
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _dec(s):
    y = int.from_bytes(s, "little")
    sign, y = y >> 255, y & ((1 << 255) - 1)
    if y >= _p:
        raise ValueError("not a point")
    x = _xrecover(y)
    if (x & 1) != sign:
        if x == 0:
            raise ValueError("not a point")
        x = _p - x
    return (x, y, 1, x * y % _p)


def _expand(sk):
    h = _H(sk)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(sk):
    return _enc(_mul(_expand(sk)[0], _B))


def sign(sk, msg):
    a, prefix = _expand(sk)
    A = _enc(_mul(a, _B))
    r = int.from_bytes(_H(prefix + msg), "little") % _q
    R = _enc(_mul(r, _B))
    h = int.from_bytes(_H(R + A + msg), "little") % _q
    return R + int.to_bytes((r + h * a) % _q, 32, "little")


def verify(pk, msg, sig):
    try:
        if len(sig) != 64 or len(pk) != 32:
            return False
        A, R = _dec(pk), _dec(sig[:32])
        s = int.from_bytes(sig[32:], "little")
        if s >= _q:
            return False
        h = int.from_bytes(_H(sig[:32] + pk + msg), "little") % _q
        P, Q = _mul(s, _B), _add(R, _mul(h, A))
        return (P[0] * Q[2] - Q[0] * P[2]) % _p == 0 and (P[1] * Q[2] - Q[1] * P[2]) % _p == 0
    except (ValueError, TypeError):
        return False


# ------------------------------------------------------------------ publishing and installing
ZIP = "PremiumProject-app.zip"
RELEASE = "release.json"
SKIP_DIRS = {"__pycache__", ".git", ".github", "tests", "demo_files", ".pytest_cache", "node_modules"}
CODE_EXT = {".py", ".html", ".css", ".js", ".png", ".ico", ".svg", ".bat", ".vbs", ".sh", ".txt", ".md", ".swmt", ".json", ""}


def vtuple(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def code_files(app_dir):
    app_dir = Path(app_dir)
    out = []
    for f in sorted(app_dir.rglob("*")):
        rel = f.relative_to(app_dir)
        if f.is_file() and not (set(rel.parts) & SKIP_DIRS) and f.suffix.lower() in CODE_EXT and not rel.parts[0].startswith("."):
            out.append(rel)
    return out


def _payload_bytes(info):
    return json.dumps({k: info[k] for k in ("version", "sha256", "at", "by")}, sort_keys=True).encode("utf-8")


def team_key(team_dir):
    try:
        return json.loads((Path(team_dir) / "PremiumProject-team.json").read_text(encoding="utf-8")).get("update_key", "")
    except (OSError, ValueError):
        return ""


def trust_on_join(S, team_dir):
    """Remember the team's update key the first time this laptop joins (it never changes after that)."""
    k = team_key(team_dir)
    if k and not S.get("update_trusted_key"):
        S.put("update_trusted_key", k)


def publish(S, team_dir, app_dir, version, by=""):
    """Sign this laptop's app code and put it in the team folder. Returns (ok, message)."""
    t = Path(team_dir)
    marker = t / "PremiumProject-team.json"
    try:
        info = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "Connect to the team folder first."
    seed = S.get("update_private") or ""
    if not seed:
        if info.get("update_key"):
            return False, "Another laptop already signs the team's app updates. Only that laptop can publish."
        seed = secrets.token_hex(32)
        S.put("update_private", seed)
    pk = public_key(bytes.fromhex(seed)).hex()
    if info.get("update_key") and info["update_key"] != pk:
        return False, "Another laptop already signs the team's app updates. Only that laptop can publish."
    if not info.get("update_key"):
        info["update_key"] = pk
        marker.write_text(json.dumps(info), encoding="utf-8")
    S.put("update_trusted_key", pk)
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in code_files(app_dir):
            z.write(Path(app_dir) / rel, rel.as_posix())
    blob = bio.getvalue()
    rel_info = dict(version=version, sha256=hashlib.sha256(blob).hexdigest(), at=datetime.now().isoformat(timespec="seconds"), by=by)
    rel_info["signature"] = sign(bytes.fromhex(seed), _payload_bytes(rel_info)).hex()
    (t / "app").mkdir(exist_ok=True)
    tmp = t / "app" / (ZIP + ".tmp")
    tmp.write_bytes(blob)
    tmp.replace(t / "app" / ZIP)
    (t / "app" / RELEASE).write_text(json.dumps(rel_info, indent=1), encoding="utf-8")
    return True, f"Version {version} is in the team folder, signed. The others are offered it on their Troubleshooting page."


def check(S, team_dir, version):
    """dict(state=none|newer|same|bad, version, message)."""
    t = Path(team_dir or "")
    try:
        info = json.loads((t / "app" / RELEASE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(state="none", version="", message="No app update in the team folder.")
    key = S.get("update_trusted_key") or ""
    if not key:
        return dict(state="bad", version=info.get("version", ""), message="This laptop has no trusted signing key yet, so updates are not installed.")
    try:
        good = verify(bytes.fromhex(key), _payload_bytes(info), bytes.fromhex(info.get("signature", "")))
    except ValueError:
        good = False
    if not good:
        return dict(state="bad", version=info.get("version", ""), message="The update in the team folder is not signed by the admin's laptop. It is not installed.")
    if vtuple(info["version"]) > vtuple(version):
        return dict(state="newer", version=info["version"], message=f"Version {info['version']} is ready to install (from {info.get('by') or 'the admin'}, {info.get('at', '')[:10]}).")
    return dict(state="same", version=info["version"], message="This laptop runs the newest version.")


def install(S, team_dir, app_dir, version):
    """Copy the signed new version over the app's code. Returns (ok, message). The app then needs a restart."""
    c = check(S, team_dir, version)
    if c["state"] != "newer":
        return False, c["message"]
    t = Path(team_dir)
    info = json.loads((t / "app" / RELEASE).read_text(encoding="utf-8"))
    blob = (t / "app" / ZIP).read_bytes()
    if hashlib.sha256(blob).hexdigest() != info["sha256"]:
        return False, "The update file is not the one that was signed (OneDrive may still be bringing it in). Try again in a minute."
    app_dir = Path(app_dir).resolve()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = z.namelist()
        for n in names:
            target = (app_dir / n).resolve()
            if not target.is_relative_to(app_dir) or (set(Path(n).parts) & SKIP_DIRS):
                return False, "The update has a file outside the app folder, so it was not installed."
        for n in names:
            target = app_dir / n
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".new")
            tmp.write_bytes(z.read(n))
            os.replace(tmp, target)
    return True, f"Version {c['version']} installed. Close the app and open it again from the desktop icon to use it."
