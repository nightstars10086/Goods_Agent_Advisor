param([switch]$SkipInstall)
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$frontendPath = Join-Path $projectRoot "frontend"
Push-Location $frontendPath
try {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw "Node.js/npm is required for the initial frontend build."
    }
    if (-not $SkipInstall) {
        & npm ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "Frontend dependency installation failed." }
    }
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
    Write-Host "Frontend built. Run .\scripts\start.ps1 from the project root."
} finally { Pop-Location }
