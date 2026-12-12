@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title HTM Studio

set "PY_CMD="
where py >nul 2>nul && set "PY_CMD=py -3"
if not defined PY_CMD where python >nul 2>nul && set "PY_CMD=python"
if not defined PY_CMD (
  echo Python was not found.
  echo Install Python 3.10 or newer from https://www.python.org/downloads/
  echo During installation, enable "Add python.exe to PATH".
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating the HTM Studio Python environment...
  %PY_CMD% -m venv .venv
  if errorlevel 1 goto :error
)

set "VENV_PY=%CD%\.venv\Scripts\python.exe"
if not exist ".venv\.htm-requirements-installed" (
  echo Installing HTM Studio dependencies. This is only needed on the first run...
  "%VENV_PY%" -m pip install --upgrade pip
  if errorlevel 1 goto :error
  "%VENV_PY%" -m pip install -r requirements.txt
  if errorlevel 1 goto :error
  type nul > ".venv\.htm-requirements-installed"
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo WARNING: FFmpeg was not found on PATH.
  echo The dashboard will open, but video generation needs FFmpeg and ffprobe.
  echo Install FFmpeg, then close and reopen this launcher.
  echo.
)

if not exist ".venv\.htm-moss-installed" (
  echo Installing the free MOSS voice clone. This is only needed on the first run...
  "%VENV_PY%" -m pip install -r requirements-moss.txt
  if errorlevel 1 (
    echo WARNING: MOSS voice clone could not be installed.
    echo Add-my-voice and ElevenLabs still work; run start_htm.bat again to retry MOSS.
  ) else (
    type nul > ".venv\.htm-moss-installed"
  )
  echo.
)
echo Note: the free MOSS model ^(~728 MB^) downloads on its first use.
echo.
echo Starting HTM Studio...
start "HTM Studio Server" /min "%VENV_PY%" htm.py serve --host 127.0.0.1 --port 8765

powershell -NoProfile -ExecutionPolicy Bypass -Command "$deadline=(Get-Date).AddSeconds(60); do { try { $r=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8765/' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Milliseconds 500 } while ((Get-Date) -lt $deadline); exit 1"
if errorlevel 1 (
  echo HTM Studio did not start within 60 seconds.
  echo Check the minimized "HTM Studio Server" window for the error.
  pause
  exit /b 1
)

start "" "http://127.0.0.1:8765"
echo HTM Studio is running at http://127.0.0.1:8765
echo Keep the minimized server window open while you use the dashboard.
timeout /t 3 >nul
exit /b 0

:error
echo.
echo HTM Studio setup failed. Read the error above, fix it, then run start_htm.bat again.
pause
exit /b 1
