@echo off
rem Starts the local test instance on this PC: PostgreSQL, the API and the web app.
rem Tools are the portable copies in ..\kpa-tools (override with KPA_TOOLS).
rem Without them it uses installed PostgreSQL and the project's .postgres-test database.
setlocal
set "APP_ROOT=%~dp0"
if not defined KPA_TOOLS set "KPA_TOOLS=%APP_ROOT%..\kpa-tools"
set "PG_BIN=%KPA_TOOLS%\pg18\pgsql\bin"
if not exist "%PG_BIN%\pg_ctl.exe" set "PG_BIN=C:\Program Files\PostgreSQL\18\bin"
set "PG_DATA=%KPA_TOOLS%\pgdata"
set "PG_LOG_DIR=%KPA_TOOLS%\logs"
if not exist "%PG_DATA%\PG_VERSION" if exist "%APP_ROOT%.postgres-test\PG_VERSION" (
  set "PG_DATA=%APP_ROOT%.postgres-test"
  set "PG_LOG_DIR=%APP_ROOT%.run-logs"
)
set "PG_LOG=%PG_LOG_DIR%\postgres.log"
set "PYTHON=%APP_ROOT%.venv\Scripts\python.exe"
set "FRONTEND=%APP_ROOT%frontend"
set "FRONTEND_PORT=5173"
for /d %%D in ("%KPA_TOOLS%\node-v*-win-x64") do set "PATH=%%D;%PATH%"

if not exist "%PYTHON%" (
  echo Backend Python environment is missing: "%PYTHON%"
  pause
  exit /b 1
)
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js was not found. Install Node.js 22 or place a portable copy in "%KPA_TOOLS%".
  pause
  exit /b 1
)
if not exist "%FRONTEND%\node_modules\vite\bin\vite.js" (
  echo Frontend dependencies are missing. Run npm ci in "%FRONTEND%" first.
  pause
  exit /b 1
)
if not exist "%PG_BIN%\pg_ctl.exe" (
  echo PostgreSQL 18 was not found in "%KPA_TOOLS%\pg18" or Program Files.
  pause
  exit /b 1
)
if not exist "%PG_DATA%\PG_VERSION" (
  echo The local database was not found at "%PG_DATA%".
  echo Create it with initdb, start it, then run scripts\setup_local_pc.py. See README.md.
  pause
  exit /b 1
)
if not exist "%PG_LOG_DIR%" mkdir "%PG_LOG_DIR%"

"%PG_BIN%\pg_ctl.exe" -D "%PG_DATA%" status >nul 2>nul
if errorlevel 1 (
  echo Starting local PostgreSQL...
  "%PG_BIN%\pg_ctl.exe" -D "%PG_DATA%" -l "%PG_LOG%" -o "-p 55432 -h 127.0.0.1" -w start >nul
  if errorlevel 1 (
    echo PostgreSQL did not start. Check "%PG_LOG%".
    pause
    exit /b 1
  )
) else (
  echo Local PostgreSQL is already running.
)

curl.exe -fsS --max-time 2 http://127.0.0.1:8017/health/ready >nul 2>nul
if errorlevel 1 (
  start "KPA Backend" /D "%APP_ROOT%backend" cmd /k ""%PYTHON%" -m uvicorn app.main:app --host 127.0.0.1 --port 8017"
) else (
  echo Backend is already running.
)

curl.exe -fsS --max-time 2 http://127.0.0.1:%FRONTEND_PORT%/ 2>nul | findstr /C:"Employee KPA Management" >nul
if errorlevel 1 (
  curl.exe -fsS --max-time 2 http://127.0.0.1:%FRONTEND_PORT%/ >nul 2>nul
  if not errorlevel 1 (
    echo Port %FRONTEND_PORT% is used by another app. Close it and run this launcher again.
    pause
    exit /b 1
  )
  start "KPA React Frontend" /D "%FRONTEND%" cmd /k "set API_PROXY_URL=http://127.0.0.1:8017&& npm run dev -- --port %FRONTEND_PORT% --strictPort"
) else (
  echo Frontend is already running.
)

for /L %%I in (1,1,60) do (
  curl.exe -fsS --max-time 1 http://127.0.0.1:8017/health/ready >nul 2>nul
  if not errorlevel 1 goto backend_ready
  timeout.exe /t 1 /nobreak >nul
)
echo Backend is not ready. Check the KPA Backend window.
pause
exit /b 1
:backend_ready
for /L %%I in (1,1,40) do (
  curl.exe -fsS --max-time 1 http://127.0.0.1:%FRONTEND_PORT%/ 2>nul | findstr /C:"Employee KPA Management" >nul
  if not errorlevel 1 goto frontend_ready
  timeout.exe /t 1 /nobreak >nul
)
echo Frontend is not ready. Check the KPA React Frontend window.
pause
exit /b 1
:frontend_ready

echo.
echo App: http://127.0.0.1:%FRONTEND_PORT%
echo Sign-in details: .local-access.txt
start "" http://127.0.0.1:%FRONTEND_PORT%
exit /b 0
