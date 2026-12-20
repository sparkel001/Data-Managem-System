$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.\.venv\Scripts\python.exe')) { throw 'Missing virtual environment. Run setup.ps1 first.' }
& .\.venv\Scripts\python.exe -I -m pip check
if ($LASTEXITCODE) { throw 'Dependency check failed.' }
& .\.venv\Scripts\python.exe -E -s -X utf8 -m scripts.launch --check
if ($LASTEXITCODE) { throw 'Database check failed.' }
