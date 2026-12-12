@echo off
setlocal EnableDelayedExpansion

title DATAFLOW - Multi-Module Gateway (KP / AYP / RDQA)
cd /d "%~dp0"

echo =======================================================
echo    DATAFLOW - Multi-Module Gateway (KP / AYP / RDQA)
echo    Starting local privacy-preserving application...
echo =======================================================
echo.

:: 1. Verify project directory and entry point
set "PROJECT_DIR=%~dp0"
if not exist "%PROJECT_DIR%launcher.py" (
    if exist "%PROJECT_DIR%dataflow-agent-pack\launcher.py" (
        cd /d "%PROJECT_DIR%dataflow-agent-pack"
        set "PROJECT_DIR=%CD%\"
    )
)

if not exist "%PROJECT_DIR%launcher.py" (
    echo [ERROR] Streamlit entry point launcher.py not found in:
    echo   "%PROJECT_DIR%"
    echo Please run this script from the DataFlow project folder.
    exit /b 1
)

:: 2. Execute via PowerShell launcher (Preferred: auto-bootstraps .venv, installs dependencies, and launches browser)
where powershell.exe >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_DIR%run_dataflow.ps1" %*
    set "EXIT_CODE=!ERRORLEVEL!"
    if !EXIT_CODE! NEQ 0 (
        echo.
        echo [ERROR] Application exited with code !EXIT_CODE!.
    )
    exit /b !EXIT_CODE!
)

:: 3. Fallback: Verify Python virtual environment for pure batch execution
set "VENV_PYTHON=%PROJECT_DIR%.venv\Scripts\python.exe"
if not exist "%VENV_PYTHON%" (
    echo [ERROR] Virtual environment Python not found at:
    echo   "%VENV_PYTHON%"
    echo Please set up the Python virtual environment in .venv before launching DataFlow.
    exit /b 1
)

:: 4. Fallback Execution in Pure Batch (if powershell.exe is unavailable)
set "PORT=8501"
set "HEALTH_URL=http://127.0.0.1:%PORT%/_stcore/health"
set "APP_URL=http://127.0.0.1:%PORT%"

:: Port conflict check
netstat -ano | findstr /R /C:":%PORT% .*LISTENING" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    echo.
    echo =======================================================
    echo  [ERROR] Port Conflict Detected on Port %PORT%!
    echo  Port %PORT% is already in use by another process.
    echo  Please terminate the conflicting process or use another port.
    echo =======================================================
    echo.
    exit /b 1
)

echo [INFO] Starting Streamlit application in background...
start /b "" "%VENV_PYTHON%" -m streamlit run "%PROJECT_DIR%launcher.py" --server.address=127.0.0.1 --server.port=%PORT% --browser.gatherUsageStats=false --server.headless=true

echo [INFO] Waiting for startup health check at %HEALTH_URL% (up to 60s)...
set /a ELAPSED=0

:health_poll_loop
if !ELAPSED! GEQ 60 (
    echo.
    echo =======================================================
    echo  [ERROR] Startup Health Check Timed Out after 60 seconds!
    echo  Streamlit failed to respond at %HEALTH_URL%.
    echo =======================================================
    echo.
    exit /b 1
)

curl -s -f -o nul %HEALTH_URL% >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    echo.
    echo [OK] Startup health check PASSED (HTTP 200 OK).
    echo [INFO] Automatically opening default browser: %APP_URL%
    start "" "%APP_URL%"
    echo [INFO] DataFlow is running. Press Ctrl+C in this console to stop.
    goto :keep_alive
)

timeout /t 1 /nobreak >nul 2>&1
set /a ELAPSED+=1
goto :health_poll_loop

:keep_alive
exit /b 0
