# Universal PC MCP - process operations (suspend/resume/start/stop/restart/list/info/resources/services/ports)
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

try {
  switch ($Action) {
    'identity' {
      $proc = Get-Process -Id ([int]$p.pid) -ErrorAction Stop
      $handle = $proc.Handle
      if ($proc.HasExited) { throw 'Process has exited' }
      Send-Result @{ ok = $true; pid = $proc.Id; start_ticks = [string]$proc.StartTime.ToUniversalTime().Ticks }
    }
    'suspend' {
      if (-not ('UpcmNtApi' -as [type])) {
        Add-Type -Namespace UpcmNtApi -Name Native -MemberDefinition @"
[DllImport("ntdll.dll", SetLastError=true)] public static extern uint NtSuspendProcess(IntPtr hProcess);
[DllImport("ntdll.dll", SetLastError=true)] public static extern uint NtResumeProcess(IntPtr hProcess);
"@
      }
      $proc = Get-Process -Id ([int]$p.pid) -ErrorAction Stop
      $handle = $proc.Handle
      if ($p.expected_start_ticks -and ([string]$proc.StartTime.ToUniversalTime().Ticks -ne [string]$p.expected_start_ticks)) { throw 'Process identity mismatch' }
      if ($proc.HasExited) { throw 'Process has exited' }
      $status = [UpcmNtApi.Native]::NtSuspendProcess($handle)
      Send-Result @{ ok = ($status -eq 0); pid = [int]$p.pid; ntstatus = $status }
    }
    'resume' {
      if (-not ('UpcmNtApi' -as [type])) {
        Add-Type -Namespace UpcmNtApi -Name Native -MemberDefinition @"
[DllImport("ntdll.dll", SetLastError=true)] public static extern uint NtSuspendProcess(IntPtr hProcess);
[DllImport("ntdll.dll", SetLastError=true)] public static extern uint NtResumeProcess(IntPtr hProcess);
"@
      }
      $proc = Get-Process -Id ([int]$p.pid) -ErrorAction Stop
      $handle = $proc.Handle
      if ($p.expected_start_ticks -and ([string]$proc.StartTime.ToUniversalTime().Ticks -ne [string]$p.expected_start_ticks)) { throw 'Process identity mismatch' }
      if ($proc.HasExited) { throw 'Process has exited' }
      $status = [UpcmNtApi.Native]::NtResumeProcess($handle)
      Send-Result @{ ok = ($status -eq 0); pid = [int]$p.pid; ntstatus = $status }
    }
    'list' {
      $max = 200
      if ($null -ne $p.limit) { $max = [int]$p.limit }
      $items = Get-Process | Sort-Object -Property WorkingSet64 -Descending | Select-Object -First $max | ForEach-Object {
        $cpu = $null
        try { $cpu = [Math]::Round($_.CPU, 1) } catch { }
        $title = ''
        try { $title = [string]$_.MainWindowTitle } catch { }
        [pscustomobject]@{
          pid         = $_.Id
          name        = $_.ProcessName
          cpu_seconds = $cpu
          memory_mb   = [Math]::Round($_.WorkingSet64 / 1MB, 1)
          threads     = $_.Threads.Count
          window      = $title
        }
      }
      Send-Result @{ ok = $true; count = @($items).Count; processes = @($items) }
    }
    'info' {
      $proc = Get-Process -Id ([int]$p.pid) -ErrorAction Stop
      $cim = Get-CimInstance Win32_Process -Filter "ProcessId=$([int]$p.pid)" -ErrorAction SilentlyContinue
      $parent = $null
      $cmdline = $null
      if ($cim) { $parent = $cim.ParentProcessId; $cmdline = $cim.CommandLine }
      Send-Result @{
        ok              = $true
        pid             = $proc.Id
        name            = $proc.ProcessName
        path            = $proc.Path
        command_line    = $cmdline
        parent_pid      = $parent
        started_at      = $proc.StartTime.ToString('o')
        cpu_seconds     = $proc.CPU
        memory_mb       = [Math]::Round($proc.WorkingSet64 / 1MB, 1)
        threads         = $proc.Threads.Count
        handles         = $proc.HandleCount
        window_title    = [string]$proc.MainWindowTitle
        responding      = $proc.Responding
      }
    }
    'start' {
      if (-not $p.file) { throw 'file is required' }
      $splat = @{ FilePath = [string]$p.file; PassThru = $true }
      if ($p.args) { $splat['ArgumentList'] = @($p.args) }
      if ($p.cwd) { $splat['WorkingDirectory'] = [string]$p.cwd }
      if ($p.hidden -eq $true) { $splat['WindowStyle'] = 'Hidden' }
      $proc = Start-Process @splat
      Send-Result @{ ok = $true; pid = $proc.Id; name = $proc.ProcessName }
    }
    'stop' {
      $proc = Get-Process -Id ([int]$p.pid) -ErrorAction Stop
      $graceful = $false
      if ($p.force -ne $true) {
        try {
          $graceful = $proc.CloseMainWindow()
          if ($graceful) { Start-Sleep -Milliseconds 800 }
        } catch { }
      }
      $proc.Refresh()
      if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
      Send-Result @{ ok = $true; pid = [int]$p.pid; graceful = $graceful }
    }
    'restart' {
      $proc = Get-Process -Id ([int]$p.pid) -ErrorAction Stop
      $cim = Get-CimInstance Win32_Process -Filter "ProcessId=$([int]$p.pid)" -ErrorAction Stop
      $cmdline = [string]$cim.CommandLine
      if (-not $cmdline) { throw 'Cannot determine command line for this process' }
      Stop-Process -Id $proc.Id -Force
      Start-Sleep -Milliseconds 300
      $res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmdline }
      $newPid = $null
      if ($res.ReturnValue -eq 0) { $newPid = [int]$res.ProcessId }
      Send-Result @{ ok = ($null -ne $newPid); old_pid = [int]$p.pid; new_pid = $newPid; command_line = $cmdline }
    }
    'resources' {
      $proc = Get-Process -Id ([int]$p.pid) -ErrorAction Stop
      $cpuCount = [Environment]::ProcessorCount
      $t1 = $proc.TotalProcessorTime
      $w1 = $proc.WorkingSet64
      Start-Sleep -Milliseconds 1000
      $proc.Refresh()
      $t2 = $proc.TotalProcessorTime
      $w2 = $proc.WorkingSet64
      $cpuPercent = [Math]::Round((($t2 - $t1).TotalMilliseconds / (1000.0 * $cpuCount)) * 100, 1)
      Send-Result @{
        ok             = $true
        pid            = $proc.Id
        name           = $proc.ProcessName
        cpu_percent    = $cpuPercent
        memory_mb      = [Math]::Round($w2 / 1MB, 1)
        memory_delta_mb = [Math]::Round(($w2 - $w1) / 1MB, 1)
        threads        = $proc.Threads.Count
        handles        = $proc.HandleCount
        uptime_sec     = [Math]::Round(((Get-Date) - $proc.StartTime).TotalSeconds, 0)
      }
    }
    'services' {
      $all = Get-Service
      if ($p.filter) { $all = $all | Where-Object { $_.Name -like "*$($p.filter)*" -or $_.DisplayName -like "*$($p.filter)*" } }
      $items = $all | Select-Object -First 300 | ForEach-Object {
        [pscustomobject]@{ name = $_.Name; display_name = $_.DisplayName; status = [string]$_.Status; start_type = [string]$_.StartType }
      }
      Send-Result @{ ok = $true; count = @($items).Count; services = @($items) }
    }
    'ports' {
      $conns = Get-NetTCPConnection -ErrorAction Stop
      if ($p.port) { $conns = $conns | Where-Object { $_.LocalPort -eq [int]$p.port } }
      $items = $conns | Sort-Object LocalPort | Select-Object -First 400 | ForEach-Object {
        $pname = $null
        try { $pname = (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName } catch { }
        [pscustomobject]@{
          local_address  = $_.LocalAddress
          local_port     = $_.LocalPort
          remote_address = $_.RemoteAddress
          remote_port    = $_.RemotePort
          state          = [string]$_.State
          pid            = $_.OwningProcess
          process        = $pname
        }
      }
      Send-Result @{ ok = $true; count = @($items).Count; ports = @($items) }
    }
    'kill_tree' {
      $out = & taskkill /PID ([string]$p.pid) /T /F 2>&1
      Send-Result @{ ok = ($LASTEXITCODE -eq 0); output = ($out -join "`n") }
    }
    default {
      Send-Result @{ ok = $false; error = "Unknown action: $Action" }
    }
  }
} catch {
  Send-Result @{ ok = $false; error = $_.Exception.Message; action = $Action }
}