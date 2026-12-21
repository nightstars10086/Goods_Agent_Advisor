param([string]$Python=".local-tools\desktop\Scripts\python.exe")
$ErrorActionPreference="Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
Push-Location frontend
try { npm.cmd run build; if($LASTEXITCODE){throw 'Vue build failed'} } finally { Pop-Location }
& $Python -m PyInstaller --noconfirm --name GoodsAdvisor --icon assets/goods.ico --add-data "assets/goods.ico;assets" --distpath dist321 --onedir --windowed --add-data "frontend/dist;frontend/dist" --collect-all webview --collect-all langgraph --collect-submodules uvicorn --collect-all tiktoken_ext --hidden-import pystray._win32 --hidden-import sqlalchemy.dialects.sqlite.aiosqlite --copy-metadata langchain-core --copy-metadata langchain-deepseek --copy-metadata langchain-openai --copy-metadata langsmith --copy-metadata langgraph --copy-metadata apscheduler --exclude-module matplotlib --exclude-module tkinter --exclude-module numpy --exclude-module pandas --exclude-module pytest --exclude-module IPython --exclude-module jedi desktop.py
if($LASTEXITCODE){throw 'PyInstaller failed'}
$CondaBin = Join-Path (& $Python -c "import sys;print(sys.base_prefix)") "Library/bin"
if (Test-Path "$CondaBin/sqlite3.dll") {
    foreach ($dll in @('ffi.dll','libbz2.dll','libcrypto-3-x64.dll','libexpat.dll','liblzma.dll','libssl-3-x64.dll','sqlite3.dll','zlib.dll')) {
        Copy-Item -LiteralPath (Join-Path $CondaBin $dll) -Destination "dist321/GoodsAdvisor/_internal/$dll" -Force
    }
}
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" scripts/desktop321.iss
if($LASTEXITCODE){throw 'Inno Setup failed'}


