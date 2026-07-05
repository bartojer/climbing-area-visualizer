@echo off
setlocal EnableExtensions
title Update Dierkes Lake Climbing Map
cd /d "%~dp0"

set "NO_PAUSE="
if /i "%~1"=="--no-pause" set "NO_PAUSE=1"

echo Dierkes Lake Climbing Map - Update
echo ==================================================
echo.

where git.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: Git was not found. Run Install_Dierkes_Map.cmd again.
  goto :failed
)
where npm.cmd >nul 2>nul
if errorlevel 1 (
  echo ERROR: Node.js was not found. Run Install_Dierkes_Map.cmd again.
  goto :failed
)

git rev-parse --is-inside-work-tree >nul 2>nul
if errorlevel 1 (
  echo ERROR: This file is not inside the downloaded map repository.
  goto :failed
)

echo [1/2] Downloading map updates...
git pull --ff-only
if errorlevel 1 (
  echo.
  echo ERROR: The map could not be updated. Check the internet connection and
  echo send the complete Git error above to the map owner.
  goto :failed
)

echo.
echo [2/2] Installing browser components...
npm.cmd ci --ignore-scripts
if errorlevel 1 (
  echo.
  echo ERROR: The browser components could not be installed.
  goto :failed
)

if not exist "data\basemaps\dierkes\20260703\dierkes-z0-15.pmtiles" (
  echo.
  echo ERROR: The Dierkes basemap is missing from the repository.
  echo Send this message to the map owner. Reinstalling software will not fix it.
  goto :failed
)

echo.
echo The map is up to date.
if not defined NO_PAUSE pause
exit /b 0

:failed
echo.
echo If you need help, take a screenshot that includes the complete error above.
if not defined NO_PAUSE pause
exit /b 1
