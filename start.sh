#!/usr/bin/env bash
# The same as start.bat, for Linux and Mac: launch.py makes this computer's own copy of the app and starts it.
cd "$(dirname "$0")"
exec python3 launch.py "$@"
