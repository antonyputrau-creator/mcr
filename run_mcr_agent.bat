@echo off
title MCR PC Agent
cd /d "%~dp0"

echo ============================================
echo   MCR PC AGENT v2.0 - LAUNCHER
echo ============================================
echo.

:: Check Python
where py >nul 2>&1
if %errorlevel% neq 0 (
    where python >nul 2>&1
    if %errorlevel% neq 0 (
        echo [ERROR] Python tidak ditemukan!
        echo Install Python dari https://python.org
        pause
        exit /b 1
    )
    set PYTHON=python
) else (
    set PYTHON=py
)

echo [INFO] Python OK: %PYTHON%
echo [INFO] Installing/checking dependencies...
%PYTHON% -m pip install psutil wmi --quiet --disable-pip-version-check 2>nul
echo [INFO] Dependencies OK.
echo.
echo [INFO] Memulai MCR Agent di port 8081...
echo [INFO] Tekan Ctrl+C untuk menghentikan.
echo.

%PYTHON% mcr_agent.py

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Agent berhenti dengan error!
    pause
)
