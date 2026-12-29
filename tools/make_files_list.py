"""Write FILES.json: the app's own files with their fingerprints. launch.py uses it to tell a complete update in the
shared folder from one OneDrive is still bringing in. Run it after any change to the app (a test checks it is up to date):

    python tools/make_files_list.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402


def text():
    return json.dumps(launch.app_files(ROOT, listed={}), indent=0, sort_keys=True) + "\n"


if __name__ == "__main__":
    (ROOT / "FILES.json").write_text(text(), encoding="utf-8")
    print("FILES.json is up to date")
