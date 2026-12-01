#!/usr/bin/env bash
cd "$(dirname "$0")"
ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/SolarLampVerification"
VENV="$ROOT/venv"
mkdir -p "$ROOT"
if ! "$VENV/bin/python" -c "import sys" 2>/dev/null; then
  rm -rf "$VENV"
  python3 -m venv "$VENV" || { echo "Python 3.10+ is needed."; exit 1; }
fi
if ! cmp -s requirements.txt "$VENV/installed.txt"; then
  "$VENV/bin/pip" install -r requirements.txt && cp requirements.txt "$VENV/installed.txt" || { echo "Package install failed."; exit 1; }
fi
exec "$VENV/bin/python" app.py "$@"
