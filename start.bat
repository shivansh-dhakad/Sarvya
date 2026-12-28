@echo off
setlocal
title Sarvya Launcher
cd /d "%~dp0"

echo ==============================================
echo   Sarvya - Road Infrastructure Intelligence
echo ==============================================
echo.

rem --- 1. Check that dependencies were installed ---
if not exist "backend\.venv\Scripts\python.exe" (
    echo [ERROR] Backend environment not found: backend\.venv
    echo Run the backend setup steps in README.md first.
    pause
    exit /b 1
)
if not exist "frontend\node_modules" (
    echo [ERROR] Frontend packages not found: frontend\node_modules
    echo Run: cd frontend ^&^& npm install
    pause
    exit /b 1
)

rem --- 2. Create local .env files from the templates on first run ---
if not exist "backend\.env" if exist "backend\.env.example" copy /Y "backend\.env.example" "backend\.env" >nul
if not exist "frontend\.env" if exist "frontend\.env.example" copy /Y "frontend\.env.example" "frontend\.env" >nul

rem --- 3. Prepare the database (safe to run every time) ---
echo Preparing database...
pushd backend
".venv\Scripts\python.exe" -m flask --app app db upgrade
if errorlevel 1 (
    echo [ERROR] Database upgrade failed.
    popd
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m flask --app app seed
".venv\Scripts\python.exe" -m flask --app app seed-demo
popd
echo.

rem --- 4. Start the inference worker when Redis is configured ---
set "HAS_REDIS=0"
if exist "backend\.env" (
    findstr /b /c:"REDIS_URL=redis" "backend\.env" >nul 2>&1 && set "HAS_REDIS=1"
)
if "%HAS_REDIS%"=="1" (
    echo Starting inference worker for the Redis queue...
    start "Sarvya Inference Worker" /D "%~dp0backend" cmd /k ".venv\Scripts\python.exe -m app.services.inference.worker"
) else (
    echo No Redis set. Image analysis uses the local background worker inside the API.
)

rem --- 5. Start backend API and frontend dev server ---
echo Starting backend on http://127.0.0.1:5000 ...
start "Sarvya Backend" /D "%~dp0backend" cmd /k ".venv\Scripts\python.exe run.py"

echo Starting frontend on http://localhost:5173 ...
start "Sarvya Frontend" /D "%~dp0frontend" cmd /k "npm run dev"

echo.
echo Demo accounts (also listed on the login page):
echo   Citizen        citizen@pavexa.demo    / Demo@1234
echo   Authority      authority@pavexa.demo  / Demo@1234
echo   Administrator  admin@pavexa.demo      / Demo@1234
echo.
echo Close the backend and frontend windows to stop the app.
echo.

rem --- 6. Open the app in the browser after a short wait ---
timeout /t 5 /nobreak >nul
start "" "http://localhost:5173"

endlocal
exit /b 0
