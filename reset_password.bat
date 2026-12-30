@echo off
rem Sets a new password for a login (if the admin password is forgotten). Close the app first.
rem Works from the shared folder and from this laptop's own copy.
(
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "ROOT=%LOCALAPPDATA%\SolarLampVerification"
set "VPY=!ROOT!\venv\Scripts\python.exe"
set "TOOL=reset_password.py"
if not exist "!TOOL!" if exist "!ROOT!\current.txt" (
  set /p VER=<"!ROOT!\current.txt"
  set "TOOL=!ROOT!\versions\!VER!\reset_password.py"
)
if exist "!VPY!" ( "!VPY!" "!TOOL!" ) else ( python "!TOOL!" )
pause
exit /b
)
