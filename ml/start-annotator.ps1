<#
.SYNOPSIS
    Launches the AutoDora-NEXT Phase 4 V3 Semi-Automatic Annotator & Active-Learning Workbench.

.EXAMPLE
    # Start workbench on http://127.0.0.1:7870:
    powershell -ExecutionPolicy Bypass -File ml\start-annotator.ps1

    # Start workbench on custom port and auto-open default browser:
    powershell -ExecutionPolicy Bypass -File ml\start-annotator.ps1 -Port 7870 -OpenBrowser

    # Re-ingest / refresh local corpora before serving:
    powershell -ExecutionPolicy Bypass -File ml\start-annotator.ps1 -IngestFirst
#>
param(
    [string]$HostAddr = "127.0.0.1",
    [int]$Port = 7870,
    [string]$DbPath = "",
    [string]$ExportDir = "",
    [string]$V4ExportDir = "",
    [switch]$OpenBrowser,
    [switch]$IngestFirst
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    throw "Python virtualenv not found at '$VenvPython'. Please ensure ml\.venv is created."
}

if ([string]::IsNullOrWhiteSpace($DbPath)) {
    $DbPath = Join-Path $PSScriptRoot "datasets\v3_annotator_workspace\annotations.sqlite"
}
if ([string]::IsNullOrWhiteSpace($ExportDir)) {
    $ExportDir = Join-Path $PSScriptRoot "datasets\phase4_v3"
}
if ([string]::IsNullOrWhiteSpace($V4ExportDir)) {
    $V4ExportDir = Join-Path $PSScriptRoot "datasets\verified_v4"
}

Push-Location $RepoRoot
try {
    if ($IngestFirst) {
        Write-Host "[AutoDora-V3] Running prelabel ingestion into $DbPath ..." -ForegroundColor Cyan
        & $VenvPython -m ml.tools.v3_annotator ingest --db $DbPath
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
    }

    $inUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($inUse) {
        $pids = ($inUse | Select-Object -ExpandProperty OwningProcess -Unique) -join ", "
        Write-Warning "Port $Port is already in use by PID(s): $pids. Pass -Port <other> or stop the existing process first."
        exit 1
    }

    $cmdArgs = @(
        "-m", "ml.tools.v3_annotator", "serve",
        "--host", $HostAddr,
        "--port", "$Port",
        "--db", $DbPath,
        "--export-dir", $ExportDir,
        "--v4-export-dir", $V4ExportDir
    )
    if ($OpenBrowser) {
        $cmdArgs += "--open-browser"
    }

    Write-Host "==============================================================" -ForegroundColor DarkCyan
    Write-Host " AutoDora-NEXT V4 Two-Stage 3-Game Raw & Region Workbench" -ForegroundColor Cyan
    Write-Host " URL         : http://${HostAddr}:${Port}" -ForegroundColor Green
    Write-Host " SQLite DB   : $DbPath" -ForegroundColor Gray
    Write-Host " V4 Verified : $V4ExportDir" -ForegroundColor Gray
    Write-Host " (Press Ctrl+C to stop the server)" -ForegroundColor DarkGray
    Write-Host "==============================================================" -ForegroundColor DarkCyan

    & $VenvPython @cmdArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
