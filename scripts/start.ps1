param(
    [int]$Port = 8000,
    [string]$Python = "python",
    [switch]$NoBrowser,
    [switch]$Build
)
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
if ($Port -lt 1 -or $Port -gt 65535) { throw "Port must be between 1 and 65535." }
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot "backend\.env"))) {
    Copy-Item -LiteralPath (Join-Path $projectRoot "backend\.env.example") -Destination (Join-Path $projectRoot "backend\.env")
    Write-Host "Created backend\.env from the example. Set your real API key there."
}
if ($Build -or -not (Test-Path -LiteralPath (Join-Path $projectRoot "frontend\dist\index.html"))) {
    & (Join-Path $PSScriptRoot "build.ps1")
}
Push-Location $projectRoot
try {
    & $Python -c "import fastapi,uvicorn,langgraph,langsmith,sqlalchemy,aiosqlite,langchain_deepseek,pydantic_settings"
    if ($LASTEXITCODE -ne 0) { throw "Activate Conda environment agent and install backend/requirements.txt first." }
    $probe = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Port)
    try { $probe.Start() } catch { throw "Port $Port is already in use. Stop the existing server or choose -Port." }
    finally { $probe.Stop() }
    $url = "http://127.0.0.1:$Port"
    Write-Host "Goods Agent Advisor: $url"
    Write-Host "Keep this window open. Press Ctrl+C to stop the service."
    $browserJob = $null
    if (-not $NoBrowser) {
        $browserJob = Start-Job -ArgumentList $url -ScriptBlock {
            param($target)
            for ($attempt = 0; $attempt -lt 60; $attempt++) {
                try {
                    $response = Invoke-WebRequest -Uri "$target/health" -UseBasicParsing -TimeoutSec 1
                    if ($response.StatusCode -eq 200) {
                        Start-Process $target
                        break
                    }
                } catch {}
                Start-Sleep -Seconds 1
            }
        }
    }
    try {
        & $Python -m uvicorn backend.app.main:app --host 127.0.0.1 --port $Port --workers 1
        if ($LASTEXITCODE -ne 0) { throw "Backend server exited with an error." }
    } finally {
        if ($null -ne $browserJob) {
            Stop-Job -Job $browserJob -ErrorAction SilentlyContinue
            Remove-Job -Job $browserJob -Force -ErrorAction SilentlyContinue
        }
    }
} finally { Pop-Location }
