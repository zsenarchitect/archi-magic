# Regression test for scripts/revit-auto-test.ps1: journal dialog reader,
# argument quoting, Revit year from path, and the run watchdog (stub CLI).
# Runs the functions under Set-StrictMode -Version Latest with a fake
# journal folder. No Revit is started. Windows PowerShell 5.1.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-revit-auto-test.ps1
$ErrorActionPreference = 'Stop'
$script:Fail = 0; $script:Checks = 0
function Check([bool]$ok, [string]$what) {
    $script:Checks++
    if ($ok) { Write-Host "  ok   $what" } else { Write-Host "  FAIL $what"; $script:Fail++ }
}
$helper = Join-Path $PSScriptRoot '..\revit-auto-test.ps1'
$tokens = $null; $errs = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path $helper), [ref]$tokens, [ref]$errs)
Check ($errs.Count -eq 0) 'helper parses'
# The shared runner (ConvertTo-ArgString, Invoke-CliWatched) lives in scripts/lib/am-run-watched.ps1.
. (Join-Path $PSScriptRoot '..\lib\am-run-watched.ps1')
foreach ($name in 'Get-JournalDialogs', 'Write-JournalDialogs', 'Get-RevitYearFromPath', 'Select-LiveRevitSessions', 'Select-TestSessions', 'Test-RevitMainWindow', 'Get-AgentSessions', 'Test-RevitBusyText', 'Get-BusyWindowNames', 'Test-StartedRevitGone', 'Read-PolicyMarker', 'Test-HeldMarker', 'Test-KeepHold', 'Stop-PolicyHold', 'Write-PolicyMarker') {
    $fn = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name }, $true) | Select-Object -First 1
    Check ($null -ne $fn) "function $name found"
    if ($fn) { . ([scriptblock]::Create($fn.Extent.Text)) }
}
Write-Host 'Case: stale agent session filter'
Set-StrictMode -Version 2
$names = @{ 100 = 'Revit'; 200 = 'conhost' }
$lookup = { param($ProcId) if ($names.ContainsKey([int]$ProcId)) { $names[[int]$ProcId] } else { $null } }
$script:StaleTold = @{}
$in = @([pscustomobject]@{ pid = 100; file = 'a' }, [pscustomobject]@{ pid = 200; file = 'b' }, [pscustomobject]@{ pid = 300; file = 'c' }, [pscustomobject]@{ file = 'd' })
$out = @(Select-LiveRevitSessions $in $lookup 6>$null)
Check ($out.Count -eq 1 -and $out[0].file -eq 'a') 'stale filter: only the live Revit kept'
$say = (Select-LiveRevitSessions @([pscustomobject]@{ pid = 200 }) $lookup 6>&1 | Out-String)
Check ($say -eq '') 'stale filter: the same stale pid is told once'
$script:StaleTold = @{}
$say = (Select-LiveRevitSessions @([pscustomobject]@{ pid = 200 }) $lookup 6>&1 | Out-String)
Check ($say -match 'Ignoring a stale agent session: pid 200 is not a running Revit \(registry file may be old\)') 'stale filter: prints the drop line for a non-Revit pid'
$say = (Select-LiveRevitSessions @([pscustomobject]@{ file = 'd' }) $lookup 6>&1 | Out-String)
Check ($say -match 'pid \(none\)') 'stale filter: prints a line for a missing pid'
$out = @(Select-LiveRevitSessions @() $lookup 6>$null)
Check ($out.Count -eq 0) 'stale filter: empty input gives empty output'
$out = @(Select-LiveRevitSessions $null $lookup 6>$null)
Check ($out.Count -eq 0) 'stale filter: null input gives empty output'
$out = @(Select-LiveRevitSessions @([pscustomobject]@{ pid = 100 }) $lookup 6>$null)
Check ($out.Count -eq 1) 'stale filter: single live session kept'
$me = Select-LiveRevitSessions @([pscustomobject]@{ pid = $PID }) $null 6>$null
Check (@($me).Count -eq 0) 'stale filter: default lookup drops this non-Revit process'

Write-Host 'Case: another Revit that the user accepts (-OtherRevitPid)'
$OtherRevitPid = @()
$three = @([pscustomobject]@{ pid = 10 }, [pscustomobject]@{ pid = 20 }, [pscustomobject]@{ pid = 30 })
Check (@(Select-TestSessions $three @()).Count -eq 3) 'other: with no accepted pid, each Revit counts'
$left = @(Select-TestSessions $three @(10))
Check ($left.Count -eq 2 -and $left[0].pid -eq 20) 'other: only the accepted Revit is left out, a third one still counts'
Check (@(Select-TestSessions @() @(10)).Count -eq 0) 'other: no Revit gives an empty list'

Write-Host 'Case: busy answers of the CLI (issue #590)'
$live = "Error: Revit did not become idle within 30s. Open Revit windows: 'External Tools - External Tool Failure' (#32770), 'Autodesk Revit 2026.5 - [Home]' (Afx), 'HwndWrapper[Revit;;1]' (HwndWrapper), 'Task Monitor' (x). A dialog (for example Revit's save reminder) blocks every request. Don't retry; use '--debug' (more output)."
Check (Test-RevitBusyText $live) 'busy: the pyRevit 7.1 text with no revit_busy is busy'
Check (Test-RevitBusyText '{"error":"revit_busy"}') 'busy: revit_busy is busy'
Check (-not (Test-RevitBusyText '{"title":"Project1","policy":"ask"}')) 'busy: a normal context answer is not busy'
$names = @(Get-BusyWindowNames $live)
Check ($names.Count -eq 1 -and $names[0] -eq 'External Tools - External Tool Failure') 'busy: only the blocking dialog is named'
$two = @(Get-BusyWindowNames "Open Revit windows: 'Can't open the file' (#32770), 'Sheet Issues' (#32770)")
Check ($two.Count -eq 2 -and $two[0] -eq "Can't open the file") 'busy: two dialogs, one title with an apostrophe'
Check (@(Get-BusyWindowNames 'revit_busy: "Sheet Issues" is open')[0] -eq 'Sheet Issues') 'busy: a title in double quotes is named'
function Get-Process { param($Name, $ErrorAction) $script:FakeRevit }
$script:FakeRevit = @([pscustomobject]@{ Id = 10 })
Check (Test-StartedRevitGone @(10)) 'gone: only a Revit from before the start runs'
Check (-not (Test-StartedRevitGone @())) 'gone: a new Revit runs'
$script:FakeRevit = @()
Check (Test-StartedRevitGone @()) 'gone: no Revit runs'
Remove-Item function:Get-Process

Write-Host 'Case: policy hold (-HoldPolicy)'
$MarkerFile = Join-Path ([IO.Path]::GetTempPath()) ('am-hold-' + [guid]::NewGuid().ToString('N') + '.json')
$script:PolicySet = @(); $script:RestoreOk = $true
function Restore-Policy([string]$Wanted) { $script:PolicySet += $Wanted; return $script:RestoreOk }
function Write-RestoreFailure([string]$Wanted) { }
function Set-Marker($o) { $o | ConvertTo-Json | Set-Content -LiteralPath $MarkerFile -Encoding ASCII }
try {
    Check (-not (Test-HeldMarker (Read-PolicyMarker) 7)) 'hold: no marker is no hold'
    Check ((Stop-PolicyHold 7) -and $script:PolicySet.Count -eq 0) 'hold: with no marker nothing is set'
    Set-Marker @{ old_policy = 'ask'; revit_pid = 7 }
    Check (-not (Test-HeldMarker (Read-PolicyMarker) 7)) 'hold: a marker of a normal run is no hold'
    Check ((Stop-PolicyHold 7) -and (Test-Path -LiteralPath $MarkerFile)) 'hold: the marker of a normal run stays for -Restore'
    Set-Marker @{ old_policy = 'ask'; revit_pid = 7; hold = $true }
    Check (Test-HeldMarker (Read-PolicyMarker) 7) 'hold: same pid is held'
    Check (-not (Test-HeldMarker (Read-PolicyMarker) 8)) 'hold: another pid is not held'
    $script:RestoreOk = $false
    Check (-not (Stop-PolicyHold 7) -and (Test-Path -LiteralPath $MarkerFile)) 'hold: a failed restore keeps the marker'
    $script:RestoreOk = $true
    Check ((Stop-PolicyHold 7 6>$null) -and $script:PolicySet[-1] -eq 'ask' -and -not (Test-Path -LiteralPath $MarkerFile)) 'hold: the end sets the old policy and deletes the marker'
    Set-Content -LiteralPath $MarkerFile -Value 'not json' -Encoding ASCII
    Check ($null -eq (Read-PolicyMarker)) 'hold: a damaged marker is no hold'
} finally { Remove-Item -LiteralPath $MarkerFile -Force -ErrorAction SilentlyContinue }
Remove-Item function:Restore-Policy, function:Write-RestoreFailure, function:Set-Marker
Check ((Test-KeepHold $true 0 $false) -and (Test-KeepHold $true 2 $false)) 'hold: a finished script keeps the hold'
Check (-not (Test-KeepHold $true 1 $false) -and -not (Test-KeepHold $true 4 $false) -and -not (Test-KeepHold $true 5 $false)) 'hold: a failed check, a timeout and the save reminder end it'
Check (-not (Test-KeepHold $true 2 $true) -and -not (Test-KeepHold $false 0 $false)) 'hold: an unexpected error or no switch ends it'

Write-Host 'Case: Revit main window selection'
Check (-not (Test-RevitMainWindow 0 'Autodesk Revit 2026 - [Project A]')) 'window: no handle is not ready'
Check (-not (Test-RevitMainWindow 123 '')) 'window: empty title (splash) is not ready'
Check (-not (Test-RevitMainWindow 123 'Autodesk Revit 2026')) 'window: product name only is not ready'
Check (-not (Test-RevitMainWindow 123 'Revit Splash')) 'window: splash title is not ready'
Check (Test-RevitMainWindow 123 'Autodesk Revit 2026 - [Project A - Floor Plan: Level 1]') 'window: main window title is ready'
Check (Test-RevitMainWindow 123 'Autodesk Revit 2026 - [Home]') 'window: home title is ready'
Check (-not (Test-RevitMainWindow 123 'Security - Unsigned Add-In')) 'window: a dialog title is never the main window'
Check (-not (Test-RevitMainWindow 123 'Revit')) 'window: a bare Revit title is not ready'
# Seen live on Revit 2026.5: the main window title carries the point release. Without it, -Minimized never minimized.
Check (Test-RevitMainWindow 123 'Autodesk Revit 2026.5 - [Project A - Floor Plan: Level 1]') 'window: point release title (2026.5) is ready'
Check (Test-RevitMainWindow 123 'Autodesk Revit 2027.0.1 - [Home]') 'window: point release title with two dots is ready'
Check (-not (Test-RevitMainWindow 123 'Autodesk Revit 2026.5')) 'window: product name with point release only is not ready'
Set-StrictMode -Off
$base = Join-Path $env:TEMP ('am-journal-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$oldLocal = $env:LOCALAPPDATA
try {
    $env:LOCALAPPDATA = $base
    $jdir = Join-Path $base 'Autodesk\Revit\Autodesk Revit 2026\Journals'
    New-Item -ItemType Directory -Path $jdir -Force | Out-Null
    $since = (Get-Date).AddMinutes(-5)
    Set-StrictMode -Version Latest

    Write-Host 'Case: no journal folder content'
    $told = @{}
    $threw = $false
    try { Write-JournalDialogs '2026' $since $told 6>$null } catch { $threw = $true; Write-Host "    $($_.Exception.Message)" }
    Check (-not $threw) 'no journal: no error under strict mode'

    Write-Host 'Case: journal with no dialog'
    $j = Join-Path $jdir 'journal.0001.txt'
    Set-Content -LiteralPath $j -Encoding ASCII -Value @("' Revit start", "Jrn.Directive ""Version"" , ""2026""")
    $threw = $false
    try { $r = @(Get-JournalDialogs '2026' $since); Write-JournalDialogs '2026' $since $told 6>$null } catch { $threw = $true; Write-Host "    $($_.Exception.Message)" }
    Check (-not $threw) 'journal without dialog: no error under strict mode'
    Check ($r.Count -eq 0) 'journal without dialog: zero dialogs'

    Write-Host 'Case: journal with one dialog'
    Add-Content -LiteralPath $j -Encoding ASCII -Value @("' 0:< TaskDialog ""The publisher of this add-in could not be verified""", "'   Id: TaskDialog_Security_Unsigned_File_Loading")
    $r = @(Get-JournalDialogs '2026' $since)
    Check ($r.Count -eq 1) 'one dialog found'
    if ($r.Count -eq 1) {
        Check ($r[0].Id -eq 'TaskDialog_Security_Unsigned_File_Loading') 'dialog id read'
        Check ($r[0].Title -like 'The publisher*') 'dialog title read'
    }
    Write-JournalDialogs '2026' $since $told 6>$null
    Write-JournalDialogs '2026' $since $told 6>$null
    Check ($told.Count -eq 1 -and $told.ContainsKey('TaskDialog_Security_Unsigned_File_Loading')) 'dialog reported once'
}
finally {
    Set-StrictMode -Off
    $env:LOCALAPPDATA = $oldLocal
    Remove-Item -LiteralPath $base -Recurse -Force -ErrorAction SilentlyContinue
}
Set-StrictMode -Version Latest
Write-Host 'Case: argument quoting'
Check ((ConvertTo-ArgString @('agent', 'run', '--mode=modify')) -eq 'agent run --mode=modify') 'plain arguments stay plain'
Check ((ConvertTo-ArgString @('a b')) -eq '"a b"') 'space: quoted'
Check ((ConvertTo-ArgString @('say "hi"')) -eq '"say \"hi\""') 'inner quotes: escaped'
Check ((ConvertTo-ArgString @('')) -eq '""') 'empty argument: ""'
Check ((ConvertTo-ArgString @('C:\my dir\')) -eq '"C:\my dir\\"') 'trailing backslash doubled inside quotes'
Check ((ConvertTo-ArgString @('C:\dir\file.py')) -eq 'C:\dir\file.py') 'backslashes without space: plain'
Check ((ConvertTo-ArgString @('a\"b c')) -eq '"a\\\"b c"') 'backslash before quote: doubled plus escaped quote'
Check ((ConvertTo-ArgString @()) -eq '') 'no arguments: empty string'
Check ((ConvertTo-ArgString @('x', '', 'y z')) -eq 'x "" "y z"') 'mixed list'

Write-Host 'Case: Revit year from path'
Check ((Get-RevitYearFromPath 'C:\Program Files\Autodesk\Revit 2026\Revit.exe') -eq '2026') 'year 2026'
Check ((Get-RevitYearFromPath 'D:\apps\revit 2027\revit.exe') -eq '2027') 'lower case path'
Check ($null -eq (Get-RevitYearFromPath 'C:\Tools\notepad.exe')) 'no year: null'
Check ($null -eq (Get-RevitYearFromPath '')) 'empty path: null'
Check ($null -eq (Get-RevitYearFromPath $null)) 'null path: null'

Write-Host 'Case: watchdog with stub CLI'
$stubDir = Join-Path $env:TEMP ('am-stub-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $stubDir -Force | Out-Null
try {
    $fast = Join-Path $stubDir 'fast.cmd'
    Set-Content -LiteralPath $fast -Encoding ASCII -Value @('@echo off', 'echo hello %1', 'echo oops 1>&2', 'exit /b 7')
    $slow = Join-Path $stubDir 'slow.cmd'
    Set-Content -LiteralPath $slow -Encoding ASCII -Value @('@echo off', 'ping -n 30 127.0.0.1 >nul')

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-CliWatched $fast @('world') 20 $null
    Check ($r.ExitCode -eq 7) 'fast stub: exit code returned'
    Check ($r.Stdout -match 'hello world') 'fast stub: stdout returned'
    Check ($r.Stderr -match 'oops') 'fast stub: stderr returned'
    Check (-not $r.TimedOut) 'fast stub: not timed out'
    Check ($sw.Elapsed.TotalSeconds -lt 10) 'fast stub: returns quickly'

    $script:polls = 0
    $sw.Restart()
    $r = Invoke-CliWatched $slow @() 3 { $script:polls++ }
    $sec = $sw.Elapsed.TotalSeconds
    Check ($r.TimedOut) 'slow stub: TIMEOUT'
    Check ($sec -lt 20) "slow stub: ends in under 20 s ($([math]::Round($sec, 1)) s)"
    Check ($script:polls -ge 1) 'slow stub: poll callback ran'
    $alive = @(Get-Process -Id $r.ProcId -ErrorAction SilentlyContinue)
    Check ($alive.Count -eq 0) 'slow stub: stub process is gone'
    $pingAlive = @(Get-CimInstance Win32_Process -Filter "Name='PING.EXE'" -ErrorAction SilentlyContinue | Where-Object { $_.ParentProcessId -eq $r.ProcId })
    Check ($pingAlive.Count -eq 0) 'slow stub: its child process is gone'
}
finally {
    Set-StrictMode -Off
    Remove-Item -LiteralPath $stubDir -Recurse -Force -ErrorAction SilentlyContinue
}

# "agent status --json" keeps an entry while its pid is alive. Windows reuses pids, so after a Revit closes another
# program can hold the same pid. Seen live: the entry of a closed Revit blocked -Start with "A Revit with the agent
# host already runs". Get-AgentSessions must keep only entries whose pid is a running Revit.exe.
Write-Host 'Case: stale agent sessions (dead pid, pid reused by another program)'
$stubDir = Join-Path $env:TEMP ('am-stub-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $stubDir -Force | Out-Null
$savedExe = $null
if (Test-Path variable:script:Exe) { $savedExe = $script:Exe }
try {
    $dead = Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', 'exit 0' -WindowStyle Hidden -PassThru
    $dead.WaitForExit()
    $deadPid = $dead.Id
    $reusedPid = $PID   # this test's own powershell.exe: alive, but not Revit
    $status = Join-Path $stubDir 'status.cmd'
    $json = '[{"pid": ' + $reusedPid + ', "revit_version": "2026"}, {"pid": ' + $deadPid + ', "revit_version": "2026"}, {"revit_version": "2026"}]'
    Set-Content -LiteralPath $status -Encoding ASCII -Value @('@echo off', ('echo ' + $json))
    $script:Exe = $status
    Set-StrictMode -Version Latest

    $script:StaleTold = @{}
    $r = Get-AgentSessions 6>$null
    Check ($r.Count -eq 0) "end to end through the CLI: none kept (pid reused by powershell, dead pid, no pid) (kept $($r.Count))"

    Set-Content -LiteralPath $status -Encoding ASCII -Value @('@echo off', 'echo []')
    $r = Get-AgentSessions 6>$null
    Check ($r.Count -eq 0) 'empty list: zero sessions, no error under strict mode'

    $src = Get-Content -LiteralPath $helper -Raw
    Check ($src -match '\$running = Get-AgentSessions') 'static: -Start checks running Revits through Get-AgentSessions (so the filter applies)'
    # Seen live: "agent context" answered before the main window had its title, so the one minimize try in the wait
    # loop found nothing. -Start must try again after the ready check and before it prints RevitPid=.
    $iReady = $src.IndexOf('if (-not $ready) {')
    $iRetry = $src.IndexOf('$minUntil = (Get-Date).AddSeconds(30)')
    $iOut = $src.IndexOf('Write-Host "RevitPid=$newPid"')
    Check ($iReady -gt 0 -and $iRetry -gt $iReady -and $iOut -gt $iRetry) "static: -Minimized retries the minimize after the ready check, before RevitPid= ($iReady < $iRetry < $iOut)"
}
finally {
    Set-StrictMode -Off
    $script:Exe = $savedExe
    Remove-Item -LiteralPath $stubDir -Recurse -Force -ErrorAction SilentlyContinue
}
# -NoDocument: a Revit with no open document runs only family worker scripts (the worker opens its own documents).
Write-Host 'Case: scripts that may run in a Revit with no document'
$fnAst = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Test-NoDocumentScript' }, $true) | Select-Object -First 1
Check ($null -ne $fnAst) 'function Test-NoDocumentScript found'
$allowAst = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and $n.Left.Extent.Text -eq '$script:NoDocumentScripts' }, $true) | Select-Object -First 1
Check ($null -ne $allowAst) 'allow list $script:NoDocumentScripts found'
$ndDir = Join-Path $env:TEMP ('am-nodoc-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $ndDir -Force | Out-Null
try {
    if ($fnAst -and $allowAst) {
        . ([scriptblock]::Create($allowAst.Extent.Text))
        . ([scriptblock]::Create($fnAst.Extent.Text))
        $worker = Join-Path $ndDir 'read_family_library.py'
        Set-Content -LiteralPath $worker -Encoding ASCII -Value 'print(1)'
        $wrap = Join-Path $ndDir 'wrap.py'
        Set-Content -LiteralPath $wrap -Encoding ASCII -Value @('import os', 'exec(compile(open(r"C:\\repo\\scripts\\READ_FAMILY_LIBRARY.PY").read(), "x", "exec"))')
        $model = Join-Path $ndDir 'rename_sheets.py'
        Set-Content -LiteralPath $model -Encoding ASCII -Value @('t = Transaction(doc, "x")', 't.Start()')
        $other = Join-Path $ndDir 'family_placement_probe.py'
        Set-Content -LiteralPath $other -Encoding ASCII -Value 'x = 1'
        Check (Test-NoDocumentScript $worker) 'no document: the family worker script by its file name passes'
        Check (Test-NoDocumentScript $wrap) 'no document: a wrapper that runs the worker by path passes (name match ignores case)'
        Check (-not (Test-NoDocumentScript $model)) 'no document: a model script that needs a document does not pass'
        Check (-not (Test-NoDocumentScript $other)) 'no document: a script that only has a similar name does not pass'
        Check (-not (Test-NoDocumentScript (Join-Path $ndDir 'missing.py'))) 'no document: a missing file does not pass'
        Check (-not (Test-NoDocumentScript '')) 'no document: an empty path does not pass'
    }
}
finally {
    Remove-Item -LiteralPath $ndDir -Recurse -Force -ErrorAction SilentlyContinue
}
$src = Get-Content -LiteralPath $helper -Raw
Check ($src -match '\[switch\]\$NoDocument') 'static: the switch -NoDocument exists'
Check ($src -match 'if \(\$NoDocument -and -not \$Start\) \{ Stop-Check') 'static: -NoDocument without -Start stops'
Check ($src -match 'if \(\$NoDocument -and \$Template\) \{ Stop-Check') 'static: -NoDocument with -Template stops'
$iStart = $src.IndexOf('$proc = Start-Process -FilePath $revitExe -WindowStyle $style -PassThru')
$iNo = $src.IndexOf('if ($NoDocument) {', $src.IndexOf('# ---- Start mode'))
Check ($iNo -gt 0 -and $iStart -gt $iNo) 'static: -NoDocument starts Revit with no file argument'
Check ($src -match '"has_document": d is not None') 'static: the preflight reports has_document'
Check ($src -match 'Test-SafeDocument -ScriptFiles \$scriptPaths' -and $src -match 'Test-SafeDocument -ScriptFiles @\(\$p\)') 'static: attach mode checks the scripts against a Revit with no document before and between runs'
Write-Host "$($script:Checks) checks, $($script:Fail) failed"
if ($script:Fail -gt 0) { exit 1 }
