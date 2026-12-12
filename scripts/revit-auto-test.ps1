<#
.SYNOPSIS
  Runs pyRevit test scripts in a test Revit with the agent policy set to auto,
  then sets the policy back.

.DESCRIPTION
  The pyRevit agent policy is ONE setting for the whole computer. With policy
  "auto", Revit commits each modify run without a Keep/Discard click. This
  script is the only approved way to set "auto" for a test. It:

    1. finds pyrevit.exe (pyRevit 7) and checks that exactly one Revit runs
       and that its process id is -RevitPid;
    2. before EACH script, runs a read-only preflight query. The active
       document must be new and unsaved (empty PathName) or detached
       (IsDetached). A workshared document that is not detached stops the run;
    3. writes a marker file with the old policy, sets "auto", runs each script
       with --mode=modify, and in "finally" sets the old policy back, reads it
       again to verify, and deletes the marker only when the policy is back.

  Use it only with the user's yes for this test session, and only on a safe
  model: a new document from a default template, or a detached copy.
  Never use it on a central model or on a local copy of one.

.PARAMETER RevitPid
  Process id of the test Revit (see "pyrevit agent status --json"). Required
  unless -Restore is used.

.PARAMETER Script
  One or more .py files. They run in the given order.

.PARAMETER Engine
  Optional: ironpython or cpython. Default: the configured agent engine.

.PARAMETER OutDir
  Folder for the preflight script, the run records and summary.json.
  Default: a new folder under $env:TEMP.

.PARAMETER Restore
  Sets the policy back from the marker file after a test stopped early.
  With no marker file, prints the current policy and does nothing.

.PARAMETER DryRun
  Alias: -WhatIf. Runs check 1 (read only), prints the plan, changes nothing,
  and starts no run.

.PARAMETER PyRevit
  Optional path of pyrevit.exe. Default: %APPDATA%\pyRevit-Master\bin\pyrevit.exe,
  then pyrevit on PATH. The file must support "agent status --json" (pyRevit 7).

.EXAMPLE
  .\scripts\revit-auto-test.ps1 -RevitPid 12345 -Script .\test1.py,.\test2.py

.EXAMPLE
  .\scripts\revit-auto-test.ps1 -Restore

.NOTES
  Exit codes: 0 all runs ok. 1 a check failed (nothing changed). 2 a test run
  failed (policy restored). 3 the policy could not be restored.
#>
[CmdletBinding()]
param(
    [int]$RevitPid,
    [string[]]$Script,
    [ValidateSet('ironpython', 'cpython')]
    [string]$Engine,
    [string]$OutDir,
    [switch]$Restore,
    [Alias('WhatIf')]
    [switch]$DryRun,
    [string]$PyRevit
)

Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'

$MarkerDir = Join-Path $env:LOCALAPPDATA 'archi-magic'
$MarkerFile = Join-Path $MarkerDir 'auto-test-policy.json'
$RunsDir = Join-Path $env:APPDATA 'pyRevit\agent\runs'

function Stop-Check([string]$Message) {
    Write-Host "CHECK FAILED: $Message" -ForegroundColor Red
    Write-Host 'Nothing was changed.'
    exit 1
}

function Find-PyRevit {
    if ($PyRevit) {
        if (-not (Test-Path -LiteralPath $PyRevit)) { Stop-Check "-PyRevit file not found: $PyRevit" }
        return (Resolve-Path -LiteralPath $PyRevit).Path
    }
    $user7 = Join-Path $env:APPDATA 'pyRevit-Master\bin\pyrevit.exe'
    if (Test-Path -LiteralPath $user7) { return $user7 }
    $cmd = Get-Command pyrevit -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    Stop-Check 'pyrevit.exe not found. Install pyRevit 7 (see the am-pyrevit7-setup skill).'
}

function Get-Policy {
    $out = (& $script:Exe configs agent policy) -join "`n"
    $m = [regex]::Match($out, 'Agent policy:\s*(\w+)')
    if (-not $m.Success) { throw "Cannot read the agent policy. Output: $out" }
    return $m.Groups[1].Value.ToLowerInvariant()
}

function Set-Policy([string]$Value) {
    & $script:Exe configs agent policy $Value | Out-Null
}

function Restore-Policy([string]$Wanted) {
    # Returns $true when the policy is verified back.
    try {
        Set-Policy $Wanted
        $now = Get-Policy
        if ($now -eq $Wanted) { return $true }
    } catch {
        Write-Host "Restore error: $($_.Exception.Message)" -ForegroundColor Red
    }
    return $false
}

function Write-RestoreFailure([string]$Wanted) {
    Write-Host ''
    Write-Host '################################################################' -ForegroundColor Red
    Write-Host 'THE AGENT POLICY IS STILL "auto". THIS IS NOT SAFE.' -ForegroundColor Red
    Write-Host "Fix it now: `"$script:Exe`" configs agent policy $Wanted" -ForegroundColor Red
    Write-Host 'Or run: scripts\revit-auto-test.ps1 -Restore' -ForegroundColor Red
    Write-Host '################################################################' -ForegroundColor Red
}

$script:Exe = Find-PyRevit

# ---- Restore mode ---------------------------------------------------------
if ($Restore) {
    if (-not (Test-Path -LiteralPath $MarkerFile)) {
        Write-Host "No marker file. Current policy: $(Get-Policy). Nothing to do."
        exit 0
    }
    $marker = Get-Content -LiteralPath $MarkerFile -Raw | ConvertFrom-Json
    $wanted = 'ask'
    if ($marker.PSObject.Properties['old_policy'] -and $marker.old_policy) { $wanted = [string]$marker.old_policy }
    if ($DryRun) {
        Write-Host "WhatIf: would set the policy back to '$wanted' and delete $MarkerFile."
        exit 0
    }
    if (Restore-Policy $wanted) {
        Remove-Item -LiteralPath $MarkerFile -Force
        Write-Host "Policy is back to '$wanted'. Marker deleted."
        exit 0
    }
    Write-RestoreFailure $wanted
    exit 3
}

# ---- Argument checks ------------------------------------------------------
if (-not $RevitPid) { Stop-Check '-RevitPid is required (unless -Restore).' }
if (-not $Script -or $Script.Count -eq 0) { Stop-Check '-Script is required (one or more .py files).' }
$scriptPaths = @()
# "powershell -File" passes "a.py,b.py" as one string: split it.
$Script = @($Script | ForEach-Object { $_ -split ',' } | Where-Object { $_.Trim() } | ForEach-Object { $_.Trim() })
foreach ($s in $Script) {
    if (-not (Test-Path -LiteralPath $s -PathType Leaf)) { Stop-Check "Script not found: $s" }
    $scriptPaths += (Resolve-Path -LiteralPath $s).Path
}

# ---- Check 1: exactly one Revit, and it is -RevitPid ----------------------
try {
    $statusText = (& $script:Exe agent status --json) -join "`n"
    if ($LASTEXITCODE -ne 0) { throw "exit code $LASTEXITCODE" }
    $sessions = @($statusText | ConvertFrom-Json)
} catch {
    Stop-Check "'agent status --json' failed ($($_.Exception.Message)). This needs pyRevit 7 with the agent host. Exe: $script:Exe"
}
if ($sessions.Count -ne 1) {
    Stop-Check "Expected exactly one Revit with the agent host, found $($sessions.Count). Close the other Revit sessions: the policy is one setting for the whole computer."
}
if ([int]$sessions[0].pid -ne $RevitPid) {
    Stop-Check "The running Revit has pid $($sessions[0].pid), not $RevitPid."
}

if (-not $OutDir) { $OutDir = Join-Path $env:TEMP ('revit-auto-test-' + (Get-Date -Format 'yyyyMMdd-HHmmss')) }

if (Test-Path -LiteralPath $MarkerFile) {
    Stop-Check "A marker file exists: $MarkerFile. An earlier test did not restore the policy. Run: scripts\revit-auto-test.ps1 -Restore"
}

$oldPolicy = Get-Policy

if ($DryRun) {
    Write-Host 'WhatIf plan (nothing is changed, no run starts):'
    Write-Host "  pyrevit.exe : $script:Exe"
    Write-Host "  Revit       : pid $RevitPid, version $($sessions[0].revit_version)"
    Write-Host "  Policy now  : $oldPolicy (would go to auto, then back to $oldPolicy)"
    Write-Host "  Out folder  : $OutDir"
    Write-Host '  Steps       : marker file; set auto; for each script: preflight query, then modify run; finally restore + verify + delete marker'
    foreach ($p in $scriptPaths) { Write-Host "  Script      : $p" }
    exit 0
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

# ---- Preflight query script (IronPython 2.7 and CPython 3 safe) -----------
$preflightPath = Join-Path $OutDir 'preflight.py'
$preflightCode = @'
d = doc
def _get(name):
    try:
        return getattr(d, name)
    except Exception:
        return None
result = {
    "title": _get("Title"),
    "path_name": _get("PathName"),
    "is_workshared": _get("IsWorkshared"),
    "is_detached": _get("IsDetached"),
    "is_family": _get("IsFamilyDocument"),
}
'@
Set-Content -LiteralPath $preflightPath -Value $preflightCode -Encoding ASCII

function Get-RunIds {
    if (-not (Test-Path -LiteralPath $RunsDir)) { return @() }
    return @(Get-ChildItem -LiteralPath $RunsDir -Directory | ForEach-Object { $_.Name })
}

# Runs one agent script. Returns the parsed response.json, or $null.
function Invoke-AgentRun([string]$File, [string]$Mode, [string]$Title) {
    $before = Get-RunIds
    $args2 = @('agent', 'run', $File, "--mode=$Mode", "--revit=$RevitPid", '--title', $Title)
    if ($Engine) { $args2 += "--engine=$Engine" }
    $stdout = (& $script:Exe @args2) -join "`n"
    $code = $LASTEXITCODE
    $after = Get-RunIds
    $new = @($after | Where-Object { $before -notcontains $_ } | Sort-Object)
    $resp = $null
    if ($new.Count -gt 0) {
        $respFile = Join-Path (Join-Path $RunsDir $new[-1]) 'response.json'
        if (Test-Path -LiteralPath $respFile) { $resp = Get-Content -LiteralPath $respFile -Raw | ConvertFrom-Json }
    }
    return [pscustomobject]@{ ExitCode = $code; Stdout = $stdout; Response = $resp }
}

# Check 2: the active document must be new and unsaved, or detached.
function Test-SafeDocument {
    # The policy is one setting for the whole computer: check again that the
    # test Revit is still the only Revit with the agent host.
    try {
        $now = @(((& $script:Exe agent status --json) -join "`n") | ConvertFrom-Json)
    } catch {
        return "'agent status --json' failed: $($_.Exception.Message)"
    }
    if ($now.Count -ne 1 -or [int]$now[0].pid -ne $RevitPid) {
        return "another Revit with the agent host is running now (found $($now.Count) session(s))"
    }
    $r = Invoke-AgentRun $preflightPath 'query' 'auto-test: preflight'
    if (-not $r.Response -or $r.Response.status -ne 'ok') { return "preflight query failed (exit $($r.ExitCode))" }
    $d = $r.Response.result
    $path = [string]$d.path_name
    $detached = ($d.is_detached -eq $true)
    if ($d.is_workshared -eq $true -and -not $detached) { return 'the document is workshared and not detached' }
    if ($path -eq '' -or $detached) { return $null }
    return 'the document has a file path and is not detached (open it with "Detach from Central", or use a new document from a default template)'
}

# ---- Main: marker, auto, runs, finally restore ----------------------------
New-Item -ItemType Directory -Force -Path $MarkerDir | Out-Null
$markerObj = [ordered]@{
    old_policy = $oldPolicy
    revit_pid  = $RevitPid
    started    = (Get-Date).ToString('o')
    out_dir    = $OutDir
}
$markerObj | ConvertTo-Json | Set-Content -LiteralPath $MarkerFile -Encoding ASCII

$exit = 0
$summary = @()
$restored = $false
try {
    # Preflight on the current document BEFORE we switch to auto.
    $why = Test-SafeDocument
    if ($why) {
        Write-Host "CHECK FAILED: $why" -ForegroundColor Red
        $exit = 1
    } else {
        Set-Policy 'auto'
        if ((Get-Policy) -ne 'auto') { throw 'Could not set the policy to auto.' }
        Write-Host "Policy is now auto (was $oldPolicy). Running $($scriptPaths.Count) script(s)."
        foreach ($p in $scriptPaths) {
            $name = Split-Path -Leaf $p
            $why = Test-SafeDocument
            if ($why) {
                Write-Host "CHECK FAILED before ${name}: $why" -ForegroundColor Red
                $summary += [pscustomobject]@{ script = $name; run_id = $null; status = 'skipped'; exit_code = $null; note = $why }
                $exit = 1
                break
            }
            $r = Invoke-AgentRun $p 'modify' "auto-test: $name"
            $runId = $null; $status = 'unknown'
            if ($r.Response) { $runId = $r.Response.run_id; $status = $r.Response.status }
            $summary += [pscustomobject]@{ script = $name; run_id = $runId; status = $status; exit_code = $r.ExitCode; note = $null }
            Write-Host "  $name : status=$status exit=$($r.ExitCode) run=$runId"
            if ($r.ExitCode -ne 0 -or $status -ne 'ok') { $exit = 2; break }
        }
    }
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host $_.InvocationInfo.PositionMessage
    if ($exit -eq 0) { $exit = 2 }
} finally {
    $restored = Restore-Policy $oldPolicy
    if ($restored) {
        Remove-Item -LiteralPath $MarkerFile -Force -ErrorAction SilentlyContinue
        Write-Host "Policy is back to '$oldPolicy' (verified). Marker deleted."
    } else {
        Write-RestoreFailure $oldPolicy
    }
    try {
        [pscustomobject]@{
            revit_pid       = $RevitPid
            old_policy      = $oldPolicy
            policy_restored = $restored
            exit_code       = $(if ($restored) { $exit } else { 3 })
            runs            = $summary
        } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutDir 'summary.json') -Encoding ASCII
        Write-Host "Summary: $(Join-Path $OutDir 'summary.json')"
    } catch {
        Write-Host "Could not write summary.json: $($_.Exception.Message)"
    }
}
if (-not $restored) { exit 3 }
exit $exit
