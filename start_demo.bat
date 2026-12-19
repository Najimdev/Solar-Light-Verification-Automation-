@echo off
setlocal
title Premium Project (SAMPLE DATA) - keep this window open
cd /d "%~dp0"
rem Runs the app on a separate SAMPLE data folder, so nothing here mixes with your real data.
rem It also writes made-up sample files into the folder "demo_files" for you to upload.
set "SOLAR_DATA=%LOCALAPPDATA%\PremiumProjectSample\data"
set "SOLAR_PORT=5058"
set "SOLAR_USER=Sample reviewer"
set "VPY=%LOCALAPPDATA%\SolarLampVerification\venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo Run start.bat once first, so the packages are installed. Then run this again.
  pause
  exit /b 1
)
"%VPY%" tools\make_demo.py demo_files
echo.
echo Sample files are in the folder demo_files. Upload them in the app, in the order of their numbers.
echo.
"%VPY%" app.py %*
pause
