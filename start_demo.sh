#!/usr/bin/env bash
# Runs the app on a separate SAMPLE data folder and writes made-up sample files into ./demo_files.
cd "$(dirname "$0")"
ROOT="${XDG_DATA_HOME:-$HOME/.local/share}"
export SOLAR_DATA="$ROOT/PremiumProjectSample/data" SOLAR_PORT=5058 SOLAR_USER="Sample reviewer"
VPY="$ROOT/SolarLampVerification/venv/bin/python"
[ -x "$VPY" ] || { echo "Run ./start.sh once first, so the packages are installed."; exit 1; }
"$VPY" tools/make_demo.py demo_files
exec "$VPY" app.py "$@"
