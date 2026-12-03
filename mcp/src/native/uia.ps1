# Universal PC MCP - Windows UI Automation bridge (tree inspection, element clicks, waits)
param(
  [Parameter(Mandatory = $true)][string]$Action,
  [string]$PayloadB64 = 'e30='
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$p = @{}
try {
  $raw = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($PayloadB64))
  if ($raw -and $raw.Trim() -ne '{}') {
    $obj = $raw | ConvertFrom-Json
    foreach ($prop in $obj.PSObject.Properties) { $p[$prop.Name] = $prop.Value }
  }
} catch { }

if (-not ('UpcmUiaUser32' -as [type])) {
  Add-Type @"
using System;
using System.Runtime.InteropServices;
public class UpcmUiaUser32 {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, int dwData, UIntPtr dwExtraInfo);
}
"@
}

$AE = [System.Windows.Automation.AutomationElement]
$TS = [System.Windows.Automation.TreeScope]
$TC = [System.Windows.Automation.Condition]::TrueCondition

function Send-Result([object]$data) {
  $data | ConvertTo-Json -Depth 14 -Compress
}

function Get-WindowElement() {
  if ($p.handle) {
    return $AE::FromHandle([IntPtr][int64]$p.handle)
  }
  $wins = $AE::RootElement.FindAll($TS::Children, $TC)
  if ($p.pid) {
    foreach ($w in $wins) {
      try { if ($w.Current.ProcessId -eq [int]$p.pid -and $w.Current.ControlType.ProgrammaticName -like '*Window*') { return $w } } catch { }
    }
  }
  if ($p.title) {
    foreach ($w in $wins) {
      try { if ($w.Current.Name -match [string]$p.title) { return $w } } catch { }
    }
  }
  if ($p.active -eq $true -or (-not $p.handle -and -not $p.pid -and -not $p.title)) {
    $hwnd = [UpcmUiaUser32]::GetForegroundWindow()
    if ($hwnd -ne [IntPtr]::Zero) { return $AE::FromHandle($hwnd) }
  }
  return $null
}

function Get-ControlTypeByName([string]$name) {
  $prop = [System.Windows.Automation.ControlType].GetProperty($name, [System.Reflection.BindingFlags]::Public -bor [System.Reflection.BindingFlags]::Static -bor [System.Reflection.BindingFlags]::IgnoreCase)
  if ($prop) { return $prop.GetValue($null) }
  return $null
}

function New-Conditions($crit) {
  $list = New-Object System.Collections.Generic.List[System.Windows.Automation.Condition]
  if ($crit.automation_id) {
    $list.Add((New-Object System.Windows.Automation.PropertyCondition($AE::AutomationIdProperty, [string]$crit.automation_id)))
  }
  if ($crit.name) {
    $list.Add((New-Object System.Windows.Automation.PropertyCondition($AE::NameProperty, [string]$crit.name)))
  }
  if ($crit.control_type) {
    $ct = Get-ControlTypeByName ([string]$crit.control_type)
    if ($ct) { $list.Add((New-Object System.Windows.Automation.PropertyCondition($AE::ControlTypeProperty, $ct))) }
  }
  if ($crit.class_name) {
    $list.Add((New-Object System.Windows.Automation.PropertyCondition($AE::ClassNameProperty, [string]$crit.class_name)))
  }
  if ($list.Count -eq 0) { return , @($TC) }
  return , $list.ToArray()
}

function Find-Element($root, $crit) {
  $conditions = New-Conditions $crit
  $cond = $TC
  if ($conditions.Count -eq 1) { $cond = $conditions[0] }
  elseif ($conditions.Count -gt 1) { $cond = New-Object System.Windows.Automation.AndCondition($conditions) }
  return $root.FindFirst($TS::Descendants, $cond)
}

function Get-ElementRect($el) {
  try {
    $r = $el.Current.BoundingRectangle
    return @{ x = [Math]::Round($r.X); y = [Math]::Round($r.Y); width = [Math]::Round($r.Width); height = [Math]::Round($r.Height) }
  } catch { return @{ x = 0; y = 0; width = 0; height = 0 } }
}

function Invoke-CenterClick($rect) {
  $cx = [int]($rect.x + $rect.width / 2)
  $cy = [int]($rect.y + $rect.height / 2)
  if ($rect.width -le 0 -or $rect.height -le 0) { throw 'Element has zero bounding rectangle' }
  [void][UpcmUiaUser32]::SetCursorPos($cx, $cy)
  Start-Sleep -Milliseconds 80
  [UpcmUiaUser32]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
  [UpcmUiaUser32]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
  return @{ x = $cx; y = $cy }
}

$script:nodeCount = 0

function Get-TreeNodes($el, [int]$depth, [int]$maxNodes) {
  $result = New-Object System.Collections.ArrayList
  if ($depth -le 0 -or $script:nodeCount -ge $maxNodes) { return @() }
  $children = $null
  try { $children = $el.FindAll($TS::Children, $TC) } catch { return @() }
  foreach ($c in $children) {
    if ($script:nodeCount -ge $maxNodes) { break }
    $script:nodeCount++
    $node = $null
    try {
      $cur = $c.Current
      $ctName = $cur.ControlType.ProgrammaticName -replace '^ControlType\.', ''
      $rect = Get-ElementRect $c
      $node = [ordered]@{
        name          = $cur.Name
        control_type  = $ctName
        automation_id = $cur.AutomationId
        class_name    = $cur.ClassName
        enabled       = $cur.IsEnabled
        offscreen     = $cur.IsOffscreen
        focused       = $cur.HasKeyboardFocus
        rect          = $rect
        children      = @()
      }
    } catch { continue }
    if ($depth -gt 1) {
      $kids = Get-TreeNodes $c ($depth - 1) $maxNodes
      if ($kids.Count -gt 0) { $node.children = @($kids) }
    }
    [void]$result.Add($node)
  }
  return @($result)
}

try {
  switch ($Action) {
    'tree' {
      $root = Get-WindowElement
      if (-not $root) { Send-Result @{ ok = $false; error = 'Window/element not found' }; break }
      $maxNodes = 300
      if ($p.max_nodes) { $maxNodes = [int]$p.max_nodes }
      $depth = 6
      if ($p.max_depth) { $depth = [int]$p.max_depth }
      $script:nodeCount = 0
      $rootInfo = [ordered]@{
        name          = ''
        control_type  = ''
        automation_id = ''
        rect          = @{ x = 0; y = 0; width = 0; height = 0 }
        children      = @()
      }
      try {
        $cur = $root.Current
        $rootInfo.name = $cur.Name
        $rootInfo.control_type = $cur.ControlType.ProgrammaticName -replace '^ControlType\.', ''
        $rootInfo.automation_id = $cur.AutomationId
        $rootInfo.rect = Get-ElementRect $root
      } catch { }
      $rootInfo.children = @(Get-TreeNodes $root $depth $maxNodes)
      Send-Result @{ ok = $true; nodes = $script:nodeCount; tree = $rootInfo }
    }
    'find' {
      $root = Get-WindowElement
      if (-not $root) { Send-Result @{ ok = $false; error = 'Window/element not found' }; break }
      $el = Find-Element $root $p.criteria
      if (-not $el) { Send-Result @{ ok = $false; error = 'Element not found' }; break }
      $cur = $el.Current
      Send-Result @{ ok = $true; element = @{ name = $cur.Name; control_type = ($cur.ControlType.ProgrammaticName -replace '^ControlType\.', ''); automation_id = $cur.AutomationId; enabled = $cur.IsEnabled; rect = (Get-ElementRect $el) } }
    }
    'click' {
      $root = Get-WindowElement
      if (-not $root) { Send-Result @{ ok = $false; error = 'Window/element not found' }; break }
      $el = Find-Element $root $p.criteria
      if (-not $el) { Send-Result @{ ok = $false; error = 'Element not found' }; break }
      $mode = $null
      try {
        $pattern = $el.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
        $pattern.Invoke()
        $mode = 'invoke'
      } catch {
        $rect = Get-ElementRect $el
        $pt = Invoke-CenterClick $rect
        $mode = 'click'
      }
      Start-Sleep -Milliseconds 200
      Send-Result @{ ok = $true; mode = $mode; name = $el.Current.Name; control_type = ($el.Current.ControlType.ProgrammaticName -replace '^ControlType\.', '') }
    }
    'set_value' {
      $root = Get-WindowElement
      if (-not $root) { Send-Result @{ ok = $false; error = 'Window/element not found' }; break }
      $el = Find-Element $root $p.criteria
      if (-not $el) { Send-Result @{ ok = $false; error = 'Element not found' }; break }
      $pattern = $null
      try { $pattern = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern) } catch { }
      if (-not $pattern) { Send-Result @{ ok = $false; error = 'Element does not support ValuePattern' }; break }
      $pattern.SetValue([string]$p.text)
      Send-Result @{ ok = $true; value = [string]$p.text; control_type = ($el.Current.ControlType.ProgrammaticName -replace '^ControlType\.', '') }
    }
    'get_value' {
      $root = Get-WindowElement
      if (-not $root) { Send-Result @{ ok = $false; error = 'Window/element not found' }; break }
      $el = Find-Element $root $p.criteria
      if (-not $el) { Send-Result @{ ok = $false; error = 'Element not found' }; break }
      $pattern = $null
      try { $pattern = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern) } catch { }
      if (-not $pattern) { Send-Result @{ ok = $false; error = 'Element does not support ValuePattern' }; break }
      Send-Result @{ ok = $true; value = $pattern.Current.Value; name = $el.Current.Name; control_type = ($el.Current.ControlType.ProgrammaticName -replace '^ControlType\.', '') }
    }
    'wait_for_element' {
      $timeout = 15000
      if ($p.timeout_ms) { $timeout = [int]$p.timeout_ms }
      $deadline = (Get-Date).AddMilliseconds($timeout)
      $found = $null
      while ((Get-Date) -lt $deadline) {
        $root = Get-WindowElement
        if ($root) { $found = Find-Element $root $p.criteria }
        if ($found) { break }
        Start-Sleep -Milliseconds 300
      }
      if ($found) {
        $cur = $found.Current
        Send-Result @{ ok = $true; element = @{ name = $cur.Name; control_type = ($cur.ControlType.ProgrammaticName -replace '^ControlType\.', ''); automation_id = $cur.AutomationId; rect = (Get-ElementRect $found) } }
      } else {
        Send-Result @{ ok = $false; error = 'Element not found before timeout' }
      }
    }
    default {
      Send-Result @{ ok = $false; error = "Unknown action: $Action" }
    }
  }
} catch {
  Send-Result @{ ok = $false; error = $_.Exception.Message; action = $Action }
}