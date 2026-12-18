@echo off
setlocal
rem ============================================================
rem  AMAN - start the local server and open the dashboard.
rem  Close this window (or press Ctrl+C) to stop AMAN.
rem ============================================================
cd /d "%~dp0"
title AMAN server

if not exist "backend\.venv\Scripts\python.exe" (
  echo.
  echo  AMAN is not set up yet. Run setup.bat first.
  echo.
  pause
  exit /b 1
)
if not exist "frontend\dist\index.html" (
  echo.
  echo  The dashboard has not been built. Run setup.bat first.
  echo.
  pause
  exit /b 1
)

set "AMAN_URL=http://127.0.0.1:8000"
if exist ".env" (
  for /f "usebackq tokens=1,* delims==" %%a in (".env") do (
    if /i "%%a"=="AMAN_PORT" set "AMAN_URL=http://127.0.0.1:%%b"
  )
)

echo.
echo  Tip: close the Arduino IDE Serial Monitor first - only one program can use a COM port.
echo.

rem Open the browser a moment after the server starts.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process '%AMAN_URL%'"

pushd backend
".venv\Scripts\python.exe" -m app
set "RC=%ERRORLEVEL%"
popd

if not "%RC%"=="0" (
  echo.
  echo  AMAN stopped with an error ^(code %RC%^). See the message above.
  pause
)
exit /b %RC%
