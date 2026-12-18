@echo off
rem ============================================================
rem  AMAN - development mode.
rem    dev.bat         backend (auto-reload) + Vite dev server (hot reload)
rem    dev.bat test    run backend tests and frontend type-check
rem ============================================================
cd /d "%~dp0"

if /i "%1"=="test" (
  pushd backend
  ".venv\Scripts\python.exe" -m pytest || (popd & exit /b 1)
  popd
  pushd frontend
  call npm run typecheck || (popd & exit /b 1)
  popd
  echo All checks passed.
  exit /b 0
)

start "AMAN backend (dev)" cmd /k "cd /d backend && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
start "AMAN frontend (dev)" cmd /k "cd /d frontend && npm run dev"
echo Backend:  http://127.0.0.1:8000  (API)
echo Frontend: http://127.0.0.1:5173  (open this one)
