@echo off
setlocal EnableExtensions
title Install Dierkes Lake Climbing Map

set "REPOSITORY_URL=https://github.com/bartojer/climbing-area-visualizer.git"
set "INSTALL_DIR=%~dp0climbing-area-visualizer"

echo Dierkes Lake Climbing Map - First-Time Setup
echo ==================================================
echo.
echo The map will be installed here:
echo   %INSTALL_DIR%
echo.
echo This setup installs Git, Python, and Node.js using Windows Package
echo Manager. Windows may ask for administrator permission.
echo.
pause

where winget.exe >nul 2>nul
if errorlevel 1 (
  echo.
  echo ERROR: Windows Package Manager ^(winget^) was not found.
  echo Install or update "App Installer" from the Microsoft Store, then run
  echo this file again.
  goto :failed
)

echo.
echo [1/4] Installing Git...
where git.exe >nul 2>nul
if errorlevel 1 (
  winget install --exact --id Git.Git --source winget --accept-source-agreements --accept-package-agreements
  if errorlevel 1 (
    echo ERROR: Git installation failed.
    goto :failed
  )
) else (
  echo Git is already installed.
)

echo.
echo [2/4] Installing Python...
py.exe -3 --version >nul 2>nul
if errorlevel 1 (
  winget install --exact --id Python.Python.3.13 --source winget --accept-source-agreements --accept-package-agreements
  if errorlevel 1 (
    echo ERROR: Python installation failed.
    goto :failed
  )
) else (
  echo Python 3 is already installed.
)

echo.
echo [3/4] Installing Node.js LTS...
where npm.cmd >nul 2>nul
if errorlevel 1 (
  winget install --exact --id OpenJS.NodeJS.LTS --source winget --accept-source-agreements --accept-package-agreements
  if errorlevel 1 (
    echo ERROR: Node.js installation failed.
    goto :failed
  )
) else (
  echo Node.js is already installed.
)

rem Programs installed above update the saved Windows PATH, but this command
rem window still has the old value. Reload the machine and user PATH values.
for /f "usebackq delims=" %%P in (`powershell.exe -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%%P"

where git.exe >nul 2>nul
if errorlevel 1 goto :restart_required
where py.exe >nul 2>nul
if errorlevel 1 goto :restart_required
where npm.cmd >nul 2>nul
if errorlevel 1 goto :restart_required

echo.
echo [4/4] Downloading the map...
if exist "%INSTALL_DIR%\.git\" (
  echo The map repository is already present. It will be updated during setup.
) else (
  if exist "%INSTALL_DIR%\" (
    echo ERROR: This folder already exists but is not a Git repository:
    echo   %INSTALL_DIR%
    echo Rename or remove that folder, then run this installer again.
    goto :failed
  )
  git clone "%REPOSITORY_URL%" "%INSTALL_DIR%"
  if errorlevel 1 (
    echo ERROR: The map download failed. Check the internet connection.
    goto :failed
  )
)

if not exist "%INSTALL_DIR%\Start_Dierkes_Map.cmd" (
  echo ERROR: The downloaded repository does not contain Start_Dierkes_Map.cmd.
  goto :failed
)
if not exist "%INSTALL_DIR%\Update_Dierkes_Map.cmd" (
  echo ERROR: The downloaded repository does not contain Update_Dierkes_Map.cmd.
  goto :failed
)

echo.
echo Installing the map's browser components...
call "%INSTALL_DIR%\Update_Dierkes_Map.cmd" --no-pause
if errorlevel 1 goto :failed

echo.
echo Setup is complete. Starting the map...
call "%INSTALL_DIR%\Start_Dierkes_Map.cmd"
exit /b %ERRORLEVEL%

:restart_required
echo.
echo The software was installed, but this window cannot find the new commands.
echo Close this window and run Install_Dierkes_Map.cmd again. The second run
echo will continue without reinstalling software that is already current.
goto :failed

:failed
echo.
echo Setup stopped. If you need help, take a screenshot that includes the
echo complete error above.
pause
exit /b 1
