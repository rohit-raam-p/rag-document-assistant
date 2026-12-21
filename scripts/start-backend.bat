
@echo off
setlocal

cd /d "%~dp0.."
set "PROJECT_ROOT=%CD%"
set "ACTIVATE=%PROJECT_ROOT%\.venv\Scripts\activate.bat"

echo ==========================================
echo RAG Document Assistant - Backend
echo ==========================================

if not exist "%ACTIVATE%" (
    echo ERROR: Virtual environment not found.
    echo Run scripts\setup.bat first.
    exit /b 1
)

call "%ACTIVATE%"

echo.
echo Active Python:
where python

echo.
echo Starting FastAPI server...
echo API documentation: http://127.0.0.1:8000/docs
echo.

python -m uvicorn backend.app.main:app --reload

endlocal
