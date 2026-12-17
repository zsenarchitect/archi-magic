<#
.SYNOPSIS
  Tests for hooks/usage-guard/usage-guard.ps1 (the command line). Hermetic: temp
  state files, a fixed clock (-NowUtc), a fixed time zone (-TimeZoneId). The CLI runs
  in its own powershell.exe process, like the model runs it. No network, no real session.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-usage-guard-cli.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Cli = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\usage-guard\usage-guard.ps1'))
$GuardDir = Split-Path -Parent $Cli
$RulesPath = Join-Path $GuardDir 'RULES.md'
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-usage-guard-cli-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0; $script:Seq = 0
$Inv = [Globalization.CultureInfo]::InvariantCulture
$T0 = [datetime]::Parse('2026-12-13T10:00:00Z', $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal)
$Zone = 'Eastern Standard Time'    # UTC-5 on 13 December

function Plus([double]$minutes) { return $T0.AddMinutes($minutes) }
function Iso($when) { return ([datetime]$when).ToString('o', $Inv) }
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
    if (-not $err -and ([string]$got) -ceq ([string]$expected)) { Write-Host "PASS $name" }
    else {
        $script:Fail++
        if (-not $err) { $err = "expected '$expected' got '$got'" }
        Write-Host "FAIL $name : $err"
    }
}
function New-StatePath { $script:Seq++; return (Join-Path $Root ("state-$($script:Seq).json")) }
function Invoke-Cli([string]$state, [string[]]$cliArgs, $now = $T0, [string]$adapter = 'claude-desktop') {
    # Run the CLI in a new process with the fixed clock, zone and adapter.
    $all = @($cliArgs) + @('-StateFile', $state, '-NowUtc', (Iso $now), '-Adapter', $adapter, '-TimeZoneId', $Zone)
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Cli @all 2>&1 | Out-String } finally { $ErrorActionPreference = $old }
    $code = $LASTEXITCODE
    $text = $out.Trim()
    return @{ Code = $code; Out = $text; Lines = @($text -split "\r?\n" | Where-Object { $_ -ne '' }) }
}
function Get-StateJson([string]$p) {
    # The state file as an object, or null when the file is missing.
    if (-not (Test-Path -LiteralPath $p)) { return $null }
    return ([IO.File]::ReadAllText($p) | ConvertFrom-Json)
}
function Get-StateText([string]$p) {
    # The state file text, or an empty text when the file is missing (for a failure detail).
    if (-not (Test-Path -LiteralPath $p)) { return '' }
    return [IO.File]::ReadAllText($p)
}
function Get-Hash([string]$p) {
    # The bytes of a file as one text, or MISSING.
    if (-not (Test-Path -LiteralPath $p)) { return 'MISSING' }
    $b = [IO.File]::ReadAllBytes($p)
    $sha = [Security.Cryptography.SHA256]::Create()
    return ("{0}:{1}" -f $b.Length, ([BitConverter]::ToString($sha.ComputeHash($b)).Replace("-", "")))
}
function Test-Ascii([string]$text) {
    foreach ($c in $text.ToCharArray()) { if ([int]$c -gt 127) { return $false } }
    return $true
}

$origEntry = $env:CLAUDE_CODE_ENTRYPOINT
$origOptOut = $env:ARCHI_MAGIC_NO_USAGE_GUARD
try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:CLAUDE_CODE_ENTRYPOINT = $null
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null
    . (Join-Path $GuardDir 'usage-guard-core.ps1')
    $desk = Import-UsageGuardAdapter 'claude-desktop'
    $cliAd = Import-UsageGuardAdapter 'claude-cli'

    # ------------------------------------------------------------------
    # 1. Record: below the limits
    # ------------------------------------------------------------------
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '72', '-FiveHourResetsAt', (Iso (Plus 120)), '-Weekly', '17', '-WeeklyResetsAt', (Iso (Plus 6000)), '-Overage', '12', '-Source', 'get_usage')
    Assert-True 'record 72/17: exit 0' { $r.Code -eq 0 } "exit $($r.Code) out '$($r.Out)'"
    Assert-Equal 'record 72/17: line 1' { $r.Lines[0] } 'usage-guard: OK five-hour 72% weekly 17%'
    Assert-Equal 'record 72/17: one line only' { $r.Lines.Count } '1'
    $j = Get-StateJson $s
    Assert-True 'record 72/17: state has both readings' { $j.readings.fiveHour.percent -eq 72 -and $j.readings.weekly.percent -eq 17 } ([IO.File]::ReadAllText($s))
    Assert-True 'record 72/17: readings have the reset time and the source' { $j.readings.fiveHour.resetsAt -like '2026-12-13T12:00:00*' -and $j.readings.fiveHour.source -eq 'get_usage' } ([IO.File]::ReadAllText($s))
    Assert-True 'record 72/17: lastCheck = now' { $j.lastCheck -like '2026-12-13T10:00:00*' } $j.lastCheck
    Assert-True 'record 72/17: overage percent stored' { $j.overage.percent -eq 12 } ([IO.File]::ReadAllText($s))
    Assert-True 'record 72/17: no pause' { $null -eq $j.pausedUntil -and $null -eq $j.wrapupAnnouncedAt } ([IO.File]::ReadAllText($s))
    $bytes = [IO.File]::ReadAllBytes($s)
    Assert-Equal 'record 72/17: state file has no BOM' { $bytes[0] } ([int][char]'{')

    $r = Invoke-Cli $s @('-Record', '-FiveHour', '73.5%', '-FiveHourResetsAt', (Iso (Plus 120)))
    Assert-Equal 'record with a percent sign and a fraction: accepted' { $r.Lines[0] } 'usage-guard: OK five-hour 73.5% weekly 17%'

    # ------------------------------------------------------------------
    # 2. Record: over the 5-hour limit with a reset in 45 minutes (desktop adapter)
    # ------------------------------------------------------------------
    $s = New-StatePath
    $args88 = @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso (Plus 45)), '-Weekly', '30', '-WeeklyResetsAt', (Iso (Plus 6000)), '-Source', 'get_usage')
    $r = Invoke-Cli $s $args88
    Assert-True 'record 88: exit 0' { $r.Code -eq 0 } "exit $($r.Code) out '$($r.Out)'"
    Assert-Equal 'record 88: line 1' { $r.Lines[0] } 'usage-guard: WRAPUP five-hour 88% weekly 30%'
    Assert-Equal 'record 88: resume-at is the reset + 2 min in local time' { $r.Lines[1] } 'resume-at 2026-12-13T05:47:00-05:00'
    Assert-Equal 'record 88: method in-session-timer' { $r.Lines[2] } 'method in-session-timer'
    Assert-Equal 'record 88: the adapter in-session text' { $r.Lines[3] } $desk.ResumeInSession
    Assert-Equal 'record 88: cron line' { $r.Lines[4] } 'cron 47 5 13 12 *'
    Assert-Equal 'record 88: last line points at RULES.md' { $r.Lines[5] } ("Follow the wrap-up steps in " + $RulesPath)
    Assert-Equal 'record 88: six lines' { $r.Lines.Count } '6'
    $j = Get-StateJson $s
    Assert-True 'record 88: pausedUntil = reset + 2 min' { $j.pausedUntil -like '2026-12-13T10:47:00*' } $j.pausedUntil
    Assert-True 'record 88: wrapupAnnouncedAt = now' { $j.wrapupAnnouncedAt -like '2026-12-13T10:00:00*' } ([IO.File]::ReadAllText($s))
    $r2 = Invoke-Cli $s $args88
    Assert-Equal 'record 88 again: still WRAPUP' { $r2.Lines[0] } 'usage-guard: WRAPUP five-hour 88% weekly 30%'
    Assert-True 'record 88 again: still paused, same resume time' { (Get-StateJson $s).pausedUntil -like '2026-12-13T10:47:00*' } ([IO.File]::ReadAllText($s))

    # status while paused
    $r = Invoke-Cli $s @('-Status')
    $j = $null; try { $j = $r.Out | ConvertFrom-Json } catch { }
    Assert-True 'status while paused: one line of JSON' { $null -ne $j -and $r.Lines.Count -eq 1 } $r.Out
    Assert-Equal 'status while paused: action paused (wrap-up already announced)' { $j.action } 'paused'
    Assert-Equal 'status while paused: resumeDue false' { $j.resumeDue } 'False'
    Assert-Equal 'status while paused: plan method' { $j.resumePlan.method } 'in-session-timer'
    Assert-Equal 'status while paused: plan cron' { $j.resumePlan.cron } '47 5 13 12 *'
    Assert-Equal 'status while paused: plan resume time' { $j.resumePlan.fireAtLocalIso } '2026-12-13T05:47:00-05:00'
    Assert-Equal 'status while paused: five-hour percent' { $j.readings.fiveHour.percent } '88'
    Assert-Equal 'status while paused: pausedUntil' { ([datetime]::Parse($j.pausedUntil, $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal)).ToString('o', $Inv) } (Iso (Plus 47))
    $r = Invoke-Cli $s @('-Status') (Plus 48)
    $j = $r.Out | ConvertFrom-Json
    Assert-True 'status after the pause time: resumeDue true, action resume' { $j.resumeDue -eq $true -and $j.action -eq 'resume' } $r.Out

    # a reading of 40 after the pause clears it
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '40', '-FiveHourResetsAt', (Iso (Plus 120)), '-Weekly', '30', '-WeeklyResetsAt', (Iso (Plus 6000))) (Plus 50)
    Assert-Equal 'record 40 after a pause: OK' { $r.Lines[0] } 'usage-guard: OK five-hour 40% weekly 30%'
    $j = Get-StateJson $s
    Assert-True 'record 40 after a pause: pause and wrap-up mark cleared' { $null -eq $j.pausedUntil -and $null -eq $j.wrapupAnnouncedAt -and $j.resumeUnknown -eq $false } ([IO.File]::ReadAllText($s))

    # ------------------------------------------------------------------
    # 3. Resume methods
    # ------------------------------------------------------------------
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso (Plus 120)))
    Assert-Equal 'wait over 60 min, desktop: method scheduled-task' { $r.Lines[2] } 'method scheduled-task'
    Assert-Equal 'wait over 60 min, desktop: the scheduled text' { $r.Lines[3] } $desk.ResumeScheduled
    Assert-Equal 'wait over 60 min, desktop: resume-at with offset' { $r.Lines[1] } 'resume-at 2026-12-13T07:02:00-05:00'
    Assert-True 'wait over 60 min, desktop: no cron line' { -not ($r.Out -match '(?m)^cron ') } $r.Out
    Assert-Equal 'wait over 60 min, desktop: five lines' { $r.Lines.Count } '5'

    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso (Plus 120))) $T0 'claude-cli'
    Assert-Equal 'wait over 60 min, cli: method notify' { $r.Lines[2] } 'method notify'
    Assert-Equal 'wait over 60 min, cli: the notify text' { $r.Lines[3] } $cliAd.ResumeNotify
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso (Plus 30))) $T0 'claude-cli'
    Assert-Equal 'wait under 60 min, cli: method in-session-timer' { $r.Lines[2] } 'method in-session-timer'

    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-Weekly', '91', '-WeeklyResetsAt', (Iso (Plus 3000)))
    Assert-Equal 'weekly 91: WRAPUP (limit 90)' { $r.Lines[0] } 'usage-guard: WRAPUP five-hour n/a weekly 91%'
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-Weekly', '89', '-WeeklyResetsAt', (Iso (Plus 3000)))
    Assert-Equal 'weekly 89: OK' { $r.Lines[0] } 'usage-guard: OK five-hour n/a weekly 89%'

    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '90')
    Assert-Equal 'no reset time at 90: WRAPUP' { $r.Lines[0] } 'usage-guard: WRAPUP five-hour 90% weekly n/a'
    Assert-Equal 'no reset time at 90: resume-at unknown' { $r.Lines[1] } 'resume-at unknown'
    Assert-Equal 'no reset time at 90: method notify' { $r.Lines[2] } 'method notify'
    Assert-Equal 'no reset time at 90: the notify text' { $r.Lines[3] } $desk.ResumeNotify
    $j = Get-StateJson $s
    Assert-True 'no reset time at 90: resumeUnknown set, no pausedUntil, announced' { $j.resumeUnknown -eq $true -and $null -eq $j.pausedUntil -and $null -ne $j.wrapupAnnouncedAt } ([IO.File]::ReadAllText($s))

    # Reset time formats: -FiveHourResetsAt and -WeeklyResetsAt take an ISO 8601 text or Unix seconds.
    # A time with no Z and no offset is UTC. All of them go through ConvertTo-UsageGuardTime.
    $unixOf = { param($when) [DateTimeOffset]::new([datetime]::SpecifyKind($when, [DateTimeKind]::Utc)).ToUnixTimeSeconds() }
    $unix120 = & $unixOf (Plus 120)
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', "$unix120")
    Assert-Equal 'reset time as Unix seconds: WRAPUP' { $r.Lines[0] } 'usage-guard: WRAPUP five-hour 88% weekly n/a'
    Assert-Equal 'reset time as Unix seconds: resume-at is the reset + 2 min in local time' { $r.Lines[1] } 'resume-at 2026-12-13T07:02:00-05:00'
    $j = Get-StateJson $s
    Assert-True 'reset time as Unix seconds: stored as an ISO UTC time' { $j.readings.fiveHour.resetsAt -like '2026-12-13T12:00:00*' -and $j.pausedUntil -like '2026-12-13T12:02:00*' } (Get-StateText $s)
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-Weekly', '91', '-WeeklyResetsAt', ("$(& $unixOf (Plus 90))" + '.5'))
    Assert-Equal 'weekly reset time as Unix seconds with a decimal part: WRAPUP' { $r.Lines[0] } 'usage-guard: WRAPUP five-hour n/a weekly 91%'
    Assert-True 'weekly reset time as Unix seconds with a decimal part: stored' { (Get-StateJson $s).readings.weekly.resetsAt -like '2026-12-13T11:30:00*' } (Get-StateText $s)
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', '2026-12-13T12:00:00')
    Assert-True 'reset time with no Z and no offset is UTC' { $r.Lines[0] -like 'usage-guard: WRAPUP*' -and (Get-StateJson $s).readings.fiveHour.resetsAt -like '2026-12-13T12:00:00*Z' } (Get-StateText $s)
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', '2026-12-13T12:00:00-05:00')
    Assert-True 'reset time with an offset is converted to UTC' { (Get-StateJson $s).readings.fiveHour.resetsAt -like '2026-12-13T17:00:00*' } (Get-StateText $s)
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', '20261213')
    Assert-True 'reset time with 8 digits is not a Unix time: exit 1, one line' { $r.Code -eq 1 -and $r.Lines.Count -eq 1 -and -not (Test-Path -LiteralPath $s) } "exit $($r.Code) out '$($r.Out)'"

    # The window name goes to Get-EffectiveReading: a reading with no reset time goes stale
    # after 5 hours (fiveHour) or 7 days (weekly). Status shows only the readings that are still current.
    $s = New-StatePath
    [IO.File]::WriteAllText($s, ('{"readings":{"fiveHour":{"percent":90,"resetsAt":null,"source":"test","recordedAt":"' + (Iso (Plus -300)) + '"},"weekly":{"percent":50,"resetsAt":null,"source":"test","recordedAt":"' + (Iso (Plus -300)) + '"}}}'))
    $r = Invoke-Cli $s @('-Status')
    $j = $r.Out | ConvertFrom-Json
    Assert-True 'status: a fiveHour reading with no reset time recorded 5 h ago is stale, a weekly one is not' { $null -eq $j.readings.fiveHour -and $j.readings.weekly.percent -eq 50 } $r.Out
    $s = New-StatePath
    [IO.File]::WriteAllText($s, ('{"readings":{"fiveHour":{"percent":90,"resetsAt":null,"source":"test","recordedAt":"' + (Iso (Plus -299)) + '"},"weekly":{"percent":50,"resetsAt":null,"source":"test","recordedAt":"' + (Iso $T0.AddDays(-7)) + '"}}}'))
    $r = Invoke-Cli $s @('-Status')
    $j = $r.Out | ConvertFrom-Json
    Assert-True 'status: a fiveHour reading recorded 4 h 59 min ago is current, a weekly one recorded 7 days ago is stale' { $j.readings.fiveHour.percent -eq 90 -and $null -eq $j.readings.weekly } $r.Out
    $s = New-StatePath
    [IO.File]::WriteAllText($s, ('{"readings":{"fiveHour":{"percent":90,"resetsAt":null,"source":"test","recordedAt":"' + (Iso (Plus -299)) + '"}},"resumeUnknown":true,"wrapupAnnouncedAt":"' + (Iso (Plus -200)) + '","lastCheck":"' + (Iso (Plus -20)) + '"}'))
    $r = Invoke-Cli $s @('-Status')
    Assert-Equal 'status: an unknown-reset pause with a current reading and a check due: action check' { ($r.Out | ConvertFrom-Json).action } 'check'
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '20')
    Assert-Equal 'record at 20 percent after an unknown-reset pause: OK' { $r.Lines[0] } 'usage-guard: OK five-hour 20% weekly n/a'

    # default adapter from CLAUDE_CODE_ENTRYPOINT
    $s = New-StatePath
    $env:CLAUDE_CODE_ENTRYPOINT = 'claude-desktop'
    $all = @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso (Plus 120)), '-StateFile', $s, '-NowUtc', (Iso $T0), '-TimeZoneId', $Zone)
    $out = (& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Cli @all 2>&1 | Out-String).Trim()
    Assert-True 'entrypoint claude-desktop: desktop text (scheduled task)' { $out.Contains($desk.ResumeScheduled) } $out
    $s = New-StatePath
    $env:CLAUDE_CODE_ENTRYPOINT = 'cli'
    $all = @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso (Plus 120)), '-StateFile', $s, '-NowUtc', (Iso $T0), '-TimeZoneId', $Zone)
    $out = (& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Cli @all 2>&1 | Out-String).Trim()
    Assert-True 'entrypoint cli: cli text (notify)' { $out.Contains($cliAd.ResumeNotify) -and -not $out.Contains($desk.ResumeScheduled) } $out
    $env:CLAUDE_CODE_ENTRYPOINT = $null

    # ------------------------------------------------------------------
    # 4. Plan status
    # ------------------------------------------------------------------
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-PlanStatus', 'not_applicable')
    Assert-Equal 'plan not_applicable: line 1' { $r.Lines[0] } 'usage-guard: NOT_APPLICABLE five-hour n/a weekly n/a'
    $j = Get-StateJson $s
    Assert-True 'plan not_applicable: state stores it' { $j.planStatus -eq 'not_applicable' -and $j.planStatusAt -like '2026-12-13T10:00:00*' } ([IO.File]::ReadAllText($s))
    $r = Invoke-Cli $s @('-Status')
    Assert-Equal 'plan not_applicable: status action none' { ($r.Out | ConvertFrom-Json).action } 'none'
    $r = Invoke-Cli $s @('-Record', '-PlanStatus', 'unavailable') (Plus 5)
    Assert-Equal 'plan unavailable: line 1' { $r.Lines[0] } 'usage-guard: UNAVAILABLE five-hour n/a weekly n/a'
    Assert-Equal 'plan unavailable: exit 0, one line' { "$($r.Code) $($r.Lines.Count)" } '0 1'
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Record', '-PlanStatus', 'ok', '-FiveHour', '10')
    Assert-Equal 'plan ok with a percent: OK' { $r.Lines[0] } 'usage-guard: OK five-hour 10% weekly n/a'
    $r = Invoke-Cli $s @('-Record', '-PlanStatus', 'Not_Applicable')
    Assert-Equal 'plan status in another case is accepted' { $r.Lines[0] } 'usage-guard: NOT_APPLICABLE five-hour n/a weekly n/a'

    # ------------------------------------------------------------------
    # 5. Status
    # ------------------------------------------------------------------
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Status')
    $j = $null; try { $j = $r.Out | ConvertFrom-Json } catch { }
    Assert-True 'status on an empty state: exit 0, one line, JSON' { $r.Code -eq 0 -and $r.Lines.Count -eq 1 -and $null -ne $j } $r.Out
    Assert-Equal 'status on an empty state: action check' { $j.action } 'check'
    Assert-True 'status on an empty state: enabled, no readings, no pause' { $j.enabled -eq $true -and $null -eq $j.readings.fiveHour -and $null -eq $j.readings.weekly -and $null -eq $j.pausedUntil } $r.Out
    Assert-True 'status: has every key' { $names = @($j.PSObject.Properties.Name); (@('enabled', 'action', 'readings', 'pausedUntil', 'resumeDue', 'overageApprovalValid', 'resumePlan') | Where-Object { $names -notcontains $_ }).Count -eq 0 } $r.Out
    Assert-Equal 'status on an empty state: overageApprovalValid false' { $j.overageApprovalValid } 'False'
    Assert-Equal 'status on an empty state: plan method notify, no time' { "$($j.resumePlan.method) [$($j.resumePlan.fireAtLocalIso)]" } 'notify []'
    Assert-True 'status does not write the state file' { -not (Test-Path -LiteralPath $s) } ''
    $r = Invoke-Cli $s @('-Status') $T0 'claude-cli'
    Assert-Equal 'status, cli adapter, no session id: none (no nosource without a session)' { ($r.Out | ConvertFrom-Json).action } 'none'

    # An unreadable state file (not JSON, empty, white space only): -Status still works and writes nothing.
    # -Record, -ApproveOverage, -Enable and -Disable print one error line, exit 1 and keep the exact bytes.
    $unreadableContents = [ordered]@{ 'not json' = 'not json'; 'empty' = ''; 'white space only' = "  `r`n " }
    foreach ($label in $unreadableContents.Keys) {
        $s = New-StatePath
        [IO.File]::WriteAllText($s, $unreadableContents[$label])
        $before = Get-Hash $s
        $expected = 'usage-guard: error: the state file cannot be read (' + $s + '). Fix it or delete it, then try again.'
        $r = Invoke-Cli $s @('-Status')
        $j = $null; try { $j = $r.Out | ConvertFrom-Json } catch { }
        Assert-True "status on an unreadable state file ($label): exit 0, one line, JSON" { $r.Code -eq 0 -and $r.Lines.Count -eq 1 -and $null -ne $j } $r.Out
        Assert-Equal "status on an unreadable state file ($label): stateUnreadable is true" { $j.stateUnreadable } 'True'
        Assert-Equal "status on an unreadable state file ($label): the bytes are unchanged" { Get-Hash $s } $before
        foreach ($mode in @(@('-Record', '-FiveHour', '10'), @('-Record', '-PlanStatus', 'unavailable'), @('-ApproveOverage'), @('-ApproveOverage', '-Window', 'weekly'), @('-Enable'), @('-Disable'))) {
            $r = Invoke-Cli $s $mode
            $modeText = $mode -join ' '
            Assert-True "unreadable state file ($label), $modeText : exit 1, one line" { $r.Code -eq 1 -and $r.Lines.Count -eq 1 } "exit $($r.Code) out '$($r.Out)'"
            Assert-Equal "unreadable state file ($label), $modeText : the message" { $r.Out } $expected
            Assert-Equal "unreadable state file ($label), $modeText : the bytes are unchanged" { Get-Hash $s } $before
        }
        Assert-Equal "unreadable state file ($label): no temp file is left" { @(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count } 0
    }

    # A valid state file and a missing one: stateUnreadable is false. A missing file is normal and -Record creates it.
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Status')
    Assert-Equal 'status on a missing state file: stateUnreadable is false' { ($r.Out | ConvertFrom-Json).stateUnreadable } 'False'
    Assert-True 'status on a missing state file: the file is not created' { -not (Test-Path -LiteralPath $s) } ''
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '10')
    Assert-True 'record on a missing state file: exit 0 and the file is created' { $r.Code -eq 0 -and (Get-StateJson $s).readings.fiveHour.percent -eq 10 } "exit $($r.Code) out '$($r.Out)'"
    Assert-Equal 'status on a valid state file: stateUnreadable is false' { ((Invoke-Cli $s @('-Status')).Out | ConvertFrom-Json).stateUnreadable } 'False'
    Assert-Equal 'record: no temp file is left in the state folder' { @(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count } 0
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '11')
    Assert-True 'record over a valid state file replaces it' { $r.Code -eq 0 -and (Get-StateJson $s).readings.fiveHour.percent -eq 11 } "exit $($r.Code) out '$($r.Out)'"
    Assert-Equal 'record over a valid state file: no temp file is left' { @(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count } 0
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Disable')
    Assert-True 'disable on a missing state file: exit 0 and the file is created' { $r.Code -eq 0 -and (Get-StateJson $s).enabled -eq $false } "exit $($r.Code) out '$($r.Out)'"

    # ------------------------------------------------------------------
    # 6. Overage approval
    # ------------------------------------------------------------------
    $s = New-StatePath
    $r = Invoke-Cli $s @('-ApproveOverage')
    Assert-True 'approve with no reading: exit 1, one message line' { $r.Code -eq 1 -and $r.Lines.Count -eq 1 } "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'approve with no reading: no state file written' { -not (Test-Path -LiteralPath $s) } ''
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '70')
    $r = Invoke-Cli $s @('-ApproveOverage', '-Window', 'weekly')
    Assert-True 'approve for a window with no reading: exit 1' { $r.Code -eq 1 -and $r.Lines.Count -eq 1 } "exit $($r.Code) out '$($r.Out)'"
    $r = Invoke-Cli $s @('-ApproveOverage')
    Assert-True 'approve with a reading that has no reset time: exit 1' { $r.Code -eq 1 -and $r.Lines.Count -eq 1 } "exit $($r.Code) out '$($r.Out)'"
    $r = Invoke-Cli $s @('-ApproveOverage', '-Window', 'daily')
    Assert-True 'approve with a bad window: exit 1' { $r.Code -eq 1 -and $r.Lines.Count -eq 1 } "exit $($r.Code) out '$($r.Out)'"

    $s = New-StatePath
    $reset = Plus 100
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso $reset))
    Assert-Equal 'before approval: WRAPUP' { $r.Lines[0] } 'usage-guard: WRAPUP five-hour 88% weekly n/a'
    $before = (Get-StateJson $s).lastCheck
    $r = Invoke-Cli $s @('-ApproveOverage') (Plus 3)
    Assert-True 'approve: exit 0' { $r.Code -eq 0 } "exit $($r.Code) out '$($r.Out)'"
    Assert-Equal 'approve: message' { $r.Out } ('overage approved for window ' + (Iso $reset))
    $j = Get-StateJson $s
    Assert-True 'approve: approval stored for the window and its reset time' { $j.overageApproval.window -eq 'fiveHour' -and $j.overageApproval.windowResetsAt -like '2026-12-13T11:40:00*' -and $j.overageApproval.approvedAt -like '2026-12-13T10:03:00*' } ([IO.File]::ReadAllText($s))
    Assert-True 'approve: the pause is cleared' { $null -eq $j.pausedUntil -and $null -eq $j.wrapupAnnouncedAt } ([IO.File]::ReadAllText($s))
    Assert-Equal 'approve: lastCheck is not moved' { $j.lastCheck } $before
    $r = Invoke-Cli $s @('-Status') (Plus 4)
    Assert-Equal 'status after approval: overageApprovalValid true' { ($r.Out | ConvertFrom-Json).overageApprovalValid } 'True'
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '89', '-FiveHourResetsAt', (Iso $reset)) (Plus 5)
    Assert-Equal 'record in the same window after approval: OK, no pause' { $r.Lines[0] } 'usage-guard: OK five-hour 89% weekly n/a'
    $r = Invoke-Cli $s @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso (Plus 400))) (Plus 6)
    Assert-Equal 'record with a new reset time: WRAPUP again (approval does not carry over)' { $r.Lines[0] } 'usage-guard: WRAPUP five-hour 88% weekly n/a'
    $r = Invoke-Cli $s @('-Status') (Plus 7)
    Assert-Equal 'status after a new window: overageApprovalValid false' { ($r.Out | ConvertFrom-Json).overageApprovalValid } 'False'

    $s = New-StatePath
    $null = Invoke-Cli $s @('-Record', '-Weekly', '95', '-WeeklyResetsAt', (Iso (Plus 3000)))
    $r = Invoke-Cli $s @('-ApproveOverage', '-Window', 'weekly')
    Assert-Equal 'approve the weekly window: message' { $r.Out } ('overage approved for window ' + (Iso (Plus 3000)))
    Assert-Equal 'approve the weekly window: stored' { (Get-StateJson $s).overageApproval.window } 'weekly'

    # No -Window: the one window that is over its limit. Only weekly is over here.
    $s = New-StatePath
    $null = Invoke-Cli $s @('-Record', '-FiveHour', '20', '-FiveHourResetsAt', (Iso (Plus 100)), '-Weekly', '95', '-WeeklyResetsAt', (Iso (Plus 3000)))
    $r = Invoke-Cli $s @('-ApproveOverage')
    Assert-Equal 'approve with no -Window: takes the window that is over (weekly)' { (Get-StateJson $s).overageApproval.window } 'weekly'
    # Both windows over: the default stays fiveHour. The weekly window still pauses.
    $s = New-StatePath
    $null = Invoke-Cli $s @('-Record', '-FiveHour', '90', '-FiveHourResetsAt', (Iso (Plus 100)), '-Weekly', '95', '-WeeklyResetsAt', (Iso (Plus 3000)))
    $r = Invoke-Cli $s @('-ApproveOverage')
    $j = Get-StateJson $s
    Assert-Equal 'approve with both windows over: default window is fiveHour' { $j.overageApproval.window } 'fiveHour'
    Assert-Equal 'approve with both windows over: the weekly window still pauses' { $j.pausedUntil } (Iso (Plus 3002))

    # ------------------------------------------------------------------
    # 7. Enable and disable
    # ------------------------------------------------------------------
    $s = New-StatePath
    $r = Invoke-Cli $s @('-Disable')
    Assert-True 'disable: exit 0, one line' { $r.Code -eq 0 -and $r.Lines.Count -eq 1 } $r.Out
    $r = Invoke-Cli $s @('-Status')
    $j = $r.Out | ConvertFrom-Json
    Assert-True 'disable then status: enabled false, action none' { $j.enabled -eq $false -and $j.action -eq 'none' } $r.Out
    $r = Invoke-Cli $s @('-Enable')
    Assert-True 'enable: exit 0, one line' { $r.Code -eq 0 -and $r.Lines.Count -eq 1 } $r.Out
    $j = (Invoke-Cli $s @('-Status')).Out | ConvertFrom-Json
    Assert-True 'enable then status: enabled true' { $j.enabled -eq $true } ''
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '1'
    $j = (Invoke-Cli $s @('-Status')).Out | ConvertFrom-Json
    Assert-True 'env opt-out: status shows enabled false' { $j.enabled -eq $false -and $j.action -eq 'none' } ''
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null

    # ------------------------------------------------------------------
    # 8. Bad arguments: exit 1 and one message line, no stack trace
    # ------------------------------------------------------------------
    $s = New-StatePath
    $badCases = [ordered]@{
        'record with no reading'               = @('-Record')
        'record with only a reset time'        = @('-Record', '-FiveHourResetsAt', (Iso (Plus 60)))
        'a reset time with no percent'         = @('-Record', '-Weekly', '10', '-FiveHourResetsAt', (Iso (Plus 60)))
        'a percent that is not a number'       = @('-Record', '-FiveHour', 'abc')
        'a percent over 100'                   = @('-Record', '-FiveHour', '150')
        'a negative percent'                   = @('-Record', '-Weekly', '-5')
        'a reset time that is not a date'      = @('-Record', '-FiveHour', '50', '-FiveHourResetsAt', 'tomorrow-ish')
        'a bad plan status'                    = @('-Record', '-PlanStatus', 'maybe')
        'no mode'                              = @()
        'two modes'                            = @('-Record', '-Status')
        'enable and disable'                   = @('-Enable', '-Disable')
        'an unknown argument'                  = @('-Status', '-Frobnicate')
    }
    foreach ($key in $badCases.Keys) {
        $r = Invoke-Cli $s $badCases[$key]
        Assert-True "bad arguments, $key : exit 1, one line, no stack trace" { $r.Code -eq 1 -and $r.Lines.Count -eq 1 -and $r.Out -notmatch 'At line|CategoryInfo|\bat <ScriptBlock>' } "exit $($r.Code) out '$($r.Out)'"
    }
    Assert-True 'bad arguments: the state file was never written' { -not (Test-Path -LiteralPath $s) } ''
    $r = Invoke-Cli $s @('-Status') $T0 'no-such-adapter'
    Assert-True 'a named adapter that does not exist: exit 1, one line' { $r.Code -eq 1 -and $r.Lines.Count -eq 1 } "exit $($r.Code) out '$($r.Out)'"
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    $out = (& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Cli -Status -StateFile $s -NowUtc 'garbage' 2>&1 | Out-String).Trim(); $code = $LASTEXITCODE
    $out2 = (& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Cli -Status -StateFile $s -TimeZoneId 'No Such Zone' 2>&1 | Out-String).Trim(); $code2 = $LASTEXITCODE
    $out3 = (& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Cli -Record -FiveHour 10 -StateFile $s -Source 2>&1 | Out-String).Trim(); $code3 = $LASTEXITCODE
    $out4 = (& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Cli -Rec -FiveHour 10 -StateFile $s 2>&1 | Out-String).Trim(); $code4 = $LASTEXITCODE
    $out5 = (& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Cli -Status -StateFile $s extra 2>&1 | Out-String).Trim(); $code5 = $LASTEXITCODE
    $ErrorActionPreference = $old
    Assert-True 'a bad -NowUtc: exit 1, one line' { $code -eq 1 -and @($out -split "\r?\n").Count -eq 1 } "exit $code out '$out'"
    Assert-True 'a bad -TimeZoneId: exit 1, one line' { $code2 -eq 1 -and @($out2 -split "\r?\n").Count -eq 1 } "exit $code2 out '$out2'"
    Assert-True 'an option with no value at the end: exit 1, one line (no binder text)' { $code3 -eq 1 -and @($out3 -split "\r?\n").Count -eq 1 -and $out3 -match 'needs a value' } "exit $code3 out '$out3'"
    Assert-True 'a short form of a name: exit 1, one line' { $code4 -eq 1 -and @($out4 -split "\r?\n").Count -eq 1 -and $out4 -match 'unknown argument' } "exit $code4 out '$out4'"
    Assert-True 'a loose word as an argument: exit 1, one line' { $code5 -eq 1 -and @($out5 -split "\r?\n").Count -eq 1 } "exit $code5 out '$out5'"
    Assert-Equal 'the -Name:value form works' { (Invoke-Cli $s @('-Record', '-FiveHour:12')).Lines[0] } 'usage-guard: OK five-hour 12% weekly n/a'

    # a state write failure: the state path is a folder
    $r = Invoke-Cli $Root @('-Record', '-FiveHour', '10')
    Assert-True 'state write failure: exit 1, one line, no stack trace' { $r.Code -eq 1 -and $r.Lines.Count -eq 1 -and $r.Out -notmatch 'At line|CategoryInfo' } "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'state path is a folder: the folder is not changed, no temp file' { (Test-Path -LiteralPath $Root -PathType Container) -and @(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count -eq 0 } ''
    $folderState = Join-Path $Root 'state-is-a-folder.json'
    New-Item -ItemType Directory -Force $folderState | Out-Null
    foreach ($mode in @(@('-Record', '-FiveHour', '10'), @('-ApproveOverage'), @('-Enable'), @('-Disable'))) {
        $r = Invoke-Cli $folderState $mode
        Assert-True "state path is a folder, $($mode -join ' ') : exit 1, one line, no stack trace" { $r.Code -eq 1 -and $r.Lines.Count -eq 1 -and $r.Out -match '^usage-guard: error: ' -and $r.Out -notmatch 'At line|CategoryInfo' } "exit $($r.Code) out '$($r.Out)'"
    }
    Assert-True 'state path is a folder: still a folder, no temp file' { (Test-Path -LiteralPath $folderState -PathType Container) -and @(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count -eq 0 } ''
    # a state write failure where the folder cannot be made (a file is in the way): one message line
    $blocker = Join-Path $Root 'blocker.txt'
    [IO.File]::WriteAllText($blocker, 'x')
    $r = Invoke-Cli (Join-Path $blocker 'sub\usage-guard.json') @('-Record', '-FiveHour', '10')
    Assert-True 'state folder cannot be made: exit 1, one line, cannot write message' { $r.Code -eq 1 -and $r.Lines.Count -eq 1 -and $r.Out -match '^usage-guard: error: cannot write the state file' -and $r.Out -notmatch 'At line|CategoryInfo' } "exit $($r.Code) out '$($r.Out)'"

    # ------------------------------------------------------------------
    # 9. Output bytes: no BOM, ASCII only
    # ------------------------------------------------------------------
    $s = New-StatePath
    $outFile = Join-Path $Root 'stdout.txt'
    foreach ($case in @(
            @('wrapup', @('-Record', '-FiveHour', '88', '-FiveHourResetsAt', (Iso (Plus 30)))),
            @('status', @('-Status')),
            @('bad', @('-Record')))) {
        $argText = ($case[1] | ForEach-Object { '"' + $_ + '"' }) -join ' '
        $line = '-NoProfile -ExecutionPolicy Bypass -File "' + $Cli + '" ' + $argText + ' -StateFile "' + $s + '" -NowUtc "' + (Iso $T0) + '" -Adapter claude-desktop -TimeZoneId "' + $Zone + '"'
        $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $line -NoNewWindow -Wait -PassThru -RedirectStandardOutput $outFile
        $b = [IO.File]::ReadAllBytes($outFile)
        $hasBom = ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF) -or ($b.Length -ge 2 -and $b[0] -eq 0xFF -and $b[1] -eq 0xFE)
        $nonAscii = @($b | Where-Object { $_ -gt 127 }).Count
        Assert-True "stdout of $($case[0]): has output, no BOM, ASCII only" { $b.Length -gt 0 -and -not $hasBom -and $nonAscii -eq 0 } "length $($b.Length) bom $hasBom non-ASCII $nonAscii"
    }
} finally {
    $env:CLAUDE_CODE_ENTRYPOINT = $origEntry
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $origOptOut
    try { Remove-Item -Recurse -Force $Root } catch { }
}
Write-Host ("{0} asserts, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL no asserts ran'; exit 1 }
exit [int]($script:Fail -gt 0)
