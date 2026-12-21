
@echo off
setlocal

cd /d "%~dp0.."
set "PROJECT_ROOT=%CD%"
set "VENV=%PROJECT_ROOT%\.venv"
set "PYTHON="

echo ==========================================
echo RAG Document Assistant - Environment Setup
echo ==========================================

REM Find Python 3.11 using the Windows Python Launcher
where py >nul 2>&1
if not errorlevel 1 (
    py -3.11 --version >nul 2>&1
    if not errorlevel 1 set "PYTHON=py -3.11"
)

REM Fallback: check the standard Anaconda installation
if not defined PYTHON (
    if exist "%USERPROFILE%\anaconda3\python.exe" (
        "%USERPROFILE%\anaconda3\python.exe" --version 2>&1 | findstr /C:"Python 3.11" >nul
        if not errorlevel 1 set "PYTHON=%USERPROFILE%\anaconda3\python.exe"
    )
)

if not defined PYTHON (
    echo ERROR: Python 3.11 was not found.
    echo Install Python 3.11 or configure the Python Launcher.
    exit /b 1
)

echo Using Python 3.11.

REM Validate existing virtual environment
if exist "%VENV%\Scripts\python.exe" (
    "%VENV%\Scripts\python.exe" --version 2>&1 | findstr /C:"Python 3.11" >nul
    if errorlevel 1 (
        echo Existing .venv is not Python 3.11.
        echo Rename or remove it before setup.
        exit /b 1
    )
) else (
    echo Creating virtual environment...
    %PYTHON% -m venv "%VENV%"
    if errorlevel 1 exit /b 1
)

echo.
echo Installing backend dependencies...
"%VENV%\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 (
    echo ERROR: Dependency installation failed.
    exit /b 1
)

echo.
echo Checking dependencies...
"%VENV%\Scripts\python.exe" -m pip check
if errorlevel 1 exit /b 1

echo.
echo ==========================================
echo Setup completed successfully.
echo ==========================================
echo Activate with: .venv\Scripts\activate.bat

endlocal
