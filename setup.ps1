param(
    [Parameter(Mandatory=$true)][string]$Database,
    [string]$DbHost='127.0.0.1', [int]$DbPort=5432,
    [string]$Admin='postgres', [string]$Maintenance='postgres',
    [string]$Python='', [string]$PgBin='', [string]$Seed='', [string]$Archive=''
)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8='1'
if ($PgBin) { $env:Path="$PgBin;$env:Path" }
if (-not (Get-Command pg_isready.exe -ErrorAction SilentlyContinue)) { throw 'PostgreSQL client missing. Set -PgBin to the PostgreSQL bin directory.' }
if (-not (Get-Command psql.exe -ErrorAction SilentlyContinue)) { throw 'Add PostgreSQL bin to PATH or pass -PgBin.' }
& psql.exe --version
if ($LASTEXITCODE) { throw 'Cannot run PostgreSQL client.' }
& pg_isready.exe -h $DbHost -p $DbPort -d $Maintenance -U $Admin -t 5
if ($LASTEXITCODE) { throw 'PostgreSQL unavailable. Check host, port and service.' }
$venv=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venv)) {
    if (Test-Path -LiteralPath '.venv') { throw 'Incomplete .venv directory. Inspect it first.' }
    if ($Python -and -not (Get-Command $Python -ErrorAction SilentlyContinue)) { throw 'Python executable not found. Check -Python.' }
    if ($Python) { & $Python -m venv .venv }
    elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
        foreach ($version in @('-3.14','-3.13','-3.12')) {
            & py.exe $version -c 'import sys' 2>$null
            if ($LASTEXITCODE -eq 0) { & py.exe $version -m venv .venv; break }
        }
    }
    else { & python.exe -m venv .venv }
    if ($LASTEXITCODE) { throw 'Python 3.12, 3.13 or 3.14 and venv required. Use -Python to specify python.exe.' }
}
& $venv -I -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3,12),(3,13),(3,14)) and sys.prefix!=sys.base_prefix else 1)"
if ($LASTEXITCODE) { throw 'Expected a Python 3.12, 3.13 or 3.14 virtual environment.' }
& $venv -I -m pip install --disable-pip-version-check -r requirements-runtime.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed. Check pip connectivity or PIP_FIND_LINKS and matching Python 3.12, 3.13 or 3.14 wheels. Retry setup in this directory.' }
& $venv -I -m pip check
if ($LASTEXITCODE) { throw 'Dependency conflict. Run .venv\Scripts\python.exe -m pip check and reinstall requirements-runtime.txt.' }
$options=@('--database',$Database,'--host',$DbHost,'--port',$DbPort,'--admin',$Admin,'--maintenance',$Maintenance)
if ($Archive) { $options+=@('--archive',$Archive) }
if ($Seed) { $options+=@('--seed',$Seed) }
& $venv -X utf8 -E -s -m scripts.deploy @options
if ($LASTEXITCODE) { throw 'Initialization stopped. Check the message above.' }
