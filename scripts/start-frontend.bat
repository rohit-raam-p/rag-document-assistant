
@echo off
setlocal

cd /d "%~dp0.."
set "PROJECT_ROOT=%CD%"
set "FRONTEND=%PROJECT_ROOT%\frontend"

echo ==========================================
echo RAG Document Assistant - Frontend
echo ==========================================

if not exist "%FRONTEND%\package.json" (
    echo ERROR: frontend\package.json not found.
    exit /b 1
)

where npm >nul 2>&1
if errorlevel 1 (
    echo ERROR: Node.js/npm is not installed or not in PATH.
    exit /b 1
)

cd /d "%FRONTEND%"

if not exist "node_modules" (
    echo Installing frontend dependencies...
    call npm install
    if errorlevel 1 (
        echo ERROR: npm install failed.
        exit /b 1
    )
)

echo.
echo Starting React development server...
echo.

call npm run dev

endlocal
