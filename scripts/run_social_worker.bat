
@echo off
setlocal

REM ==========================================
REM CyberMiyako - Social Watch Worker Launcher
REM ==========================================

set "PROJECT_ROOT=%~dp0.."
set "BACKEND_DIR=%PROJECT_ROOT%\backend"
set "LOG_DIR=%PROJECT_ROOT%\logs"

REM Update this path if a different Python environment is used.
set "PYTHON_EXE=%BACKEND_DIR%\.venv\Scripts\python.exe"

if not exist "%LOG_DIR%" (
    mkdir "%LOG_DIR%"
)

set "LOG_FILE=%LOG_DIR%\social_worker.log"

if not exist "%PYTHON_EXE%" (
    echo [%date% %time%] ERROR: Python executable not found. >> "%LOG_FILE%"
    exit /b 1
)

cd /d "%BACKEND_DIR%"

if errorlevel 1 (
    echo [%date% %time%] ERROR: Backend directory unavailable. >> "%LOG_FILE%"
    exit /b 1
)

set "PYTHONUTF8=1"
set "PYTHONUNBUFFERED=1"

echo. >> "%LOG_FILE%"
echo [%date% %time%] Starting Social Watch Worker... >> "%LOG_FILE%"

"%PYTHON_EXE%" -u -m social_watch.worker >> "%LOG_FILE%" 2>&1

set "EXIT_CODE=%ERRORLEVEL%"

echo [%date% %time%] Worker exited with code %EXIT_CODE%. >> "%LOG_FILE%"

exit /b %EXIT_CODE%
