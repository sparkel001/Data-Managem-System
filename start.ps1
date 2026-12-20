param([int]$Port=8000, [switch]$NoBrowser)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$python='.\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run setup.ps1 first.' }
$opts=@('--port',$Port)
if ($NoBrowser) { $opts+='--no-browser' }
& $python -E -s -X utf8 -m scripts.launch @opts
if ($LASTEXITCODE) { throw 'Startup stopped. See message above.' }
