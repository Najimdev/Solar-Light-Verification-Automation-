"""Offline list of Nigerian villages and towns (GeoNames) for the community check.

The allocation workbook has no GPS, so "is this lamp really in Odeyemi?" is answered by:
1. the place list: the allocated community's name looked up among villages near the pin, and the
   villages nearest the pin with their state;
2. the community's own reference point, once M&E confirms one (Communities page);
3. the community's other lamps (in analysis.py).

The list is downloaded once from GeoNames (NG.zip, about 3 MB, public data) into the data folder, or
NG.zip / NG.txt can be dropped there by hand. After that no lookup leaves the computer.
"""
import difflib
import io
import math
import re
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

GEONAMES_URL = "https://download.geonames.org/export/dump/NG.zip"
ADMIN1_URL = "https://download.geonames.org/export/dump/admin1CodesASCII.txt"



def _words(s):
    return [w for w in re.split(r"[^a-z]+", str(s or "").lower()) if w]


def _skel(w):
    """Consonants only, doubled letters once: 'Etikpe' and 'Itekpe' both give 'tkp'."""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouy]", "", w))


def name_similarity(a, b):
    """0..1 for two spellings of a place: whole name, best word pair, or the same consonants."""
    na, nb = "".join(_words(a)), "".join(_words(b))
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    wa = [w for w in _words(a) if len(w) >= 4] or [na]
    wb = [w for w in _words(b) if len(w) >= 4] or [nb]
    s = [difflib.SequenceMatcher(None, na, nb).ratio()]
    s += [difflib.SequenceMatcher(None, x, y).ratio() * 0.95 for x in wa for y in wb]
    s += [0.8 for x in wa for y in wb if len(_skel(x)) >= 3 and _skel(x) == _skel(y)]
    return max(s)


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(min(1.0, h)))


class Places:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.names, self.states, self.lat, self.lon = [], [], None, None
        self.load()

    @property
    def ready(self):
        return bool(self.names)

    def _source(self):
        txt, zp = self.data_dir / "NG.txt", self.data_dir / "NG.zip"
        if txt.exists():
            return txt.read_text("utf-8", "replace")
        if zp.exists():
            with zipfile.ZipFile(zp) as z:
                return z.read("NG.txt").decode("utf-8", "replace")
        return None

    def load(self, text=None):
        src = text if text is not None else self._source()
        if not src:
            return
        admin1 = self._admin1()
        names, states, lat, lon = [], [], [], []
        for line in src.splitlines():
            p = line.split("\t")
            if len(p) < 11 or p[6] != "P":          # populated places only
                continue
            names.append(p[1])
            states.append(admin1.get(p[10], ""))
            lat.append(float(p[4]))
            lon.append(float(p[5]))
        self.names, self.states = names, states
        self.lat, self.lon = np.radians(lat), np.radians(lon)

    def _admin1(self):
        """GeoNames admin1 code -> state name ('Ondo'), from admin1CodesASCII.txt when it was downloaded."""
        f = self.data_dir / "admin1CodesASCII.txt"
        out = {}
        if f.exists():
            for line in f.read_text("utf-8", "replace").splitlines():
                p = line.split("\t")
                if len(p) >= 2 and p[0].startswith("NG."):
                    out[p[0][3:]] = re.sub(r"\s+State$", "", p[1]).strip()
        return out

    def download(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(GEONAMES_URL, timeout=90) as r:
            data = r.read()
        zipfile.ZipFile(io.BytesIO(data)).testzip()
        (self.data_dir / "NG.zip").write_bytes(data)
        try:
            with urllib.request.urlopen(ADMIN1_URL, timeout=60) as r:
                (self.data_dir / "admin1CodesASCII.txt").write_bytes(r.read())
        except OSError:
            pass                      # states stay blank; the place names still work
        self.load()

    def _dist(self, lat, lon):
        p1 = math.radians(lat)
        dp, dl = self.lat - p1, self.lon - math.radians(lon)
        h = np.sin(dp / 2) ** 2 + math.cos(p1) * np.cos(self.lat) * np.sin(dl / 2) ** 2
        return 6371 * 2 * np.arcsin(np.sqrt(np.minimum(1.0, h)))

    def nearest(self, lat, lon, k=3):
        if not self.ready or lat is None:
            return []
        d = self._dist(lat, lon)
        idx = np.argsort(d)[:k]
        return [{"name": self.names[i], "state": self.states[i], "km": round(float(d[i]), 2),
                 "lat": math.degrees(self.lat[i]), "lon": math.degrees(self.lon[i])} for i in idx]

    def find_near(self, name, lat, lon, radius_km=25.0, threshold=0.78):
        """The village called `name` (any spelling close enough) among villages within radius_km of the pin."""
        if not self.ready or not name or lat is None:
            return None
        d = self._dist(lat, lon)
        idx = np.where(d <= radius_km)[0]
        best = None
        for i in idx:
            s = name_similarity(name, self.names[i])
            if s >= threshold:
                key = (-round(s, 1), float(d[i]))
                if best is None or key < best[0]:
                    best = (key, i, s)
        if not best:
            return None
        i = best[1]
        return {"name": self.names[i], "state": self.states[i], "km": round(float(d[i]), 2),
                "lat": math.degrees(self.lat[i]), "lon": math.degrees(self.lon[i]), "similar": round(best[2], 2)}
