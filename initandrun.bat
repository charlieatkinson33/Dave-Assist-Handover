@echo off
setlocal

REM R
cd /d "%~dp0"

set "VENV_DIR=.venv"
set "PYTHON_EXE=%VENV_DIR%\Scripts\python.exe"

if not exist "%PYTHON_EXE%" (
    echo [DaveAssist] Creating virtual environment in %VENV_DIR%...
    where py >nul 2>&1
    if %ERRORLEVEL% EQU 0 (
        py -3 -m venv "%VENV_DIR%"
    ) else (
        python -m venv "%VENV_DIR%"
    )
    if %ERRORLEVEL% NEQ 0 goto :error
)

echo [DaveAssist] Upgrading pip...
"%PYTHON_EXE%" -m pip install --upgrade pip
if %ERRORLEVEL% NEQ 0 goto :error

echo [DaveAssist] Installing dependencies...
"%PYTHON_EXE%" -m pip install -r "DaveAssist\requirements.txt"
if %ERRORLEVEL% NEQ 0 goto :error

if not exist ".env" if exist ".env.example" (
    echo [DaveAssist] Creating .env from .env.example...
    copy /Y ".env.example" ".env" >nul
)

echo [DaveAssist] Starting app at http://127.0.0.1:8000 ...
"%PYTHON_EXE%" "DaveAssist\DaveAssist.py"
set "EXIT_CODE=%ERRORLEVEL%"

if %EXIT_CODE% NEQ 0 (
    echo [DaveAssist] App exited with code %EXIT_CODE%.
)

exit /b %EXIT_CODE%

:error
echo [DaveAssist] Setup failed. See messages above.
exit /b 1
