@echo off
setlocal EnableDelayedExpansion
rem ============================================================
rem  AMAN - one-time setup (Windows)
rem  Checks Python and Node.js, creates the Python virtual
rem  environment, installs dependencies, builds the dashboard
rem  and creates the local SQLite database.
rem  Everything stays on this computer. Re-running is safe.
rem ============================================================
cd /d "%~dp0"
echo.
echo  AMAN setup
echo  ----------

rem ---- Python 3.11+ -------------------------------------------
set "PY="
where py >nul 2>&1 && (py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1 && set "PY=py -3")
if not defined PY (
  where python >nul 2>&1 && (python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1 && set "PY=python")
)
if not defined PY (
  echo  [X] Python 3.11 or newer was not found.
  echo      Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  goto :fail
)
for /f "delims=" %%v in ('%PY% -c "import platform; print(platform.python_version())"') do echo  [OK] Python %%v

rem ---- Node.js 18+ --------------------------------------------
where node >nul 2>&1 || (
  echo  [X] Node.js was not found. Install the LTS version from https://nodejs.org/
  goto :fail
)
node -e "process.exit(+process.versions.node.split('.')[0] >= 18 ? 0 : 1)" || (
  echo  [X] Node.js 18 or newer is required.
  goto :fail
)
for /f "delims=" %%v in ('node -v') do echo  [OK] Node.js %%v

rem ---- Python virtual environment -----------------------------
if not exist "backend\.venv\Scripts\python.exe" (
  echo  [..] Creating Python virtual environment
  %PY% -m venv backend\.venv || goto :fail
)
echo  [..] Installing Python packages
"backend\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip >nul
"backend\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r backend\requirements-dev.txt || (
  echo  [X] pip install failed. Check your internet connection for this one-time download.
  goto :fail
)
echo  [OK] Python packages installed

rem ---- Frontend ----------------------------------------------
pushd frontend
echo  [..] Installing dashboard packages (npm)
call npm install --no-audit --no-fund --loglevel=error || (popd & echo  [X] npm install failed. & goto :fail)
echo  [..] Building dashboard
call npm run build --silent || (popd & echo  [X] Dashboard build failed. & goto :fail)
popd
echo  [OK] Dashboard built (frontend\dist)

rem ---- Database ----------------------------------------------
pushd backend
".venv\Scripts\python.exe" -m app --init-db || (popd & goto :fail)
popd

if not exist ".env" copy ".env.example" ".env" >nul

echo.
echo  Setup complete. Run start.bat to launch AMAN.
echo.
pause
exit /b 0

:fail
echo.
echo  Setup did not finish. Fix the problem above and run setup.bat again.
echo.
pause
exit /b 1
