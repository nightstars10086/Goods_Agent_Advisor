param([string]$Python = ".local-tools\desktop\Scripts\python.exe")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path $Python)) { $Python = "python" }
if (-not (Test-Path "frontend\dist\index.html")) { & .\scripts\build.ps1 }
& $Python desktop.py

