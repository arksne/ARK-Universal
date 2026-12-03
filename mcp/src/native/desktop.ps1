# Universal PC MCP - Windows desktop automation (windows, screenshots, input, launch)
param(
  [Parameter(Mandatory = $true)][string]$Action,
  [string]$PayloadB64 = 'e30='
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms

$p = @{}
try {
  $raw = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($PayloadB64))
  if ($raw -and $raw.Trim() -ne '{}') {
    $obj = $raw | ConvertFrom-Json
    foreach ($prop in $obj.PSObject.Properties) { $p[$prop.Name] = $prop.Value }
  }
} catch { }

if (-not ('UpcmUser32' -as [type])) {
  Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class UpcmUser32 {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
  [DllImport("user32.dll")] public static extern int GetWindowTextLength(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach);
  [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, int dwData, UIntPtr dwExtraInfo);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);
  public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
}
$U32 = [UpcmUser32]

function Send-Result([object]$data) {
  $data | ConvertTo-Json -Depth 12 -Compress
}

function Get-WindowsList() {
  $script:winList = New-Object System.Collections.ArrayList
  $cb = [UpcmUser32+EnumWindowsProc]{
    param([IntPtr]$hwnd, [IntPtr]$lparam)
    try {
      if ([UpcmUser32]::IsWindowVisible($hwnd)) {
        $len = [UpcmUser32]::GetWindowTextLength($hwnd)
        if ($len -gt 0) {
          $sb = New-Object System.Text.StringBuilder ($len + 2)
          [void][UpcmUser32]::GetWindowText($hwnd, $sb, $sb.Capacity)
          $wpid = [uint32]0
          [void][UpcmUser32]::GetWindowThreadProcessId($hwnd, [ref]$wpid)
          $r = [UpcmUser32+RECT]::new()
          [void][UpcmUser32]::GetWindowRect($hwnd, [ref]$r)
          $pname = ''
          try { $pname = (Get-Process -Id $wpid -ErrorAction SilentlyContinue).ProcessName } catch { }
          [void]$script:winList.Add([pscustomobject]@{
            handle    = $hwnd.ToInt64()
            title     = $sb.ToString()
            pid       = [int]$wpid
            process   = $pname
            minimized = [UpcmUser32]::IsIconic($hwnd)
            rect      = @{ left = $r.Left; top = $r.Top; width = ($r.Right - $r.Left); height = ($r.Bottom - $r.Top) }
          })
        }
      }
    } catch { }
    return $true
  }
  [void][UpcmUser32]::EnumWindows($cb, [IntPtr]::Zero)
  return @($script:winList)
}

function Find-Window($handle, $wpid, $titlePattern) {
  $wins = Get-WindowsList
  if ($null -ne $handle -and [int64]$handle -ne 0) {
    $w = $wins | Where-Object { $_.handle -eq [int64]$handle } | Select-Object -First 1
    if ($w) { return $w }
    return @{ handle = [int64]$handle; title = ''; pid = 0; rect = @{ left = 0; top = 0; width = 0; height = 0 } }
  }
  if ($null -ne $wpid -and [int]$wpid -ne 0) {
    $w = $wins | Where-Object { $_.pid -eq [int]$wpid } | Select-Object -First 1
    if ($w) { return $w }
  }
  if ($titlePattern) {
    $w = $wins | Where-Object { $_.title -match [string]$titlePattern } | Select-Object -First 1
    if ($w) { return $w }
  }
  return $null
}

function Capture-Hwnd([IntPtr]$hwnd) {
  $r = [UpcmUser32+RECT]::new()
  [void][UpcmUser32]::GetWindowRect($hwnd, [ref]$r)
  $w = $r.Right - $r.Left
  $h = $r.Bottom - $r.Top
  if ($w -le 0 -or $h -le 0) { throw 'Window has zero size (minimized?)' }
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $hdc = $g.GetHdc()
  $okPw = [UpcmUser32]::PrintWindow($hwnd, $hdc, 2)
  $g.ReleaseHdc($hdc)
  $g.Dispose()
  if (-not $okPw) {
    $bmp.Dispose()
    $bmp = New-Object System.Drawing.Bitmap $w, $h
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($r.Left, $r.Top, 0, 0, (New-Object System.Drawing.Size $w, $h))
    $g.Dispose()
  }
  $ms = New-Object System.IO.MemoryStream
  $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
  $b64 = [Convert]::ToBase64String($ms.ToArray())
  return @{ base64 = $b64; width = $w; height = $h }
}

function Invoke-MouseClick([int]$x, [int]$y, [string]$button, [int]$count) {
  [void][UpcmUser32]::SetCursorPos($x, $y)
  Start-Sleep -Milliseconds 80
  $down = 0x0002
  $up = 0x0004
  if ($button -eq 'right') { $down = 0x0008; $up = 0x0010 }
  for ($i = 0; $i -lt [Math]::Max(1, $count); $i++) {
    [UpcmUser32]::mouse_event($down, 0, 0, 0, [UIntPtr]::Zero)
    [UpcmUser32]::mouse_event($up, 0, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 70
  }
}

function Escape-SendKeys([string]$text) {
  $map = @{ '{' = '{{'; '}' = '}}'; '+' = '{+}'; '^' = '{^}'; '%' = '{%}'; '~' = '{~}'; '(' = '{(}'; ')' = '{)}'; '[' = '{[}'; ']' = '{]}' }
  $sb = New-Object System.Text.StringBuilder
  foreach ($ch in $text.ToCharArray()) {
    $s = [string]$ch
    if ($map.ContainsKey($s)) { [void]$sb.Append($map[$s]) } else { [void]$sb.Append($ch) }
  }
  return $sb.ToString()
}

try {
  switch ($Action) {
    'list_windows' {
      $wins = Get-WindowsList
      Send-Result @{ ok = $true; count = @($wins).Count; windows = @($wins) }
    }
    'active_window' {
      $hwnd = [UpcmUser32]::GetForegroundWindow()
      $w = Find-Window $hwnd.ToInt64() 0 $null
      Send-Result @{ ok = $true; window = $w; handle = $hwnd.ToInt64() }
    }
    'focus' {
      $w = Find-Window $p.handle $p.pid $p.title
      if (-not $w) { throw 'Window not found' }
      $hwnd = [IntPtr]([int64]$w.handle)
      [void][UpcmUser32]::ShowWindow($hwnd, 9)
      $ok = [UpcmUser32]::SetForegroundWindow($hwnd)
      if (-not $ok) {
        $flags = 0x0001 -bor 0x0002
        [void][UpcmUser32]::SetWindowPos($hwnd, [IntPtr](-1), 0, 0, 0, 0, $flags)
        [void][UpcmUser32]::SetWindowPos($hwnd, [IntPtr](-2), 0, 0, 0, 0, $flags)
        $fg = [UpcmUser32]::GetForegroundWindow()
        $fgPid = [uint32]0
        $targetPid = [uint32]0
        $fgThread = [UpcmUser32]::GetWindowThreadProcessId($fg, [ref]$fgPid)
        $targetThread = [UpcmUser32]::GetWindowThreadProcessId($hwnd, [ref]$targetPid)
        $curThread = [UpcmUser32]::GetCurrentThreadId()
        if ($fgThread -ne 0) { [void][UpcmUser32]::AttachThreadInput($curThread, $fgThread, $true) }
        if ($targetThread -ne 0) { [void][UpcmUser32]::AttachThreadInput($curThread, $targetThread, $true) }
        [void][UpcmUser32]::BringWindowToTop($hwnd)
        $ok = [UpcmUser32]::SetForegroundWindow($hwnd)
        if ($fgThread -ne 0) { [void][UpcmUser32]::AttachThreadInput($curThread, $fgThread, $false) }
        if ($targetThread -ne 0) { [void][UpcmUser32]::AttachThreadInput($curThread, $targetThread, $false) }
        if (-not $ok) {
          try {
            $shell = New-Object -ComObject WScript.Shell
            $ok = $shell.AppActivate([int]$w.pid)
          } catch { }
        }
      }
      Start-Sleep -Milliseconds 300
      $fg = [UpcmUser32]::GetForegroundWindow()
      Send-Result @{ ok = $ok; handle = $w.handle; title = $w.title; foreground = ($fg -eq $hwnd); pid = $w.pid }
    }
    'capture_screen' {
      $bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
      $bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
      $g = [System.Drawing.Graphics]::FromImage($bmp)
      $g.CopyFromScreen($bounds.Left, $bounds.Top, 0, 0, (New-Object System.Drawing.Size $bounds.Width, $bounds.Height))
      $g.Dispose()
      $ms = New-Object System.IO.MemoryStream
      $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
      $bmp.Dispose()
      $b64 = [Convert]::ToBase64String($ms.ToArray())
      $path = $null
      if ($p.save_path) { [System.IO.File]::WriteAllBytes([string]$p.save_path, $ms.ToArray()); $path = $p.save_path }
      Send-Result @{ ok = $true; base64 = $b64; width = $bounds.Width; height = $bounds.Height; saved_path = $path }
    }
    'capture_window' {
      $w = Find-Window $p.handle $p.pid $p.title
      if (-not $w) { throw 'Window not found' }
      $cap = Capture-Hwnd ([IntPtr]([int64]$w.handle))
      $path = $null
      if ($p.save_path) { [System.IO.File]::WriteAllBytes([string]$p.save_path, [Convert]::FromBase64String($cap.base64)); $path = $p.save_path }
      Send-Result @{ ok = $true; base64 = $cap.base64; width = $cap.width; height = $cap.height; handle = $w.handle; title = $w.title; saved_path = $path }
    }
    'click_coordinates' {
      Invoke-MouseClick ([int]$p.x) ([int]$p.y) ([string]$p.button) ([int]$p.count)
      Send-Result @{ ok = $true; x = [int]$p.x; y = [int]$p.y; button = [string]$p.button; count = [int]$p.count }
    }
    'move_mouse' {
      $ok = [UpcmUser32]::SetCursorPos([int]$p.x, [int]$p.y)
      Send-Result @{ ok = $ok; x = [int]$p.x; y = [int]$p.y }
    }
    'scroll' {
      [void][UpcmUser32]::SetCursorPos([int]$p.x, [int]$p.y)
      $notches = [int]$p.delta
      $sign = 1
      if ($notches -lt 0) { $sign = -1 }
      $steps = [Math]::Abs($notches)
      for ($i = 0; $i -lt $steps; $i++) {
        [UpcmUser32]::mouse_event(0x0800, 0, 0, (120 * $sign), [UIntPtr]::Zero)
        Start-Sleep -Milliseconds 40
      }
      Send-Result @{ ok = $true; x = [int]$p.x; y = [int]$p.y; delta = $notches }
    }
    'drag' {
      [void][UpcmUser32]::SetCursorPos([int]$p.x1, [int]$p.y1)
      Start-Sleep -Milliseconds 100
      [UpcmUser32]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
      $steps = 12
      for ($i = 1; $i -le $steps; $i++) {
        $nx = [int]([int]$p.x1 + ([int]$p.x2 - [int]$p.x1) * $i / $steps)
        $ny = [int]([int]$p.y1 + ([int]$p.y2 - [int]$p.y1) * $i / $steps)
        [void][UpcmUser32]::SetCursorPos($nx, $ny)
        Start-Sleep -Milliseconds 30
      }
      [UpcmUser32]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
      Send-Result @{ ok = $true; from = @{ x = [int]$p.x1; y = [int]$p.y1 }; to = @{ x = [int]$p.x2; y = [int]$p.y2 } }
    }
    'type_text' {
      $text = [string]$p.text
      if ($p.raw -eq $true) { [System.Windows.Forms.SendKeys]::SendWait($text) }
      else { [System.Windows.Forms.SendKeys]::SendWait((Escape-SendKeys $text)) }
      Send-Result @{ ok = $true; length = $text.Length }
    }
    'send_keys' {
      [System.Windows.Forms.SendKeys]::SendWait([string]$p.keys)
      Send-Result @{ ok = $true; keys = [string]$p.keys }
    }
    'launch' {
      if (-not $p.file) { throw 'file is required' }
      $splat = @{ FilePath = [string]$p.file; PassThru = $true }
      if ($p.args) { $splat['ArgumentList'] = @($p.args) }
      if ($p.cwd) { $splat['WorkingDirectory'] = [string]$p.cwd }
      $proc = Start-Process @splat
      Send-Result @{ ok = $true; pid = $proc.Id; name = $proc.ProcessName }
    }
    'move_window' {
      $w = Find-Window $p.handle $p.pid $p.title
      if (-not $w) { throw 'Window not found' }
      $hwnd = [IntPtr]([int64]$w.handle)
      $flags = 0x0004 -bor 0x0010
      $ok = [UpcmUser32]::SetWindowPos($hwnd, [IntPtr]::Zero, [int]$p.x, [int]$p.y, 0, 0, $flags)
      Send-Result @{ ok = $ok; handle = $w.handle; x = [int]$p.x; y = [int]$p.y }
    }
    'resize_window' {
      $w = Find-Window $p.handle $p.pid $p.title
      if (-not $w) { throw 'Window not found' }
      $hwnd = [IntPtr]([int64]$w.handle)
      $flags = 0x0004 -bor 0x0002
      $ok = [UpcmUser32]::SetWindowPos($hwnd, [IntPtr]::Zero, 0, 0, [int]$p.width, [int]$p.height, $flags)
      Send-Result @{ ok = $ok; handle = $w.handle; width = [int]$p.width; height = [int]$p.height }
    }
    'window_state' {
      $w = Find-Window $p.handle $p.pid $p.title
      if (-not $w) { Send-Result @{ ok = $false; error = 'Window not found' }; break }
      $hwnd = [IntPtr]([int64]$w.handle)
      $r = [UpcmUser32+RECT]::new()
      [void][UpcmUser32]::GetWindowRect($hwnd, [ref]$r)
      $fg = [UpcmUser32]::GetForegroundWindow()
      Send-Result @{ ok = $true; handle = $w.handle; title = $w.title; pid = $w.pid; minimized = [UpcmUser32]::IsIconic($hwnd); visible = [UpcmUser32]::IsWindowVisible($hwnd); foreground = ($fg -eq $hwnd); rect = @{ left = $r.Left; top = $r.Top; width = ($r.Right - $r.Left); height = ($r.Bottom - $r.Top) } }
    }
    'wait_for_window' {
      $deadline = (Get-Date).AddMilliseconds([int]$p.timeout_ms)
      $found = $null
      while ((Get-Date) -lt $deadline) {
        $found = Find-Window $p.handle $p.pid $p.title
        if ($found) { break }
        Start-Sleep -Milliseconds 250
      }
      if ($found) { Send-Result @{ ok = $true; window = $found } }
      else { Send-Result @{ ok = $false; error = 'Window not found before timeout' } }
    }
    default {
      Send-Result @{ ok = $false; error = "Unknown action: $Action" }
    }
  }
} catch {
  Send-Result @{ ok = $false; error = $_.Exception.Message; action = $Action }
}