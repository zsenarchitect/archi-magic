<#
.SYNOPSIS
  Tests for hooks/usage-guard/usage-guard-core.ps1. Hermetic: the core is dot-sourced
  in this process, state files live in a temp folder, the clock is fixed. No network,
  no real session.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-usage-guard-core.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Core = Join-Path $PSScriptRoot '..\usage-guard\usage-guard-core.ps1'
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-usage-guard-core-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0; $script:StateSeq = 0
$Inv = [Globalization.CultureInfo]::InvariantCulture
$T0 = [datetime]::Parse('2026-12-13T10:00:00Z', $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal)

function Plus([double]$minutes) { return $T0.AddMinutes($minutes) }
function Iso($when) { return ([datetime]$when).ToString('o', $Inv) }
function Format-Val($v) {
    if ($null -eq $v) { return '<null>' }
    if ($v -is [datetime]) { return $v.ToString('o', $Inv) }
    if ($v -is [bool]) { if ($v) { return 'true' } else { return 'false' } }
    return [string]$v
}
function Assert-True([string]$name, [scriptblock]$test, [string]$detail = '') {
    $script:Asserts++
    $ok = $false
    try { $ok = [bool](& $test) } catch { $detail = 'error: ' + $_.Exception.Message }
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function Assert-Equal([string]$name, [scriptblock]$actual, $expected) {
    $script:Asserts++
    $got = $null; $err = ''
    try { $got = & $actual } catch { $err = 'error: ' + $_.Exception.Message }
    $g = Format-Val $got; $e = Format-Val $expected
    if (-not $err -and $g -ceq $e) { Write-Host "PASS $name" }
    else {
        $script:Fail++
        if (-not $err) { $err = "expected '$e' got '$g'" }
        Write-Host "FAIL $name : $err"
    }
}
function New-TestState($props) {
    # Write the props as a JSON state file, then read it back with the core.
    $script:StateSeq++
    $p = Join-Path $Root ("state-$($script:StateSeq).json")
    [IO.File]::WriteAllText($p, ($props | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding $false))
    return (Read-UsageGuardState $p)
}
function New-Reading([double]$percent, $resetsAt) {
    $r = @{ percent = $percent; resetsAt = $null; source = 'test'; recordedAt = (Iso $T0) }
    if ($null -ne $resetsAt) { $r.resetsAt = (Iso $resetsAt) }
    return $r
}
function New-ReadingAt([double]$percent, $resetsAt, $recordedAt) {
    # A reading with its own recordedAt. A null argument leaves that time out.
    $r = @{ percent = $percent; resetsAt = $null; source = 'test'; recordedAt = $null }
    if ($null -ne $resetsAt) { $r.resetsAt = (Iso $resetsAt) }
    if ($null -ne $recordedAt) { $r.recordedAt = (Iso $recordedAt) }
    return $r
}
function Over($state, $now) { return ((@(Get-UsageOverWindows $state $now)) -join ',') }
function Save-Try([string]$path, $state, [switch]$Force) {
    # Save and return the result. An error comes back as a text, so one failure does not stop the run.
    try {
        if ($Force) { return (Save-UsageGuardState $path $state -Force) }
        return (Save-UsageGuardState $path $state)
    } catch { return ('error: ' + $_.Exception.Message) }
}
function Get-Bytes([string]$p) {
    # A short digest of the file bytes (length and SHA-256), so a failure line stays short.
    $b = [IO.File]::ReadAllBytes($p)
    $sha = [Security.Cryptography.SHA256]::Create()
    return ("{0}:{1}" -f $b.Length, ([BitConverter]::ToString($sha.ComputeHash($b)).Replace("-", "")))
}
function Get-TempFiles([string]$dir) { return @(Get-ChildItem -LiteralPath $dir -Filter '*.tmp-*' -Force -ErrorAction SilentlyContinue) }
function UtcText($value) {
    $t = ConvertTo-UsageGuardTime $value
    if ($null -eq $t) { return '<null>' }
    return $t.ToString('o', $Inv)
}

$origLocal = $env:LOCALAPPDATA
$origOptOut = $env:ARCHI_MAGIC_NO_USAGE_GUARD
try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null

    Assert-True 'core file exists' { Test-Path -LiteralPath $Core }
    if (Test-Path -LiteralPath $Core) {
        $dotOut = @(. $Core)
        Assert-True 'dot-source prints nothing' { $dotOut.Count -eq 0 } ("printed " + $dotOut.Count + " items")
    }

    # ---- Task 2: defaults ----
    $d = Get-UsageGuardDefaults
    Assert-Equal 'defaults: five-hour percent is 85' { $d.FiveHourPercent } 85
    Assert-Equal 'defaults: weekly percent is 90' { $d.WeeklyPercent } 90
    Assert-Equal 'defaults: check interval is 10' { $d.CheckIntervalMinutes } 10
    Assert-Equal 'defaults: resume buffer is 2' { $d.ResumeBufferMinutes } 2
    Assert-Equal 'defaults: in-session max is 60' { $d.InSessionMaxMinutes } 60

    # ---- Task 2: state path ----
    Assert-Equal 'path: override wins' { Get-UsageGuardStatePath 'C:\x\y.json' } 'C:\x\y.json'
    $env:LOCALAPPDATA = Join-Path $Root 'local'
    Assert-Equal 'path: default under LOCALAPPDATA' { Get-UsageGuardStatePath '' } (Join-Path $Root 'local\archi-magic\usage-guard.json')
    $env:LOCALAPPDATA = $null
    Assert-Equal 'path: no LOCALAPPDATA gives empty text' { Get-UsageGuardStatePath '' } ''
    $env:LOCALAPPDATA = $origLocal

    # ---- Time parsing: ISO text, Unix seconds ----
    # The expected value of a Unix time comes from FromUnixTimeSeconds, not from a hand calculation.
    # These cases must hold in any machine time zone.
    $unixSec = 1765627200
    $unixIso = [DateTimeOffset]::FromUnixTimeSeconds($unixSec).UtcDateTime.ToString('o', $Inv)
    Assert-Equal 'time: ISO text with Z is UTC' { UtcText '2026-12-13T10:00:00Z' } '2026-12-13T10:00:00.0000000Z'
    Assert-Equal 'time: ISO text with no Z and no offset is read as UTC' { UtcText '2026-12-13T10:00:00' } '2026-12-13T10:00:00.0000000Z'
    Assert-Equal 'time: ISO text with no Z and no offset has Kind Utc' { (ConvertTo-UsageGuardTime '2026-12-13T10:00:00').Kind } 'Utc'
    Assert-Equal 'time: ISO text with a -05:00 offset is converted to UTC' { UtcText '2026-12-13T10:00:00-05:00' } '2026-12-13T15:00:00.0000000Z'
    Assert-Equal 'time: ISO text with a +02:00 offset is converted to UTC' { UtcText '2026-12-13T10:00:00+02:00' } '2026-12-13T08:00:00.0000000Z'
    Assert-Equal 'time: ISO text with a fraction and no Z is UTC' { UtcText '2026-12-13T10:00:00.5' } '2026-12-13T10:00:00.5000000Z'
    Assert-Equal 'time: a date with no time is midnight UTC' { UtcText '2026-12-13' } '2026-12-13T00:00:00.0000000Z'
    Assert-Equal 'time: a [datetime] with Kind Utc is kept' { UtcText ([datetime]::SpecifyKind($T0, [DateTimeKind]::Utc)) } (Iso $T0)
    Assert-Equal 'time: a [datetime] with Kind Unspecified is read as UTC' { UtcText ([datetime]::SpecifyKind($T0, [DateTimeKind]::Unspecified)) } (Iso $T0)
    Assert-Equal 'time: a [DateTimeOffset] is converted to UTC' { UtcText ([DateTimeOffset]::new(2026, 12, 13, 10, 0, 0, [TimeSpan]::FromHours(-5))) } '2026-12-13T15:00:00.0000000Z'
    Assert-Equal 'time: Unix seconds as text' { UtcText '1765627200' } $unixIso
    Assert-Equal 'time: Unix seconds as text with spaces around' { UtcText '  1765627200 ' } $unixIso
    Assert-Equal 'time: Unix seconds as [int]' { UtcText ([int]1765627200) } $unixIso
    Assert-Equal 'time: Unix seconds as [long]' { UtcText ([long]1765627200) } $unixIso
    Assert-Equal 'time: Unix seconds as [double]' { UtcText ([double]1765627200) } $unixIso
    Assert-Equal 'time: Unix seconds as text with a decimal part' { UtcText '1765627200.5' } $unixIso
    Assert-Equal 'time: Unix seconds as text with a zero decimal part' { UtcText '1765627200.0' } $unixIso
    Assert-Equal 'time: Unix seconds as [double] with a decimal part' { UtcText ([double]1765627200.5) } $unixIso
    Assert-Equal 'time: Unix seconds result has Kind Utc' { (ConvertTo-UsageGuardTime '1765627200').Kind } 'Utc'
    Assert-Equal 'time: 9 digits is a Unix time' { UtcText '100000000' } ([DateTimeOffset]::FromUnixTimeSeconds(100000000).UtcDateTime.ToString('o', $Inv))
    Assert-Equal 'time: 11 digits is a Unix time' { UtcText '10000000000' } ([DateTimeOffset]::FromUnixTimeSeconds(10000000000).UtcDateTime.ToString('o', $Inv))
    Assert-Equal 'time: 8 digits as text is not a Unix time' { UtcText '20261213' } '<null>'
    Assert-Equal 'time: 8 digits as a number is not a Unix time' { UtcText ([int]20261213) } '<null>'
    Assert-Equal 'time: 12 digits as text is not a Unix time' { UtcText '100000000000' } '<null>'
    Assert-Equal 'time: 12 digits as a number is not a Unix time' { UtcText ([long]100000000000) } '<null>'
    Assert-Equal 'time: a negative number is not a Unix time' { UtcText ([long]-1765627200) } '<null>'
    Assert-Equal 'time: a negative number as text is not a Unix time' { UtcText '-1765627200' } '<null>'
    Assert-Equal 'time: garbage text gives null' { UtcText 'tomorrow-ish' } '<null>'
    Assert-Equal 'time: empty text gives null' { UtcText '' } '<null>'
    Assert-Equal 'time: white space gives null' { UtcText '   ' } '<null>'
    Assert-Equal 'time: null gives null' { UtcText $null } '<null>'
    Assert-Equal 'time: a boolean gives null' { UtcText $true } '<null>'
    Assert-Equal 'time: Format-UsageGuardTime of Unix seconds is an ISO text with Z' { Format-UsageGuardTime '1765627200' } $unixIso
    Assert-Equal 'time: Format-UsageGuardTime of ISO text with no Z ends with Z' { Format-UsageGuardTime '2026-12-13T10:00:00' } '2026-12-13T10:00:00.0000000Z'

    # ---- Task 2: read state ----
    $keys = @('enabled', 'thresholds', 'checkIntervalMinutes', 'lastCheck', 'lastNudge', 'readings', 'overage',
        'planStatus', 'planStatusAt', 'pausedUntil', 'resumeUnknown', 'wrapupAnnouncedAt', 'overageApproval',
        'noSourceSession', 'Unreadable')
    function Test-AllKeys($s, [bool]$withUnreadable = $true) {
        # Update-UsageGuardState returns a state with every key except Unreadable (only Read adds it).
        $names = @($s.PSObject.Properties | ForEach-Object { $_.Name })
        foreach ($k in $keys) {
            if ($k -eq 'Unreadable' -and -not $withUnreadable) { continue }
            if ($names -notcontains $k) { return $false }
        }
        return ($null -ne $s.thresholds -and $null -ne $s.readings -and $null -ne $s.overage -and $null -ne $s.overageApproval)
    }
    $s = Read-UsageGuardState (Join-Path $Root 'missing.json')
    Assert-True 'state: missing file gives empty state, not unreadable' { $s.Unreadable -eq $false -and $s.enabled -eq $true -and $null -eq $s.lastCheck -and $null -eq $s.pausedUntil }
    Assert-True 'state: empty state has every key' { Test-AllKeys $s }
    Assert-True 'state: empty state has no readings' { $null -eq $s.readings.fiveHour -and $null -eq $s.readings.weekly }
    Assert-Equal 'state: empty state resumeUnknown is false' { $s.resumeUnknown } $false
    $s = Read-UsageGuardState ''
    Assert-True 'state: empty path gives empty state' { $s.Unreadable -eq $false -and (Test-AllKeys $s) }

    $bad = Join-Path $Root 'bad.json'
    [IO.File]::WriteAllText($bad, 'not json {')
    $s = Read-UsageGuardState $bad
    Assert-True 'state: bad JSON gives empty state with Unreadable' { $s.Unreadable -eq $true -and (Test-AllKeys $s) -and $s.enabled -eq $true }
    $empty = Join-Path $Root 'empty.json'
    [IO.File]::WriteAllText($empty, '')
    Assert-Equal 'state: empty file is Unreadable' { (Read-UsageGuardState $empty).Unreadable } $true
    $arr = Join-Path $Root 'array.json'
    [IO.File]::WriteAllText($arr, '[1,2,3]')
    Assert-Equal 'state: JSON array is Unreadable' { (Read-UsageGuardState $arr).Unreadable } $true
    $num = Join-Path $Root 'number.json'
    [IO.File]::WriteAllText($num, '42')
    Assert-Equal 'state: JSON number is Unreadable' { (Read-UsageGuardState $num).Unreadable } $true
    Assert-True 'state: a folder in place of the file does not throw' { (Read-UsageGuardState $Root).Unreadable -eq $true }

    $s = New-TestState @{ enabled = $false }
    Assert-True 'state: partial file fills the other keys' { $s.enabled -eq $false -and (Test-AllKeys $s) -and $s.Unreadable -eq $false }
    $s = New-TestState @{ lastCheck = 'not a time'; pausedUntil = 5; readings = @{ fiveHour = @{ percent = 'abc'; resetsAt = (Iso (Plus 5)) } } }
    Assert-True 'state: bad time and bad percent become null' { $null -eq $s.lastCheck -and $null -eq $s.pausedUntil -and $null -eq $s.readings.fiveHour }
    $s = New-TestState @{ readings = @{ weekly = (New-Reading 91 (Plus 600)) }; lastNudge = '2026-12-13T09:55:00Z' }
    Assert-Equal 'state: time strings are kept as round-trip UTC' { $s.lastNudge } '2026-12-13T09:55:00.0000000Z'
    Assert-Equal 'state: reading percent is read' { $s.readings.weekly.percent } 91
    Assert-Equal 'state: reading source is read' { $s.readings.weekly.source } 'test'

    # ---- Task 2: save state ----
    $saveDir = Join-Path $Root 'deep\er'
    $savePath = Join-Path $saveDir 'usage-guard.json'
    $src = New-TestState @{ enabled = $true; lastCheck = (Iso $T0); readings = @{ fiveHour = (New-Reading 72.5 (Plus 90)) }
        overageApproval = @{ window = 'fiveHour'; windowResetsAt = (Iso (Plus 90)); approvedAt = (Iso $T0) }; noSourceSession = 'sess-1' }
    [void](Save-UsageGuardState $savePath $src)
    Assert-True 'save: creates the folder and the file' { Test-Path -LiteralPath $savePath }
    $bytes = [IO.File]::ReadAllBytes($savePath)
    Assert-True 'save: no BOM' { $bytes[0] -eq [byte][char]'{' } ("first byte " + $bytes[0])
    Assert-True 'save: ASCII only' { -not (@($bytes | Where-Object { $_ -gt 127 }).Count) }
    $back = Read-UsageGuardState $savePath
    Assert-True 'save: round trip keeps readings and times' { $back.readings.fiveHour.percent -eq 72.5 -and $back.lastCheck -eq $src.lastCheck -and $back.readings.fiveHour.resetsAt -eq $src.readings.fiveHour.resetsAt }
    Assert-True 'save: round trip keeps approval and session' { $back.overageApproval.window -eq 'fiveHour' -and $back.noSourceSession -eq 'sess-1' }
    Assert-True 'save: Unreadable is not written' { -not ([IO.File]::ReadAllText($savePath) -match 'Unreadable') }
    Assert-True 'save: empty path does nothing and does not throw' { [void](Save-UsageGuardState '' $src); $true }
    Assert-Equal 'save: empty path returns false (wrote nothing)' { Save-UsageGuardState '' $src } $false

    # ---- Save: atomic write, no temp file left, an unreadable file is not overwritten ----
    $atomDir = Join-Path $Root 'atomic'
    $atomPath = Join-Path $atomDir 'usage-guard.json'
    $ret = Save-Try $atomPath $src
    Assert-Equal 'save: a missing file is created, returns true' { $ret } $true
    Assert-True 'save: the created file reads back' { (Read-UsageGuardState $atomPath).readings.fiveHour.percent -eq 72.5 }
    Assert-Equal 'save: no temp file is left after a save' { (Get-TempFiles $atomDir).Count } 0
    $newer = New-TestState @{ enabled = $true; lastCheck = (Iso (Plus 7)); readings = @{ fiveHour = (New-Reading 11 (Plus 90)) } }
    $ret = Save-Try $atomPath $newer
    Assert-Equal 'save: over a valid file returns true' { $ret } $true
    $back = Read-UsageGuardState $atomPath
    Assert-True 'save: over a valid file replaces its content' { $back.readings.fiveHour.percent -eq 11 -and $back.lastCheck -eq (Iso (Plus 7)) -and $null -eq $back.noSourceSession }
    Assert-Equal 'save: no temp file is left after a replace' { (Get-TempFiles $atomDir).Count } 0
    Assert-Equal 'save: the folder holds only the state file' { @(Get-ChildItem -LiteralPath $atomDir -Force).Count } 1
    $bytes = [IO.File]::ReadAllBytes($atomPath)
    Assert-True 'save: the replaced file has no BOM' { $bytes[0] -eq [byte][char]'{' }

    $unreadableCases = [ordered]@{
        'not JSON'           = 'not json {'
        'empty'              = ''
        'white space only'   = "  `r`n  "
        'a JSON array'       = '[1,2,3]'
        'a JSON number'      = '42'
    }
    $caseNo = 0
    foreach ($label in $unreadableCases.Keys) {
        $caseNo++
        $uDir = Join-Path $Root ("unreadable-$caseNo")
        New-Item -ItemType Directory -Force $uDir | Out-Null
        $uPath = Join-Path $uDir 'usage-guard.json'
        [IO.File]::WriteAllText($uPath, $unreadableCases[$label], (New-Object Text.UTF8Encoding $false))
        $before = Get-Bytes $uPath
        $ret = Save-Try $uPath $src
        Assert-Equal "save: an unreadable file ($label) is skipped, returns false" { $ret } $false
        Assert-Equal "save: an unreadable file ($label) keeps its exact bytes" { Get-Bytes $uPath } $before
        Assert-Equal "save: an unreadable file ($label) leaves no temp file" { (Get-TempFiles $uDir).Count } 0
        $ret = Save-Try $uPath $src -Force
        Assert-Equal "save: -Force over an unreadable file ($label) returns true" { $ret } $true
        Assert-True "save: -Force over an unreadable file ($label) writes a readable state" { $r2 = Read-UsageGuardState $uPath; $r2.Unreadable -eq $false -and $r2.readings.fiveHour.percent -eq 72.5 }
        Assert-Equal "save: -Force over an unreadable file ($label) leaves no temp file" { (Get-TempFiles $uDir).Count } 0
    }

    $missDir = Join-Path $Root 'missing-with-force'
    Assert-Equal 'save: -Force with a missing file creates it, returns true' { Save-UsageGuardState (Join-Path $missDir 'usage-guard.json') $src -Force } $true
    Assert-True 'save: -Force with a missing file wrote a readable state' { (Read-UsageGuardState (Join-Path $missDir 'usage-guard.json')).readings.fiveHour.percent -eq 72.5 }

    # A target that is a folder: without -Force it is skipped (false). With -Force the write fails and the error is thrown.
    $dirHost = Join-Path $Root 'target-is-folder'
    $dirTarget = Join-Path $dirHost 'usage-guard.json'
    New-Item -ItemType Directory -Force $dirTarget | Out-Null
    Assert-Equal 'save: a target that is a folder is skipped, returns false' { Save-UsageGuardState $dirTarget $src } $false
    Assert-Equal 'save: a target that is a folder, no temp file left (no -Force)' { (Get-TempFiles $dirHost).Count } 0
    $threw = $false
    try { [void](Save-UsageGuardState $dirTarget $src -Force) } catch { $threw = ($_.FullyQualifiedErrorId -notmatch "ParameterNotFound|ParameterBinding") }
    Assert-Equal 'save: -Force on a target that is a folder throws a catchable error' { $threw } $true
    Assert-Equal 'save: a failed write leaves no temp file' { (Get-TempFiles $dirHost).Count } 0
    Assert-True 'save: a failed write leaves the folder in place' { Test-Path -LiteralPath $dirTarget -PathType Container }
    # A parent that cannot be created (a file is in the way): the error is thrown, nothing is left.
    $blocker = Join-Path $Root 'blocker.txt'
    [IO.File]::WriteAllText($blocker, 'x')
    $threw = $false
    try { [void](Save-UsageGuardState (Join-Path $blocker 'sub\usage-guard.json') $src) } catch { $threw = $true }
    Assert-Equal 'save: a parent that cannot be created throws a catchable error' { $threw } $true
    Assert-Equal 'save: the function returns only the boolean (no stray output)' { @(Save-UsageGuardState (Join-Path $Root 'one-output\usage-guard.json') $src).Count } 1

    # ---- Task 2: config ----
    $c = Get-UsageGuardConfig (New-TestState @{})
    Assert-True 'config: empty state gives defaults' { $c.Enabled -eq $true -and $c.FiveHourPercent -eq 85 -and $c.WeeklyPercent -eq 90 -and $c.CheckIntervalMinutes -eq 10 }
    Assert-True 'config: null state gives defaults' { (Get-UsageGuardConfig $null).FiveHourPercent -eq 85 }
    $c = Get-UsageGuardConfig (New-TestState @{ thresholds = @{ fiveHour = 70; weekly = 95 }; checkIntervalMinutes = 5 })
    Assert-True 'config: good state values win' { $c.FiveHourPercent -eq 70 -and $c.WeeklyPercent -eq 95 -and $c.CheckIntervalMinutes -eq 5 }
    $c = Get-UsageGuardConfig (New-TestState @{ thresholds = @{ fiveHour = 'abc'; weekly = 'abc' }; checkIntervalMinutes = 'abc' })
    Assert-True 'config: text values fall back' { $c.FiveHourPercent -eq 85 -and $c.WeeklyPercent -eq 90 -and $c.CheckIntervalMinutes -eq 10 }
    $c = Get-UsageGuardConfig (New-TestState @{ thresholds = @{ fiveHour = 0; weekly = 150 }; checkIntervalMinutes = 0 })
    Assert-True 'config: 0 and 150 fall back' { $c.FiveHourPercent -eq 85 -and $c.WeeklyPercent -eq 90 -and $c.CheckIntervalMinutes -eq 10 }
    $c = Get-UsageGuardConfig (New-TestState @{ thresholds = @{ fiveHour = -5; weekly = 100.5 }; checkIntervalMinutes = 1441 })
    Assert-True 'config: negative, above 100 and interval above 1440 fall back' { $c.FiveHourPercent -eq 85 -and $c.WeeklyPercent -eq 90 -and $c.CheckIntervalMinutes -eq 10 }
    $c = Get-UsageGuardConfig (New-TestState @{ thresholds = @{ fiveHour = 1; weekly = 100 }; checkIntervalMinutes = 1440 })
    Assert-True 'config: edges 1, 100 and 1440 are valid' { $c.FiveHourPercent -eq 1 -and $c.WeeklyPercent -eq 100 -and $c.CheckIntervalMinutes -eq 1440 }
    $c = Get-UsageGuardConfig (New-TestState @{ thresholds = @{ fiveHour = $true; weekly = @(1, 2) } })
    Assert-True 'config: boolean and list values fall back' { $c.FiveHourPercent -eq 85 -and $c.WeeklyPercent -eq 90 }
    $c = Get-UsageGuardConfig (New-TestState @{ thresholds = @{ fiveHour = 'abc'; weekly = 80 } })
    Assert-True 'config: one bad value does not spoil the other' { $c.FiveHourPercent -eq 85 -and $c.WeeklyPercent -eq 80 }
    Assert-Equal 'config: state enabled false disables' { (Get-UsageGuardConfig (New-TestState @{ enabled = $false })).Enabled } $false
    Assert-Equal 'config: bad file keeps it enabled with defaults' { (Get-UsageGuardConfig (Read-UsageGuardState $bad)).Enabled } $true
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '1'
    Assert-Equal 'config: env opt-out disables' { (Get-UsageGuardConfig (New-TestState @{ enabled = $true })).Enabled } $false
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '0'
    Assert-Equal 'config: env value 0 does not disable' { (Get-UsageGuardConfig (New-TestState @{})).Enabled } $true
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null

    # ---- Task 2: effective reading ----
    Assert-True 'effective: no reading gives null' { $null -eq (Get-EffectiveReading $null $T0) }
    Assert-True 'effective: resetsAt equal to now is expired' { $null -eq (Get-EffectiveReading (New-Reading 99 $T0) $T0) }
    Assert-True 'effective: resetsAt in the past is expired' { $null -eq (Get-EffectiveReading (New-Reading 99 (Plus -30)) $T0) }
    Assert-True 'effective: resetsAt 1 s ahead is kept' { $null -ne (Get-EffectiveReading (New-Reading 99 $T0.AddSeconds(1)) $T0) }
    Assert-True 'effective: no resetsAt is kept' { $null -ne (Get-EffectiveReading (New-Reading 90 $null) $T0) }
    Assert-True 'effective: reading with no percent gives null' { $null -eq (Get-EffectiveReading @{ percent = $null; resetsAt = $null } $T0) }
    # A reading with no resetsAt goes stale: 5 hours for fiveHour (and for an empty or unknown window), 7 days for weekly.
    Assert-True 'effective: fiveHour, no resetsAt, recorded 4 h 59 min ago is kept' { $null -ne (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -299)) $T0 'fiveHour') }
    Assert-True 'effective: fiveHour, no resetsAt, recorded 5 h ago is stale' { $null -eq (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -300)) $T0 'fiveHour') }
    Assert-True 'effective: fiveHour, no resetsAt, recorded 6 h ago is stale' { $null -eq (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -360)) $T0 'fiveHour') }
    Assert-True 'effective: no window name, no resetsAt, recorded 4 h 59 min ago is kept' { $null -ne (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -299)) $T0) }
    Assert-True 'effective: no window name, no resetsAt, recorded 5 h ago is stale' { $null -eq (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -300)) $T0) }
    Assert-True 'effective: empty window name, no resetsAt, recorded 5 h ago is stale' { $null -eq (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -300)) $T0 '') }
    Assert-True 'effective: unknown window name, no resetsAt, recorded 5 h ago is stale' { $null -eq (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -300)) $T0 'daily') }
    Assert-True 'effective: unknown window name, no resetsAt, recorded 4 h 59 min ago is kept' { $null -ne (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -299)) $T0 'daily') }
    Assert-True 'effective: weekly, no resetsAt, recorded 6 days ago is kept' { $null -ne (Get-EffectiveReading (New-ReadingAt 90 $null $T0.AddDays(-6)) $T0 'weekly') }
    Assert-True 'effective: weekly, no resetsAt, recorded 7 days less 1 min ago is kept' { $null -ne (Get-EffectiveReading (New-ReadingAt 90 $null $T0.AddDays(-7).AddMinutes(1)) $T0 'weekly') }
    Assert-True 'effective: weekly, no resetsAt, recorded 7 days ago is stale' { $null -eq (Get-EffectiveReading (New-ReadingAt 90 $null $T0.AddDays(-7)) $T0 'weekly') }
    Assert-True 'effective: weekly, no resetsAt, recorded 5 h ago is kept (the 5 h rule is for fiveHour only)' { $null -ne (Get-EffectiveReading (New-ReadingAt 90 $null (Plus -300)) $T0 'weekly') }
    Assert-True 'effective: no resetsAt and no recordedAt is kept, whatever the window' { ($null -ne (Get-EffectiveReading (New-ReadingAt 90 $null $null) $T0 'fiveHour')) -and ($null -ne (Get-EffectiveReading (New-ReadingAt 90 $null $null) $T0 'weekly')) -and ($null -ne (Get-EffectiveReading (New-ReadingAt 90 $null $null) $T0)) }
    Assert-True 'effective: a known resetsAt in the future is kept, however old the reading' { $null -ne (Get-EffectiveReading (New-ReadingAt 90 (Plus 60) $T0.AddDays(-30)) $T0 'fiveHour') }
    Assert-True 'effective: a known resetsAt in the past is still expired' { $null -eq (Get-EffectiveReading (New-ReadingAt 90 (Plus -1) (Plus -2)) $T0 'weekly') }
    Assert-True 'effective: a recordedAt in the future does not make a reading stale' { $null -ne (Get-EffectiveReading (New-ReadingAt 90 $null (Plus 30)) $T0 'fiveHour') }

    # ---- Task 2: check due ----
    Assert-Equal 'check due: first run with neither time is due' { Test-UsageCheckDue (New-TestState @{}) $T0 } $true
    Assert-Equal 'check due: 9 min after lastCheck is not due' { Test-UsageCheckDue (New-TestState @{ lastCheck = (Iso (Plus -9)) }) $T0 } $false
    Assert-Equal 'check due: 10 min after lastCheck is due' { Test-UsageCheckDue (New-TestState @{ lastCheck = (Iso (Plus -10)) }) $T0 } $true
    Assert-Equal 'check due: lastNudge 3 min ago blocks it' { Test-UsageCheckDue (New-TestState @{ lastCheck = (Iso (Plus -30)); lastNudge = (Iso (Plus -3)) }) $T0 } $false
    Assert-Equal 'check due: lastCheck 1 min ago beats an old lastNudge' { Test-UsageCheckDue (New-TestState @{ lastCheck = (Iso (Plus -1)); lastNudge = (Iso (Plus -60)) }) $T0 } $false
    Assert-Equal 'check due: only an old lastNudge is due' { Test-UsageCheckDue (New-TestState @{ lastNudge = (Iso (Plus -11)) }) $T0 } $true
    Assert-Equal 'check due: state interval 30 holds at 20 min' { Test-UsageCheckDue (New-TestState @{ checkIntervalMinutes = 30; lastCheck = (Iso (Plus -20)) }) $T0 } $false
    Assert-Equal 'check due: state interval 30 is due at 30 min' { Test-UsageCheckDue (New-TestState @{ checkIntervalMinutes = 30; lastCheck = (Iso (Plus -30)) }) $T0 } $true
    Assert-Equal 'check due: bad interval text uses 10' { Test-UsageCheckDue (New-TestState @{ checkIntervalMinutes = 'abc'; lastCheck = (Iso (Plus -10)) }) $T0 } $true
    Assert-Equal 'check due: unreadable lastCheck counts as first run' { Test-UsageCheckDue (New-TestState @{ lastCheck = 'xyz' }) $T0 } $true
    Assert-Equal 'check due: unreadable state file is due' { Test-UsageCheckDue (Read-UsageGuardState $bad) $T0 } $true

    # ---- Task 2: over threshold ----
    Assert-Equal 'over: five-hour 84 is not over' { Over (New-TestState @{ readings = @{ fiveHour = (New-Reading 84 (Plus 60)) } }) $T0 } ''
    Assert-Equal 'over: five-hour 85 is over' { Over (New-TestState @{ readings = @{ fiveHour = (New-Reading 85 (Plus 60)) } }) $T0 } 'fiveHour'
    Assert-Equal 'over: weekly 89 is not over' { Over (New-TestState @{ readings = @{ weekly = (New-Reading 89 (Plus 600)) } }) $T0 } ''
    Assert-Equal 'over: weekly 90 is over' { Over (New-TestState @{ readings = @{ weekly = (New-Reading 90 (Plus 600)) } }) $T0 } 'weekly'
    Assert-Equal 'over: weekly 89 stays out when five-hour is over' { Over (New-TestState @{ readings = @{ fiveHour = (New-Reading 85 (Plus 60)); weekly = (New-Reading 89 (Plus 600)) } }) $T0 } 'fiveHour'
    Assert-Equal 'over: two windows over, both named' { Over (New-TestState @{ readings = @{ fiveHour = (New-Reading 99 (Plus 60)); weekly = (New-Reading 95 (Plus 600)) } }) $T0 } 'fiveHour,weekly'
    Assert-Equal 'over: no readings gives an empty list' { @(Get-UsageOverWindows (New-TestState @{}) $T0).Count } 0
    Assert-Equal 'over: reading with resetsAt equal to now is expired' { Over (New-TestState @{ readings = @{ fiveHour = (New-Reading 99 $T0) } }) $T0 } ''
    Assert-Equal 'over: reading with resetsAt in the past is expired' { Over (New-TestState @{ readings = @{ fiveHour = (New-Reading 100 (Plus -1)); weekly = (New-Reading 100 (Plus -600)) } }) $T0 } ''
    Assert-Equal 'over: expired window does not hide a live one' { Over (New-TestState @{ readings = @{ fiveHour = (New-Reading 100 (Plus -1)); weekly = (New-Reading 92 (Plus 600)) } }) $T0 } 'weekly'
    Assert-Equal 'over: reading with no resetsAt at 90 percent counts' { Over (New-TestState @{ readings = @{ fiveHour = (New-Reading 90 $null) } }) $T0 } 'fiveHour'
    Assert-Equal 'over: weekly with no resetsAt at 90 percent counts' { Over (New-TestState @{ readings = @{ weekly = (New-Reading 90 $null) } }) $T0 } 'weekly'
    Assert-Equal 'over: fiveHour with no resetsAt recorded 4 h 59 min ago still counts' { Over (New-TestState @{ readings = @{ fiveHour = (New-ReadingAt 90 $null (Plus -299)) } }) $T0 } 'fiveHour'
    Assert-Equal 'over: fiveHour with no resetsAt recorded 5 h ago is stale, not over' { Over (New-TestState @{ readings = @{ fiveHour = (New-ReadingAt 90 $null (Plus -300)) } }) $T0 } ''
    Assert-Equal 'over: weekly with no resetsAt recorded 6 days ago still counts' { Over (New-TestState @{ readings = @{ weekly = (New-ReadingAt 95 $null $T0.AddDays(-6)) } }) $T0 } 'weekly'
    Assert-Equal 'over: weekly with no resetsAt recorded 7 days ago is stale, not over' { Over (New-TestState @{ readings = @{ weekly = (New-ReadingAt 95 $null $T0.AddDays(-7)) } }) $T0 } ''
    Assert-Equal 'over: a stale fiveHour reading does not hide a live weekly one' { Over (New-TestState @{ readings = @{ fiveHour = (New-ReadingAt 99 $null (Plus -400)); weekly = (New-ReadingAt 95 $null (Plus -400)) } }) $T0 } 'weekly'
    Assert-Equal 'over: a known resetsAt keeps an old reading over' { Over (New-TestState @{ readings = @{ fiveHour = (New-ReadingAt 90 (Plus 60) $T0.AddDays(-3)) } }) $T0 } 'fiveHour'
    Assert-Equal 'over: state thresholds are used' { Over (New-TestState @{ thresholds = @{ fiveHour = 70; weekly = 50 }; readings = @{ fiveHour = (New-Reading 75 (Plus 60)); weekly = (New-Reading 55 (Plus 600)) } }) $T0 } 'fiveHour,weekly'
    Assert-Equal 'over: bad thresholds fall back to 85 and 90' { Over (New-TestState @{ thresholds = @{ fiveHour = 'abc'; weekly = 150 }; readings = @{ fiveHour = (New-Reading 84 (Plus 60)); weekly = (New-Reading 89 (Plus 600)) } }) $T0 } ''
    Assert-Equal 'over: unreadable state file has no windows over' { Over (Read-UsageGuardState $bad) $T0 } ''

    # ---- Task 2: resume due ----
    Assert-Equal 'resume due: no pause is not due' { Test-UsageResumeDue (New-TestState @{}) $T0 } $false
    Assert-Equal 'resume due: pausedUntil 1 s ahead is not due' { Test-UsageResumeDue (New-TestState @{ pausedUntil = (Iso $T0.AddSeconds(1)) }) $T0 } $false
    Assert-Equal 'resume due: pausedUntil equal to now is due' { Test-UsageResumeDue (New-TestState @{ pausedUntil = (Iso $T0) }) $T0 } $true
    Assert-Equal 'resume due: pausedUntil in the past is due' { Test-UsageResumeDue (New-TestState @{ pausedUntil = (Iso (Plus -5)) }) $T0 } $true

    # ---- Task 2: overage approval ----
    function New-ApprovedState($window, $readingResets, $approvalResets) {
        $props = @{ readings = @{}; overageApproval = @{ window = $window; windowResetsAt = (Iso $approvalResets); approvedAt = (Iso (Plus -5)) } }
        $props.readings[$window] = (New-Reading 95 $readingResets)
        return (New-TestState $props)
    }
    Assert-Equal 'approval: valid inside the same five-hour window' { Test-OverageApprovalValid (New-ApprovedState 'fiveHour' (Plus 120) (Plus 120)) $T0 } $true
    Assert-Equal 'approval: valid inside the same weekly window' { Test-OverageApprovalValid (New-ApprovedState 'weekly' (Plus 3000) (Plus 3000)) $T0 } $true
    Assert-Equal 'approval: still valid 1 s before windowResetsAt' { Test-OverageApprovalValid (New-ApprovedState 'fiveHour' (Plus 120) (Plus 120)) (Plus 120).AddSeconds(-1) } $true
    Assert-Equal 'approval: invalid at windowResetsAt' { Test-OverageApprovalValid (New-ApprovedState 'fiveHour' (Plus 120) (Plus 120)) (Plus 120) } $false
    Assert-Equal 'approval: invalid after windowResetsAt' { Test-OverageApprovalValid (New-ApprovedState 'fiveHour' (Plus 120) (Plus 120)) (Plus 121) } $false
    Assert-Equal 'approval: invalid when the reading has a new resetsAt (new window)' { Test-OverageApprovalValid (New-ApprovedState 'fiveHour' (Plus 420) (Plus 120)) $T0 } $false
    Assert-Equal 'approval: invalid with no approval' { Test-OverageApprovalValid (New-TestState @{ readings = @{ fiveHour = (New-Reading 95 (Plus 120)) } }) $T0 } $false
    Assert-Equal 'approval: invalid for an unknown window name' { Test-OverageApprovalValid (New-ApprovedState 'daily' (Plus 120) (Plus 120)) $T0 } $false
    Assert-Equal 'approval: invalid when the reading has no resetsAt' { Test-OverageApprovalValid (New-ApprovedState 'fiveHour' $null (Plus 120)) $T0 } $false
    Assert-Equal 'approval: invalid when the approved window has no reading' { Test-OverageApprovalValid (New-TestState @{ readings = @{ weekly = (New-Reading 95 (Plus 120)) }; overageApproval = @{ window = 'fiveHour'; windowResetsAt = (Iso (Plus 120)); approvedAt = (Iso $T0) } }) $T0 } $false
    Assert-Equal 'approval: sub-second jitter in resetsAt is the same window' { Test-OverageApprovalValid (New-ApprovedState 'fiveHour' (Plus 120).AddMilliseconds(500) (Plus 120)) $T0 } $true
    Assert-Equal 'approval: unreadable state file has no approval' { Test-OverageApprovalValid (Read-UsageGuardState $bad) $T0 } $false

    # ---- Task 3: Update-UsageGuardState ----
    function Rec($state, [hashtable]$reading, $now = $null) {
        if ($null -eq $now) { $now = $T0 }
        return (Update-UsageGuardState $state $reading $now)
    }
    $blank = New-TestState @{}
    $u = Rec $blank @{ FiveHour = 72; FiveHourResetsAt = (Iso (Plus 200)); Weekly = 17; WeeklyResetsAt = (Plus 5000); Source = 'get_usage' }
    Assert-True 'record: both readings stored' { $u.readings.fiveHour.percent -eq 72 -and $u.readings.weekly.percent -eq 17 }
    Assert-Equal 'record: five-hour resetsAt stored as round-trip text' { $u.readings.fiveHour.resetsAt } (Iso (Plus 200))
    Assert-Equal 'record: weekly resetsAt from a datetime stored as text' { $u.readings.weekly.resetsAt } (Iso (Plus 5000))
    Assert-Equal 'record: source stored' { $u.readings.fiveHour.source } 'get_usage'
    Assert-Equal 'record: recordedAt is now' { $u.readings.weekly.recordedAt } (Iso $T0)
    Assert-Equal 'record: lastCheck is now' { $u.lastCheck } (Iso $T0)
    Assert-True 'record: below both thresholds sets no pause' { $null -eq $u.pausedUntil -and $u.resumeUnknown -eq $false -and $null -eq $u.wrapupAnnouncedAt }
    Assert-Equal 'record: planStatus is ok after a reading' { $u.planStatus } 'ok'
    Assert-True 'record: the input state is not changed' { $null -eq $blank.readings.fiveHour -and $null -eq $blank.lastCheck }
    Assert-True 'record: result has every state key' { Test-AllKeys $u $false }
    Assert-Equal 'record: a recorded state is not due for a check at once' { Test-UsageCheckDue $u $T0 } $false
    Assert-True 'record: bad percent text is ignored' { $x = Rec $blank @{ FiveHour = 'abc'; Weekly = $null }; $null -eq $x.readings.fiveHour -and $null -eq $x.readings.weekly -and $x.lastCheck -eq (Iso $T0) }
    Assert-True 'record: empty reading only sets lastCheck' { $x = Rec $blank @{}; $x.lastCheck -eq (Iso $T0) -and $null -eq $x.readings.fiveHour -and $null -eq $x.planStatus }
    Assert-True 'record: null reading does not throw' { $x = Update-UsageGuardState $blank $null $T0; $x.lastCheck -eq (Iso $T0) }
    Assert-True 'record: a reading with only one window keeps the other' { $x = Rec $u @{ FiveHour = 10; FiveHourResetsAt = (Iso (Plus 200)) }; $x.readings.fiveHour.percent -eq 10 -and $x.readings.weekly.percent -eq 17 }
    $x = Rec $blank @{ Overage = 12.5 }
    Assert-True 'record: overage percent stored with time' { $x.overage.percent -eq 12.5 -and $x.overage.recordedAt -eq (Iso $T0) }
    $x = Rec $blank @{ FiveHour = 75; FiveHourResetsAt = (Iso (Plus 200)) }
    Assert-Equal 'record: no pause at 75 with default thresholds' { $x.pausedUntil } $null
    $x = Rec (New-TestState @{ thresholds = @{ fiveHour = 70 } }) @{ FiveHour = 75; FiveHourResetsAt = (Iso (Plus 200)) }
    Assert-Equal 'record: state threshold 70 pauses at 75' { $x.pausedUntil } (Iso (Plus 202))

    # pause: one window, two windows
    $p = Rec $blank @{ FiveHour = 88; FiveHourResetsAt = (Iso (Plus 120)) }
    Assert-Equal 'pause: five-hour 88 pauses until resetsAt plus 2 min' { $p.pausedUntil } (Iso (Plus 122))
    Assert-Equal 'pause: a known reset time keeps resumeUnknown false' { $p.resumeUnknown } $false
    Assert-Equal 'pause: not due before the time' { Test-UsageResumeDue $p (Plus 121) } $false
    Assert-Equal 'pause: due at the time' { Test-UsageResumeDue $p (Plus 122) } $true
    $x = Rec $blank @{ FiveHour = 88; FiveHourResetsAt = (Iso (Plus 120)); Weekly = 92; WeeklyResetsAt = (Iso (Plus 3000)) }
    Assert-Equal 'pause: both over, the later weekly reset wins' { $x.pausedUntil } (Iso (Plus 3002))
    $x = Rec $blank @{ FiveHour = 88; FiveHourResetsAt = (Iso (Plus 400)); Weekly = 92; WeeklyResetsAt = (Iso (Plus 100)) }
    Assert-Equal 'pause: both over, the later five-hour reset wins' { $x.pausedUntil } (Iso (Plus 402))
    $x = Rec $blank @{ FiveHour = 88; FiveHourResetsAt = (Iso (Plus 120)); Weekly = 50; WeeklyResetsAt = (Iso (Plus 3000)) }
    Assert-Equal 'pause: a window under its threshold does not count' { $x.pausedUntil } (Iso (Plus 122))
    $x = Rec $blank @{ Weekly = 95; WeeklyResetsAt = (Iso (Plus 3000)) }
    Assert-Equal 'pause: weekly 95 alone pauses until the weekly reset' { $x.pausedUntil } (Iso (Plus 3002))
    # The caller picks the highest weekly window. The core stores the weekly reading it is given.
    $x = Rec (Rec $blank @{ Weekly = 95; WeeklyResetsAt = (Iso (Plus 3000)) }) @{ Weekly = 40; WeeklyResetsAt = (Iso (Plus 3000)) }
    Assert-True 'pause: the core stores the weekly value it is given' { $x.readings.weekly.percent -eq 40 -and $null -eq $x.pausedUntil }
    $x = Rec $blank @{ FiveHour = 99; FiveHourResetsAt = (Iso $T0); Weekly = 99; WeeklyResetsAt = (Iso (Plus -60)) }
    Assert-True 'pause: readings whose window already reset set no pause' { $null -eq $x.pausedUntil -and $x.resumeUnknown -eq $false }
    $x = Rec $blank @{ FiveHour = 99; FiveHourResetsAt = (Iso (Plus -1)); Weekly = 91; WeeklyResetsAt = (Iso (Plus 900)) }
    Assert-Equal 'pause: an expired window does not stretch the pause' { $x.pausedUntil } (Iso (Plus 902))

    # clear
    $paused = New-TestState @{ pausedUntil = (Iso (Plus 122)); wrapupAnnouncedAt = (Iso (Plus -5)); resumeUnknown = $true
        readings = @{ fiveHour = (New-Reading 88 (Plus 120)) } }
    $x = Rec $paused @{ FiveHour = 40; FiveHourResetsAt = (Iso (Plus 300)) }
    Assert-True 'clear: a later reading at 40 clears pause, wrap-up mark and resumeUnknown' { $null -eq $x.pausedUntil -and $null -eq $x.wrapupAnnouncedAt -and $x.resumeUnknown -eq $false }
    Assert-Equal 'clear: the new reading is stored' { $x.readings.fiveHour.percent } 40

    # resume that finds usage still high: new pause, mark kept (no new wrap-up nudge)
    $x = Rec $paused @{ FiveHour = 90; FiveHourResetsAt = (Iso (Plus 300)) } (Plus 123)
    Assert-Equal 'again: usage still high gives a new, later pause' { $x.pausedUntil } (Iso (Plus 302))
    Assert-Equal 'again: the wrap-up mark is kept, so no nudge loop' { $x.wrapupAnnouncedAt } (Iso (Plus -5))
    Assert-Equal 'again: the new pause is not due yet' { Test-UsageResumeDue $x (Plus 123) } $false

    # overage approval
    $approved = New-TestState @{ readings = @{ fiveHour = (New-Reading 92 (Plus 120)) }; wrapupAnnouncedAt = (Iso (Plus -5)); pausedUntil = (Iso (Plus 122))
        overageApproval = @{ window = 'fiveHour'; windowResetsAt = (Iso (Plus 120)); approvedAt = (Iso (Plus -3)) } }
    $x = Rec $approved @{ FiveHour = 93; FiveHourResetsAt = (Iso (Plus 120)) }
    Assert-True 'approval: over threshold with a valid approval sets no pause' { $null -eq $x.pausedUntil -and $null -eq $x.wrapupAnnouncedAt -and $x.resumeUnknown -eq $false }
    Assert-Equal 'approval: the approval is kept in the state' { $x.overageApproval.window } 'fiveHour'
    $x = Rec $approved @{ FiveHour = 93; FiveHourResetsAt = (Iso (Plus 420)) }
    Assert-Equal 'approval: a reading in a new window ignores the old approval' { $x.pausedUntil } (Iso (Plus 422))
    $x = Rec $approved @{ FiveHour = 93; FiveHourResetsAt = (Iso (Plus 120)) } (Plus 121)
    Assert-True 'approval: after the approved window the reading is expired, no pause' { $null -eq $x.pausedUntil }
    $x = Rec $approved @{ FiveHour = 93; FiveHourResetsAt = (Iso (Plus 600)) } (Plus 121)
    Assert-Equal 'approval: approval from an earlier window does not carry over' { $x.pausedUntil } (Iso (Plus 602))

    # one approval covers one window only
    $both = New-TestState @{ readings = @{ fiveHour = (New-Reading 92 (Plus 120)); weekly = (New-Reading 95 (Plus 3000)) }
        overageApproval = @{ window = 'weekly'; windowResetsAt = (Iso (Plus 3000)); approvedAt = (Iso (Plus -3)) } }
    $x = Rec $both @{ FiveHour = 92; FiveHourResetsAt = (Iso (Plus 120)); Weekly = 95; WeeklyResetsAt = (Iso (Plus 3000)) }
    Assert-Equal 'approval of weekly: the five-hour window still pauses until its own reset' { $x.pausedUntil } (Iso (Plus 122))
    $both = New-TestState @{ readings = @{ fiveHour = (New-Reading 92 (Plus 120)); weekly = (New-Reading 95 (Plus 3000)) }
        overageApproval = @{ window = 'fiveHour'; windowResetsAt = (Iso (Plus 120)); approvedAt = (Iso (Plus -3)) } }
    $x = Rec $both @{ FiveHour = 92; FiveHourResetsAt = (Iso (Plus 120)); Weekly = 95; WeeklyResetsAt = (Iso (Plus 3000)) }
    Assert-Equal 'approval of five-hour: the weekly window still pauses until its own reset' { $x.pausedUntil } (Iso (Plus 3002))

    # no resetsAt
    $x = Rec $blank @{ FiveHour = 90 }
    Assert-True 'no resetsAt: 90 percent gives no time and resumeUnknown' { $null -eq $x.pausedUntil -and $x.resumeUnknown -eq $true }
    Assert-Equal 'no resetsAt: the reading is stored with no resetsAt' { $x.readings.fiveHour.resetsAt } $null
    Assert-Equal 'no resetsAt: a stale pause time is cleared' { (Rec $paused @{ FiveHour = 90 }).pausedUntil } $null
    $x = Rec $blank @{ FiveHour = 88; FiveHourResetsAt = (Iso (Plus 120)); Weekly = 95 }
    Assert-True 'no resetsAt: one unknown over window makes the pause unknown' { $null -eq $x.pausedUntil -and $x.resumeUnknown -eq $true }
    Assert-Equal 'no resetsAt: the resume plan is notify' { (Get-ResumePlan $x $T0 @{ ResumeInSession = 'timer'; ResumeScheduled = 'task' } $null).Method } 'notify'
    $x = Rec (Rec $blank @{ FiveHour = 90 }) @{ FiveHour = 20 }
    Assert-Equal 'no resetsAt: a low reading clears resumeUnknown' { $x.resumeUnknown } $false
    # An unknown-reset pause goes stale with its reading: the next Update clears it.
    $unknownStale = New-TestState @{ resumeUnknown = $true; wrapupAnnouncedAt = (Iso (Plus -200)); readings = @{ fiveHour = (New-ReadingAt 90 $null (Plus -300)) } }
    $x = Rec $unknownStale @{}
    Assert-True 'stale: a fiveHour 90 percent reading with no resetsAt recorded 5 h ago clears the unknown pause' { $null -eq $x.pausedUntil -and $x.resumeUnknown -eq $false -and $null -eq $x.wrapupAnnouncedAt }
    $unknownFresh = New-TestState @{ resumeUnknown = $true; wrapupAnnouncedAt = (Iso (Plus -200)); readings = @{ fiveHour = (New-ReadingAt 90 $null (Plus -299)) } }
    $x = Rec $unknownFresh @{}
    Assert-True 'stale: the same reading recorded 4 h 59 min ago keeps the unknown pause' { $null -eq $x.pausedUntil -and $x.resumeUnknown -eq $true -and $null -ne $x.wrapupAnnouncedAt }
    $weeklyStale = New-TestState @{ resumeUnknown = $true; readings = @{ weekly = (New-ReadingAt 95 $null $T0.AddDays(-7)) } }
    Assert-Equal 'stale: a weekly reading with no resetsAt recorded 7 days ago clears the unknown pause' { (Rec $weeklyStale @{}).resumeUnknown } $false
    $weeklyFresh = New-TestState @{ resumeUnknown = $true; readings = @{ weekly = (New-ReadingAt 95 $null $T0.AddDays(-6)) } }
    Assert-Equal 'stale: a weekly reading with no resetsAt recorded 6 days ago keeps the unknown pause' { (Rec $weeklyFresh @{}).resumeUnknown } $true

    # plan status
    $x = Rec $paused @{ PlanStatus = 'not_applicable'; FiveHour = 99; FiveHourResetsAt = (Iso (Plus 120)) }
    Assert-True 'not_applicable: stores the status and clears the pause' { $x.planStatus -eq 'not_applicable' -and $x.planStatusAt -eq (Iso $T0) -and $null -eq $x.pausedUntil -and $null -eq $x.wrapupAnnouncedAt -and $x.resumeUnknown -eq $false }
    Assert-Equal 'not_applicable: a high reading on a clean state does not pause' { (Rec $blank @{ PlanStatus = 'not_applicable'; FiveHour = 99; FiveHourResetsAt = (Iso (Plus 120)) }).pausedUntil } $null
    Assert-Equal 'not_applicable: lastCheck is set' { $x.lastCheck } (Iso $T0)
    $x = Rec $paused @{ PlanStatus = 'unavailable'; FiveHour = 10; FiveHourResetsAt = (Iso (Plus 300)) }
    Assert-Equal 'unavailable: sets lastCheck' { $x.lastCheck } (Iso $T0)
    Assert-True 'unavailable: changes nothing else' { $x.pausedUntil -eq (Iso (Plus 122)) -and $x.readings.fiveHour.percent -eq 88 -and $null -eq $x.planStatus -and $x.wrapupAnnouncedAt -eq (Iso (Plus -5)) }
    $x = Rec (Rec $blank @{ PlanStatus = 'not_applicable' }) @{ FiveHour = 20; FiveHourResetsAt = (Iso (Plus 200)) } (Plus 10)
    Assert-True 'ok: a real reading after not_applicable sets planStatus ok' { $x.planStatus -eq 'ok' -and $x.planStatusAt -eq (Iso (Plus 10)) }
    Assert-Equal 'ok: PlanStatus ok is stored' { (Rec $blank @{ PlanStatus = 'ok' }).planStatus } 'ok'

    # the result can be saved and read back
    $savePath2 = Join-Path $Root 'after-update.json'
    $p = Rec $blank @{ FiveHour = 88; FiveHourResetsAt = (Iso (Plus 120)); Weekly = 30; WeeklyResetsAt = (Iso (Plus 3000)); Source = 'statusline'; Overage = 5 }
    [void](Save-UsageGuardState $savePath2 $p)
    $back = Read-UsageGuardState $savePath2
    Assert-True 'save: a recorded state survives a file round trip' { $back.pausedUntil -eq $p.pausedUntil -and $back.readings.weekly.percent -eq 30 -and $back.readings.fiveHour.source -eq 'statusline' -and $back.overage.percent -eq 5 -and $back.Unreadable -eq $false }

    # ---- Task 3: Get-ResumePlan ----
    # A fixed UTC-5 zone with no daylight saving time.
    $tz = [TimeZoneInfo]::CreateCustomTimeZone('UG-Test-UTC-5', [TimeSpan]::FromHours(-5), 'UG Test', 'UG Test')
    $desktop = @{ ResumeInSession = 'Set a one-shot timer with the cron line.'; ResumeScheduled = 'Create a one-time scheduled task.' }
    $cliOnly = @{ ResumeInSession = ''; ResumeScheduled = '' }
    function New-PausedState($until) { return (New-TestState @{ pausedUntil = (Iso $until) }) }

    $plan = Get-ResumePlan (New-PausedState (Plus 45)) $T0 $desktop $tz
    Assert-Equal 'plan: 45 min wait with the desktop adapter is in-session-timer' { $plan.Method } 'in-session-timer'
    Assert-Equal 'plan: FireAtUtc is the pause time' { $plan.FireAtUtc } (Plus 45)
    Assert-Equal 'plan: FireAtLocalIso has the local time and offset' { $plan.FireAtLocalIso } '2026-12-13T05:45:00-05:00'
    Assert-Equal 'plan: cron is the local time of FireAtUtc' { $plan.Cron } '45 5 13 12 *'
    Assert-True 'plan: cron fields follow the local time of FireAtUtc' {
        $loc = [TimeZoneInfo]::ConvertTimeFromUtc($plan.FireAtUtc, $tz)
        $plan.Cron -eq ("{0} {1} {2} {3} *" -f $loc.Minute, $loc.Hour, $loc.Day, $loc.Month)
    }
    Assert-Equal 'plan: FireAtUtc is a UTC datetime' { $plan.FireAtUtc.Kind } 'Utc'
    Assert-Equal 'plan: 60 min wait is still in-session-timer' { (Get-ResumePlan (New-PausedState (Plus 60)) $T0 $desktop $tz).Method } 'in-session-timer'
    $plan = Get-ResumePlan (New-PausedState (Plus 61)) $T0 $desktop $tz
    Assert-Equal 'plan: 61 min wait is scheduled-task' { $plan.Method } 'scheduled-task'
    Assert-True 'plan: scheduled-task FireAtLocalIso ends with -05:00' { $plan.FireAtLocalIso -match '-05:00$' } $plan.FireAtLocalIso
    Assert-Equal 'plan: scheduled-task local time is right' { $plan.FireAtLocalIso } '2026-12-13T06:01:00-05:00'
    Assert-Equal 'plan: scheduled-task cron is right' { $plan.Cron } '1 6 13 12 *'
    $plan = Get-ResumePlan (New-PausedState (Plus 30)) $T0 $cliOnly $tz
    Assert-Equal 'plan: CLI adapter with no options gives notify at 30 min' { $plan.Method } 'notify'
    Assert-Equal 'plan: CLI adapter with no options gives notify at 120 min' { (Get-ResumePlan (New-PausedState (Plus 120)) $T0 $cliOnly $tz).Method } 'notify'
    Assert-Equal 'plan: notify still gives the time to show' { $plan.FireAtLocalIso } '2026-12-13T05:30:00-05:00'
    Assert-Equal 'plan: adapter with only a scheduled option uses it at 30 min' { (Get-ResumePlan (New-PausedState (Plus 30)) $T0 @{ ResumeInSession = ''; ResumeScheduled = 'task' } $tz).Method } 'scheduled-task'
    Assert-Equal 'plan: adapter with only an in-session option gives notify at 120 min' { (Get-ResumePlan (New-PausedState (Plus 120)) $T0 @{ ResumeInSession = 'timer'; ResumeScheduled = '' } $tz).Method } 'notify'
    Assert-Equal 'plan: adapter keys that are missing count as empty' { (Get-ResumePlan (New-PausedState (Plus 30)) $T0 @{ Name = 'x' } $tz).Method } 'notify'
    Assert-Equal 'plan: null adapter gives notify' { (Get-ResumePlan (New-PausedState (Plus 30)) $T0 $null $tz).Method } 'notify'
    $plan = Get-ResumePlan (New-TestState @{}) $T0 $desktop $tz
    Assert-True 'plan: no pause time gives notify and empty fields' { $plan.Method -eq 'notify' -and $null -eq $plan.FireAtUtc -and $null -eq $plan.FireAtLocalIso -and $null -eq $plan.Cron }
    $plan = Get-ResumePlan (Rec $blank @{ FiveHour = 90 }) $T0 $desktop $tz
    Assert-True 'plan: resumeUnknown state gives notify' { $plan.Method -eq 'notify' -and $null -eq $plan.Cron }
    $plan = Get-ResumePlan (New-PausedState (Plus 45).AddSeconds(30)) $T0 $desktop $tz
    Assert-Equal 'plan: fire time rounds up to the next whole minute' { $plan.FireAtUtc } (Plus 46)
    Assert-Equal 'plan: the method uses the real wait, not the rounded one' { $plan.Method } 'in-session-timer'
    $plan = Get-ResumePlan (New-PausedState (Plus -5)) $T0 $desktop $tz
    Assert-Equal 'plan: a pause time in the past fires 1 min from now' { $plan.FireAtUtc } (Plus 1)
    Assert-Equal 'plan: a pause time in the past is in-session-timer' { $plan.Method } 'in-session-timer'
    # Day and month roll over in local time: 2027-01-01T05:10Z is 00:10 on 1 January at UTC-5.
    $now2 = [datetime]::Parse('2027-01-01T04:30:00Z', $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal)
    $plan = Get-ResumePlan (New-PausedState $now2.AddMinutes(40)) $now2 $desktop $tz
    Assert-Equal 'plan: cron uses the local day and month' { $plan.Cron } '10 0 1 1 *'
    Assert-Equal 'plan: local ISO crosses into the new year' { $plan.FireAtLocalIso } '2027-01-01T00:10:00-05:00'
    $plan = Get-ResumePlan (New-PausedState (Plus 30)) $T0 $desktop $null
    Assert-True 'plan: no time zone uses the local zone' { $plan.FireAtLocalIso -match '^\d{4}-\d\d-\d\dT\d\d:\d\d:00[+-]\d\d:\d\d$' } $plan.FireAtLocalIso
    $plan = Get-ResumePlan (Rec $blank @{ FiveHour = 88; FiveHourResetsAt = (Iso (Plus 120)) }) $T0 $desktop $tz
    Assert-True 'plan: a recorded 88 percent reading gives a scheduled task at 07:02 local' { $plan.Method -eq 'scheduled-task' -and $plan.FireAtLocalIso -eq '2026-12-13T07:02:00-05:00' } ($plan.Method + ' ' + $plan.FireAtLocalIso)

    # ---- Invoke-UsageGuardHook, ConvertTo-UsageGuardAsciiJson, Get-UsageGuardHookOutput, the -Adapter text ----
    # Fixed clock T0. Every case has its own state file in the temp folder.
    # Do not use the names $name, $test, $detail, $ok, $actual, $expected, $got, $err, $g or $e in a
    # test block: the Assert functions have local variables with these names.
    $guardTest = Join-Path $Root 'guard dir'
    $tzHook = [TimeZoneInfo]::CreateCustomTimeZone('UG-Hook-UTC-5', [TimeSpan]::FromHours(-5), 'UG Hook', 'UG Hook')
    $adSrc = @{ Name = 'claude-test'; HasUsageSource = $true; ReadUsage = 'Call the usage tool.'; ResumeInSession = ''; ResumeScheduled = ''; ResumeNotify = 'Tell the user.'; Hooks = @() }
    $adNone = @{ Name = 'codex'; HasUsageSource = $false; ReadUsage = 'Ask the user for the numbers.'; ResumeInSession = ''; ResumeScheduled = ''; ResumeNotify = 'Tell the user.'; Hooks = @() }
    $adCodexSrc = @{ Name = 'codex'; HasUsageSource = $true; ReadUsage = 'Call the usage tool.'; ResumeInSession = ''; ResumeScheduled = ''; ResumeNotify = 'Tell the user.'; Hooks = @() }
    $script:HookSeq = 0
    function New-HookPath { $script:HookSeq++; return (Join-Path $Root ("hook-" + $script:HookSeq + ".json")) }
    function Invoke-TestHook([string]$path, $adapter, $now, $reading = $null, [string]$sid = 's1', [string]$ev = 'UserPromptSubmit') {
        return (Invoke-UsageGuardHook -HookEvent $ev -SessionId $sid -Adapter $adapter -GuardDir $guardTest -StatePath $path -Now $now -Reading $reading -TimeZone $tzHook)
    }
    function Write-HookState([string]$path, $props) {
        [IO.File]::WriteAllText($path, ($props | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding $false))
    }
    function Get-HookPastProps {
        # Paused until 5 min before T0 (the reset time passed), wrap-up announced, last nudge 60 min ago.
        return @{
            lastCheck = (Iso (Plus -60)); lastNudge = (Iso (Plus -60)); wrapupAnnouncedAt = (Iso (Plus -90))
            pausedUntil = (Iso (Plus -5))
            readings = @{ fiveHour = (New-ReadingAt 90 (Plus -7) (Plus -60)) }
        }
    }
    $rdLow = @{ FiveHour = 40; FiveHourResetsAt = (Iso (Plus 200)); Weekly = 20; WeeklyResetsAt = (Iso (Plus 9000)); Source = 'test' }

    # (a) fresh state and a reading of 40 and 20 percent: none, the reading is saved, no nudge mark
    $hp = New-HookPath
    $h1 = Invoke-TestHook $hp $adSrc $T0 $rdLow
    Assert-Equal 'hook a: fresh state and a 40/20 reading gives none' { $h1.Action } 'none'
    Assert-Equal 'hook a: the nudge is empty' { $h1.Nudge } ''
    Assert-True 'hook a: the state file was written' { Test-Path -LiteralPath $hp }
    $sv = Read-UsageGuardState $hp
    Assert-True 'hook a: the state holds both readings and the source' { $sv.readings.fiveHour.percent -eq 40 -and $sv.readings.weekly.percent -eq 20 -and $sv.readings.fiveHour.source -eq 'test' }
    Assert-Equal 'hook a: lastCheck is now' { $sv.lastCheck } (Iso $T0)
    Assert-Equal 'hook a: no lastNudge' { $sv.lastNudge } $null
    Assert-True 'hook a: the result has Action, Reason and Nudge' { ($h1.PSObject.Properties.Name -join ',') -eq 'Action,Reason,Nudge' -and $h1.Reason.Length -gt 0 }

    # (b) a weekly reading of 90 percent with a future reset: wrapup, then none one minute later
    $hp = New-HookPath
    $rdWeekly = @{ FiveHour = 30; FiveHourResetsAt = (Iso (Plus 200)); Weekly = 90; WeeklyResetsAt = (Iso (Plus 3000)); Source = 'test' }
    $h1 = Invoke-TestHook $hp $adSrc $T0 $rdWeekly
    Assert-Equal 'hook b: weekly 90 percent gives wrapup' { $h1.Action } 'wrapup'
    Assert-True 'hook b: the nudge is the wrap-up text with the new reading' { $h1.Nudge -match 'Usage limit reached' -and $h1.Nudge.Contains('weekly 90%') } $h1.Nudge
    Assert-True 'hook b: the nudge shows the resume time in the given zone' { $h1.Nudge.Contains('2026-12-15T07:02-05:00') } $h1.Nudge
    $sv = Read-UsageGuardState $hp
    Assert-Equal 'hook b: wrapupAnnouncedAt is now' { $sv.wrapupAnnouncedAt } (Iso $T0)
    Assert-Equal 'hook b: lastNudge is now' { $sv.lastNudge } (Iso $T0)
    Assert-Equal 'hook b: pausedUntil is the reset time plus 2 minutes' { $sv.pausedUntil } (Iso (Plus 3002))
    Assert-Equal 'hook b: the weekly reading is saved' { $sv.readings.weekly.percent } 90
    $h2 = Invoke-TestHook $hp $adSrc (Plus 1) $rdWeekly
    Assert-Equal 'hook b: the same call 1 minute later gives none' { $h2.Action } 'none'
    Assert-Equal 'hook b: the second nudge is empty' { $h2.Nudge } ''
    $sv = Read-UsageGuardState $hp
    Assert-Equal 'hook b: the second call keeps lastNudge' { $sv.lastNudge } (Iso $T0)
    Assert-Equal 'hook b: the second call saves its reading (lastCheck moves)' { $sv.lastCheck } (Iso (Plus 1))
    Assert-Equal 'hook b: the pause is kept' { $sv.pausedUntil } (Iso (Plus 3002))

    # (c) D6 order: the reset time passed and the reading is low. The resume nudge uses the old state.
    $hp = New-HookPath
    Write-HookState $hp (Get-HookPastProps)
    $rdBack = @{ FiveHour = 10; FiveHourResetsAt = (Iso (Plus 290)); Weekly = 15; WeeklyResetsAt = (Iso (Plus 9000)); Source = 'test' }
    $h1 = Invoke-TestHook $hp $adSrc $T0 $rdBack
    Assert-Equal 'hook c: a due resume with a low reading gives resume (decided on the old state)' { $h1.Action } 'resume'
    Assert-True 'hook c: the nudge says the reset time passed' { $h1.Nudge -match 'Reset time passed' -and $h1.Nudge -match 'Read usage first' } $h1.Nudge
    $sv = Read-UsageGuardState $hp
    Assert-True 'hook c: the saved state has the new reading' { $sv.readings.fiveHour.percent -eq 10 -and $sv.readings.weekly.percent -eq 15 }
    Assert-Equal 'hook c: the pause is cleared' { $sv.pausedUntil } $null
    Assert-Equal 'hook c: the wrap-up mark is cleared' { $sv.wrapupAnnouncedAt } $null
    Assert-Equal 'hook c: lastNudge is now (the same state holds the reading and the nudge mark)' { $sv.lastNudge } (Iso $T0)
    Assert-Equal 'hook c: lastCheck is now' { $sv.lastCheck } (Iso $T0)
    $h2 = Invoke-TestHook $hp $adSrc (Plus 11) $rdBack
    Assert-Equal 'hook c: the same call 11 minutes later gives none' { $h2.Action } 'none'
    Assert-Equal 'hook c: the second nudge is empty' { $h2.Nudge } ''

    # (c2) the same order, but the reading is still high: resume now, then a new pause and no second wrap-up
    $hp = New-HookPath
    Write-HookState $hp (Get-HookPastProps)
    $rdHigh = @{ FiveHour = 92; FiveHourResetsAt = (Iso (Plus 120)); Weekly = 15; WeeklyResetsAt = (Iso (Plus 9000)); Source = 'test' }
    $h1 = Invoke-TestHook $hp $adSrc $T0 $rdHigh
    Assert-Equal 'hook c2: a due resume with a high reading still gives resume' { $h1.Action } 'resume'
    $sv = Read-UsageGuardState $hp
    Assert-Equal 'hook c2: the saved state has a new, later pause' { $sv.pausedUntil } (Iso (Plus 122))
    Assert-Equal 'hook c2: the wrap-up mark is kept' { $sv.wrapupAnnouncedAt } (Iso (Plus -90))
    Assert-Equal 'hook c2: lastNudge is now' { $sv.lastNudge } (Iso $T0)
    $h2 = Invoke-TestHook $hp $adSrc (Plus 11) $rdHigh
    Assert-Equal 'hook c2: 11 minutes later it is paused (no new wrap-up, no new resume)' { $h2.Action } 'paused'

    # (d) resume due and no reading: the resume nudge, the pause stays, lastNudge is set
    $hp = New-HookPath
    Write-HookState $hp (Get-HookPastProps)
    $h1 = Invoke-TestHook $hp $adSrc $T0
    Assert-Equal 'hook d: a due resume with no reading gives resume' { $h1.Action } 'resume'
    Assert-True 'hook d: the nudge says the reset time passed' { $h1.Nudge -match 'Reset time passed' } $h1.Nudge
    $sv = Read-UsageGuardState $hp
    Assert-Equal 'hook d: pausedUntil is unchanged' { $sv.pausedUntil } (Iso (Plus -5))
    Assert-Equal 'hook d: lastNudge is now' { $sv.lastNudge } (Iso $T0)
    Assert-Equal 'hook d: lastCheck is unchanged (nothing was read)' { $sv.lastCheck } (Iso (Plus -60))
    Assert-Equal 'hook d: the old reading is unchanged' { $sv.readings.fiveHour.percent } 90
    $h2 = Invoke-TestHook $hp $adSrc (Plus 1)
    Assert-Equal 'hook d: 1 minute later, UserPromptSubmit gives none (nudge gate)' { $h2.Action } 'none'
    $h3 = Invoke-TestHook $hp $adSrc (Plus 1) $null 's1' 'PreToolUse'
    Assert-Equal 'hook d: 1 minute later, PreToolUse gives resume (the event is passed on)' { $h3.Action } 'resume'

    # (e) a state file that cannot be read: skip, the file stays as it is
    $hp = New-HookPath
    [IO.File]::WriteAllText($hp, 'not json', (New-Object Text.UTF8Encoding $false))
    $before = Get-Bytes $hp
    $h1 = Invoke-TestHook $hp $adSrc $T0 $rdLow
    Assert-Equal 'hook e: unreadable state and a reading gives skip' { $h1.Action } 'skip'
    Assert-Equal 'hook e: the nudge is empty' { $h1.Nudge } ''
    Assert-Equal 'hook e: the file bytes are unchanged' { Get-Bytes $hp } $before
    $h2 = Invoke-TestHook $hp $adSrc $T0
    Assert-Equal 'hook e: unreadable state and no reading gives skip' { $h2.Action } 'skip'
    Assert-Equal 'hook e: the bytes are still unchanged' { Get-Bytes $hp } $before
    Assert-Equal 'hook e: no temp file is left' { (Get-TempFiles $Root).Count } 0
    $hp = New-HookPath
    [IO.File]::WriteAllText($hp, "   `r`n", (New-Object Text.UTF8Encoding $false))
    $before = Get-Bytes $hp
    $h1 = Invoke-TestHook $hp $adSrc $T0 $rdLow
    Assert-True 'hook e: a white-space file gives skip and stays as it is' { $h1.Action -eq 'skip' -and (Get-Bytes $hp) -ceq $before }
    $h1 = Invoke-TestHook '' $adSrc $T0 $rdLow
    Assert-Equal 'hook e: an empty state path gives skip' { $h1.Action } 'skip'
    Assert-Equal 'hook e: an empty state path gives an empty nudge' { $h1.Nudge } ''

    # (f) a save that cannot work: skip and no nudge
    $hp = New-HookPath
    New-Item -ItemType Directory -Force $hp | Out-Null
    $h1 = Invoke-TestHook $hp $adSrc $T0
    Assert-True 'hook f: the state path is a folder: skip and an empty nudge' { $h1.Action -eq 'skip' -and $h1.Nudge -eq '' }
    Assert-True 'hook f: the folder is still a folder' { Test-Path -LiteralPath $hp -PathType Container }
    $fileAsParent = Join-Path $Root 'i-am-a-file'
    [IO.File]::WriteAllText($fileAsParent, 'x', (New-Object Text.UTF8Encoding $false))
    $hp = Join-Path $fileAsParent 'state.json'
    $h1 = Invoke-TestHook $hp $adSrc $T0
    Assert-True 'hook f: the save throws (the parent is a file): skip and an empty nudge, no error' { $h1.Action -eq 'skip' -and $h1.Nudge -eq '' }
    $h2 = Invoke-TestHook $hp $adSrc $T0 $rdLow
    Assert-True 'hook f: the save throws and the action is none: still none, no error' { $h2.Action -eq 'none' -and $h2.Nudge -eq '' }

    # (g) no usage source: nosource once per session id
    $hp = New-HookPath
    $h1 = Invoke-TestHook $hp $adNone $T0 $null 's1'
    Assert-Equal 'hook g: no source, session s1: nosource' { $h1.Action } 'nosource'
    Assert-True 'hook g: the nudge says there is no usage source' { $h1.Nudge -match 'No usage source in this session' } $h1.Nudge
    $sv = Read-UsageGuardState $hp
    Assert-True 'hook g: the state has noSourceSession s1 and lastNudge' { $sv.noSourceSession -eq 's1' -and $sv.lastNudge -eq (Iso $T0) }
    $h2 = Invoke-TestHook $hp $adNone (Plus 11) $null 's1'
    Assert-True 'hook g: 11 minutes later, session s1: none and an empty nudge' { $h2.Action -eq 'none' -and $h2.Nudge -eq '' }
    $h3 = Invoke-TestHook $hp $adNone (Plus 11) $null 's2'
    Assert-Equal 'hook g: 11 minutes later, session s2: nosource' { $h3.Action } 'nosource'
    Assert-Equal 'hook g: the state has noSourceSession s2' { (Read-UsageGuardState $hp).noSourceSession } 's2'
    $h4 = Invoke-TestHook (New-HookPath) $adNone $T0 $null ''
    Assert-Equal 'hook g: no session id: none' { $h4.Action } 'none'

    # (h) a check is due and a usage source exists
    $hp = New-HookPath
    $h1 = Invoke-TestHook $hp $adSrc $T0
    Assert-Equal 'hook h: first run with a source: check' { $h1.Action } 'check'
    Assert-True 'hook h: the nudge asks for a usage check' { $h1.Nudge -match 'Usage check is due' -and $h1.Nudge.Contains('Call the usage tool.') } $h1.Nudge
    Assert-True 'hook h: the nudge has the -Record command line for a Claude adapter (no -Adapter)' { $h1.Nudge.Contains('-File "' + (Join-Path $guardTest 'usage-guard.ps1') + '" -Record ') -and -not $h1.Nudge.Contains('-Adapter') } $h1.Nudge
    Assert-Equal 'hook h: lastNudge is now' { (Read-UsageGuardState $hp).lastNudge } (Iso $T0)
    $h2 = Invoke-TestHook $hp $adSrc (Plus 3)
    Assert-Equal 'hook h: 3 minutes later: none' { $h2.Action } 'none'
    $h3 = Invoke-TestHook (New-HookPath) $adCodexSrc $T0
    Assert-True 'hook h: an adapter named codex gives a check nudge with -Adapter codex' { $h3.Action -eq 'check' -and $h3.Nudge.Contains(' -Source <tool> -Adapter codex') } $h3.Nudge
    $h5 = Invoke-TestHook (New-HookPath) $adSrc $T0 $rdWeekly
    Assert-True 'hook h: a Claude adapter with a wrap-up has -Status and no -Adapter' { $h5.Action -eq 'wrapup' -and $h5.Nudge.Contains('" -Status ') -and -not $h5.Nudge.Contains('-Adapter') } $h5.Nudge
    $h6 = Invoke-TestHook (New-HookPath) $adCodexSrc $T0 $rdWeekly
    Assert-True 'hook h: an adapter named codex gives a wrap-up with -Status -Adapter codex' { $h6.Action -eq 'wrapup' -and $h6.Nudge.Contains('" -Status -Adapter codex ') } $h6.Nudge
    $hp = New-HookPath
    $sv0 = ConvertTo-UsageGuardState @{ lastCheck = (Iso (Plus -30)) }
    [void](Save-UsageGuardState $hp $sv0)
    $h7 = Invoke-TestHook $hp $adSrc $T0 @{ PlanStatus = 'not_applicable' }
    Assert-True 'hook h: a not_applicable reading gives none and is saved' { $h7.Action -eq 'none' -and (Read-UsageGuardState $hp).planStatus -eq 'not_applicable' }
    $h8 = Invoke-TestHook (New-HookPath) $adSrc $T0 @{}
    Assert-Equal 'hook h: an empty reading counts as no reading (check is still due)' { $h8.Action } 'check'
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '1'
    $hp = New-HookPath
    $h9 = Invoke-TestHook $hp $adSrc $T0
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null
    Assert-True 'hook h: the env opt-out gives none and writes no file' { $h9.Action -eq 'none' -and $h9.Nudge -eq '' -and -not (Test-Path -LiteralPath $hp) }
    $out = @(Invoke-TestHook (New-HookPath) $adSrc $T0)
    Assert-True 'hook h: the call returns exactly one object and prints nothing else' { $out.Count -eq 1 }

    # (i) ConvertTo-UsageGuardAsciiJson
    $eAcute = [string][char]233
    # $bs is one back slash. The escape text is built from it, so no file line holds a back slash and a u escape.
    $bs = [string][char]92
    Assert-Equal 'ascii json: an e with acute (char 233) becomes the 4-digit escape u00e9' { ConvertTo-UsageGuardAsciiJson ('{"a":"caf' + $eAcute + '"}') } ('{"a":"caf' + $bs + 'u00e9"}')
    Assert-Equal 'ascii json: the hex digits are lower case' { ConvertTo-UsageGuardAsciiJson ([string][char]0x00C9) } ($bs + 'u00c9')
    Assert-Equal 'ascii json: a character with 4 hex digits' { ConvertTo-UsageGuardAsciiJson ([string][char]0x4E2D) } ($bs + 'u4e2d')
    Assert-Equal 'ascii json: a surrogate pair gives two escapes' { ConvertTo-UsageGuardAsciiJson ([string][char]0xD83D + [string][char]0xDE00) } ($bs + 'ud83d' + $bs + 'ude00')
    Assert-Equal 'ascii json: character 127 stays' { (ConvertTo-UsageGuardAsciiJson ([string][char]127)).Length } 1
    Assert-Equal 'ascii json: character 128 is escaped' { ConvertTo-UsageGuardAsciiJson ([string][char]128) } ($bs + 'u0080')
    Assert-Equal 'ascii json: ASCII text, quotes and back slashes stay' { ConvertTo-UsageGuardAsciiJson '{"a":"x\\y"}' } '{"a":"x\\y"}'
    Assert-Equal 'ascii json: an empty text gives an empty text' { ConvertTo-UsageGuardAsciiJson '' } ''
    Assert-Equal 'ascii json: null gives an empty text' { ConvertTo-UsageGuardAsciiJson $null } ''

    # (i) Get-UsageGuardHookOutput, style additionalContext
    $userLines = @{
        wrapup = 'archi-magic usage guard: a plan limit is over. Claude wraps up and plans the resume.'
        paused = 'archi-magic usage guard: work is paused until the reset.'
        resume = 'archi-magic usage guard: the reset time passed. Claude checks usage before it resumes.'
    }
    $hookScriptText = [IO.File]::ReadAllText((Join-Path (Split-Path -Parent $Core) 'adapters\claude-code-hook.ps1'))
    foreach ($act in @('wrapup', 'paused', 'resume')) {
        Assert-True "output ac: the $act user line is the same as in claude-code-hook.ps1" { $hookScriptText.Contains("'" + $userLines[$act] + "'") }
    }
    $nudgeText = 'Test nudge.'
    foreach ($act in @('wrapup', 'paused', 'resume', 'check', 'nosource')) {
        $res = [pscustomobject]@{ Action = $act; Reason = 'test'; Nudge = $nudgeText }
        $o = Get-UsageGuardHookOutput -Result $res -HookEvent 'UserPromptSubmit' -Style 'additionalContext'
        $oj = $null
        try { $oj = $o | ConvertFrom-Json -ErrorAction Stop } catch { }
        Assert-True "output ac $act : valid JSON with the event name and the nudge" { $null -ne $oj -and $oj.hookSpecificOutput.hookEventName -ceq 'UserPromptSubmit' -and $oj.hookSpecificOutput.additionalContext -ceq $nudgeText } $o
        if ($userLines.ContainsKey($act)) {
            Assert-True "output ac $act : has the fixed user line" { $oj.PSObject.Properties.Name -contains 'systemMessage' -and $oj.systemMessage -ceq $userLines[$act] } $o
        }
        else {
            Assert-True "output ac $act : has no user line" { -not ($oj.PSObject.Properties.Name -contains 'systemMessage') } $o
        }
        Assert-True "output ac $act : one line, ASCII only, no trailing white space" { $o -cnotmatch '[\r\n]' -and $o -cnotmatch '\s$' -and (Test-UsageGuardAscii $o) } $o
        Assert-True "output ac $act : no permissionDecision and no decision key" { $o -notmatch 'permissionDecision' -and $o -notmatch '"decision"' -and $o -notmatch '"block"' } $o
    }
    $res = [pscustomobject]@{ Action = 'check'; Reason = 'test'; Nudge = $nudgeText }
    Assert-Equal 'output ac: exact shape for check' { Get-UsageGuardHookOutput -Result $res -HookEvent 'PreToolUse' -Style 'additionalContext' } '{"hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":"Test nudge."}}'
    $res = [pscustomobject]@{ Action = 'wrapup'; Reason = 'test'; Nudge = $nudgeText }
    Assert-Equal 'output ac: exact shape for wrapup (systemMessage first)' { Get-UsageGuardHookOutput -Result $res -HookEvent 'UserPromptSubmit' -Style 'additionalContext' } ('{"systemMessage":"' + $userLines['wrapup'] + '","hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"Test nudge."}}')
    Assert-Equal 'output ac: the style is additionalContext when none is given' { Get-UsageGuardHookOutput -Result $res -HookEvent 'UserPromptSubmit' } (Get-UsageGuardHookOutput -Result $res -HookEvent 'UserPromptSubmit' -Style 'additionalContext')
    $res = [pscustomobject]@{ Action = 'check'; Reason = 'test'; Nudge = ('Say caf' + $eAcute + '.') }
    $o = Get-UsageGuardHookOutput -Result $res -HookEvent 'UserPromptSubmit' -Style 'additionalContext'
    Assert-True 'output ac: a nudge with char 233 gives ASCII output with the escape u00e9' { (Test-UsageGuardAscii $o) -and $o.Contains('Say caf' + $bs + 'u00e9.') } $o
    Assert-True 'output ac: the escaped text reads back as the original nudge' { ($o | ConvertFrom-Json).hookSpecificOutput.additionalContext -ceq ('Say caf' + $eAcute + '.') } $o
    # A real nudge has quotes, a back slash path and angle brackets. It must survive the JSON round trip.
    $h1 = Invoke-TestHook (New-HookPath) $adCodexSrc $T0
    $o = Get-UsageGuardHookOutput -Result $h1 -HookEvent 'UserPromptSubmit' -Style 'additionalContext'
    Assert-True 'output ac: a real check nudge reads back unchanged' { ($o | ConvertFrom-Json).hookSpecificOutput.additionalContext -ceq $h1.Nudge } $o
    $h1 = Invoke-TestHook (New-HookPath) $adSrc $T0 $rdWeekly
    $o = Get-UsageGuardHookOutput -Result $h1 -HookEvent 'UserPromptSubmit' -Style 'additionalContext'
    Assert-True 'output ac: a real wrapup result gives the wrap-up user line and its nudge' { $oj = $o | ConvertFrom-Json; $oj.systemMessage -ceq $userLines['wrapup'] -and $oj.hookSpecificOutput.additionalContext -ceq $h1.Nudge } $o

    # (i) Get-UsageGuardHookOutput, style injectSteps and the empty cases
    foreach ($act in @('wrapup', 'paused', 'resume', 'check', 'nosource')) {
        $res = [pscustomobject]@{ Action = $act; Reason = 'test'; Nudge = $nudgeText }
        $o = Get-UsageGuardHookOutput -Result $res -HookEvent 'SessionStart' -Style 'injectSteps'
        Assert-Equal "output is $act : exact shape, no user line" { $o } '{"injectSteps":[{"systemMessage":{"systemMessage":"Test nudge."}}]}'
        Assert-True "output is $act : no permissionDecision and no decision key" { $o -notmatch 'permissionDecision' -and $o -notmatch '"decision"' -and $o -notmatch 'systemMessage":"archi-magic' } $o
    }
    $res = [pscustomobject]@{ Action = 'check'; Reason = 'test'; Nudge = ('Say caf' + $eAcute + '.') }
    $o = Get-UsageGuardHookOutput -Result $res -HookEvent 'PreInvocation' -Style 'injectSteps'
    Assert-True 'output is: a nudge with char 233 gives ASCII output with the escape u00e9' { (Test-UsageGuardAscii $o) -and $o.Contains('Say caf' + $bs + 'u00e9.') } $o
    $oj = $o | ConvertFrom-Json
    Assert-True 'output is: parsed, injectSteps is a list with one step that holds the nudge' { @($oj.injectSteps).Count -eq 1 -and $oj.injectSteps[0].systemMessage.systemMessage -ceq ('Say caf' + $eAcute + '.') }
    Assert-Equal 'output is: the only top-level key is injectSteps' { ($oj.PSObject.Properties.Name -join ',') } 'injectSteps'
    $h1 = Invoke-TestHook (New-HookPath) $adCodexSrc $T0
    $o = Get-UsageGuardHookOutput -Result $h1 -HookEvent 'SessionStart' -Style 'injectSteps'
    Assert-True 'output is: a real nudge reads back unchanged' { ($o | ConvertFrom-Json).injectSteps[0].systemMessage.systemMessage -ceq $h1.Nudge } $o
    foreach ($styleName in @('additionalContext', 'injectSteps')) {
        $skipRes = [pscustomobject]@{ Action = 'skip'; Reason = 'test'; Nudge = '' }
        Assert-Equal "output $styleName : an empty Nudge gives an empty text" { Get-UsageGuardHookOutput -Result $skipRes -HookEvent 'SessionStart' -Style $styleName } ''
        Assert-Equal "output $styleName : a none result gives an empty text" { Get-UsageGuardHookOutput -Result ([pscustomobject]@{ Action = 'none'; Reason = 'test'; Nudge = '' }) -HookEvent 'SessionStart' -Style $styleName } ''
        Assert-Equal "output $styleName : a null result gives an empty text" { Get-UsageGuardHookOutput -Result $null -HookEvent 'SessionStart' -Style $styleName } ''
    }
    Assert-Equal 'output: an unknown style gives an empty text' { Get-UsageGuardHookOutput -Result ([pscustomobject]@{ Action = 'check'; Nudge = 'x' }) -HookEvent 'SessionStart' -Style 'other' } ''

    # (j) the -Adapter text in New-UsageGuardNudge
    # The expected nudge texts below are the texts of the PR 1 code. A Claude adapter must not change them.
    $emptyState = ConvertTo-UsageGuardState $null
    $rulesQ = '"' + (Join-Path $guardTest 'RULES.md') + '"'
    $guardQ = '"' + (Join-Path $guardTest 'usage-guard.ps1') + '"'
    $lineRecord = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ' + $guardQ + ' -Record -FiveHour <pct> -FiveHourResetsAt <iso> -Weekly <pct> -WeeklyResetsAt <iso> -Overage <pct> -Source <tool>'
    $lineStatus = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ' + $guardQ + ' -Status'
    $wantCheck = 'Usage check is due. Read it. Then run: ' + $lineRecord + ' Steps: ' + $rulesQ
    $wantWrap = 'Usage limit reached: 5-hour n/a, weekly n/a. Resume time is not known. Start no new worker. Tell running workers to stop at a safe point. Write the handoff note. Tell the user. For the resume plan, run: ' + $lineStatus + ' Steps: ' + $rulesQ
    $wantResume = 'Reset time passed. Read usage first. Read it. Then run: ' + $lineRecord + ' Resume only if both limits are below thresholds. Approved work only. Leave approvals to the user. Steps: ' + $rulesQ
    $dCheck = [pscustomobject]@{ Action = 'check' }
    $dWrap = [pscustomobject]@{ Action = 'wrapup' }
    $dResume = [pscustomobject]@{ Action = 'resume' }
    $dPaused = [pscustomobject]@{ Action = 'paused' }
    $dNosrc = [pscustomobject]@{ Action = 'nosource' }
    $noName = @{ ReadUsage = 'Read it.' }
    Assert-Equal 'nudge: an adapter with no Name, check text is as before (no -Adapter)' { New-UsageGuardNudge $dCheck $emptyState $noName $guardTest $tzHook } $wantCheck
    Assert-Equal 'nudge: an adapter with no Name, wrapup text is as before (no -Adapter)' { New-UsageGuardNudge $dWrap $emptyState $noName $guardTest $tzHook } $wantWrap
    Assert-Equal 'nudge: an adapter with no Name, resume text is as before (no -Adapter)' { New-UsageGuardNudge $dResume $emptyState $noName $guardTest $tzHook } $wantResume
    Assert-Equal 'nudge: a null adapter gives the text with no -Adapter' { New-UsageGuardNudge $dCheck $emptyState $null $guardTest $tzHook } ('Usage check is due. Then run: ' + $lineRecord + ' Steps: ' + $rulesQ)
    foreach ($claudeName in @('claude-cli', 'claude-desktop', 'Claude-Desktop', 'CLAUDE-X', 'claude-')) {
        $adC = @{ Name = $claudeName; ReadUsage = 'Read it.' }
        Assert-True "nudge: Claude adapter name '$claudeName' keeps check, wrapup and resume byte for byte" {
            (New-UsageGuardNudge $dCheck $emptyState $adC $guardTest $tzHook) -ceq $wantCheck -and
            (New-UsageGuardNudge $dWrap $emptyState $adC $guardTest $tzHook) -ceq $wantWrap -and
            (New-UsageGuardNudge $dResume $emptyState $adC $guardTest $tzHook) -ceq $wantResume
        }
    }
    foreach ($badName in @('x;y', 'two words', 'a"b', '-lead', '')) {
        $adB = @{ Name = $badName; ReadUsage = 'Read it.' }
        Assert-True "nudge: a Name that is not a plain name ('$badName') adds no -Adapter" { (New-UsageGuardNudge $dCheck $emptyState $adB $guardTest $tzHook) -ceq $wantCheck }
    }
    $adX = @{ Name = 'codex'; ReadUsage = 'Read it.' }
    Assert-Equal 'nudge: Name codex puts -Adapter codex at the end of the -Record line (check)' { New-UsageGuardNudge $dCheck $emptyState $adX $guardTest $tzHook } ('Usage check is due. Read it. Then run: ' + $lineRecord + ' -Adapter codex Steps: ' + $rulesQ)
    Assert-Equal 'nudge: Name codex puts -Adapter codex at the end of the -Status line (wrapup)' { New-UsageGuardNudge $dWrap $emptyState $adX $guardTest $tzHook } ($wantWrap.Replace(' Steps: ', ' -Adapter codex Steps: '))
    Assert-Equal 'nudge: Name codex puts -Adapter codex on the -Record line (resume)' { New-UsageGuardNudge $dResume $emptyState $adX $guardTest $tzHook } ($wantResume.Replace(' Resume only if', ' -Adapter codex Resume only if'))
    Assert-True 'nudge: Name codex, paused and nosource have no command line and no -Adapter' {
        -not (New-UsageGuardNudge $dPaused $emptyState $adX $guardTest $tzHook).Contains('-Adapter') -and
        -not (New-UsageGuardNudge $dNosrc $emptyState $adX $guardTest $tzHook).Contains('-Adapter')
    }
    Assert-True 'nudge: Name antigravity and cursor get -Adapter <name>' {
        (New-UsageGuardNudge $dCheck $emptyState @{ Name = 'antigravity'; ReadUsage = 'Read it.' } $guardTest $tzHook).Contains(' -Source <tool> -Adapter antigravity Steps:') -and
        (New-UsageGuardNudge $dCheck $emptyState @{ Name = 'cursor'; ReadUsage = 'Read it.' } $guardTest $tzHook).Contains(' -Source <tool> -Adapter cursor Steps:')
    }
    Assert-True 'nudge: Name claudex (no dash after claude) is not a Claude adapter name' { (New-UsageGuardNudge $dCheck $emptyState @{ Name = 'claudex'; ReadUsage = 'Read it.' } $guardTest $tzHook).Contains(' -Adapter claudex ') }
    $adPs = ConvertTo-UsageGuardState @{ readings = @{ fiveHour = (New-Reading 88 (Plus 120)) }; pausedUntil = (Iso (Plus 122)) }
    Assert-True 'nudge: the -Adapter text does not change the other words of a wrapup' {
        $plain = New-UsageGuardNudge $dWrap $adPs $noName $guardTest $tzHook
        $coded = New-UsageGuardNudge $dWrap $adPs $adX $guardTest $tzHook
        $coded.Replace(' -Adapter codex', '') -ceq $plain
    }
    Assert-True 'nudge: the word count grows by 2 for check, wrapup and resume (an adapter named codex)' {
        $plain = New-UsageGuardNudge $dCheck $emptyState $noName $guardTest $tzHook
        $coded = New-UsageGuardNudge $dCheck $emptyState $adX $guardTest $tzHook
        (Get-UsageGuardWordCount $coded -QuotedAsOne) -eq ((Get-UsageGuardWordCount $plain -QuotedAsOne) + 2)
    }
} catch {
    $script:Asserts++; $script:Fail++
    Write-Host ("FAIL test run stopped : " + $_.Exception.Message)
} finally {
    $env:LOCALAPPDATA = $origLocal
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $origOptOut
    try { Remove-Item -Recurse -Force $Root } catch { }
}
Write-Host ("{0} asserts, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL no asserts ran'; exit 1 }
exit [int]($script:Fail -gt 0)
