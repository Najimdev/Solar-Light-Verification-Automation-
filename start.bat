@echo off
setlocal
title Premium Project - keep this window open while you use the app
cd /d "%~dp0"
rem Premium Project. The Python environment lives on THIS PC (never in the app folder, which may sit in OneDrive).
set "ROOT=%LOCALAPPDATA%\SolarLampVerification"
set "VENV=%ROOT%\venv"
set "VPY=%VENV%\Scripts\python.exe"
if not exist "%ROOT%" mkdir "%ROOT%"
set "PY="
python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY goto :nopython
if not exist "%VPY%" (
  echo First run: creating the Python environment...
  %PY% -m venv "%VENV%" || goto :nopython
  del "%VENV%\installed.txt" >nul 2>nul
)
fc /b requirements.txt "%VENV%\installed.txt" >nul 2>nul
if errorlevel 1 (
  echo Installing packages, this can take a few minutes...
  if exist "%ROOT%\loading" >"%ROOT%\loading\status.js" echo window.PPSTATUS={state:"setup",text:"Installing what the app needs. The first start on a laptop takes a few minutes"};
  "%VPY%" -m pip install --upgrade pip
  "%VPY%" -m pip install -r requirements.txt || goto :pipfail
  copy /y requirements.txt "%VENV%\installed.txt" >nul
  if exist "%ROOT%\loading" >"%ROOT%\loading\status.js" echo window.PPSTATUS=null;
)
if /i not "%~1"=="--quiet" if exist "Premium Project.vbs" start "" wscript //nologo //B "Premium Project.vbs" /shortcuts
rem The desktop icon runs this with --quiet in a hidden window, so there is nothing to press at the end
"%VPY%" app.py %*
if /i not "%~1"=="--quiet" pause
exit /b
:nopython
echo Python 3.10 or newer is needed. Install it from python.org and tick "Add Python to PATH", then run this again.
pause
exit /b 1
:pipfail
echo Installing the packages failed. Check the internet connection and run this again.
pause
exit /b 1
