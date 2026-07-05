@echo off
setlocal EnableExtensions
title Dierkes Lake Climbing Map
cd /d "%~dp0"

echo Dierkes Lake Climbing Map
echo ==================================================
echo.

where py.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python was not found. Run Install_Dierkes_Map.cmd again.
  goto :failed
)

if not exist "data\basemaps\dierkes\20260703\dierkes-z0-15.pmtiles" (
  echo.
  echo ERROR: The Dierkes basemap is missing from the repository.
  echo Send this message to the map owner. Reinstalling software will not fix it.
  goto :failed
)
if not exist "node_modules\maplibre-gl\dist\maplibre-gl.js" (
  echo.
  echo ERROR: The browser components are missing.
  echo Run Update_Dierkes_Map.cmd, then start the map again.
  goto :failed
)
if not exist "node_modules\pmtiles\dist\pmtiles.js" (
  echo.
  echo ERROR: The browser components are missing.
  echo Run Update_Dierkes_Map.cmd, then start the map again.
  goto :failed
)

echo.
echo Starting the map...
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
