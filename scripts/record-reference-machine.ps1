param([string]$Out = 'omni-reference-machine.json')
$ErrorActionPreference = 'Stop'
$cpu = @(Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors)
$computer = Get-CimInstance Win32_ComputerSystem
$os = Get-CimInstance Win32_OperatingSystem
$disks = @(Get-PhysicalDisk | Select-Object MediaType, BusType, Size)
[ordered]@{
    recorded_at_utc = [DateTime]::UtcNow.ToString('o')
    environment = 'real Windows desktop (owner-reported)'
    cpu = $cpu
    ram_bytes = [long]$computer.TotalPhysicalMemory
    disks = $disks
    os = [ordered]@{ caption = $os.Caption; version = $os.Version; build = $os.BuildNumber }
    benchmarks = 'not measured'
} | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -Path $Out
Write-Output "Saved $Out. No benchmark was run."
