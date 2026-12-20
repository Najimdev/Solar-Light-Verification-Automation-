@echo off
rem Sets a new password for a login (if the admin password is forgotten). Close the app first.
cd /d "%~dp0"
set "VPY=%LOCALAPPDATA%\SolarLampVerification\venv\Scripts\python.exe"
if exist "%VPY%" ( "%VPY%" reset_password.py ) else ( python reset_password.py )
pause
