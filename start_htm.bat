@echo off
setlocal EnableExtensions

rem HTM Studio launcher.
rem Double-click this file. It updates itself from GitHub (when this folder
rem is a git clone), closes any old HTM Studio server still running, then
rem starts the dashboard and opens it in the browser. No cmd commands needed.
rem Your config.json, voice sample (ref.wav), uploads and jobs are not in
rem git, so updating never touches them.

rem Locate the real HTM Studio folder before doing anything. This file
rem might have been copied somewhere else (for example the Desktop) or
rem started from a shortcut: never create .venv or install anything
rem outside the folder that actually contains requirements.txt + htm.py.
rem Make sure HTM_HOME ends with a backslash so file names can be
rem appended directly. Appending unconditionally is safe: a double
rem backslash in a Windows path is harmless.
if defined HTM_HOME set "HTM_HOME=%HTM_HOME%\"
if defined HTM_HOME if exist "%HTM_HOME%requirements.txt" if exist "%HTM_HOME%htm.py" goto :home_ok
if exist "%~dp0requirements.txt" if exist "%~dp0htm.py" (
  set "HTM_HOME=%~dp0"
  goto :home_ok
)
if exist "%USERPROFILE%\htm-studio\requirements.txt" if exist "%USERPROFILE%\htm-studio\htm.py" (
  set "HTM_HOME=%USERPROFILE%\htm-studio\"
  goto :home_ok
)
echo HTM Studio folder not found.
echo.
echo This launcher must run from inside the htm-studio folder, or from a
echo Desktop shortcut to start_htm.bat in that folder. Do not copy
echo start_htm.bat by itself - a copy on its own cannot find the tool.
echo.
echo Expected folder: %USERPROFILE%\htm-studio
echo If HTM Studio is installed somewhere else, open that folder and
echo double-click start_htm.bat there.
echo.
pause
exit /b 1

:home_ok
rem Run a copy from %TEMP% so the auto-update below can safely replace
rem this very file while it is running.
if defined HTM_LAUNCHER_TEMP goto :launcher_ready
set "HTM_LAUNCHER_TEMP=1"
copy /y "%~f0" "%TEMP%\htm-studio-start.bat" >nul
call "%TEMP%\htm-studio-start.bat" %*
exit /b %errorlevel%

:launcher_ready

cd /d "%HTM_HOME%"
rem Final guard: if we are somehow not in the install folder, stop here
rem instead of creating .venv or installing anything in the wrong place.
if not exist requirements.txt goto :wrong_folder
if not exist htm.py goto :wrong_folder
title HTM Studio

rem Close the old HTM Studio server if one is still running, so the new
rem dashboard is the one that opens (an old server would keep serving the
rem old dashboard, or block the new one from starting).
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { $p = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $_.OwningProcess) -ErrorAction SilentlyContinue; if ($p -and $p.CommandLine -match 'htm\.py') { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue } }"
timeout /t 1 >nul

rem Auto-update from GitHub. Local edits to tracked code files are replaced
rem by the newest version; config.json, ref.wav, uploads, jobs and .venv
rem are untracked and stay exactly as they are. If there is no internet,
rem the version already on this PC starts instead.
if exist ".git" (
  where git >nul 2>nul
  if not errorlevel 1 (
    echo Checking for HTM Studio updates...
    git fetch origin main --quiet 2>nul
    if not errorlevel 1 (
      git reset --hard origin/main --quiet
      echo HTM Studio is up to date.
    ) else (
      echo Update check failed - starting the version already on this PC.
    )
    echo.
  )
)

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

rem Install dependencies on first run, and again whenever an update
rem changes requirements.txt.
set "NEED_DEPS="
if not exist ".venv\.htm-requirements-installed" set "NEED_DEPS=1"
if not exist ".venv\requirements-used.txt" set "NEED_DEPS=1"
if exist ".venv\requirements-used.txt" (
  fc /b requirements.txt ".venv\requirements-used.txt" >nul 2>nul
  if errorlevel 1 set "NEED_DEPS=1"
)
if defined NEED_DEPS (
  echo Installing HTM Studio dependencies...
  "%VENV_PY%" -m pip install --upgrade pip
  if errorlevel 1 goto :error
  "%VENV_PY%" -m pip install -r requirements.txt
  if errorlevel 1 goto :error
  type nul > ".venv\.htm-requirements-installed"
  copy /y requirements.txt ".venv\requirements-used.txt" >nul
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo WARNING: FFmpeg was not found on PATH.
  echo The dashboard will open, but video generation needs FFmpeg and ffprobe.
  echo Install FFmpeg, then close and reopen this launcher.
  echo.
)

set "NEED_MOSS="
if not exist ".venv\.htm-moss-installed" set "NEED_MOSS=1"
if not exist ".venv\requirements-moss-used.txt" set "NEED_MOSS=1"
if exist ".venv\requirements-moss-used.txt" (
  fc /b requirements-moss.txt ".venv\requirements-moss-used.txt" >nul 2>nul
  if errorlevel 1 set "NEED_MOSS=1"
)
if defined NEED_MOSS (
  echo Installing the free MOSS voice clone...
  "%VENV_PY%" -m pip install -r requirements-moss.txt
  if errorlevel 1 (
    echo WARNING: MOSS voice clone could not be installed.
    echo Add-my-voice and ElevenLabs still work; run start_htm.bat again to retry MOSS.
  ) else (
    type nul > ".venv\.htm-moss-installed"
    copy /y requirements-moss.txt ".venv\requirements-moss-used.txt" >nul
  )
  echo.
)
echo Note: the free MOSS model ^(~728 MB^) downloads on its first use.
echo.
echo Starting HTM Studio...
start "HTM Studio Server - keep this window open" "%VENV_PY%" htm.py serve --host 127.0.0.1 --port 8765

powershell -NoProfile -ExecutionPolicy Bypass -Command "$deadline=(Get-Date).AddSeconds(60); do { try { $r=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8765/' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Milliseconds 500 } while ((Get-Date) -lt $deadline); exit 1"
if errorlevel 1 (
  echo HTM Studio did not start within 60 seconds.
  echo Check the "HTM Studio Server" window for the error.
  pause
  exit /b 1
)

start "" "http://127.0.0.1:8765"
echo HTM Studio is running at http://127.0.0.1:8765
echo Keep the server window open while you use the dashboard.
timeout /t 3 >nul
exit /b 0

:wrong_folder
echo.
echo HTM Studio folder not found: %CD%
echo Run start_htm.bat from inside the htm-studio folder, or from a
echo Desktop shortcut to it. Nothing was installed here.
pause
exit /b 1

:error
echo.
echo HTM Studio setup failed. Read the error above, fix it, then run start_htm.bat again.
pause
exit /b 1
