<#
.SYNOPSIS
  Tests for the am-doctor elevated-Revit finding (issue #659). Hermetic: a stub pyrevit program whose
  'agent status' answers from the test, and -ElevationFixture for the Revit process list, the token
  result, EnableLUA and the admin role. Never reads a real process, never writes the registry.

  Cases:
    - Agent not responding + elevated token: AGENT_ELEVATED_REVIT error; Reload advice is replaced.
    - Denied token + EnableLUA=0 + admin: AGENT_ELEVATED_REVIT error.
    - Denied token, no other evidence: AGENT_ELEVATED_REVIT unchecked ("could not tell").
    - Normal Revit (not elevated): no finding. Agent responding: no finding even when elevated.
    - -Fix AGENT_ELEVATED_REVIT: manual, exit 4.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-doctor\tests\test-elevated-revit.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Doctor = (Resolve-Path (Join-Path $PSScriptRoot '..\scripts\doctor.ps1')).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-doctor-elevated-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$OnWindows = ([IO.Path]::DirectorySeparatorChar -eq '\')
$HostExe = (Get-Process -Id $PID).Path
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
# A stub pyrevit: agent enabled, policy ask, and the given 'agent status' line.
function New-StubPy7([string]$dir, [string]$status) {
    New-Item -ItemType Directory -Force $dir | Out-Null
    $py7 = Join-Path $dir 'pyrevit.cmd'
    if ($OnWindows) {
        $text = "@echo off`r`nif `"%3`"==`"policy`" (echo Agent policy: ask& exit /b 0)`r`nif `"%1`"==`"configs`" (echo Agent host is Enabled& exit /b 0)`r`necho $status`r`n"
        [IO.File]::WriteAllText($py7, $text)
    } else {
        $text = "#!/bin/sh`nif [ `"`$3`" = policy ]; then echo 'Agent policy: ask'; elif [ `"`$1`" = configs ]; then echo 'Agent host is Enabled'; else echo '$status'; fi`n"
        [IO.File]::WriteAllText($py7, $text)
        & chmod +x $py7
    }
    return $py7
}
function Invoke-Doctor([string]$name, [string]$status, $fixture, [string[]]$extra = @()) {
    $d = Join-Path $Root $name
    $py7 = New-StubPy7 $d $status
    $fx = Join-Path $d 'elevation.json'
    [IO.File]::WriteAllText($fx, ($fixture | ConvertTo-Json -Depth 4))
    $out = & $HostExe -NoProfile -ExecutionPolicy Bypass -File $Doctor -Only agent -Py7Exe $py7 -Py7Root (Join-Path $d 'no-py7') -ElevationFixture $fx -LogDir (Join-Path $Root 'logs') -BusyWaitSec 0 @extra 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}
function Get-Line([string]$out, [string]$pattern) { @(($out -split "`r?`n") | Where-Object { $_ -match $pattern }) }
function New-Fx([string]$token, $lua, [bool]$admin) { @{ pids = @(4242); token = $token; enableLua = $lua; admin = $admin } }

$savedLog = $env:ARCHI_MAGIC_LOG_DIR; $savedApp = $env:APPDATA; $savedProfile = $env:USERPROFILE
try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:ARCHI_MAGIC_LOG_DIR = Join-Path $Root 'logs'
    $env:APPDATA = Join-Path $Root 'roaming'
    if (-not $env:USERPROFILE) { $env:USERPROFILE = Join-Path $Root 'user' }
    $down = 'No running Revit with the agent host'

    $r = Invoke-Doctor 'token' $down (New-Fx 'elevated' 1 $true)
    Assert-True 'elevated token: AGENT_ELEVATED_REVIT error, exit 1' ((Get-Line $r.Out '^AGENT_ELEVATED_REVIT \| error \|.*4242').Count -eq 1 -and $r.Code -eq 1) "exit $($r.Code)`n$($r.Out)"
    $l = @(Get-Line $r.Out '^AGENT_NOT_RESPONDING \|')
    Assert-True 'elevated: the Reload advice is replaced' ($l.Count -eq 1 -and $l[0] -match 'do not help' -and $l[0] -notmatch 'click pyRevit tab') $r.Out

    $r = Invoke-Doctor 'uacoff' $down (New-Fx 'denied' 0 $true)
    Assert-True 'UAC off and admin: AGENT_ELEVATED_REVIT error' ((Get-Line $r.Out '^AGENT_ELEVATED_REVIT \| error \|.*EnableLUA=0').Count -eq 1) $r.Out

    foreach ($c in @(@{ n = 'denied-uac-on'; lua = 1; admin = $true }, @{ n = 'denied-not-admin'; lua = 0; admin = $false })) {
        $r = Invoke-Doctor $c.n $down (New-Fx 'denied' $c.lua $c.admin)
        $l = @(Get-Line $r.Out '^AGENT_ELEVATED_REVIT \|')
        Assert-True "$($c.n): unchecked, could not tell" ($l.Count -eq 1 -and $l[0] -match '\| unchecked \|' -and $l[0] -match 'could not tell') $r.Out
        Assert-True "$($c.n): Reload advice stays" ((Get-Line $r.Out '^AGENT_NOT_RESPONDING \|.*Reload').Count -eq 1) $r.Out
    }

    $r = Invoke-Doctor 'normal' $down (New-Fx 'not-elevated' 0 $true)
    Assert-True 'normal Revit: no elevation finding' ((Get-Line $r.Out '^AGENT_ELEVATED_REVIT').Count -eq 0 -and (Get-Line $r.Out '^AGENT_NOT_RESPONDING \| error').Count -eq 1) $r.Out

    $r = Invoke-Doctor 'responding' 'Revit 2026 (build x) pid 4242: responding' (New-Fx 'elevated' 0 $true)
    Assert-True 'agent responding: no elevation finding' ((Get-Line $r.Out '^AGENT_ELEVATED_REVIT').Count -eq 0 -and (Get-Line $r.Out '^AGENT_STATUS \| ok').Count -eq 1) $r.Out

    $r = Invoke-Doctor 'fix' $down (New-Fx 'elevated' 1 $true) @('-Fix', 'AGENT_ELEVATED_REVIT')
    Assert-True '-Fix AGENT_ELEVATED_REVIT is manual (exit 4)' ($r.Code -eq 4 -and $r.Out -match 'no automatic fix') "exit $($r.Code)`n$($r.Out)"
} finally {
    $env:ARCHI_MAGIC_LOG_DIR = $savedLog; $env:APPDATA = $savedApp; $env:USERPROFILE = $savedProfile
    Remove-Item -LiteralPath $Root -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0 -or $script:Fail -gt 0) { exit 1 }
exit 0
