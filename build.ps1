# Crea dist\homr-gui.exe. Richiede uv.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

uv sync
if ($LASTEXITCODE) { throw 'uv sync non riuscito' }

# uv.exe vero, dal pacchetto PyPI: quello di Scoop è solo un collegamento.
$python = uv run python -c 'import sys; print(sys.executable)'
$uvExe = Join-Path (Split-Path $python) 'uv.exe'
if (-not (Test-Path $uvExe)) { throw "uv.exe non trovato: $uvExe" }

uv run pyinstaller --noconfirm --clean --onefile --windowed --name homr-gui `
    --paths src `
    --add-binary "$uvExe;." `
    --add-data 'licenses;licenses' `
    --add-data 'LICENSE;licenses' `
    --copy-metadata pypdfium2 `
    --copy-metadata uv `
    --copy-metadata pillow `
    src/homr_gui/__main__.py
if ($LASTEXITCODE) { throw 'PyInstaller non riuscito' }

Get-Item dist\homr-gui.exe | Select-Object FullName, Length
