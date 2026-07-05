@echo off
setlocal EnableExtensions
title Dierkes Lake Climbing Map
cd /d "%~dp0"

echo Dierkes Lake Climbing Map
echo ==================================================
echo.

where git.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: Git was not found. Run Install_Dierkes_Map.cmd again.
  goto :failed
)
where py.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python was not found. Run Install_Dierkes_Map.cmd again.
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

echo [1/3] Checking for map updates...
git pull --ff-only
if errorlevel 1 (
  echo.
  echo ERROR: The map could not be updated. Check the internet connection and
  echo send the complete Git error above to the map owner.
  goto :failed
)

echo.
echo [2/3] Checking browser components...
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
echo [3/3] Starting the map...
echo Keep this window open. Press Ctrl+C here when you want to stop the map.
echo.
py -3 -B serve_offline_map.py
if errorlevel 1 (
  echo.
  echo ERROR: The local map server stopped because of the error above.
  goto :failed
)

echo.
echo The map server has stopped.
pause
exit /b 0

:failed
echo.
echo If you need help, take a screenshot that includes the complete error above.
pause
exit /b 1
