@echo off
rem Premium Project. launch.py makes this laptop's own copy of the app from this folder, checks that it opens, and starts it.
rem Everything below is one block, so OneDrive may replace this file while the app runs.
(
setlocal EnableDelayedExpansion
title Premium Project - keep this window open while you use the app
cd /d "%~dp0"
set "PY="
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=py -3"
if not defined PY (
  echo Python 3.10 or newer is needed. Install it from python.org and tick "Add Python to PATH", then start this again.
  if /i not "%~1"=="--quiet" pause
  exit /b 1
)
!PY! launch.py %~2
if errorlevel 1 if /i not "%~1"=="--quiet" pause
exit /b
)
