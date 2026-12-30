@echo off
rem Puts the app in your OneDrive folder, ready to share. Double-click it in the folder where you pull, the first time and after every pull.
rem Only the app's own files are copied, never your data, backups or spreadsheets. See tools\share_folder.py.
(
setlocal EnableDelayedExpansion
title Premium Project - set up the shared folder
cd /d "%~dp0"
set "PY="
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=py -3"
if not defined PY (
  echo Python 3.10 or newer is needed. Install it from python.org and tick "Add Python to PATH", then start this again.
) else if not exist "tools\share_folder.py" (
  echo Start this in the folder where you pull. The app's files are not beside it here.
) else (
  !PY! tools\share_folder.py
)
if /i not "%~1"=="--quiet" pause
exit /b
)
