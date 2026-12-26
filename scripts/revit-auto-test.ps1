<#
.SYNOPSIS
  Starts a test Revit on a throwaway copy of a default template, runs pyRevit
  test scripts in it with the agent policy set to auto, sets the policy back,
  and stops the test Revit.

.DESCRIPTION
  The pyRevit agent policy is ONE setting for the whole computer. With policy
  "auto", Revit commits each modify run without a Keep/Discard click. This
  script is the only approved way to set "auto" for a test. It has four modes.

  -Start -RevitYear <yyyy> [-Template <path>] [-NoDocument]
    Copies a default template (.rte) into -TestDir and starts Revit with the
    COPY. Never open the template in ProgramData directly: that is the real
    template file. Waits until the agent host lists the new Revit and answers
    a context query. Prints RevitPid=<pid> and TestModel=<path>. It never
    closes a window. If a dialog blocks, it prints the dialog name once and
    keeps waiting: ask the user to close it. While it waits (and on timeout)
    it also reads the newest Revit journal of that year (read only) and prints
    each start-up TaskDialog id and title once, for example the add-in
    "publisher could not be verified" dialog. The only dialog it answers is the
    add-in security dialog ("Security - Unsigned Add-In" or "Security - Signed
    Add-In") of the test Revit that it started: it presses Do Not Load (see
    scripts\lib\revit-addin-prompt.ps1) and prints SkippedAddin=<name> for each
    one. Revit does not store a Do Not Load answer, so the user's own Revit
    does not change, and a Revit that was already running is never touched.
    -KeepAddinPrompts turns the answering off. -Start also writes a state
    file (auto-test-started.json: the Revit pid and its process start time),
    so a later attach run can prove that this helper started that Revit and
    may answer its save reminder (see below). If the dialog is about pyRevit,
    it presses nothing and stops with exit 1: the agent host cannot load
    without pyRevit, so the user must start Revit once by hand and choose
    Always Load for pyRevit. On timeout, when the started process never
    registered with the agent host, it prints the exact Stop-Process command
    for that one pid and does not run it.
    With -Minimized the Revit window starts minimized, and the helper minimizes
    the main window once more after the splash (never hidden, and never a
    dialog). The dialog poll still runs: it finds the dialog by process id,
    not by the foreground window.

  (default) -RevitPid <pid> -Script <file.py>[,<file.py>...]
    1. finds pyrevit.exe (pyRevit 7) and checks that exactly one Revit runs
       and that its process id is -RevitPid;
    2. before EACH script, runs a read-only preflight query. The active
       document must be new and unsaved (empty PathName), detached
       (IsDetached), or a file inside -TestDir. A workshared document that is
       not detached stops the run;
    3. writes a marker file with the old policy, sets "auto", runs each script
       with --mode=modify, and in "finally" sets the old policy back, reads it
       again to verify, and deletes the marker only when the policy is back.
    4. each run has a watchdog (-RunTimeoutSec). The CLI runs as a child
       process. Every 2 s the script reads the Revit journal and prints each NEW
       TaskDialog once. The run then waits: the user can answer the dialog in
       Revit. In this mode the script answers one dialog only: the save
       reminder ("Project Not Saved Recently", about 30 minutes after start,
       because the test copy is never saved), with Cancel (nothing is saved),
       and only in a Revit that the state file proves -Start started (same
       pid and process start time; see scripts\lib\revit-save-reminder.ps1).
       It never answers the add-in security dialog in attach mode, and it
       never touches a Revit that the helper did not start. When a run
       returns revit_busy (or times out) and the journal shows a new save
       reminder that was not answered, it prints one clear line and exits
       with code 5. When the time is over, it ends ONLY the CLI child process
       (never Revit), records the run as TIMEOUT, skips the remaining
       scripts and restores the policy.

    With -HoldPolicy the policy stays "auto" after a run, until -Stop or
    -Restore. pyRevit asks the user in Revit ("pyRevit Agent policy") after
    each change to "auto". This script never answers that question. -HoldPolicy
    makes one change for the whole test session, so the user answers once.

  -Stop -RevitPid <pid>
    Runs the preflight. Deletes the started-Revit state file when it names
    this pid. Stops the Revit only when its active document is a file
    inside -TestDir, or is new and unsaved. Then it ends the process (the test
    model is throwaway) and deletes test-*.rte copies created more than 1 day ago in
    -TestDir. It deletes no other file.

  -Restore
    Sets the policy back from the marker file after a test stopped early.
    With no marker file, prints the current policy and does nothing.

  Use it only with the user's yes for this test session, and only on a safe
  model: a copy in -TestDir, a new document from a default template, or a
  detached copy. Never use it on a central model or on a local copy of one.

.PARAMETER RevitPid
  Process id of the test Revit (see "pyrevit agent status --json"). Required
  for the default mode and for -Stop.

.PARAMETER Script
  One or more .py files. They run in the given order.

.PARAMETER Engine
  Optional: ironpython or cpython. Default: the configured agent engine.

.PARAMETER OutDir
  Folder for the preflight script, the run records and summary.json.
  Default: a new folder under $env:TEMP.

.PARAMETER TestDir
  Folder for the throwaway template copies. Default:
  %TEMP%\archi-magic-revit-test. A document whose file is inside this folder
  counts as safe.

.PARAMETER Start
  Starts a test Revit on a copy of a template (needs -RevitYear).

.PARAMETER OtherRevitPid
  Process ids of Revits that stay open beside the test Revit. Use it only when
  the user accepts this for the session: the policy is one setting for the
  whole computer. The script never calls these Revits. A Revit that is not in
  this list still stops the run. Give it to each -Start and -Script call.

.PARAMETER RevitYear
  Revit year for -Start, for example 2026.

.PARAMETER Template
  Optional template file for -Start. Default: Default_I_ENU.rte in
  C:\ProgramData\Autodesk\RVT <year>\Templates, else the first Default_*.rte
  there.

.PARAMETER NoDocument
  With -Start: starts Revit with no file argument (home screen, no open
  document) and copies no template. Prints RevitPid=<pid> and an empty
  TestModel=. Everything else of -Start stays (Do Not Load answer, stale pid
  filter, wait for the agent host, -Minimized). For the family worker, which
  needs a Revit with no open documents. In attach mode, a Revit with no
  document runs only scripts that name a family worker script (see
  Test-NoDocumentScript); any other script stops with CHECK FAILED.

.PARAMETER KeepAddinPrompts
  With -Start: do not answer the add-in security dialog. Without this switch,
  -Start answers it with Do Not Load in the test Revit it started (only that
  process; never Always Load, never Load Once). Attach mode (-RevitPid) never
  answers the add-in security dialog.

.PARAMETER KeepSaveReminder
  Do not answer the save reminder ("Project Not Saved Recently"). With
  -Start the choice is written to the state file, so attach runs keep it too.
  Without this switch, the reminder is answered with "Do not save the
  project" only in the test Revit that -Start started (proved by the state
  file in attach mode). It never presses "Save the project".

.PARAMETER HoldPolicy
  With -Script: keep the policy "auto" after the run, for the next -HoldPolicy
  run in the same test Revit. Only for a Revit that -Start started (state-file
  proof). The marker file keeps the old policy. -Stop and -Restore set it back.
  The policy also goes back at once when a check fails, a run hits the
  watchdog, the save reminder blocks, or another Revit runs. A script that
  ends with an error keeps the hold, so that the next script can run. Always
  end the session with -Stop or -Restore: the policy is one setting for the
  whole computer.

.PARAMETER HoldMinutes
  With -HoldPolicy: the longest time that the policy stays "auto" after a run
  when no next run comes. Default 30. A hidden watch process
  (scripts\lib\revit-policy-watch.ps1) then sets the old policy back, also when
  the session that started the test is gone.

.PARAMETER Minimized
  With -Start: starts the Revit window minimized (Start-Process -WindowStyle
  Minimized). Revit restores its own window after the splash, so the helper
  also minimizes the main window of the Revit it started, once (user32
  ShowWindowAsync, SW_SHOWMINNOACTIVE), and prints whether it worked. This is
  not yet verified live. The window is never hidden. A dialog still shows in
  the task bar.

.PARAMETER RunTimeoutSec
  Watchdog for each agent run, in seconds. Default 1800. When it passes, the
  CLI child process ends and the run counts as TIMEOUT (exit code 4). Revit is
  not touched. Note: "pyrevit agent run" has its own --timeout=<seconds>
  (default 300, max 3600) that stops the script inside Revit. This helper does
  not set it. The watchdog covers a run that waits on a Revit dialog.

.PARAMETER Stop
  Stops the test Revit with the given -RevitPid (see above).

.PARAMETER Restore
  Sets the policy back from the marker file.

.PARAMETER DryRun
  Alias: -WhatIf. Runs the read-only checks, prints the plan, changes nothing,
  and starts no run, no Revit and no stop.

.PARAMETER PyRevit
  Optional path of pyrevit.exe. Default: %APPDATA%\pyRevit-Master\bin\pyrevit.exe,
  then pyrevit on PATH. The file must support "agent status --json" (pyRevit 7).

.EXAMPLE
  .\scripts\revit-auto-test.ps1 -Start -RevitYear 2026

.EXAMPLE
  .\scripts\revit-auto-test.ps1 -RevitPid 12345 -Script .\test1.py,.\test2.py

.EXAMPLE
  .\scripts\revit-auto-test.ps1 -Stop -RevitPid 12345

.EXAMPLE
  .\scripts\revit-auto-test.ps1 -Restore

.NOTES
  Exit codes: 0 all runs ok (or Start/Stop done). 1 a check failed or Start
  timed out, or Start found a Security dialog about pyRevit (nothing changed,
  nothing closed). 2 a test run failed (policy restored). 3 the policy could
  not be restored. 4 a run hit -RunTimeoutSec (policy restored). 5 the save
  reminder blocks the run: revit_busy with a new TaskDialog_Project_Not_
  Saved_Recently in the journal, not answered (policy restored).
#>
[CmdletBinding()]
param(
    [int]$RevitPid,
    [string[]]$Script,
    [ValidateSet('ironpython', 'cpython')]
    [string]$Engine,
    [string]$OutDir,
    [string]$TestDir,
    [switch]$Start,
    [switch]$Minimized,
    [ValidateRange(5, 86400)]
    [int]$RunTimeoutSec = 1800,
    [ValidatePattern('^\d{4}$')]
    [string]$RevitYear,
    [string]$Template,
    [switch]$KeepAddinPrompts,
    [switch]$KeepSaveReminder,
    [switch]$NoDocument,
    [switch]$HoldPolicy,
    [ValidateRange(1, 240)]
    [int]$HoldMinutes = 30,
    [int[]]$OtherRevitPid = @(),
    [switch]$Stop,
    [switch]$Restore,
    [Alias('WhatIf')]
    [switch]$DryRun,
    [string]$PyRevit
)

Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'

$MarkerDir = Join-Path $env:LOCALAPPDATA 'archi-magic'
$MarkerFile = Join-Path $MarkerDir 'auto-test-policy.json'
$StartedFile = Join-Path $MarkerDir 'auto-test-started.json'
$RunsDir = Join-Path $env:APPDATA 'pyRevit\agent\runs'
if (-not $TestDir) { $TestDir = Join-Path $env:TEMP 'archi-magic-revit-test' }
$TestDir = [System.IO.Path]::GetFullPath($TestDir)

# Shared runner (ConvertTo-ArgString, Invoke-CliWatched): scripts/lib/am-run-watched.ps1.
. (Join-Path $PSScriptRoot 'lib\am-run-watched.ps1')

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

# The marker file as an object, or $null when there is none or it cannot be read.
function Read-PolicyMarker {
    if (-not (Test-Path -LiteralPath $MarkerFile)) { return $null }
    try { return (Get-Content -LiteralPath $MarkerFile -Raw | ConvertFrom-Json) } catch { return $null }
}

# The marker file. The watch process reads "token" and "expires_utc".
function Write-PolicyMarker($Marker, [double]$Minutes) {
    $Marker['expires_utc'] = [datetime]::UtcNow.AddMinutes($Minutes).ToString('yyyyMMddHHmmss')
    $Marker | ConvertTo-Json | Set-Content -LiteralPath $MarkerFile -Encoding ASCII
}

# Starts the watch process for this marker. Returns its pid, or 0.
function Start-PolicyWatch([string]$Token) {
    $watch = Join-Path $PSScriptRoot 'lib\revit-policy-watch.ps1'
    $watchArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $watch, '-MarkerFile', $MarkerFile,
        '-Token', $Token, '-Helper', $PSCommandPath, '-PyRevit', $script:Exe)
    $line = (@($watchArgs | ForEach-Object { ConvertTo-ArgString $_ }) -join ' ')
    try {
        $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $line -WindowStyle Hidden -PassThru
        return [int]$p.Id
    } catch {
        return 0
    }
}

# True when the marker says that -HoldPolicy keeps "auto" for this Revit pid.
function Test-HeldMarker($Marker, [int]$ProcId) {
    if ($null -eq $Marker) { return $false }
    foreach ($n in 'hold', 'revit_pid', 'old_policy') { if (-not $Marker.PSObject.Properties[$n]) { return $false } }
    return ($Marker.hold -eq $true -and [int]$Marker.revit_pid -eq $ProcId -and [string]$Marker.old_policy -ne '')
}

# Only a finished script (ok, or ended with an error) keeps the hold. A failed check, a timeout, the save
# reminder or an unexpected error sets the policy back.
function Test-KeepHold([bool]$Hold, [int]$ExitCode, [bool]$Unexpected) {
    return ($Hold -and -not $Unexpected -and ($ExitCode -eq 0 -or $ExitCode -eq 2))
}

# Ends a hold: sets the old policy back and deletes the marker. Does nothing with no held marker.
function Stop-PolicyHold([int]$ProcId) {
    $marker = Read-PolicyMarker
    if (-not (Test-HeldMarker $marker $ProcId)) { return $true }
    $old = [string]$marker.old_policy
    if (Restore-Policy $old) {
        Remove-Item -LiteralPath $MarkerFile -Force -ErrorAction SilentlyContinue
        Write-Host "The policy hold ended. Policy is back to '$old' (verified). Marker deleted."
        return $true
    }
    Write-RestoreFailure $old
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

# Reads "agent status --json". In Windows PowerShell 5.1 a JSON array can come
# back as ONE element that is itself the array, so flatten it by hand.
# "agent status" keeps an entry while its pid is alive, but Windows reuses pids:
# after a Revit closes, another program can get the same pid, and the stale
# entry then blocks -Start ("A Revit with the agent host already runs") or gives
# the wrong RevitPid. Select-LiveRevitSessions keeps only the entries whose pid
# is a running Revit.exe.
# Returns an array (possibly empty). Throws when the command fails.
function Get-AgentSessions {
    $text = (& $script:Exe agent status --json) -join "`n"
    if ($LASTEXITCODE -ne 0) { throw "exit code $LASTEXITCODE" }
    $list = @()
    if ($text.Trim()) {
        foreach ($s in ($text | ConvertFrom-Json)) {
            if ($s -is [array]) {
                foreach ($t in $s) { $list += $t }
            } else {
                $list += $s
            }
        }
    }
    $list = @(Select-TestSessions (Select-LiveRevitSessions $list) $OtherRevitPid)
    return ,$list
}

# Drops only the Revits that the user accepted by pid (-OtherRevitPid). Any other
# extra Revit stays in the list, so the "exactly one" checks still stop the run.
function Select-TestSessions([object[]]$Sessions, [int[]]$OtherPids) {
    foreach ($s in @($Sessions)) {
        if ($null -eq $s) { continue }
        if (@($OtherPids) -contains [int]$s.pid) { continue }
        $s
    }
}

# Drops agent sessions whose pid is not a running process named Revit. A stale
# registry file can name a pid that Windows reused for another process. Nothing
# is deleted or moved. $GetProcName takes a pid and returns the process name
# (or $null); the default asks Get-Process. Callers wrap the call in @( ).
function Select-LiveRevitSessions([object[]]$Sessions, [scriptblock]$GetProcName) {
    if (-not $GetProcName) {
        $GetProcName = {
            param($ProcId)
            $p = Get-Process -Id $ProcId -ErrorAction SilentlyContinue
            if ($p) { return [string]$p.ProcessName }
            return $null
        }
    }
    $kept = @()
    if (-not (Test-Path variable:script:StaleTold)) { $script:StaleTold = @{} }
    foreach ($s in @($Sessions)) {
        if ($null -eq $s) { continue }
        $n = $null
        $pidText = '(none)'
        $pidProp = $s.PSObject.Properties['pid']
        if ($pidProp -and $null -ne $pidProp.Value -and "$($pidProp.Value)" -match '^\d+$') {
            $pidText = "$($pidProp.Value)"
            try { $n = & $GetProcName ([int]$pidProp.Value) } catch { $n = $null }
        }
        if ($n -eq 'Revit') {
            $kept += $s
        } else {
            if (-not $script:StaleTold.ContainsKey($pidText)) {
                $script:StaleTold[$pidText] = $true
                Write-Host "Ignoring a stale agent session: pid $pidText is not a running Revit (registry file may be old)"
            }
        }
    }
    return $kept
}

# Pure: true only when a window title is the Revit main window with a document
# or the Home page, for example "Autodesk Revit 2026 - [Home]". Any other title
# (splash, product name only, or a dialog such as a security prompt) is not the
# main window, so the helper never minimizes a dialog. $Handle 0 = no window yet.
function Test-RevitMainWindow([long]$Handle, [string]$Title) {
    if ($Handle -eq 0) { return $false }
    if (-not $Title) { return $false }
    # The year can carry a point release: "Autodesk Revit 2026.5 - [...]".
    return [bool]($Title -match '(?i)^\s*Autodesk Revit\s+\d{4}(?:\.\d+)*\s+-\s+\[')
}

# Minimizes the main window of ONE Revit process (SW_SHOWMINNOACTIVE, never
# hide). Returns $null when the main window is not ready yet (try again later),
# $true when the window is now minimized, $false when the call did not work.
function Invoke-MinimizeRevitWindow([int]$ProcId) {
    $p = Get-Process -Id $ProcId -ErrorAction SilentlyContinue
    if (-not $p -or $p.ProcessName -ne 'Revit') { return $null }
    $p.Refresh()
    if (-not (Test-RevitMainWindow ([long]$p.MainWindowHandle) $p.MainWindowTitle)) { return $null }
    try {
        if (-not (('AmAutoTest.Win32' -as [type]))) {
            $sig = '[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool ShowWindowAsync(System.IntPtr hWnd, int nCmdShow);' +
                ' [System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool IsIconic(System.IntPtr hWnd);'
            Add-Type -Namespace 'AmAutoTest' -Name 'Win32' -MemberDefinition $sig -ErrorAction Stop
        }
        $h = [System.IntPtr]$p.MainWindowHandle
        [void][AmAutoTest.Win32]::ShowWindowAsync($h, 7)
        $iconic = $false
        for ($i = 0; $i -lt 5 -and -not $iconic; $i++) {
            Start-Sleep -Milliseconds 500
            $iconic = [AmAutoTest.Win32]::IsIconic($h)
        }
        return [bool]$iconic
    } catch {
        Write-Host "Note: could not minimize the Revit window ($($_.Exception.Message)). Continuing." -ForegroundColor Yellow
        return $false
    }
}

# True when $Path is a file path inside $Dir (full path, case-insensitive,
# trailing separator, so a sibling folder with the same prefix does not match).
function Test-InsideDir([string]$Path, [string]$Dir) {
    if (-not $Path) { return $false }
    try { $full = [System.IO.Path]::GetFullPath($Path) } catch { return $false }
    $root = [System.IO.Path]::GetFullPath($Dir).TrimEnd('\', '/') + '\'
    return $full.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)
}

# Finds the Revit journal of this start (newest journal.*.txt of the year,
# created at or after $Since) and returns the TaskDialog entries in it as
# objects with Id and Title. Read only. The journal is open in Revit, so it is
# read with a shared lock. Returns an empty array when nothing is found.
# Journal pattern (checked in a real journal):
#   ' 0:< TaskDialog "<title>"
#   'Id : TaskDialog_<name>
function Get-JournalDialogs([string]$Year, [datetime]$Since) {
    $found = @()
    try {
        $dir = Join-Path $env:LOCALAPPDATA "Autodesk\Revit\Autodesk Revit $Year\Journals"
        if (-not (Test-Path -LiteralPath $dir)) { return $found }
        $j = Get-ChildItem -LiteralPath $dir -Filter 'journal.*.txt' -File |
            Where-Object { $_.CreationTime -ge $Since.AddMinutes(-1) } |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $j) { return $found }
        $fs = [System.IO.File]::Open($j.FullName, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        try {
            $sr = New-Object System.IO.StreamReader($fs)
            $title = $null
            while (($line = $sr.ReadLine()) -ne $null) {
                $m = [regex]::Match($line, '^''.*?TaskDialog\s+"(.*)"\s*$')
                if ($m.Success) { $title = $m.Groups[1].Value; continue }
                if ($title -ne $null) {
                    $m = [regex]::Match($line, '^''\s*Id\s*:\s*(\S+)')
                    if ($m.Success) { $found += [pscustomobject]@{ Id = $m.Groups[1].Value; Title = $title }; $title = $null }
                    elseif ($line -notmatch '^''\s*$') { $title = $null }
                }
            }
        } finally { $fs.Dispose() }
    } catch { }
    return $found
}

# Prints each start-up dialog from the journal once. Never clicks anything.
function Write-JournalDialogs([string]$Year, [datetime]$Since, [hashtable]$Told, [bool]$SkipSecurity = $false) {
    foreach ($d in @(Get-JournalDialogs $Year $Since)) {
        if ($Told.ContainsKey($d.Id)) { continue }
        $Told[$d.Id] = $true
        # The add-in security dialog is answered by this script (see Update-AddinPrompts): do not ask the user.
        if ($SkipSecurity -and $d.Id -match '^TaskDialog_Security_') { continue }
        Write-Host "Revit shows a dialog (journal): $($d.Id) - ""$($d.Title)"". Ask the user to answer it in Revit. Still waiting (nothing is clicked by this script)." -ForegroundColor Yellow
    }
}

# True when the CLI answer says that Revit is blocked. pyRevit 7.1 does not always print revit_busy:
# "Revit did not become idle within 30s. Open Revit windows: '<title>' (#32770), ..." (seen live, issue #590).
function Test-RevitBusyText([string]$Text) {
    return ($Text -match 'revit_busy|did not become idle|Open Revit windows:')
}

# The window titles in a busy answer (they are in quotes). Left out: a "Monitor" progress window, a nameless
# HwndWrapper window and the Revit main window. None of them is a dialog that blocks.
# After "Open Revit windows:" the list is '<title>' (<class>), '<title>' (<class>). The help text that follows the
# list also has quotes, so only the unbroken list is read.
function Get-BusyWindowNames([string]$Text) {
    $names = @()
    $pattern = '"([^"]+)"|''([^'']+)'''
    $mark = 'Open Revit windows:'
    $at = $Text.IndexOf($mark, [StringComparison]::OrdinalIgnoreCase)
    if ($at -ge 0) {
        $Text = $Text.Substring($at + $mark.Length)
        $pattern = '\G[\s,]*(?:"(.+?)"|''(.+?)'')\s*\([^)]*\)'
    }
    foreach ($m in [regex]::Matches($Text, $pattern)) {
        $n = $m.Groups[1].Value
        if (-not $n) { $n = $m.Groups[2].Value }
        if ($n -match 'Monitor\s*$|^HwndWrapper|^Autodesk Revit \d{4}' -or $n -eq 'revit_busy') { continue }
        $names += $n
    }
    return $names
}

# True when no Revit process started after -Start began. The first Revit process can hand over to another pid,
# so the check looks for any new Revit, not only for the first pid.
function Test-StartedRevitGone([int[]]$PidsBefore) {
    $new = @(Get-Process -Name Revit -ErrorAction SilentlyContinue | Where-Object { $PidsBefore -notcontains $_.Id })
    return ($new.Count -eq 0)
}

function Write-NotRegistered([int]$ProcId) {
    Write-Host "The Revit process I started (pid $ProcId) never registered with the agent host. A dialog or a failed pyRevit load may be the cause." -ForegroundColor Yellow
    Write-Host "To end ONLY that process, run: Stop-Process -Id $ProcId" -ForegroundColor Yellow
    Write-Host 'This script did not end it.'
}

# ---- Add-in security dialog ------------------------------------------------
# Revit shows "Security - Unsigned Add-In" or "Security - Signed Add-In" while it loads add-ins and waits for a
# click. The Revit API cannot see it. Two helpers (both in scripts\lib):
#   revit-addin-trust.ps1  : READ ONLY. Reads the journal and the .addin files and says which add-in asks.
#   revit-addin-prompt.ps1 : -Start only. Presses Do Not Load in the test Revit that -Start started.
$script:AddinLibOk = $true
try {
    . (Join-Path $PSScriptRoot 'lib\revit-addin-trust.ps1')
    . (Join-Path $PSScriptRoot 'lib\revit-addin-prompt.ps1')
    . (Join-Path $PSScriptRoot 'lib\revit-save-reminder.ps1')
} catch {
    $script:AddinLibOk = $false
    Write-Host "Add-in security helpers not loaded: $($_.Exception.Message)" -ForegroundColor DarkYellow
}
$script:PromptState = $null
$script:SaveReminderWarned = @{}
$script:SaveReminderAnswered = 0
$script:SaveReminderBlocker = $false
$script:SaveReminderOpen = $false   # a reminder was seen and could not be answered
$script:HelperStarted = $false

# The state file that -Start writes: proof that this helper started one test
# Revit (pid + process start time). Attach mode reads it before it may answer
# the save reminder. No file, or a pid/start-time mismatch: nothing is clicked.
function Write-StartedState([int]$AgentPid, [int]$StartedPid, [string]$Copy, [string]$Year) {
    try {
        New-Item -ItemType Directory -Force -Path $MarkerDir | Out-Null
        $procStart = ''
        try { $procStart = (Get-Process -Id $AgentPid -ErrorAction Stop).StartTime.ToString('o') } catch { }
        $obj = [ordered]@{
            revit_pid          = $AgentPid
            started_pid        = $StartedPid
            process_start      = $procStart
            test_model         = $Copy
            revit_year         = $Year
            keep_save_reminder = [bool]$KeepSaveReminder
            started_at         = (Get-Date).ToString('o')
        }
        [IO.File]::WriteAllText($StartedFile, ($obj | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
        Write-Host "Started-Revit state file: $StartedFile (attach runs may answer the save reminder of pid $AgentPid only)"
    } catch {
        Write-Host "WARNING: the started-Revit state file was not written ($($_.Exception.Message)). Attach runs will not answer the save reminder." -ForegroundColor Yellow
    }
}

function Read-StartedState {
    try {
        if (-not (Test-Path -LiteralPath $StartedFile)) { return $null }
        return ([IO.File]::ReadAllText($StartedFile) | ConvertFrom-Json)
    } catch {
        return $null
    }
}

function Remove-StartedState([int]$ProcId) {
    $state = Read-StartedState
    if ($null -ne $state -and [int](Get-StartedStateField $state 'revit_pid') -eq $ProcId) {
        Remove-Item -LiteralPath $StartedFile -Force -ErrorAction SilentlyContinue
        Write-Host 'Started-Revit state file deleted.'
    }
}

# True only when the state file proves that -Start started this Revit process
# and the reminder was not kept by hand. Read only.
function Test-HelperStartedRevit([int]$ProcId) {
    if ($KeepSaveReminder -or -not $script:AddinLibOk) { return $false }
    $state = Read-StartedState
    if ($null -eq $state) { return $false }
    $procStart = [datetime]::MinValue
    try { $procStart = (Get-Process -Id $ProcId -ErrorAction Stop).StartTime } catch { return $false }
    return (Test-StartedRevitState $state $ProcId $procStart)
}

# One save-reminder poll for the given test Revit pid(s). Prints each answer
# and each warning once. The lib decides the window and the button; the
# caller decides which pids may be answered at all.
function Update-SaveReminder([int[]]$TestPids) {
    if ($KeepSaveReminder -or -not $script:AddinLibOk) { return }
    foreach ($ev in @(Update-SaveReminderPrompt -TestPids $TestPids -Warned $script:SaveReminderWarned)) {
        if ($ev.Kind -eq 'Answered') {
            $script:SaveReminderAnswered = $script:SaveReminderAnswered + 1
            $script:SaveReminderOpen = $false
            Write-Host $ev.Message
            Write-Host 'SaveReminderAnswered=Cancel'
        } else {
            $script:SaveReminderOpen = $true
            Write-Host "WARNING: $($ev.Message) Answer it in Revit by hand. Still waiting." -ForegroundColor Yellow
        }
    }
}

# Attach-mode poll: only the one Revit that the state file proves -Start
# started. With no proof this does nothing and clicks nothing.
function Update-SaveReminderAttach {
    if (-not $script:HelperStarted) { return }
    Update-SaveReminder @($RevitPid)
}

# Read only. Prints the report, and $WhenAsk when an add-in will ask. Never blocks and never throws.
function Write-AddinSecurityReport([string]$Year, [string]$WhenAsk) {
    if (-not $script:AddinLibOk) { return }
    try {
        $sec = Get-RevitAddinSecurity -Year $Year
        if ($sec.Blockers.Count -gt 0 -or $sec.Journal.DialogCount -gt 0) {
            Write-RevitAddinSecurity $sec
            if ($sec.WillPrompt) { Write-Host $WhenAsk -ForegroundColor Yellow }
        } else {
            Write-Host "Add-in security check: no add-in should show the Security dialog (Revit $Year)."
        }
    } catch {
        Write-Host "Add-in security check skipped: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
}

# One poll: answers the add-in security dialog of the test Revit with Do Not Load (the lib decides which processes
# may be answered: only the one that -Start started, see Get-TestRevitPids). Does nothing with -KeepAddinPrompts, or
# before the test Revit was started.
function Update-AddinPrompts {
    if (-not $script:AddinLibOk -or $null -eq $script:PromptState) { return }
    # The save reminder can also fire while -Start waits: same test Revit only.
    # The pid list is the add-in poll's list (refreshed every 5 polls there);
    # before its first refresh, compute it once here.
    $savePids = @($script:PromptState.TestPids)
    if ($savePids.Count -eq 0) {
        $savePids = @(Get-TestRevitPids -StartedPid $script:PromptState.StartedPid -Before $script:PromptState.PidsBefore -CopyName $script:PromptState.CopyName -Extra $script:PromptState.AgentPid)
    }
    Update-SaveReminder $savePids
    if ($KeepAddinPrompts -or $null -eq $script:PromptState) { return }
    foreach ($ev in @(Update-AddinPromptState $script:PromptState)) {
        if ($ev.Kind -eq 'Answered') {
            Write-Host "Add-in security dialog answered with Do Not Load ($($ev.Method)) in the test Revit (pid $($ev.Pid)). Path: $($ev.AddinPath)"
            Write-Host "SkippedAddin=$($ev.AddinName)"
        } elseif ($ev.Kind -eq 'PyRevit') {
            Write-Host "The Security dialog is about pyRevit (add-in: $($ev.AddinName)). Nothing was pressed." -ForegroundColor Red
            Write-Host 'The agent host cannot load without pyRevit. Start Revit once by hand, choose Always Load for pyRevit, close that Revit, then run -Start again.' -ForegroundColor Red
            Write-Host "The Revit I started (pid $($ev.Pid)) is still open at the dialog. This script closed nothing."
            exit 1
        } else {
            Write-Host "WARNING: $($ev.Message) Ask the user to answer it in Revit. Still waiting." -ForegroundColor Yellow
        }
    }
}

# True when this script has answered an add-in security dialog in the test Revit (then Write-JournalDialogs does not ask the user for it).
function Test-AddinPromptAnswered {
    return ((-not $KeepAddinPrompts) -and ($null -ne $script:PromptState) -and ($script:PromptState.Skipped.Count -gt 0))
}

# Sleeps $Seconds in steps of one second and polls the add-in security dialog at each step.
function Wait-WithPrompts([int]$Seconds) {
    for ($i = 0; $i -lt $Seconds; $i++) {
        Start-Sleep -Seconds 1
        Update-AddinPrompts
    }
}

# Reads the Revit year from a Revit.exe path, for example
# "C:\Program Files\Autodesk\Revit 2026\Revit.exe" gives "2026".
# Returns $null when the path has no year. Pure function.
function Get-RevitYearFromPath([string]$Path) {
    if (-not $Path) { return $null }
    $m = [regex]::Match($Path, 'Revit\s+(\d{4})(?!\d)', 'IgnoreCase')
    if ($m.Success) { return $m.Groups[1].Value }
    return $null
}

$script:Exe = Find-PyRevit
if ($Minimized -and -not $Start) { Stop-Check '-Minimized is only for -Start.' }
if ($OtherRevitPid.Count -gt 0) {
    if ($RevitPid -and $OtherRevitPid -contains $RevitPid) { Stop-Check '-OtherRevitPid must not name the test Revit.' }
    foreach ($other in $OtherRevitPid) {
        $otherProc = Get-Process -Id $other -ErrorAction SilentlyContinue
        if (-not $otherProc -or $otherProc.ProcessName -ne 'Revit') { Stop-Check "-OtherRevitPid $other is not a running Revit." }
    }
    Write-Host "WARNING: another Revit stays open (pid $($OtherRevitPid -join ', ')). This script never calls it, but the policy is one setting for the whole computer. If that Revit asks about the agent policy, answer No there." -ForegroundColor Yellow
}
if ($NoDocument -and -not $Start) { Stop-Check '-NoDocument is only for -Start.' }
if ($NoDocument -and $Template) { Stop-Check '-NoDocument and -Template cannot be used together.' }

# A Revit with no open document runs only the family worker scripts (they open their own background
# documents and need none). Other scripts need a model document, so they must not run. A wrapper
# script passes when its text names one of these files (it runs the repo script by path).
$script:NoDocumentScripts = @('read_family_library.py', 'batch_family_export.py', 'family_parameter_transfer_export.py', 'read_family_parameter_transfer.py')
function Test-NoDocumentScript([string]$Path) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    $leaf = [System.IO.Path]::GetFileName($Path)
    $text = ''
    try { $text = [System.IO.File]::ReadAllText($Path) } catch { return $false }
    foreach ($n in $script:NoDocumentScripts) {
        if ($leaf -ieq $n -or $text.IndexOf($n, [StringComparison]::OrdinalIgnoreCase) -ge 0) { return $true }
    }
    return $false
}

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

# ---- Start mode -----------------------------------------------------------
if ($Start) {
    if ($Stop) { Stop-Check '-Start and -Stop cannot be used together.' }
    if (-not $RevitYear) { Stop-Check '-RevitYear <yyyy> is required with -Start.' }
    try {
        $running = Get-AgentSessions
    } catch {
        Stop-Check "'agent status --json' failed ($($_.Exception.Message)). This needs pyRevit 7 with the agent host. Exe: $script:Exe"
    }
    if ($running.Count -gt 0) {
        Stop-Check "A Revit with the agent host already runs (found $($running.Count)). Close it first: the policy is one setting for the whole computer."
    }

    if ($NoDocument) {
        $tplFile = $null
    } elseif ($Template) {
        if (-not (Test-Path -LiteralPath $Template -PathType Leaf)) { Stop-Check "-Template file not found: $Template" }
        $tplFile = (Resolve-Path -LiteralPath $Template).Path
    } else {
        $tplDir = "C:\ProgramData\Autodesk\RVT $RevitYear\Templates"
        $tplFile = Join-Path $tplDir 'Default_I_ENU.rte'
        if (-not (Test-Path -LiteralPath $tplFile -PathType Leaf)) {
            $alt = $null
            if (Test-Path -LiteralPath $tplDir) {
                $alt = Get-ChildItem -LiteralPath $tplDir -Filter 'Default_*.rte' -File | Sort-Object Name | Select-Object -First 1
            }
            if (-not $alt) { Stop-Check "No Default_*.rte template in $tplDir. Give one with -Template." }
            $tplFile = $alt.FullName
        }
    }

    $revitExe = "C:\Program Files\Autodesk\Revit $RevitYear\Revit.exe"
    if (-not (Test-Path -LiteralPath $revitExe -PathType Leaf)) {
        $revitExe = $null
        try {
            $txt = (& $script:Exe revits --installed) -join "`n"
            foreach ($m in [regex]::Matches($txt, '[A-Za-z]:\\[^\r\n"<>|]*?Revit\.exe')) {
                if ($m.Value -match $RevitYear) { $revitExe = $m.Value; break }
            }
        } catch { }
        if (-not $revitExe -or -not (Test-Path -LiteralPath $revitExe -PathType Leaf)) {
            Stop-Check "Revit.exe for $RevitYear not found."
        }
    }

    $copy = ''
    if (-not $NoDocument) { $copy = Join-Path $TestDir ('test-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.rte') }
    # Read only: which add-in will show the Security dialog at the start of this Revit.
    $askMsg = 'WARNING: a Security dialog can block Revit. -KeepAddinPrompts is set: this script will NOT answer it. Answer it in the test Revit by hand.'
    if (-not $KeepAddinPrompts) { $askMsg = 'The test Revit will show the Security dialog for these add-ins. This script answers it with Do Not Load, so they are skipped in the test Revit only.' }
    Write-AddinSecurityReport $RevitYear $askMsg
    if ($DryRun) {
        Write-Host 'WhatIf plan (nothing is changed, no Revit starts):'
        if ($NoDocument) {
            Write-Host '  Template : none (-NoDocument: Revit starts with no file, no open document)'
        } else {
            Write-Host "  Template : $tplFile"
            Write-Host "  Copy to  : $copy"
        }
        Write-Host "  Revit    : $revitExe"
        if ($KeepAddinPrompts) {
            Write-Host '  Security dialog: not answered (-KeepAddinPrompts)'
        } else {
            Write-Host '  Security dialog: answered with Do Not Load in the test Revit only (-KeepAddinPrompts turns this off)'
        }
        if ($KeepSaveReminder) {
            Write-Host '  Save reminder: not answered (-KeepSaveReminder)'
        } else {
            Write-Host '  Save reminder: answered with Cancel (nothing is saved) in the test Revit only (state file proves it in attach mode)'
        }
        if ($Minimized) { Write-Host '  Window   : minimized (not hidden)' }
        exit 0
    }
    if ($NoDocument) {
        Write-Host "Starting Revit $RevitYear with no document (home screen)."
    } else {
        New-Item -ItemType Directory -Force -Path $TestDir | Out-Null
        Copy-Item -LiteralPath $tplFile -Destination $copy
        Write-Host "Starting Revit $RevitYear with the copy: $copy"
    }
    $startedAt = Get-Date
    $pidsBefore = @(Get-Process -Name Revit -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    $style = 'Normal'
    if ($Minimized) { $style = 'Minimized' }   # never Hidden: a dialog must stay visible
    if ($NoDocument) {
        $proc = Start-Process -FilePath $revitExe -WindowStyle $style -PassThru   # no file argument: Revit opens the home screen
    } else {
        $proc = Start-Process -FilePath $revitExe -ArgumentList ('"' + $copy + '"') -WindowStyle $style -PassThru
    }
    $copyName = ''
    if ($copy) { $copyName = [System.IO.Path]::GetFileName($copy) }
    if ($script:AddinLibOk) { $script:PromptState = New-AddinPromptState -StartedPid $proc.Id -PidsBefore $pidsBefore -CopyName $copyName }
    $jTold = @{}
    $minDone = -not $Minimized   # one try after the main window is ready

    # Wait for the agent host to list the new Revit (max 5 minutes).
    $newPid = $null
    $goneCount = 0
    $deadline = (Get-Date).AddMinutes(5)
    while ((Get-Date) -lt $deadline -and -not $newPid) {
        # The security dialog blocks here: pyRevit cannot load while it is open. Poll it every second.
        Wait-WithPrompts 5
        try {
            $now = Get-AgentSessions
            if ($now.Count -gt 0) { $newPid = [int]$now[0].pid; if ($null -ne $script:PromptState) { $script:PromptState.AgentPid = $newPid } }
        } catch { }
        if (-not $minDone) {
            $m = Invoke-MinimizeRevitWindow $(if ($newPid) { $newPid } else { $proc.Id })
            if ($null -ne $m) {
                $minDone = $true
                Write-Host "Minimize the Revit main window: IsIconic=$m"
            }
        }
        if (-not $newPid) {
            Write-JournalDialogs $RevitYear $startedAt $jTold (Test-AddinPromptAnswered)
            # Two polls in a row, so that a change of process is not read as an exit.
            if (Test-StartedRevitGone $pidsBefore) { $goneCount++ } else { $goneCount = 0 }
            if ($goneCount -ge 2) {
                Write-Host 'CHECK FAILED: the test Revit closed itself before it was ready. A license problem is one possible cause: read the end of the newest Revit journal. Then run -Start again.' -ForegroundColor Red
                exit 1
            }
        }
    }
    if (-not $newPid) {
        Update-AddinPrompts
        Write-Host 'TIMEOUT: the agent host did not list the new Revit within 5 minutes. The Revit may still start; nothing was closed.' -ForegroundColor Red
        Write-JournalDialogs $RevitYear $startedAt $jTold (Test-AddinPromptAnswered)
        Write-NotRegistered $proc.Id
        exit 1
    }
    Write-Host "Agent host lists the new Revit: pid $newPid. Waiting until it answers."

    # Wait until "agent context" answers and Revit is not busy (max 10 minutes).
    $deadline = (Get-Date).AddMinutes(10)
    $ready = $false
    $told = @{}
    while ((Get-Date) -lt $deadline -and -not $ready) {
        # The first pid the host lists can be a start-up process that is replaced
        # by the real Revit pid. Read the list again each time.
        try {
            $cur = Get-AgentSessions
            if ($cur.Count -eq 1 -and [int]$cur[0].pid -ne $newPid) {
                $newPid = [int]$cur[0].pid
                Write-Host "The agent host now lists pid $newPid."
            }
        } catch { }
        if (-not $minDone) {
            $m = Invoke-MinimizeRevitWindow $newPid
            if ($null -ne $m) {
                $minDone = $true
                Write-Host "Minimize the Revit main window: IsIconic=$m"
            }
        }
        $ctx = ''
        $code = 1
        try {
            $ctx = (& $script:Exe agent context "--revit=$newPid" 2>&1 | ForEach-Object { "$_" }) -join "`n"
            $code = $LASTEXITCODE
        } catch {
            $ctx = $_.Exception.Message
        }
        if ($code -eq 0 -and -not (Test-RevitBusyText $ctx)) {
            $ready = $true
            break
        }
        if (Test-RevitBusyText $ctx) {
            foreach ($n in @(Get-BusyWindowNames $ctx)) {
                if (-not $told.ContainsKey($n)) {
                    $told[$n] = $true
                    Write-Host "A dialog may block Revit: '$n'. Ask the user to close it. Still waiting (nothing is closed by this script)." -ForegroundColor Yellow
                }
            }
        }
        Update-AddinPrompts
        Write-JournalDialogs $RevitYear $startedAt $jTold (Test-AddinPromptAnswered)
        Wait-WithPrompts 15
    }
    if (-not $ready) {
        Write-Host 'TIMEOUT: Revit did not answer within 10 minutes. Last answer:' -ForegroundColor Red
        Write-Host $ctx
        Write-JournalDialogs $RevitYear $startedAt $jTold (Test-AddinPromptAnswered)
        exit 1
    }
    # "agent context" can answer before the main window has its document title. Seen live: the one try in the loop
    # above found no main window yet, the loop ended, and -Minimized left Revit open. Try again for up to 30 s.
    if (-not $minDone) {
        $minUntil = (Get-Date).AddSeconds(30)
        while (-not $minDone -and (Get-Date) -lt $minUntil) {
            $m = Invoke-MinimizeRevitWindow $newPid
            if ($null -ne $m) {
                $minDone = $true
                Write-Host "Minimize the Revit main window: IsIconic=$m"
            } else {
                Wait-WithPrompts 1
            }
        }
        if (-not $minDone) {
            Write-Host 'Note: the Revit main window was not found within 30 s, so it was not minimized. Continuing.' -ForegroundColor Yellow
        }
    }
    Update-AddinPrompts
    Write-StartedState $newPid $proc.Id $copy $RevitYear
    Write-Host "RevitPid=$newPid"
    Write-Host "TestModel=$copy"   # empty with -NoDocument
    if ($null -ne $script:PromptState -and $script:PromptState.Skipped.Count -gt 0) {
        Write-Host ('SkippedAddins={0}: {1}' -f $script:PromptState.Skipped.Count, ($script:PromptState.Skipped.ToArray() -join '; '))
    }
    exit 0
}

# ---- Argument checks (default mode and -Stop) -----------------------------
if (-not $RevitPid) { Stop-Check '-RevitPid is required (unless -Restore or -Start).' }
if ($HoldPolicy -and $Stop) { Stop-Check '-HoldPolicy and -Stop cannot be used together.' }
$scriptPaths = @()
if (-not $Stop) {
    if (-not $Script -or $Script.Count -eq 0) { Stop-Check '-Script is required (one or more .py files).' }
    # "powershell -File" passes "a.py,b.py" as one string: split it.
    $Script = @($Script | ForEach-Object { $_ -split ',' } | Where-Object { $_.Trim() } | ForEach-Object { $_.Trim() })
    foreach ($s in $Script) {
        if (-not (Test-Path -LiteralPath $s -PathType Leaf)) { Stop-Check "Script not found: $s" }
        $scriptPaths += (Resolve-Path -LiteralPath $s).Path
    }
}

# ---- Check 1: exactly one Revit, and it is -RevitPid ----------------------
try {
    $sessions = Get-AgentSessions
} catch {
    Stop-Check "'agent status --json' failed ($($_.Exception.Message)). This needs pyRevit 7 with the agent host. Exe: $script:Exe"
}
if ($Stop) {
    $found = $null
    foreach ($s in $sessions) { if ([int]$s.pid -eq $RevitPid) { $found = $s } }
    if (-not $found) { Stop-Check "No Revit with the agent host has pid $RevitPid." }
    $sessions = @($found)
} else {
    if ($sessions.Count -ne 1) {
        # Another Revit must not run under a held "auto".
        if (-not $DryRun -and -not (Stop-PolicyHold $RevitPid)) { exit 3 }
        Stop-Check "Expected exactly one Revit with the agent host, found $($sessions.Count). Close the other Revit sessions: the policy is one setting for the whole computer."
    }
    if ([int]$sessions[0].pid -ne $RevitPid) {
        if (-not $DryRun -and -not (Stop-PolicyHold $RevitPid)) { exit 3 }
        Stop-Check "The running Revit has pid $($sessions[0].pid), not $RevitPid."
    }
}

# ---- Warning only (read only, never blocks): add-in security dialog ---------
# Attach mode never answers the add-in security dialog. It only says which add-in can show
# it, so the user can answer it first. The one dialog attach mode may answer is the save
# reminder, and only with state-file proof that -Start started this Revit (issue #590).
$script:HelperStarted = Test-HelperStartedRevit $RevitPid
if (-not $Stop) {
    if ($script:HelperStarted) {
        Write-Host "Save reminder: this Revit (pid $RevitPid) was started by -Start, so the reminder is answered with Cancel. Nothing is saved."
    } else {
        Write-Host 'Save reminder: no state-file proof that -Start started this Revit, so nothing is clicked. A reminder that blocks a run exits with code 5.'
    }
}
if (-not $Stop -and $script:AddinLibOk) {
    $secTexts = @()
    if ($sessions[0].PSObject.Properties['revit_version']) { $secTexts += [string]$sessions[0].revit_version }
    try { $secTexts += [string](Get-Process -Id $RevitPid -ErrorAction Stop).Path } catch { }
    $secYear = ''
    foreach ($secText in $secTexts) { $secYear = ConvertTo-RevitYear $secText; if ($secYear) { break } }
    if (-not $secYear) {
        Write-Host 'Add-in security check skipped: the Revit year is not known.'
    } else {
        Write-AddinSecurityReport $secYear 'WARNING: a Security dialog can block Revit. The test goes on. If the dialog is open now, answer it in Revit first.'
    }
}

if (-not $OutDir) { $OutDir = Join-Path $env:TEMP ('revit-auto-test-' + (Get-Date -Format 'yyyyMMdd-HHmmss')) }

$held = $false
$marker = $null
if ($HoldPolicy) {
    if (-not $script:HelperStarted) { Stop-Check '-HoldPolicy needs a test Revit that -Start started (no state-file proof for this pid).' }
    $marker = Read-PolicyMarker
    $held = Test-HeldMarker $marker $RevitPid
}
if (-not $Stop -and -not $held -and (Test-Path -LiteralPath $MarkerFile)) {
    Stop-Check "A marker file exists: $MarkerFile. An earlier test did not restore the policy. Run: scripts\revit-auto-test.ps1 -Restore"
}

$oldPolicy = $(if ($held) { [string]$marker.old_policy } else { Get-Policy })

# ---- Preflight query script (IronPython 2.7 and CPython 3 safe) -----------
$preflightPath = Join-Path $OutDir 'preflight.py'
$preflightCode = @'
try:
    d = doc
except NameError:
    d = None
def _get(name):
    try:
        return getattr(d, name)
    except Exception:
        return None
result = {
    "has_document": d is not None,
    "title": _get("Title"),
    "path_name": _get("PathName"),
    "is_workshared": _get("IsWorkshared"),
    "is_detached": _get("IsDetached"),
    "is_family": _get("IsFamilyDocument"),
}
'@

function Get-RunIds {
    if (-not (Test-Path -LiteralPath $RunsDir)) { return @() }
    return @(Get-ChildItem -LiteralPath $RunsDir -Directory | ForEach-Object { $_.Name })
}

# Runs one agent script. Returns the parsed response.json, or $null.
function Invoke-AgentRun([string]$File, [string]$Mode, [string]$Title) {
    $before = Get-RunIds
    $args2 = @('agent', 'run', $File, "--mode=$Mode", "--revit=$RevitPid", '--title', $Title)
    if ($Engine) { $args2 += "--engine=$Engine" }
    # Dialogs that are already in the journal are not new: mark them as told.
    $year = $RevitYear
    $revitStart = Get-Date
    if (-not $year) {
        try { $year = Get-RevitYearFromPath (Get-Process -Id $RevitPid).Path } catch { }
    }
    try { $revitStart = (Get-Process -Id $RevitPid).StartTime } catch { }
    $told = @{}
    $journalBefore = @()
    $answeredBefore = $script:SaveReminderAnswered
    $onPoll = $null
    if ($year) {
        $journalBefore = @(Get-JournalDialogs $year $revitStart)
        foreach ($d in $journalBefore) { $told[$d.Id] = $true }
    }
    if ($year -or $script:HelperStarted) {
        # Journal dialogs are printed, never skipped: attach mode answers no
        # add-in security dialog. The save reminder poll clicks only with
        # state-file proof (Update-SaveReminderAttach checks it).
        $onPoll = {
            if ($year) { Write-JournalDialogs $year $revitStart $told }
            Update-SaveReminderAttach
        }.GetNewClosure()
    }
    $cli = Invoke-CliWatched $script:Exe $args2 $RunTimeoutSec $onPoll
    $stdout = ($cli.Stdout.TrimEnd() -split "\r?\n") -join "`n"
    $code = $cli.ExitCode
    if ($cli.TimedOut) {
        Write-Host "TIMEOUT: the run '$Title' did not end in $RunTimeoutSec s. Only the CLI child process (pid $($cli.ProcId)) was ended. Revit was not touched. A dialog may wait in Revit: ask the user." -ForegroundColor Red
    }
    $after = Get-RunIds
    $new = @($after | Where-Object { $before -notcontains $_ } | Sort-Object)
    $resp = $null
    if ($new.Count -gt 0) {
        $respFile = Join-Path (Join-Path $RunsDir $new[-1]) 'response.json'
        if (Test-Path -LiteralPath $respFile) {
            $respText = Get-Content -LiteralPath $respFile -Raw
            try { $resp = $respText | ConvertFrom-Json }
            catch {
                # Windows PowerShell 5.1 rejects keys that differ only by case
                # (MEP runs list the categories "Center line" and "Center Line").
                Add-Type -AssemblyName System.Web.Extensions
                $ser = New-Object System.Web.Script.Serialization.JavaScriptSerializer
                $ser.MaxJsonLength = [int]::MaxValue
                $resp = $ser.DeserializeObject($respText)
            }
        }
    }
    # Save reminder blocker (issue #590): the run came back revit_busy (or
    # timed out waiting on a dialog), the journal gained a save-reminder
    # entry during this run, and the reminder was not answered. Print one
    # clear line; the caller exits with code 5. An old journal entry from an
    # earlier reminder is not a blocker, and an answered reminder is not one.
    $blocker = $false
    if ($year -and $script:AddinLibOk) {
        $busyText = $stdout + "`n" + $cli.Stderr
        if ($resp) {
            try { $busyText = $busyText + "`n" + ($resp | ConvertTo-Json -Depth 5 -Compress) } catch { }
        }
        $answeredDuring = ($script:SaveReminderAnswered -gt $answeredBefore)
        if (($cli.TimedOut -or (Test-RevitBusyText $busyText)) -and -not $answeredDuring) {
            $journalAfter = @(Get-JournalDialogs $year $revitStart)
            # A reminder that was open before this run has no new journal entry.
            if ($script:SaveReminderOpen -or (Test-SaveReminderAppeared $journalBefore $journalAfter)) {
                $blocker = $true
                $script:SaveReminderBlocker = $true
                if ($script:HelperStarted) {
                    Write-Host 'Revit shows the save reminder; the test copy is not saved. It could not be answered automatically. Press Cancel on it in Revit, then run again.' -ForegroundColor Red
                } else {
                    Write-Host 'Revit shows the save reminder; the test copy is not saved. Nothing was clicked: this Revit was not started by -Start. Press Cancel on it in Revit, then run again, or keep each live run under 30 minutes.' -ForegroundColor Red
                }
            }
        }
    }
    return [pscustomobject]@{ ExitCode = $code; Stdout = $stdout; Response = $resp; TimedOut = $cli.TimedOut; SaveReminderBlocker = $blocker }
}

# Check 2: the active document must be new and unsaved, detached, or a file
# inside TestDir. With -Strict (used by -Stop) a detached document outside
# TestDir does not pass, and the one-Revit check is skipped (no policy change).
function Test-SafeDocument([switch]$Strict, [string[]]$ScriptFiles = @()) {
    if (-not $Strict) {
        # The policy is one setting for the whole computer: check again that the
        # test Revit is still the only Revit with the agent host.
        try {
            $now = Get-AgentSessions
        } catch {
            return "'agent status --json' failed: $($_.Exception.Message)"
        }
        if ($now.Count -ne 1 -or [int]$now[0].pid -ne $RevitPid) {
            return "another Revit with the agent host is running now (found $($now.Count) session(s))"
        }
    }
    $r = Invoke-AgentRun $preflightPath 'query' 'auto-test: preflight'
    if ($r.TimedOut) { return "preflight query timed out after $RunTimeoutSec s" }
    if (-not $r.Response -or $r.Response.status -ne 'ok') { return "preflight query failed (exit $($r.ExitCode))" }
    $d = $r.Response.result
    $noDoc = ($d.has_document -eq $false) -or ($null -eq $d.title -and $null -eq $d.path_name)
    if ($noDoc) {
        # No open document (a -NoDocument Revit, or the home screen). Stopping it loses nothing.
        if ($Strict) { return $null }
        foreach ($f in $ScriptFiles) {
            if (-not (Test-NoDocumentScript $f)) {
                return "Revit has no open document, and $([System.IO.Path]::GetFileName($f)) is not a family worker script. Only these scripts run without a document: $($script:NoDocumentScripts -join ', ')."
            }
        }
        return $null
    }
    $path = [string]$d.path_name
    $detached = ($d.is_detached -eq $true)
    $inside = Test-InsideDir $path $TestDir
    if ($d.is_workshared -eq $true -and -not $detached) { return 'the document is workshared and not detached' }
    if ($path -eq '' -or $inside) { return $null }
    if ($detached -and -not $Strict) { return $null }
    return "the document has a file path outside the test folder and is not a safe copy. Use scripts\revit-auto-test.ps1 -Start to open a throwaway copy of the template, and never open the template in ProgramData directly. Test folder: $TestDir"
}

# ---- Stop mode ------------------------------------------------------------
if ($Stop) {
    if ($DryRun) {
        Write-Host 'WhatIf plan (nothing is changed):'
        Write-Host "  Revit       : pid $RevitPid"
        Write-Host "  Test folder : $TestDir"
        Write-Host '  Steps       : preflight query; stop the process only if the document is in the test folder or new and unsaved; delete test-*.rte older than 1 day in the test folder'
        exit 0
    }
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
    Set-Content -LiteralPath $preflightPath -Value $preflightCode -Encoding ASCII
    $why = Test-SafeDocument -Strict
    if ($why) { Stop-Check "Revit $RevitPid is not stopped: $why" }
    Stop-Process -Id $RevitPid -Force
    Write-Host "Stopped Revit pid $RevitPid."
    if ($script:AddinLibOk) { Remove-StartedState $RevitPid }
    $holdEnded = Stop-PolicyHold $RevitPid
    if (Test-Path -LiteralPath $TestDir) {
        $limit = (Get-Date).AddDays(-1)
        foreach ($f in @(Get-ChildItem -LiteralPath $TestDir -Filter 'test-*.rte' -File | Where-Object { $_.CreationTime -lt $limit })) {
            Remove-Item -LiteralPath $f.FullName -Force -ErrorAction SilentlyContinue
            Write-Host "Deleted old copy: $($f.Name)"
        }
    }
    if (-not $holdEnded) { exit 3 }
    exit 0
}

if ($DryRun) {
    Write-Host 'WhatIf plan (nothing is changed, no run starts):'
    Write-Host "  pyrevit.exe : $script:Exe"
    Write-Host "  Revit       : pid $RevitPid, version $($sessions[0].revit_version)"
    Write-Host "  Policy now  : $oldPolicy (would go to auto, then back to $oldPolicy)"
    if ($HoldPolicy) { Write-Host '  Hold        : the policy stays auto after the run, until -Stop or -Restore, or for -HoldMinutes at most' }
    Write-Host "  Out folder  : $OutDir"
    Write-Host "  Test folder : $TestDir"
    Write-Host "  Run timeout : $RunTimeoutSec s per run (watchdog)"
    if ($script:HelperStarted) {
        Write-Host '  Save reminder: answered with Cancel (state-file proof)'
    } else {
        Write-Host '  Save reminder: not clicked (no state-file proof); a blocking reminder exits with code 5'
    }
    Write-Host '  Steps       : marker file; set auto; for each script: preflight query, then modify run; finally restore + verify + delete marker'
    foreach ($p in $scriptPaths) { Write-Host "  Script      : $p" }
    exit 0
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
Set-Content -LiteralPath $preflightPath -Value $preflightCode -Encoding ASCII

# ---- Main: marker, auto, runs, finally restore ----------------------------
New-Item -ItemType Directory -Force -Path $MarkerDir | Out-Null
$markerObj = [ordered]@{
    old_policy = $oldPolicy
    revit_pid  = $RevitPid
    started    = (Get-Date).ToString('o')
    out_dir    = $OutDir
    hold       = [bool]$HoldPolicy
    token      = [guid]::NewGuid().ToString('N')
}
# Longest time for this call: each script with its preflight, and 10 minutes more.
Write-PolicyMarker $markerObj ($scriptPaths.Count * ($RunTimeoutSec * 2 / 60) + 10)

$exit = 0
$summary = @()
$restored = $false
$unexpected = $false
try {
    # Preflight on the current document BEFORE we switch to auto.
    $why = Test-SafeDocument -ScriptFiles $scriptPaths
    if ($why) {
        Write-Host "CHECK FAILED: $why" -ForegroundColor Red
        $exit = $(if ($script:SaveReminderBlocker) { 5 } else { 1 })
    } else {
        $watchPid = Start-PolicyWatch $markerObj['token']
        if ($watchPid -eq 0) { throw 'Could not start the policy watch process. The policy was not changed.' }
        if (-not $held -or (Get-Policy) -ne 'auto') {
            Set-Policy 'auto'
            Write-Host 'pyRevit can now ask in Revit: "pyRevit Agent policy". The user answers it. This script never does. The run waits until then.' -ForegroundColor Yellow
        }
        if ((Get-Policy) -ne 'auto') { throw 'Could not set the policy to auto.' }
        Write-Host "Policy is now auto (was $oldPolicy). Running $($scriptPaths.Count) script(s)."
        foreach ($p in $scriptPaths) {
            $name = Split-Path -Leaf $p
            $why = Test-SafeDocument -ScriptFiles @($p)
            if ($why) {
                Write-Host "CHECK FAILED before ${name}: $why" -ForegroundColor Red
                $summary += [pscustomobject]@{ script = $name; run_id = $null; status = 'skipped'; exit_code = $null; note = $why }
                $exit = $(if ($script:SaveReminderBlocker) { 5 } else { 1 })
                break
            }
            $r = Invoke-AgentRun $p 'modify' "auto-test: $name"
            $runId = $null; $status = 'unknown'
            if ($r.Response) { $runId = $r.Response.run_id; $status = $r.Response.status }
            $note = $null
            if ($r.TimedOut) { $status = 'TIMEOUT'; $note = "no end within $RunTimeoutSec s; CLI child process ended; remaining scripts skipped" }
            if ($r.SaveReminderBlocker) { $note = 'save reminder blocks the run (TaskDialog_Project_Not_Saved_Recently in the journal, not answered); remaining scripts skipped' }
            $summary += [pscustomobject]@{ script = $name; run_id = $runId; status = $status; exit_code = $r.ExitCode; note = $note }
            Write-Host "  $name : status=$status exit=$($r.ExitCode) run=$runId"
            if ($r.SaveReminderBlocker) { $exit = 5; break }
            if ($r.TimedOut) { $exit = 4; break }
            if ($r.ExitCode -ne 0 -or $status -ne 'ok') { $exit = 2; break }
        }
    }
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host $_.InvocationInfo.PositionMessage
    $unexpected = $true
    if ($exit -eq 0) { $exit = 2 }
} finally {
    $keepHold = Test-KeepHold $HoldPolicy $exit $unexpected
    $restored = $(if ($keepHold) { $true } else { Restore-Policy $oldPolicy })
    if ($keepHold) {
        Write-PolicyMarker $markerObj $HoldMinutes
        Write-Host "The policy goes back to '$oldPolicy' by itself after $HoldMinutes minutes with no next run (-HoldMinutes)."
        Write-Host "POLICY HOLD: the policy stays 'auto' for the next -HoldPolicy run in pid $RevitPid. Do not open another Revit. End the session with -Stop or -Restore (back to '$oldPolicy')." -ForegroundColor Yellow
    } elseif ($restored) {
        Remove-Item -LiteralPath $MarkerFile -Force -ErrorAction SilentlyContinue
        Write-Host "Policy is back to '$oldPolicy' (verified). Marker deleted."
    } else {
        Write-RestoreFailure $oldPolicy
    }
    try {
        [pscustomobject]@{
            revit_pid       = $RevitPid
            old_policy      = $oldPolicy
            policy_restored = ($restored -and -not $keepHold)
            policy_held     = $keepHold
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
