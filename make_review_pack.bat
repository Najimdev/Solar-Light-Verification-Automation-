@echo off
rem Makes a review pack in Documents: the code, the guide and the published figures with codes instead of names. Sends nothing.
rem Double-click it in the shared folder.
(
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "ROOT=%LOCALAPPDATA%\SolarLampVerification"
set "VPY=!ROOT!\venv\Scripts\python.exe"
set "TOOL=tools\review_pack.py"
if exist "!VPY!" ( "!VPY!" "!TOOL!" ) else ( python "!TOOL!" )
pause
exit /b
)
