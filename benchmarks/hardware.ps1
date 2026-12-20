# Run under PowerShell on the workstation hosting the local PostgreSQL cluster.
$ErrorActionPreference = "Stop"
$name = (Get-Content -Raw -Encoding UTF8 -LiteralPath "$PSScriptRoot/config.json" | ConvertFrom-Json).run
if ($name -notmatch '^[a-zA-Z0-9]+$') { throw "Run name is invalid" }
$dir = Join-Path $PSScriptRoot "results/$name"
$envInfo = Get-Content -LiteralPath "$dir/environment.json" -Encoding UTF8 -Raw | ConvertFrom-Json
$dataDir = ($envInfo.settings | Where-Object { $_[0] -eq 'data_directory' })[1]
$file = Join-Path $dir 'hardware.json'
if (Test-Path -LiteralPath $file) { throw "Preserve existing evidence" }
$hardware = [ordered]@{
  captured_at = (Get-Date).ToString('o')
  os = Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version
  cpu = Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors
  physical_bytes = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory
  data_drive = $dataDir.Substring(0,2)
}
try {
  $sn = 'root/Microsoft/Windows/Storage'
  $letter = [int][char]$dataDir[0]
  $part = Get-CimInstance -Namespace $sn -ClassName MSFT_Partition -Filter "DriveLetter=$letter"
  $hardware['disk_number'] = $part.DiskNumber
  $hardware['physical_disk'] = Get-CimInstance -Namespace $sn -ClassName MSFT_PhysicalDisk |
      Where-Object { $_.DeviceID -eq [string]$part.DiskNumber } |
      Select-Object DeviceID,FriendlyName,MediaType
} catch {
  $hardware['physical_disk'] = 'unconfirmed'
}
$hardware | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $file -Encoding UTF8
Get-Content -LiteralPath $file -Encoding UTF8
