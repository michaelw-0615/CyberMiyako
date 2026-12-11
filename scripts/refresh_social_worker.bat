@echo off
setlocal
cd /d "%~dp0..\backend"
set "PYTHON_EXE=%CD%\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" exit /b 1
"%PYTHON_EXE%" -m social_watch.worker --once --force %*
exit /b %ERRORLEVEL%
