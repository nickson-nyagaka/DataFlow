# DATAFLOW Windows Launcher (PowerShell)
# Binds strictly to 127.0.0.1 with zero outbound telemetry
# Implements startup health check against http://127.0.0.1:8501/_stcore/health
[CmdletBinding()]
param (
    [Alias("no-browser")]
    [switch]$NoBrowser,

    [Alias("p")]
    [int]$Port = 8501,

    [Alias("timeout-seconds")]
    [int]$TimeoutSeconds = 60
)

$ErrorActionPreference = "Stop"

# 1. Project Directory Resolution & Verification
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path (Join-Path $ScriptDir "launcher.py"))) {
    if (Test-Path (Join-Path $ScriptDir "dataflow-agent-pack\launcher.py")) {
        $ScriptDir = Join-Path $ScriptDir "dataflow-agent-pack"
    } elseif (Test-Path (Join-Path $ScriptDir "..\launcher.py")) {
        $ScriptDir = Split-Path -Parent $ScriptDir
    }
}
Set-Location $ScriptDir

$AppEntry = Join-Path $ScriptDir "launcher.py"
if (-not (Test-Path $AppEntry)) {
    Write-Host "[ERROR] Streamlit entry point 'launcher.py' not found in $ScriptDir." -ForegroundColor Red
    exit 1
}

Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host "   DATAFLOW - Multi-Module Gateway (KP / AYP / RDQA)               " -ForegroundColor Green
Write-Host "   Privacy-Preserving Local Streamlit Application      " -ForegroundColor Green
Write-Host "=======================================================" -ForegroundColor Cyan
Write-Host "[INFO] Project Directory: $ScriptDir" -ForegroundColor Gray
Write-Host "[INFO] Entry Point: $AppEntry" -ForegroundColor Gray

# 2. Virtual Environment Setup & Verification
$VenvDir = Join-Path $ScriptDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "[INFO] Virtual environment not found at $VenvPython. Locating system Python..." -ForegroundColor Yellow
    $PythonCmd = $null
    if (Get-Command python -ErrorAction SilentlyContinue) {
        $PythonCmd = "python"
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        $PythonCmd = "py"
    } elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
        $PythonCmd = "python3"
    } else {
        Write-Host "[ERROR] Python 3.11+ was not found in your system PATH." -ForegroundColor Red
        Write-Host "Please install Python from https://www.python.org/downloads/ and check 'Add python.exe to PATH'." -ForegroundColor Yellow
        exit 1
    }

    Write-Host "[INFO] Creating virtual environment in .venv..." -ForegroundColor Yellow
    & $PythonCmd -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Failed to create virtual environment." -ForegroundColor Red
        exit 1
    }
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] Python executable not found in virtual environment: $VenvPython" -ForegroundColor Red
    exit 1
}
Write-Host "[OK] Using Python virtual environment: $VenvPython" -ForegroundColor Gray

# 3. Dependency Verification
$StreamlitExe = Join-Path $VenvDir "Scripts\streamlit.exe"
$RequirementsFile = Join-Path $ScriptDir "requirements.txt"
if (-not (Test-Path $StreamlitExe)) {
    if (Test-Path $RequirementsFile) {
        Write-Host "[INFO] Streamlit executable not found. Installing requirements from requirements.txt..." -ForegroundColor Yellow
        & $VenvPython -m pip install --upgrade pip --quiet
        & $VenvPython -m pip install -r requirements.txt --quiet
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[ERROR] Failed to install dependencies." -ForegroundColor Red
            exit 1
        }
    } else {
        Write-Host "[ERROR] Neither streamlit.exe nor requirements.txt was found." -ForegroundColor Red
        exit 1
    }
}

# 4. Port Conflict Check
Write-Host "[INFO] Checking port $Port availability..." -ForegroundColor Gray
$portInUse = $false
$conflictProc = $null

$conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($conn) {
    $portInUse = $true
    $conflictProc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
} else {
    try {
        $tcpClient = New-Object System.Net.Sockets.TcpClient
        $iar = $tcpClient.BeginConnect("127.0.0.1", $Port, $null, $null)
        $wait = $iar.AsyncWaitHandle.WaitOne(400, $false)
        if ($wait -and $tcpClient.Connected) {
            $portInUse = $true
            $tcpClient.EndConnect($iar)
        }
        $tcpClient.Close()
    } catch {
        $portInUse = $false
    }
}

if ($portInUse) {
    Write-Host ""
    Write-Host "=======================================================" -ForegroundColor Red
    Write-Host " [ERROR] Port Conflict Detected on Port $Port!" -ForegroundColor Red
    if ($conflictProc) {
        Write-Host " Port $Port is currently occupied by process '$($conflictProc.ProcessName)' (PID: $($conflictProc.Id))." -ForegroundColor Yellow
    } else {
        Write-Host " Another application or instance is already listening on http://127.0.0.1:$Port." -ForegroundColor Yellow
    }
    Write-Host ""
    Write-Host " To resolve this conflict:" -ForegroundColor Cyan
    Write-Host "   1. Terminate the process currently occupying port $Port, or" -ForegroundColor White
    Write-Host "   2. Launch DataFlow on a different port, for example:" -ForegroundColor White
    Write-Host "      .\run_dataflow.bat -Port 8502" -ForegroundColor Yellow
    Write-Host "=======================================================" -ForegroundColor Red
    Write-Host ""
    exit 1
}
Write-Host "[OK] Port $Port is available." -ForegroundColor Gray

# 5. Prepare Runtime Directories
$RuntimeDirs = @(
    (Join-Path $ScriptDir "runtime\temporary"),
    (Join-Path $ScriptDir "runtime\audit"),
    (Join-Path $ScriptDir "runtime\audit\diagnostics"),
    (Join-Path $ScriptDir "runtime\exports")
)
foreach ($dir in $RuntimeDirs) {
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
}

# 6. Launch Application & Perform Startup Health Check
$AppUrl = "http://127.0.0.1:$Port"
$HealthUrl = "http://127.0.0.1:$Port/_stcore/health"

Write-Host ""
Write-Host "-------------------------------------------------------" -ForegroundColor Cyan
Write-Host " Launching DATAFLOW on local host: $AppUrl" -ForegroundColor Green
Write-Host " Kenya DPA 2019 / NASCOP strict privacy mode active    " -ForegroundColor Gray
Write-Host " Press Ctrl+C in this console window to stop the server" -ForegroundColor Gray
Write-Host "-------------------------------------------------------" -ForegroundColor Cyan
Write-Host ""

$streamlitArgs = @(
    "-m", "streamlit", "run", "launcher.py",
    "--server.address=127.0.0.1",
    "--server.port=$Port",
    "--browser.gatherUsageStats=false",
    "--server.headless=true"
)

$startInfo = New-Object System.Diagnostics.ProcessStartInfo
$startInfo.FileName = $VenvPython
$startInfo.Arguments = ($streamlitArgs -join " ")
$startInfo.WorkingDirectory = $ScriptDir
$startInfo.UseShellExecute = $false
$startInfo.RedirectStandardOutput = $false
$startInfo.RedirectStandardError = $false

Write-Host "[INFO] Starting Streamlit process..." -ForegroundColor Gray
$streamlitProc = [System.Diagnostics.Process]::Start($startInfo)

if (-not $streamlitProc) {
    Write-Host "[ERROR] Failed to start Streamlit process." -ForegroundColor Red
    exit 1
}

Write-Host "[INFO] Streamlit process started (PID: $($streamlitProc.Id))." -ForegroundColor Gray
Write-Host "[INFO] Waiting for health check at $HealthUrl (timeout: ${TimeoutSeconds}s)..." -ForegroundColor Cyan

$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
$isHealthy = $false

while ($stopwatch.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
    if ($streamlitProc.HasExited) {
        Write-Host ""
        Write-Host "[ERROR] Streamlit process exited unexpectedly during startup with exit code $($streamlitProc.ExitCode)." -ForegroundColor Red
        Write-Host "Please inspect any error traceback displayed above." -ForegroundColor Yellow
        exit $streamlitProc.ExitCode
    }

    $healthy = $false
    if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
        $code = & curl.exe -s -o NUL -w "%{http_code}" --max-time 1 $HealthUrl 2>$null
        if ($code -eq "200") {
            $healthy = $true
        }
    } else {
        try {
            $resp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 1 -ErrorAction Stop
            if ($resp.StatusCode -eq 200) {
                $healthy = $true
            }
        } catch {
            $healthy = $false
        }
    }

    if ($healthy) {
        $isHealthy = $true
        break
    }

    Start-Sleep -Milliseconds 500
}

if ($isHealthy) {
    $elapsedSec = [math]::Round($stopwatch.Elapsed.TotalSeconds, 1)
    Write-Host ""
    Write-Host "[OK] Startup health check PASSED in ${elapsedSec}s (HTTP 200 OK)." -ForegroundColor Green
    Write-Host "[OK] DataFlow is responsive at $AppUrl" -ForegroundColor Green

    if (-not $NoBrowser) {
        Write-Host "[INFO] Automatically opening default browser to $AppUrl..." -ForegroundColor Cyan
        Start-Process $AppUrl
    } else {
        Write-Host "[INFO] Browser launch skipped (-NoBrowser flag active)." -ForegroundColor Gray
    }
    Write-Host "[INFO] Application active. Press Ctrl+C in this console to stop DATAFLOW." -ForegroundColor Gray
    Write-Host ""

    try {
        $streamlitProc.WaitForExit()
    } finally {
        if (-not $streamlitProc.HasExited) {
            try {
                $streamlitProc.Kill()
            } catch {}
        }
    }
} else {
    Write-Host ""
    Write-Host "=======================================================" -ForegroundColor Red
    Write-Host " [ERROR] Startup Health Check Timed Out after ${TimeoutSeconds} seconds!" -ForegroundColor Red
    Write-Host " Streamlit failed to respond at $HealthUrl within the allowed window." -ForegroundColor Red
    Write-Host " Terminating unresponsive process (PID $($streamlitProc.Id))..." -ForegroundColor Yellow
    Write-Host "=======================================================" -ForegroundColor Red
    Write-Host ""
    try {
        $streamlitProc.Kill()
    } catch {}
    exit 1
}
