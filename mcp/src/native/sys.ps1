# Universal PC MCP - system information
param(
  [Parameter(Mandatory = $true)][string]$Action,
  [string]$PayloadB64 = 'e30='
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ProgressPreference = 'SilentlyContinue'

$p = @{}
try {
  $raw = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($PayloadB64))
  if ($raw -and $raw.Trim() -ne '{}') {
    $obj = $raw | ConvertFrom-Json
    foreach ($prop in $obj.PSObject.Properties) { $p[$prop.Name] = $prop.Value }
  }
} catch { }

function Send-Result([object]$data) {
  $data | ConvertTo-Json -Depth 12 -Compress
}

function Get-ToolVersion([string]$exe, [string]$arg) {
  try {
    $cmd = Get-Command $exe -ErrorAction Stop
    $out = & $exe $arg 2>&1 | Select-Object -First 1
    return [pscustomobject]@{ name = $exe; path = $cmd.Source; version = [string]$out }
  } catch {
    return [pscustomobject]@{ name = $exe; path = $null; version = $null }
  }
}

try {
  switch ($Action) {
    'info' {
      $os = Get-CimInstance Win32_OperatingSystem
      $cs = Get-CimInstance Win32_ComputerSystem
      $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
      $gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object { [pscustomobject]@{ name = $_.Name; driver = $_.DriverVersion; memory_mb = [Math]::Round($_.AdapterRAM / 1MB, 0) } })
      $disks = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
          [pscustomobject]@{ drive = $_.DeviceID; label = $_.VolumeName; total_gb = [Math]::Round($_.Size / 1GB, 1); free_gb = [Math]::Round($_.FreeSpace / 1GB, 1) }
        })
      Send-Result @{
        ok          = $true
        os          = $os.Caption
        version     = $os.Version
        build       = $os.BuildNumber
        architecture = $os.OSArchitecture
        hostname    = $cs.Name
        user        = $cs.UserName
        domain      = $cs.Domain
        cpu         = $cpu.Name
        cpu_cores   = $cpu.NumberOfCores
        cpu_threads = $cpu.NumberOfLogicalProcessors
        cpu_mhz     = $cpu.MaxClockSpeed
        ram_total_gb = [Math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
        ram_free_gb = [Math]::Round($os.FreePhysicalMemory / 1MB, 1)
        uptime_hours = [Math]::Round(((Get-Date) - $os.LastBootUpTime).TotalHours, 1)
        gpus        = $gpus
        disks       = $disks
        powershell  = $PSVersionTable.PSVersion.ToString()
        locale      = (Get-Culture).Name
        timezone    = (Get-TimeZone).Id
      }
    }
    'resources' {
      $os = Get-CimInstance Win32_OperatingSystem
      $cpu = Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average
      $memTotal = $os.TotalVisibleMemorySize
      $memFree = $os.FreePhysicalMemory
      $top = @(Get-Process | Sort-Object -Property WorkingSet64 -Descending | Select-Object -First 10 | ForEach-Object {
          [pscustomobject]@{ pid = $_.Id; name = $_.ProcessName; memory_mb = [Math]::Round($_.WorkingSet64 / 1MB, 1) }
        })
      $drives = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
          [pscustomobject]@{ drive = $_.DeviceID; free_gb = [Math]::Round($_.FreeSpace / 1GB, 1); total_gb = [Math]::Round($_.Size / 1GB, 1) }
        })
      Send-Result @{
        ok            = $true
        cpu_percent   = [Math]::Round($cpu.Average, 1)
        memory_total_mb = [Math]::Round($memTotal / 1KB, 0)
        memory_free_mb  = [Math]::Round($memFree / 1KB, 0)
        memory_used_percent = [Math]::Round((1 - ($memFree / $memTotal)) * 100, 1)
        top_processes = $top
        drives        = $drives
      }
    }
    'disks' {
      $drives = @(Get-CimInstance Win32_LogicalDisk | ForEach-Object {
          [pscustomobject]@{
            drive     = $_.DeviceID
            type      = $_.DriveType
            label     = $_.VolumeName
            filesystem = $_.FileSystem
            total_gb  = if ($_.Size) { [Math]::Round($_.Size / 1GB, 2) } else { $null }
            free_gb   = if ($_.FreeSpace) { [Math]::Round($_.FreeSpace / 1GB, 2) } else { $null }
            used_percent = if ($_.Size -and $_.FreeSpace) { [Math]::Round((1 - ($_.FreeSpace / $_.Size)) * 100, 1) } else { $null }
          }
        })
      $path = $null
      if ($p.path) {
        $full = [System.IO.Path]::GetFullPath([string]$p.path)
        $root = [System.IO.Path]::GetPathRoot($full)
        $d = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$($root.TrimEnd('\'))'"
        if ($d) {
          $path = @{ path = $full; drive = $d.DeviceID; total_gb = [Math]::Round($d.Size / 1GB, 2); free_gb = [Math]::Round($d.FreeSpace / 1GB, 2) }
        }
      }
      Send-Result @{ ok = $true; drives = $drives; path_usage = $path }
    }
    'gpu' {
      $gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object {
          [pscustomobject]@{
            name        = $_.Name
            driver      = $_.DriverVersion
            memory_mb   = [Math]::Round($_.AdapterRAM / 1MB, 0)
            resolution  = "$($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution)"
            refresh_hz  = $_.CurrentRefreshRate
            status      = $_.Status
          }
        })
      $nvidia = $null
      $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
      if ($smi) {
        try {
          $out = & nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu,driver_version --format=csv,noheader 2>&1
          $nvidia = @($out)
        } catch { }
      }
      Send-Result @{ ok = $true; controllers = $gpus; nvidia_smi = $nvidia }
    }
    'hardware' {
      $board = Get-CimInstance Win32_BaseBoard | Select-Object -First 1
      $bios = Get-CimInstance Win32_BIOS | Select-Object -First 1
      $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
      $mem = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object {
          [pscustomobject]@{ slot = $_.DeviceLocator; capacity_gb = [Math]::Round($_.Capacity / 1GB, 0); speed_mhz = $_.Speed; manufacturer = $_.Manufacturer; part = $_.PartNumber }
        })
      $disks = @(Get-CimInstance Win32_DiskDrive | ForEach-Object {
          [pscustomobject]@{ model = $_.Model; size_gb = [Math]::Round($_.Size / 1GB, 1); interface = $_.InterfaceType; media = $_.MediaType }
        })
      Send-Result @{
        ok = $true
        manufacturer = $board.Manufacturer
        board = $board.Product
        bios_version = $bios.SMBIOSBIOSVersion
        bios_date = $bios.ReleaseDate
        cpu = $cpu.Name
        cpu_socket = $cpu.SocketDesignation
        memory = $mem
        disks = $disks
      }
    }
    'installed_programs' {
      $keys = @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
      )
      $items = @(Get-ItemProperty $keys -ErrorAction SilentlyContinue |
          Where-Object { $_.DisplayName } |
          Sort-Object DisplayName |
          ForEach-Object { [pscustomobject]@{ name = $_.DisplayName; version = $_.DisplayVersion; publisher = $_.Publisher; install_location = $_.InstallLocation } })
      if ($p.filter) { $items = @($items | Where-Object { $_.name -like "*$($p.filter)*" -or $_.publisher -like "*$($p.filter)*" }) }
      $limited = @($items | Select-Object -First 500)
      Send-Result @{ ok = $true; count = $items.Count; returned = $limited.Count; programs = $limited }
    }
    'sdk_versions' {
      $tools = @(
        @('node', '--version'), @('npm', '--version'), @('python', '--version'), @('pip', '--version'),
        @('rustc', '--version'), @('cargo', '--version'), @('git', '--version'), @('dotnet', '--version'),
        @('java', '-version'), @('go', 'version'), @('docker', '--version'), @('pwsh', '--version'),
        @('cmake', '--version'), @('code', '--version'), @('ffmpeg', '-version')
      )
      $out = @()
      foreach ($t in $tools) { $out += Get-ToolVersion $t[0] $t[1] }
      Send-Result @{ ok = $true; tools = $out }
    }
    'environment' {
      $safeKeys = @('USERPROFILE', 'USERNAME', 'COMPUTERNAME', 'OS', 'PROCESSOR_ARCHITECTURE', 'TEMP', 'TMP', 'SYSTEMDRIVE', 'HOMEDRIVE', 'HOMEPATH', 'SHELL', 'TERM', 'LANG')
      $safe = @{}
      foreach ($k in $safeKeys) {
        $v = [Environment]::GetEnvironmentVariable($k)
        if ($v) { $safe[$k] = $v }
      }
      $pathEntries = @()
      if ($env:PATH) { $pathEntries = @($env:PATH.Split(';') | Where-Object { $_ }) }
      Send-Result @{
        ok = $true
        variables = $safe
        path_entries_count = $pathEntries.Count
        path_entries = @($pathEntries | Select-Object -First 60)
        dotnet = $PSVersionTable.CLRVersion.ToString()
      }
    }
    default {
      Send-Result @{ ok = $false; error = "Unknown action: $Action" }
    }
  }
} catch {
  Send-Result @{ ok = $false; error = $_.Exception.Message; action = $Action }
}