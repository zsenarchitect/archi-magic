<#
.SYNOPSIS
  Tests for the usage guard Codex adapter: the adapter data file (codex.psd1), the rollout
  log reader (codex-rollout-reader.ps1), the hook entry (codex-hook.ps1) and the hook
  template (providers/codex/usage-guard-hooks.json). Hermetic: temp folders only, a fake
  Codex home folder with generated session logs, a fixed clock (-NowUtc), a temp state file
  and a temp log folder. It never reads the real home folder. No network, no real session.

  The reader runs in this process. The hook runs in a child powershell.exe with -File.
  The hook JSON goes in on stdin, like Codex does it.

  Static check rules (the plan text was not exact; simplest reading):
    - ASCII only: every file this task made, and this test.
    - Parse: every .ps1 and .psd1 of the task parses with 0 errors under Windows PowerShell 5.1.
    - Words that point to a secret or to the network: only CODE counts (a comment is not code).
      The check uses the PowerShell tokens and drops the comment tokens.
    - The word permissionDecision: no file of the task has it, not even in a comment.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-usage-guard-codex.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\..')).Path
$GuardDir = Join-Path $RepoRoot 'plugins\core\hooks\usage-guard'
$AdaptersDir = Join-Path $GuardDir 'adapters'
$Core = Join-Path $GuardDir 'usage-guard-core.ps1'
$ReaderPath = Join-Path $AdaptersDir 'codex-rollout-reader.ps1'
$Hook = Join-Path $AdaptersDir 'codex-hook.ps1'
$AdapterFile = Join-Path $AdaptersDir 'codex.psd1'
$Template = Join-Path $RepoRoot 'providers\codex\usage-guard-hooks.json'
$ReadmeFile = Join-Path $RepoRoot 'providers\codex\README.md'
$AmLog = Join-Path $RepoRoot 'scripts\lib\am-log.ps1'
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-usage-guard-codex-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
$script:HomeCounter = 0
$script:AllOut = New-Object System.Collections.Generic.List[string]
$Inv = [Globalization.CultureInfo]::InvariantCulture
$T0 = [datetime]::Parse('2026-12-14T10:00:00Z', $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal)
$DayDir = '2026/12/14'

function Plus([double]$minutes) { return $T0.AddMinutes($minutes) }
function Iso($when) { return ([datetime]$when).ToString('o', $Inv) }
function Unix($when) {
    $dt = [datetime]::SpecifyKind([datetime]$when, [DateTimeKind]::Utc)
    return (New-Object System.DateTimeOffset -ArgumentList $dt).ToUnixTimeSeconds()
}
function Assert-True([string]$Title, [scriptblock]$Check, [string]$Info = '') {
    $script:Asserts++
    $okFlag = $false
    try { $okFlag = [bool](& $Check) } catch { $Info = 'error: ' + $_.Exception.Message }
    if ($okFlag) { Write-Host "PASS $Title" } else { $script:Fail++; Write-Host "FAIL $Title : $Info" }
}
function Test-Ascii([string]$text) {
    foreach ($c in $text.ToCharArray()) { if ([int]$c -gt 127) { return $false } }
    return $true
}
function Get-WordCount([string]$text) {
    # A text in double quotes counts as ONE word (a path can hold spaces).
    $t = [regex]::Replace($text, '"[^"]*"', 'Q')
    return @($t -split '\s+' | Where-Object { $_ -ne '' }).Count
}

# ---------------------------------------------------------------------------
# Builders for the fake Codex home folder and its session logs
# ---------------------------------------------------------------------------
function New-Win([string]$used, [string]$minutes, [string]$resets, [string]$resetKey = 'resets_at') {
    return '{"used_percent":' + $used + ',"window_minutes":' + $minutes + ',"' + $resetKey + '":' + $resets + '}'
}
function New-Line([string]$primary = 'null', [string]$secondary = 'null', [string]$extra = '') {
    return '{"timestamp":"2026-12-14T09:55:00.000Z","type":"event_msg","payload":{"type":"token_count","info":null,"rate_limits":{"limit_id":"codex","primary":' + $primary + ',"secondary":' + $secondary + ',"credits":null,"plan_type":"plus"' + $extra + '}}}'
}
function New-Home {
    $script:HomeCounter++
    $p = Join-Path $Root ('codex-home-' + $script:HomeCounter)
    [void][IO.Directory]::CreateDirectory($p)
    return $p
}
function Write-Rollout([string]$CodexHomePath, [string]$Day, [string]$FileName, [string[]]$Lines, $WriteTime = $null, [bool]$TrailingNewline = $true) {
    $dir = Join-Path $CodexHomePath ('sessions\' + $Day.Replace('/', '\'))
    [void][IO.Directory]::CreateDirectory($dir)
    $path = Join-Path $dir $FileName
    $text = ($Lines -join "`n")
    if ($TrailingNewline) { $text += "`n" }
    [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding $false))
    if ($null -eq $WriteTime) { $WriteTime = $T0.AddMinutes(-5) }
    [IO.File]::SetLastWriteTimeUtc($path, ([datetime]$WriteTime))
    return $path
}
function New-RolloutName([string]$tag = 'aaaaaaaa') { return ('rollout-2026-12-14T09-00-00-' + $tag + '.jsonl') }
function Read-One([string[]]$Lines, [string]$Day = $DayDir) {
    # One fake home with one log file; the reader result.
    $h = New-Home
    [void](Write-Rollout $h $Day (New-RolloutName) $Lines)
    return (Get-CodexRateLimitReading -CodexHome $h -Now $T0)
}
function Get-KeyText($r) { return ((@($r.Keys) | Sort-Object) -join ',') }

# ---------------------------------------------------------------------------
# Hook runner (child powershell.exe, -File, stdin)
# ---------------------------------------------------------------------------
function New-HookJson([string]$EventName, [string]$Session = 's1') {
    return '{"session_id":"' + $Session + '","transcript_path":null,"cwd":"C:\\work","hook_event_name":"' + $EventName + '","model":"test-model","permission_mode":"default","prompt":"hello","source":"startup"}'
}
function Invoke-CodexHook {
    param(
        [string]$Stdin,
        [string]$State,
        [string]$Now,
        [string]$CodexHomePath = '',
        [string]$HookPath = $Hook
    )
    # The input goes in as a file redirect (cmd.exe < file): exact bytes, no byte-order mark. A .NET
    # stdin writer adds a byte-order mark when the console code page is UTF-8. Codex sends none.
    $argText = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $HookPath + '"'
    if ($State) { $argText += ' -StateFile "' + $State + '"' }
    if ($Now) { $argText += ' -NowUtc "' + $Now + '"' }
    if ($CodexHomePath) { $argText += ' -CodexHome "' + $CodexHomePath + '"' }
    $stdinFile = Join-Path $Root ('stdin-' + [guid]::NewGuid().ToString('N').Substring(0, 8) + '.txt')
    [IO.File]::WriteAllBytes($stdinFile, (New-Object Text.UTF8Encoding $false).GetBytes($Stdin))
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = 'cmd.exe'
    $psi.Arguments = '/d /s /c "powershell.exe ' + $argText + ' < "' + $stdinFile + '""'
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = New-Object Text.UTF8Encoding $false
    $psi.StandardErrorEncoding = New-Object Text.UTF8Encoding $false
    $p = [System.Diagnostics.Process]::Start($psi)
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit(90000)) { try { $p.Kill() } catch { } ; return @{ Code = -1; Out = 'TIMEOUT'; Err = '' } }
    $res = @{ Code = $p.ExitCode; Out = $outTask.Result; Err = $errTask.Result }
    try { Remove-Item -LiteralPath $stdinFile -Force } catch { }
    if ($res.Out) { $script:AllOut.Add([string]$res.Out) }
    return $res
}
function ConvertFrom-Out($r) {
    try { return ($r.Out | ConvertFrom-Json -ErrorAction Stop) } catch { return $null }
}
function Get-Ctx($r) {
    $j = ConvertFrom-Out $r
    if ($j -and $j.hookSpecificOutput) { return [string]$j.hookSpecificOutput.additionalContext }
    return ''
}
function Get-Evt($r) {
    $j = ConvertFrom-Out $r
    if ($j -and $j.hookSpecificOutput) { return [string]$j.hookSpecificOutput.hookEventName }
    return ''
}
function Get-SysMsg($r) {
    $j = ConvertFrom-Out $r
    if ($j -and ($j.PSObject.Properties.Name -contains 'systemMessage')) { return [string]$j.systemMessage }
    return ''
}
function Test-Quiet($r) { return ($r.Code -eq 0 -and $r.Out -eq '') }
function Get-StateText([string]$path) {
    if (Test-Path -LiteralPath $path) { return [IO.File]::ReadAllText($path) }
    return $null
}
function Get-State([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    return ([IO.File]::ReadAllText($path) | ConvertFrom-Json)
}
function New-StateFile([string]$FileName, [hashtable]$Props) {
    $p = Join-Path $Root $FileName
    [IO.File]::WriteAllText($p, ($Props | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
    return $p
}
function New-Reading([double]$percent, [double]$resetsInMinutes, [double]$recordedMinutes) {
    return @{ percent = $percent; resetsAt = (Iso (Plus $resetsInMinutes)); source = 'test'; recordedAt = (Iso (Plus $recordedMinutes)) }
}
function Get-LogText {
    $t = ''
    foreach ($f in @(Get-ChildItem -LiteralPath $env:ARCHI_MAGIC_LOG_DIR -Filter '*.jsonl' -ErrorAction SilentlyContinue)) { $t += [IO.File]::ReadAllText($f.FullName) }
    return $t
}
function Get-FileHex([string]$path) { return [BitConverter]::ToString([IO.File]::ReadAllBytes($path)) }

$origOptOut = $env:ARCHI_MAGIC_NO_USAGE_GUARD
$origLog = $env:ARCHI_MAGIC_LOG_DIR
$origCodexHome = $env:CODEX_HOME
try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:ARCHI_MAGIC_LOG_DIR = Join-Path $Root 'logs'
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null
    # A mistake in the default path must not reach the real home folder.
    $env:CODEX_HOME = Join-Path $Root 'unused-env-codex-home'

    # ------------------------------------------------------------------
    # 0. Files exist, load the core and the reader
    # ------------------------------------------------------------------
    foreach ($f in @($AdapterFile, $ReaderPath, $Hook, $Template)) {
        Assert-True ('file exists: ' + $f.Substring($RepoRoot.Length + 1)) { Test-Path -LiteralPath $f -PathType Leaf } $f
    }
    . $Core
    . $ReaderPath
    Assert-True 'reader file defines Get-CodexRateLimitReading and nothing runs on load' { [bool](Get-Command Get-CodexRateLimitReading -ErrorAction SilentlyContinue) } ''

    # ------------------------------------------------------------------
    # 1. Adapter data file
    # ------------------------------------------------------------------
    $ad = Import-UsageGuardAdapter 'codex' $AdaptersDir
    $problems = @(Test-UsageGuardAdapter $ad 'codex')
    Assert-True 'adapter codex: passes Test-UsageGuardAdapter' { $problems.Count -eq 0 } ($problems -join '; ')
    Assert-True 'adapter codex: Name is codex' { $ad.Name -ceq 'codex' } ''
    Assert-True 'adapter codex: HasUsageSource is false (the hook is the reader)' { $ad.HasUsageSource -eq $false } ''
    Assert-True 'adapter codex: no in-session timer, no scheduled task' { $ad.ResumeInSession -ceq '' -and $ad.ResumeScheduled -ceq '' } ''
    Assert-True 'adapter codex: Hooks are SessionStart and UserPromptSubmit' { (@($ad.Hooks) -join ',') -ceq 'SessionStart,UserPromptSubmit' } ((@($ad.Hooks)) -join ',')
    Assert-True 'adapter codex: ReadUsage asks the user for the /status numbers' { $ad.ReadUsage -match '/status' -and $ad.ReadUsage -match '(?i)ask the user' } $ad.ReadUsage
    Assert-True 'adapter codex: ReadUsage says LEFT and USED, 100 minus left, -Source codex-status' { $ad.ReadUsage.Contains('LEFT') -and $ad.ReadUsage.Contains('USED') -and $ad.ReadUsage.Contains('100 minus left') -and $ad.ReadUsage.Contains('-Source codex-status') } $ad.ReadUsage
    Assert-True 'adapter codex: first sentence of ReadUsage has 13 words or fewer' { (Get-UsageGuardWordCount (Get-UsageGuardFirstSentence $ad.ReadUsage)) -le 13 } ''
    Assert-True 'adapter codex: ReadUsage has 50 words or fewer' { (Get-UsageGuardWordCount $ad.ReadUsage) -le 50 } ''
    Assert-True 'adapter codex: ResumeNotify has the reset time, the note path and codex resume --last' { $ad.ResumeNotify -match 'reset time' -and $ad.ResumeNotify -match 'handoff note path' -and $ad.ResumeNotify.Contains('codex resume --last') } $ad.ResumeNotify
    $stateWithPause = ConvertTo-UsageGuardState @{ pausedUntil = (Iso (Plus 90)) }
    Assert-True 'adapter codex: the resume plan is notify only' { (Get-ResumePlan $stateWithPause $T0 $ad).Method -ceq 'notify' } ''

    # ------------------------------------------------------------------
    # 2. Reader: windows, numbers, clamp
    # ------------------------------------------------------------------
    $r = Read-One @((New-Line (New-Win 40 300 (Unix (Plus 120))) (New-Win 20 10080 (Unix (Plus 5000)))))
    Assert-True 'reader: both windows: percents' { $null -ne $r -and $r.FiveHour -eq 40 -and $r.Weekly -eq 20 } ($r | Out-String)
    Assert-True 'reader: both windows: reset times are UTC times from Unix seconds' { $r.FiveHourResetsAt -eq (Plus 120) -and $r.WeeklyResetsAt -eq (Plus 5000) } ($r | Out-String)
    Assert-True 'reader: both windows: Source is codex-rollout' { $r.Source -ceq 'codex-rollout' } ''
    Assert-True 'reader: result has only the expected keys' { (Get-KeyText $r) -ceq 'FiveHour,FiveHourResetsAt,Source,Weekly,WeeklyResetsAt' } (Get-KeyText $r)
    Assert-True 'reader: result is a hashtable the core accepts (Update-UsageGuardState)' {
        $s2 = Update-UsageGuardState (ConvertTo-UsageGuardState $null) $r $T0
        $s2.readings.fiveHour.percent -eq 40 -and $s2.readings.weekly.percent -eq 20 -and $s2.readings.weekly.source -ceq 'codex-rollout'
    } ''

    $r = Read-One @((New-Line (New-Win 55.5 300 (Unix (Plus 60))) 'null'))
    Assert-True 'reader: one window (primary only): FiveHour only, a fractional percent stays' { $null -ne $r -and $r.FiveHour -eq 55.5 -and -not $r.ContainsKey('Weekly') -and -not $r.ContainsKey('WeeklyResetsAt') } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 61 10080 (Unix (Plus 7000))) 'null'))
    Assert-True 'reader: a weekly window in primary is mapped by its length, not by its name' { $null -ne $r -and $r.Weekly -eq 61 -and -not $r.ContainsKey('FiveHour') } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 61 10080 (Unix (Plus 7000))) (New-Win 5 300 (Unix (Plus 90)))))
    Assert-True 'reader: swapped names: primary weekly, secondary five-hour' { $null -ne $r -and $r.Weekly -eq 61 -and $r.FiveHour -eq 5 } ($r | Out-String)

    $r = Read-One @((New-Line (New-Win 130 300 (Unix (Plus 60))) (New-Win -5 10080 (Unix (Plus 7000)))))
    Assert-True 'reader: used_percent 130 clamps to 100, -5 clamps to 0' { $null -ne $r -and $r.FiveHour -eq 100 -and $r.Weekly -eq 0 } ($r | Out-String)

    # window length limits
    foreach ($case in @(
            @{ M = 240; Want = 'FiveHour' }, @{ M = 360; Want = 'FiveHour' }, @{ M = 300; Want = 'FiveHour' },
            @{ M = 9000; Want = 'Weekly' }, @{ M = 11000; Want = 'Weekly' }, @{ M = 10080; Want = 'Weekly' },
            @{ M = 239; Want = '' }, @{ M = 361; Want = '' }, @{ M = 8999; Want = '' }, @{ M = 11001; Want = '' },
            @{ M = 60; Want = '' }, @{ M = 1440; Want = '' })) {
        $r = Read-One @((New-Line (New-Win 33 ([string]$case.M) (Unix (Plus 120))) 'null'))
        if ($case.Want -eq '') { Assert-True ('reader: window_minutes ' + $case.M + ' is skipped (result null)') { $null -eq $r } ($r | Out-String) }
        else { Assert-True ('reader: window_minutes ' + $case.M + ' is ' + $case.Want) { $null -ne $r -and $r.ContainsKey($case.Want) -and $r[$case.Want] -eq 33 } ($r | Out-String) }
    }
    $r = Read-One @((New-Line (New-Win 33 'null' (Unix (Plus 120))) 'null'))
    Assert-True 'reader: primary with window_minutes null is skipped (result null)' { $null -eq $r } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 33 'null' (Unix (Plus 120))) (New-Win 21 10080 (Unix (Plus 5000)))))
    Assert-True 'reader: one window with null minutes, one good: only the good one' { $null -ne $r -and $r.Weekly -eq 21 -and -not $r.ContainsKey('FiveHour') } ($r | Out-String)
    $r = Read-One @((New-Line '{"used_percent":null,"window_minutes":300,"resets_at":null}' 'null'))
    Assert-True 'reader: a window with null used_percent is skipped' { $null -eq $r } ($r | Out-String)
    $r = Read-One @((New-Line ('{"used_percent":"high","window_minutes":300,"resets_at":' + (Unix (Plus 60)) + '}') 'null'))
    Assert-True 'reader: a window with a text used_percent is skipped' { $null -eq $r } ($r | Out-String)

    # null and missing rate_limits
    $r = Read-One @('{"timestamp":"2026-12-14T09:55:00.000Z","type":"event_msg","payload":{"type":"token_count","info":null,"rate_limits":null}}')
    Assert-True 'reader: rate_limits null gives null' { $null -eq $r } ''
    $r = Read-One @('{"timestamp":"2026-12-14T09:55:00.000Z","type":"event_msg","payload":{"type":"token_count","info":null,"rate_limits":{"limit_id":"codex","primary":null,"secondary":null,"credits":null}}}')
    Assert-True 'reader: primary and secondary both null gives null' { $null -eq $r } ''
    $r = Read-One @('{"timestamp":"2026-12-14T09:55:00.000Z","type":"session_meta","payload":{"id":"x"}}')
    Assert-True 'reader: a log with no rate_limits text gives null' { $null -eq $r } ''

    # reset times
    $r = Read-One @((New-Line (New-Win 90 300 (Unix (Plus -1))) (New-Win 40 10080 (Unix (Plus 5000)))))
    Assert-True 'reader: a stale reset (1 minute ago) skips that window, the other stays' { $null -ne $r -and -not $r.ContainsKey('FiveHour') -and $r.Weekly -eq 40 } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 90 300 (Unix $T0)) 'null'))
    Assert-True 'reader: a reset time equal to now is skipped (not after now)' { $null -eq $r } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 90 300 (Unix (Plus -60))) (New-Win 40 10080 (Unix (Plus -5)))))
    Assert-True 'reader: both windows stale gives null' { $null -eq $r } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 90 300 'null') 'null'))
    Assert-True 'reader: a window with no reset time is skipped (no guess)' { $null -eq $r } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 55 300 '3600' 'resets_in_seconds') (New-Win 22 10080 '86400' 'resets_in_seconds')))
    Assert-True 'reader: resets_in_seconds form: now plus seconds' { $null -ne $r -and $r.FiveHour -eq 55 -and $r.FiveHourResetsAt -eq (Plus 60) -and $r.Weekly -eq 22 -and $r.WeeklyResetsAt -eq $T0.AddDays(1) } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 55 300 '0' 'resets_in_seconds') 'null'))
    Assert-True 'reader: resets_in_seconds 0 is not after now: skipped' { $null -eq $r } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 55 300 '17000000000000') 'null'))
    Assert-True 'reader: a reset value that is not Unix seconds (milliseconds) is skipped' { $null -eq $r } ($r | Out-String)

    # line order, bad lines
    $r = Read-One @(
        (New-Line (New-Win 40 300 (Unix (Plus 120))) (New-Win 20 10080 (Unix (Plus 5000)))),
        (New-Line (New-Win 50 300 (Unix (Plus 110))) (New-Win 25 10080 (Unix (Plus 5000)))))
    Assert-True 'reader: the last valid line wins, an earlier line is not used' { $null -ne $r -and $r.FiveHour -eq 50 -and $r.Weekly -eq 25 } ($r | Out-String)
    $r = Read-One @(
        (New-Line (New-Win 40 300 (Unix (Plus 120))) (New-Win 20 10080 (Unix (Plus 5000)))),
        '{"timestamp":"2026-12-14T09:56:00.000Z","type":"event_msg","payload":{"type":"token_count","info":null,"rate_limits":null}}',
        '{"timestamp":"2026-12-14T09:57:00.000Z","type":"event_msg","payload":{"type":"agent_message","message":"hello"}}')
    Assert-True 'reader: a later line with rate_limits null is not a valid line: the earlier valid line is used' { $null -ne $r -and $r.FiveHour -eq 40 -and $r.Weekly -eq 20 } ($r | Out-String)
    $r = Read-One @(
        (New-Line (New-Win 40 300 (Unix (Plus 120))) 'null'),
        '{"payload":{"rate_limits": broken',
        'this line says "rate_limits" but it is not JSON',
        '{"payload":{"type":"token_count","rate_limits":[1,2]}}',
        '')
    Assert-True 'reader: bad JSON lines and an empty line are skipped, the valid line is used' { $null -ne $r -and $r.FiveHour -eq 40 } ($r | Out-String)
    $r = Read-One @((New-Line (New-Win 41 300 (Unix (Plus 120))) 'null'), '{"payload":{"rate_limits":{"primary":{"used_perc')
    Assert-True 'reader: a half-written last line is skipped' { $null -ne $r -and $r.FiveHour -eq 41 } ($r | Out-String)
    $h = New-Home
    [void](Write-Rollout $h $DayDir (New-RolloutName) @((New-Line (New-Win 42 300 (Unix (Plus 120))) 'null')) $null $false)
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    Assert-True 'reader: a last line with no end of line is read' { $null -ne $r -and $r.FiveHour -eq 42 } ($r | Out-String)
    $r = Read-One @('{"type":"event_msg","payload":{"type":"token_count","info":{"rate_limits":' + (New-Win 43 300 (Unix (Plus 120))) + '},"rate_limits":null}}')
    Assert-True 'reader: no guessed shape: rate_limits inside info is not a window list' { $null -eq $r } ($r | Out-String)
    $r = Read-One @('{"type":"event_msg","payload":{"type":"token_count","info":{"rate_limits":{"primary":' + (New-Win 44 300 (Unix (Plus 120))) + ',"secondary":null}}}}')
    Assert-True 'reader: rate_limits under info is accepted when payload.type is token_count' { $null -ne $r -and $r.FiveHour -eq 44 } ($r | Out-String)
    $r = Read-One @('{"type":"event_msg","payload":{"type":"other","info":{"rate_limits":{"primary":' + (New-Win 44 300 (Unix (Plus 120))) + ',"secondary":null}}}}')
    Assert-True 'reader: rate_limits under info is NOT accepted for another payload.type' { $null -eq $r } ($r | Out-String)

    # missing folders and file kinds
    $h = New-Home
    Assert-True 'reader: no sessions folder gives null' { $null -eq (Get-CodexRateLimitReading -CodexHome $h -Now $T0) } ''
    Assert-True 'reader: a Codex home that does not exist gives null' { $null -eq (Get-CodexRateLimitReading -CodexHome (Join-Path $Root 'no-such-home') -Now $T0) } ''
    [void][IO.Directory]::CreateDirectory((Join-Path $h 'sessions\2026\12\14'))
    Assert-True 'reader: an empty day folder gives null' { $null -eq (Get-CodexRateLimitReading -CodexHome $h -Now $T0) } ''
    $h = New-Home
    $dir = Join-Path $h 'sessions\2026\12\14'
    [void][IO.Directory]::CreateDirectory($dir)
    [IO.File]::WriteAllText((Join-Path $dir 'rollout-2026-12-14T09-00-00-aaaaaaaa.jsonl.zst'), (New-Line (New-Win 40 300 (Unix (Plus 120))) 'null'))
    [IO.File]::WriteAllText((Join-Path $dir 'notes.jsonl'), (New-Line (New-Win 40 300 (Unix (Plus 120))) 'null'))
    [IO.File]::WriteAllText((Join-Path $dir 'rollout-2026-12-14T09-00-00-bbbbbbbb.txt'), (New-Line (New-Win 40 300 (Unix (Plus 120))) 'null'))
    Assert-True 'reader: only .jsonl.zst and other names present gives null' { $null -eq (Get-CodexRateLimitReading -CodexHome $h -Now $T0) } ''
    $h = New-Home
    [void][IO.Directory]::CreateDirectory((Join-Path $h 'sessions\notes'))
    [IO.File]::WriteAllText((Join-Path $h 'sessions\notes\rollout-x.jsonl'), (New-Line (New-Win 40 300 (Unix (Plus 120))) 'null'))
    [IO.File]::WriteAllText((Join-Path $h 'sessions\rollout-y.jsonl'), (New-Line (New-Win 40 300 (Unix (Plus 120))) 'null'))
    Assert-True 'reader: a log outside the year/month/day folders is not read' { $null -eq (Get-CodexRateLimitReading -CodexHome $h -Now $T0) } ''

    # ------------------------------------------------------------------
    # 3. Reader: which file is read
    # ------------------------------------------------------------------
    $h = New-Home
    [void](Write-Rollout $h $DayDir (New-RolloutName 'old00000') @((New-Line (New-Win 10 300 (Unix (Plus 120))) (New-Win 5 10080 (Unix (Plus 5000))))) (Plus -120))
    [void](Write-Rollout $h $DayDir (New-RolloutName 'new00000') @((New-Line (New-Win 70 300 (Unix (Plus 120))) (New-Win 35 10080 (Unix (Plus 5000))))) (Plus -2))
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    Assert-True 'reader: the file with the newest write time is read first' { $null -ne $r -and $r.FiveHour -eq 70 -and $r.Weekly -eq 35 } ($r | Out-String)

    $h = New-Home
    [void](Write-Rollout $h $DayDir (New-RolloutName 'old00000') @((New-Line (New-Win 10 300 (Unix (Plus 120))) 'null')) (Plus -120))
    [void](Write-Rollout $h $DayDir (New-RolloutName 'new00000') @('{"type":"session_meta","payload":{"id":"x"}}') (Plus -2))
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    Assert-True 'reader: the newest file has no numbers: the next newest file is tried' { $null -ne $r -and $r.FiveHour -eq 10 } ($r | Out-String)

    $h = New-Home
    [void](Write-Rollout $h $DayDir (New-RolloutName 'f4000000') @((New-Line (New-Win 10 300 (Unix (Plus 120))) 'null')) (Plus -300))
    foreach ($n in 1..3) { [void](Write-Rollout $h $DayDir (New-RolloutName ('f' + $n + '000000')) @('{"type":"session_meta","payload":{"id":"x"}}') (Plus (-10 * $n))) }
    Assert-True 'reader: only the 3 newest files are tried (a 4th file with numbers is not read)' { $null -eq (Get-CodexRateLimitReading -CodexHome $h -Now $T0) } ''
    $h = New-Home
    [void](Write-Rollout $h $DayDir (New-RolloutName 'f3000000') @((New-Line (New-Win 12 300 (Unix (Plus 120))) 'null')) (Plus -300))
    foreach ($n in 1..2) { [void](Write-Rollout $h $DayDir (New-RolloutName ('f' + $n + '000000')) @('{"type":"session_meta","payload":{"id":"x"}}') (Plus (-10 * $n))) }
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    Assert-True 'reader: the 3rd newest file is tried' { $null -ne $r -and $r.FiveHour -eq 12 } ($r | Out-String)

    # day folder walk
    $h = New-Home
    [void][IO.Directory]::CreateDirectory((Join-Path $h 'sessions\2026\12\14'))
    [void](Write-Rollout $h '2026/12/13' (New-RolloutName) @((New-Line (New-Win 14 300 (Unix (Plus 120))) 'null')))
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    Assert-True 'reader: the newest day folder is empty: the walk goes back one day' { $null -ne $r -and $r.FiveHour -eq 14 } ($r | Out-String)

    $h = New-Home
    foreach ($d in 15..7) { [void][IO.Directory]::CreateDirectory((Join-Path $h ('sessions\2026\12\' + $d.ToString('00')))) }
    [void](Write-Rollout $h '2026/12/06' (New-RolloutName) @((New-Line (New-Win 15 300 (Unix (Plus 120))) 'null')))
    Assert-True 'reader: a file in the 10th day folder back is found' { (Get-CodexRateLimitReading -CodexHome $h -Now $T0).FiveHour -eq 15 } ''
    $h = New-Home
    foreach ($d in 15..6) { [void][IO.Directory]::CreateDirectory((Join-Path $h ('sessions\2026\12\' + $d.ToString('00')))) }
    [void](Write-Rollout $h '2026/12/05' (New-RolloutName) @((New-Line (New-Win 16 300 (Unix (Plus 120))) 'null')))
    Assert-True 'reader: a file in the 11th day folder back is not read (limit of 10 day folders)' { $null -eq (Get-CodexRateLimitReading -CodexHome $h -Now $T0) } ''

    $h = New-Home
    [void][IO.Directory]::CreateDirectory((Join-Path $h 'sessions\2026\01\02'))
    [void](Write-Rollout $h '2025/12/31' (New-RolloutName) @((New-Line (New-Win 17 300 (Unix (Plus 120))) 'null')))
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    Assert-True 'reader: the walk goes over a year change (names sort as numbers)' { $null -ne $r -and $r.FiveHour -eq 17 } ($r | Out-String)
    $h = New-Home
    [void](Write-Rollout $h '2026/02/01' (New-RolloutName 'feb00000') @((New-Line (New-Win 18 300 (Unix (Plus 120))) 'null')) (Plus -100))
    [void](Write-Rollout $h '2026/12/01' (New-RolloutName 'dec00000') @((New-Line (New-Win 19 300 (Unix (Plus 120))) 'null')) (Plus -10))
    [void](Write-Rollout $h '2026/9/30' (New-RolloutName 'sep00000') @((New-Line (New-Win 20 300 (Unix (Plus 120))) 'null')) (Plus -50))
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    Assert-True 'reader: folders in several months (one without zero padding) are read, the newest write time wins' { $null -ne $r -and $r.FiveHour -eq 19 } ($r | Out-String)

    # a file that Codex still writes
    $h = New-Home
    $path = Write-Rollout $h $DayDir (New-RolloutName) @((New-Line (New-Win 45 300 (Unix (Plus 120))) 'null'))
    $writer = New-Object System.IO.FileStream($path, [System.IO.FileMode]::Append, [System.IO.FileAccess]::Write, [System.IO.FileShare]::ReadWrite)
    try {
        $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    } finally { $writer.Dispose() }
    Assert-True 'reader: a log that another process still has open for writing can be read' { $null -ne $r -and $r.FiveHour -eq 45 } ($r | Out-String)

    # ------------------------------------------------------------------
    # 4. Reader: big file, tail only
    # ------------------------------------------------------------------
    $padding = ([string][char]0x00E9) * 1600000
    $validBig = New-Line (New-Win 46 300 (Unix (Plus 120))) (New-Win 23 10080 (Unix (Plus 5000)))
    $h = New-Home
    $bigPath = Write-Rollout $h $DayDir (New-RolloutName) @($padding, $validBig)
    $bigSize = (Get-Item -LiteralPath $bigPath).Length
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    $sw.Stop()
    Assert-True 'reader: a 3 MB file (long padding line first, valid line last) is read' { $bigSize -gt 3000000 -and $null -ne $r -and $r.FiveHour -eq 46 -and $r.Weekly -eq 23 } ("size $bigSize " + ($r | Out-String))
    Assert-True 'reader: the 3 MB file is read in a short time (under 5 seconds)' { $sw.ElapsedMilliseconds -lt 5000 } ("ms " + $sw.ElapsedMilliseconds)
    $paddingAscii = 'x' * 3200000
    $h = New-Home
    [void](Write-Rollout $h $DayDir (New-RolloutName) @((New-Line (New-Win 47 300 (Unix (Plus 120))) 'null'), $paddingAscii))
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    $sw.Stop()
    Assert-True 'reader: only the tail is read (a valid line 3 MB from the end is not found)' { $null -eq $r } ($r | Out-String)
    Assert-True 'reader: that call is also fast' { $sw.ElapsedMilliseconds -lt 5000 } ("ms " + $sw.ElapsedMilliseconds)
    $h = New-Home
    $manyLines = @()
    foreach ($n in 1..3000) { $manyLines += '{"timestamp":"2026-12-14T09:00:00.000Z","type":"response_item","payload":{"type":"message","text":"line ' + $n + ' about rate_limits and more text to fill the line up to some length"}}' }
    $manyLines += (New-Line (New-Win 48 300 (Unix (Plus 120))) 'null')
    [void](Write-Rollout $h $DayDir (New-RolloutName) $manyLines)
    $r = Get-CodexRateLimitReading -CodexHome $h -Now $T0
    Assert-True 'reader: many lines that mention rate_limits in text: the valid last line is used' { $null -ne $r -and $r.FiveHour -eq 48 } ($r | Out-String)

    # ------------------------------------------------------------------
    # 5. Reader: CODEX_HOME, output hygiene
    # ------------------------------------------------------------------
    $h = New-Home
    [void](Write-Rollout $h $DayDir (New-RolloutName) @((New-Line (New-Win 49 300 (Unix (Plus 120))) 'null')))
    $env:CODEX_HOME = $h
    $r = Get-CodexRateLimitReading -Now $T0
    Assert-True 'reader: no -CodexHome: the CODEX_HOME variable is used' { $null -ne $r -and $r.FiveHour -eq 49 } ($r | Out-String)
    Assert-True 'Get-CodexHomePath: an argument wins over the variable' { (Get-CodexHomePath 'X:\given') -ceq 'X:\given' } ''
    Assert-True 'Get-CodexHomePath: no argument: the variable' { (Get-CodexHomePath '') -ceq $h } ''
    $env:CODEX_HOME = $null
    Assert-True 'Get-CodexHomePath: no argument, no variable: the .codex folder in the user home (name only, nothing read)' { (Get-CodexHomePath '') -ceq (Join-Path $HOME '.codex') } ''
    $env:CODEX_HOME = Join-Path $Root 'unused-env-codex-home'

    $secretText = 'SECRET-MARKER-7731'
    $h = New-Home
    [void](Write-Rollout $h $DayDir (New-RolloutName) @(
            ('{"timestamp":"2026-12-14T09:50:00.000Z","type":"response_item","payload":{"type":"message","text":"' + $secretText + '"}}'),
            (New-Line (New-Win 50 300 (Unix (Plus 120))) (New-Win 25 10080 (Unix (Plus 5000))) (',"note":"' + $secretText + '"'))))
    $all = @(& { Get-CodexRateLimitReading -CodexHome $h -Now $T0 } *>&1)
    Assert-True 'reader: one output object only, no other stream output' { $all.Count -eq 1 -and $all[0] -is [hashtable] } ("count " + $all.Count)
    Assert-True 'reader: the returned data has no text of the log' { -not (($all[0] | ConvertTo-Json -Depth 4).Contains($secretText)) } ''
    Assert-True 'reader: the returned data holds numbers, times and the source text only' {
        $bad = @($all[0].GetEnumerator() | Where-Object { -not (($_.Value -is [double]) -or ($_.Value -is [datetime]) -or ($_.Key -ceq 'Source')) })
        $bad.Count -eq 0
    } ''
    $nullNow = Get-CodexRateLimitReading -CodexHome (Join-Path $Root 'no-such-home')
    Assert-True 'reader: no -Now given and nothing to read: null' { $null -eq $nullNow } ''

    # ------------------------------------------------------------------
    # 6. Hook: no state, no log: the no-source nudge once per session
    # ------------------------------------------------------------------
    $hEmpty = New-Home
    $s = Join-Path $Root 'st-nosource.json'
    $r = Invoke-CodexHook (New-HookJson 'SessionStart' 's1') $s (Iso $T0) $hEmpty
    $j = ConvertFrom-Out $r
    $ctx = Get-Ctx $r
    Assert-True 'nosource: SessionStart s1: exit 0, one JSON object' { $r.Code -eq 0 -and $null -ne $j -and $r.Out.TrimStart().StartsWith('{') } "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'nosource: hookEventName is SessionStart' { (Get-Evt $r) -ceq 'SessionStart' } $r.Out
    Assert-True 'nosource: the nudge says No usage source and names /status' { $ctx.Contains('No usage source') -and $ctx.Contains('/status') } $ctx
    Assert-True 'nosource: the nudge ends with the quoted RULES.md path' { $ctx.EndsWith('"' + (Join-Path $GuardDir 'RULES.md') + '"') } $ctx
    Assert-True 'nosource: no systemMessage for this action' { -not ($j.PSObject.Properties.Name -contains 'systemMessage') } $r.Out
    Assert-True 'nosource: state has noSourceSession s1 and lastNudge = now' { (Get-State $s).noSourceSession -ceq 's1' -and ([string](Get-State $s).lastNudge) -ceq (Iso $T0) } (Get-StateText $s)
    $before = Get-StateText $s
    $r = Invoke-CodexHook (New-HookJson 'SessionStart' 's1') $s (Iso (Plus 11)) $hEmpty
    Assert-True 'nosource: s1 again 11 minutes later (SessionStart): quiet, state unchanged' { (Test-Quiet $r) -and (Get-StateText $s) -ceq $before } "out '$($r.Out)'"
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 11)) $hEmpty
    Assert-True 'nosource: s1 again 11 minutes later (UserPromptSubmit): quiet' { Test-Quiet $r } "out '$($r.Out)'"
    $r = Invoke-CodexHook (New-HookJson 'SessionStart' 's2') $s (Iso (Plus 11)) $hEmpty
    Assert-True 'nosource: new session s2 gets the nudge' { (Get-Ctx $r).Contains('No usage source') -and (Get-State $s).noSourceSession -ceq 's2' } "out '$($r.Out)'"

    $hBad = New-Home
    [void](Write-Rollout $hBad $DayDir (New-RolloutName) @((New-Line (New-Win 40 60 (Unix (Plus 120))) 'null')))
    $s = Join-Path $Root 'st-nosource-badlog.json'
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso $T0) $hBad
    Assert-True 'nosource: a log with no usable window gives the same nudge (UserPromptSubmit)' { (Get-Evt $r) -ceq 'UserPromptSubmit' -and (Get-Ctx $r).Contains('No usage source') } "out '$($r.Out)'"
    Assert-True 'nosource: no reading is recorded from an unusable log' { $null -eq (Get-State $s).readings.fiveHour -and $null -eq (Get-State $s).readings.weekly } (Get-StateText $s)

    # ------------------------------------------------------------------
    # 7. Hook: a log with low usage: the reading is recorded, no nudge
    # ------------------------------------------------------------------
    $hLow = New-Home
    [void](Write-Rollout $hLow $DayDir (New-RolloutName) @((New-Line (New-Win 40 300 (Unix (Plus 120))) (New-Win 20 10080 (Unix (Plus 5000))))))
    $s = Join-Path $Root 'st-low.json'
    $r = Invoke-CodexHook (New-HookJson 'SessionStart' 's1') $s (Iso $T0) $hLow
    $st = Get-State $s
    Assert-True 'low log: quiet (no nudge)' { Test-Quiet $r } "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'low log: state has both readings from codex-rollout' { $null -ne $st -and $st.readings.fiveHour.percent -eq 40 -and $st.readings.weekly.percent -eq 20 -and $st.readings.fiveHour.source -ceq 'codex-rollout' -and $st.readings.weekly.source -ceq 'codex-rollout' } (Get-StateText $s)
    Assert-True 'low log: the reset times are stored' { $st.readings.fiveHour.resetsAt -ceq (Iso (Plus 120)) -and $st.readings.weekly.resetsAt -ceq (Iso (Plus 5000)) } (Get-StateText $s)
    Assert-True 'low log: lastCheck = now, no nosource mark, no wrap-up mark' { $st.lastCheck -ceq (Iso $T0) -and $null -eq $st.noSourceSession -and $null -eq $st.wrapupAnnouncedAt -and $null -eq $st.pausedUntil } (Get-StateText $s)
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 11)) $hLow
    Assert-True 'low log: 11 minutes later: still quiet, lastCheck moves to the new time' { (Test-Quiet $r) -and (Get-State $s).lastCheck -ceq (Iso (Plus 11)) } "out '$($r.Out)'"

    # ------------------------------------------------------------------
    # 8. Hook: weekly 92 percent: wrap-up, once
    # ------------------------------------------------------------------
    $hHigh = New-Home
    [void](Write-Rollout $hHigh $DayDir (New-RolloutName) @((New-Line (New-Win 30 300 (Unix (Plus 120))) (New-Win 92 10080 (Unix (Plus 3000))))))
    $s = Join-Path $Root 'st-high.json'
    $r = Invoke-CodexHook (New-HookJson 'SessionStart' 's1') $s (Iso $T0) $hHigh
    $j = ConvertFrom-Out $r
    $ctx = Get-Ctx $r
    Assert-True 'wrap-up: exit 0, hookEventName is SessionStart' { $r.Code -eq 0 -and (Get-Evt $r) -ceq 'SessionStart' } "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'wrap-up: the nudge says the limit was reached, weekly 92%, handoff note' { $ctx.Contains('Usage limit reached') -and $ctx.Contains('weekly 92%') -and $ctx.Contains('Write the handoff note') } $ctx
    Assert-True 'wrap-up: the nudge has -Adapter codex on the -Status line' { $ctx.Contains('" -Status -Adapter codex') } $ctx
    Assert-True 'wrap-up: the nudge has 60 words or fewer' { (Get-WordCount $ctx) -le 60 } ("words " + (Get-WordCount $ctx))
    Assert-True 'wrap-up: the systemMessage line for the user is there' { (Get-SysMsg $r).Contains('plan limit is over') } $r.Out
    $st = Get-State $s
    Assert-True 'wrap-up: state has the weekly reading, pausedUntil = reset + 2 minutes, wrapupAnnouncedAt = now' { $st.readings.weekly.percent -eq 92 -and $st.pausedUntil -ceq (Iso ((Plus 3000).AddMinutes(2))) -and $st.wrapupAnnouncedAt -ceq (Iso $T0) -and $st.lastNudge -ceq (Iso $T0) } (Get-StateText $s)
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 1)) $hHigh
    $st = Get-State $s
    Assert-True 'wrap-up: 1 minute later: quiet, wrap-up mark and lastNudge stay' { (Test-Quiet $r) -and $st.wrapupAnnouncedAt -ceq (Iso $T0) -and $st.lastNudge -ceq (Iso $T0) } "out '$($r.Out)' state $(Get-StateText $s)"
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 11)) $hHigh
    Assert-True 'wrap-up: 11 minutes later: the paused nudge, event UserPromptSubmit, user line says paused' { (Get-Evt $r) -ceq 'UserPromptSubmit' -and (Get-Ctx $r).Contains('over a limit') -and (Get-SysMsg $r).Contains('paused') } "out '$($r.Out)'"

    $s = Join-Path $Root 'st-high-ups.json'
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's9') $s (Iso $T0) $hHigh
    Assert-True 'wrap-up on UserPromptSubmit: the event name is echoed' { (Get-Evt $r) -ceq 'UserPromptSubmit' -and (Get-Ctx $r).Contains('Usage limit reached') } "out '$($r.Out)'"

    # ------------------------------------------------------------------
    # 9. Hook: resume order (rule D6)
    # ------------------------------------------------------------------
    $hStale = New-Home
    [void](Write-Rollout $hStale $DayDir (New-RolloutName) @((New-Line (New-Win 30 300 (Unix (Plus -10))) (New-Win 92 10080 (Unix (Plus -3))))) (Plus -60))
    $resumeProps = {
        @{
            lastCheck         = (Iso (Plus -30))
            lastNudge         = (Iso (Plus -30))
            wrapupAnnouncedAt = (Iso (Plus -60))
            pausedUntil       = (Iso (Plus -1))
            readings          = @{ weekly = (New-Reading 92 -3 -60) }
        }
    }
    $s = New-StateFile 'st-resume1.json' (& $resumeProps)
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso $T0) $hStale
    $ctx = Get-Ctx $r
    Assert-True 'resume (stale log): the resume nudge comes' { (Get-Evt $r) -ceq 'UserPromptSubmit' -and $ctx.Contains('Reset time passed') -and $ctx.Contains('Read usage first') } "out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'resume (stale log): the nudge has -Adapter codex and the codex ReadUsage text' { $ctx.Contains(' -Source <tool> -Adapter codex') -and $ctx.Contains('/status') } $ctx
    Assert-True 'resume (stale log): the user line says the reset time passed' { (Get-SysMsg $r).Contains('reset time passed') } $r.Out
    Assert-True 'resume (stale log): lastNudge = now, the pause stays (no new reading)' { (Get-State $s).lastNudge -ceq (Iso $T0) -and $null -ne (Get-State $s).pausedUntil } (Get-StateText $s)
    $before = Get-StateText $s
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 1)) $hStale
    Assert-True 'resume (stale log): the nudge comes once: 1 minute later quiet, state unchanged' { (Test-Quiet $r) -and (Get-StateText $s) -ceq $before } "out '$($r.Out)'"
    # A fresh low reading arrives later: it clears the pause, with no nudge (the last nudge is recent).
    [void](Write-Rollout $hStale $DayDir (New-RolloutName 'fresh000') @((New-Line (New-Win 30 300 (Unix (Plus 200))) (New-Win 10 10080 (Unix (Plus 6000))))) (Plus -1))
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 1)) $hStale
    $st = Get-State $s
    Assert-True 'resume: a fresh low reading afterwards clears the pause (quiet)' { (Test-Quiet $r) -and $null -eq $st.pausedUntil -and $st.readings.weekly.percent -eq 10 -and $st.readings.fiveHour.percent -eq 30 -and $null -eq $st.wrapupAnnouncedAt } "out '$($r.Out)' state $(Get-StateText $s)"
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 11)) $hStale
    Assert-True 'resume: after the pause is cleared: quiet again' { Test-Quiet $r } "out '$($r.Out)'"

    $hFresh = New-Home
    [void](Write-Rollout $hFresh $DayDir (New-RolloutName) @((New-Line (New-Win 30 300 (Unix (Plus 200))) (New-Win 10 10080 (Unix (Plus 6000))))) (Plus -1))
    $s = New-StateFile 'st-resume2.json' (& $resumeProps)
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso $T0) $hFresh
    $st = Get-State $s
    Assert-True 'resume (fresh low log): the resume nudge still comes (decided on the state before the reading)' { (Get-Ctx $r).Contains('Reset time passed') -and (Get-SysMsg $r).Contains('reset time passed') } "out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'resume (fresh low log): the reading is recorded and the pause is cleared in the same call' { $null -eq $st.pausedUntil -and $st.readings.weekly.percent -eq 10 -and $st.readings.weekly.source -ceq 'codex-rollout' -and $st.lastNudge -ceq (Iso $T0) } (Get-StateText $s)
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 11)) $hFresh
    Assert-True 'resume (fresh low log): 11 minutes later: quiet' { Test-Quiet $r } "out '$($r.Out)'"

    # ------------------------------------------------------------------
    # 10. Hook: opt-out, disabled state, unreadable state
    # ------------------------------------------------------------------
    $h95 = New-Home
    [void](Write-Rollout $h95 $DayDir (New-RolloutName) @((New-Line (New-Win 20 300 (Unix (Plus 120))) (New-Win 95 10080 (Unix (Plus 3000))))))
    $s = Join-Path $Root 'st-optout.json'
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '1'
    try {
        $r = Invoke-CodexHook (New-HookJson 'SessionStart' 's1') $s (Iso $T0) $h95
        $r2 = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso $T0) (Join-Path $Root 'no-such-home')
    } finally { $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null }
    Assert-True 'opt-out env: no output, no state file (the 95 percent log is not used)' { (Test-Quiet $r) -and (Test-Quiet $r2) -and -not (Test-Path -LiteralPath $s) } "out '$($r.Out)' '$($r2.Out)'"
    $stOpt = New-StateFile 'st-optout-old.json' @{ lastCheck = (Iso (Plus -30)); readings = @{ fiveHour = (New-Reading 40 120 -30) } }
    $before = Get-StateText $stOpt
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '1'
    try { $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $stOpt (Iso $T0) $h95 } finally { $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null }
    Assert-True 'opt-out env: an old state file stays unchanged' { (Test-Quiet $r) -and (Get-StateText $stOpt) -ceq $before } "out '$($r.Out)'"

    $disProps = { param([bool]$on) @{ enabled = $on; lastCheck = (Iso (Plus -30)); readings = @{ fiveHour = (New-Reading 40 120 -30) } } }
    $sDis = New-StateFile 'st-disabled.json' (& $disProps $false)
    $before = Get-StateText $sDis
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $sDis (Iso $T0) $h95
    Assert-True 'state enabled=false: no output, state unchanged (the log is not read, so no reading is recorded)' { (Test-Quiet $r) -and (Get-StateText $sDis) -ceq $before -and $null -eq (Get-State $sDis).readings.weekly } "out '$($r.Out)' state $(Get-StateText $sDis)"
    $sDis2 = Join-Path $Root 'st-disabled-new.json'
    [IO.File]::WriteAllText($sDis2, '{"enabled":false}')
    $r = Invoke-CodexHook (New-HookJson 'SessionStart' 's1') $sDis2 (Iso $T0) $h95
    Assert-True 'state enabled=false, SessionStart: quiet, file bytes unchanged' { (Test-Quiet $r) -and (Get-StateText $sDis2) -ceq '{"enabled":false}' } "out '$($r.Out)'"
    $sEn = New-StateFile 'st-enabled.json' (& $disProps $true)
    $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $sEn (Iso $T0) $h95
    Assert-True 'control: the same log with enabled=true gives the wrap-up (the log was effective)' { (Get-Ctx $r).Contains('Usage limit reached') -and (Get-State $sEn).readings.weekly.percent -eq 95 } "out '$($r.Out)'"

    $badStates = [ordered]@{ 'not json' = 'not json'; 'empty' = ''; 'white space only' = "  `r`n  " }
    foreach ($key in $badStates.Keys) {
        $s = Join-Path $Root ('st-bad-' + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json')
        [IO.File]::WriteAllText($s, $badStates[$key])
        $hexBefore = Get-FileHex $s
        $warnBefore = ([regex]::Matches((Get-LogText), '"level"\s*:\s*"warn"')).Count
        foreach ($evName in @('SessionStart', 'UserPromptSubmit')) {
            $r = Invoke-CodexHook (New-HookJson $evName 's1') $s (Iso $T0) $h95
            Assert-True "unreadable state ($key), $evName : exit 0, no output, exact bytes stay" { (Test-Quiet $r) -and (Get-FileHex $s) -ceq $hexBefore } "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
        }
        $warnAfter = ([regex]::Matches((Get-LogText), '"level"\s*:\s*"warn"')).Count
        Assert-True "unreadable state ($key) : a warn line goes to the log (step usage-guard)" { $warnAfter -gt $warnBefore -and (Get-LogText) -match '"step"\s*:\s*"usage-guard"' } "warn before $warnBefore after $warnAfter"
        Assert-True "unreadable state ($key) : no temp file is left" { @(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count -eq 0 } ''
    }

    # ------------------------------------------------------------------
    # 11. Hook: quiet inputs; the CODEX_HOME variable; no real home
    # ------------------------------------------------------------------
    $quiet = [ordered]@{
        'empty stdin'        = ''
        'whitespace stdin'   = "  `r`n"
        'not json'           = 'not json'
        'JSON array'         = '[1,2]'
        'JSON string'        = '"SessionStart"'
        'unknown event Stop' = (New-HookJson 'Stop')
        'PreToolUse'         = (New-HookJson 'PreToolUse')
        'lower-case event'   = (New-HookJson 'sessionstart')
        'JSON without event' = '{"session_id":"s1"}'
        'event is a number'  = '{"hook_event_name":5,"session_id":"s1"}'
    }
    foreach ($key in $quiet.Keys) {
        $s = Join-Path $Root ('st-quiet-' + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json')
        $r = Invoke-CodexHook $quiet[$key] $s (Iso $T0) $h95
        Assert-True "quiet input ($key): exit 0, no output, no state file" { (Test-Quiet $r) -and -not (Test-Path -LiteralPath $s) } "exit $($r.Code) out '$($r.Out)' state exists: $(Test-Path -LiteralPath $s)"
    }

    $s = Join-Path $Root 'st-envhome.json'
    $env:CODEX_HOME = $h95
    try { $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso $T0) } finally { $env:CODEX_HOME = Join-Path $Root 'unused-env-codex-home' }
    Assert-True 'hook with no -CodexHome: the CODEX_HOME variable is used' { (Get-Ctx $r).Contains('Usage limit reached') -and (Get-State $s).readings.weekly.percent -eq 95 } "out '$($r.Out)' err '$($r.Err)'"

    # ------------------------------------------------------------------
    # 12. Hook: a folder name with spaces (the command path stays quoted)
    # ------------------------------------------------------------------
    foreach ($folderName in @('am guard test', ('am g' + [char]0x00FC + 'rd test'))) {
        $copyRoot = Join-Path $Root $folderName
        New-Item -ItemType Directory -Force (Join-Path $copyRoot 'hooks') | Out-Null
        New-Item -ItemType Directory -Force (Join-Path $copyRoot 'scripts\lib') | Out-Null
        Copy-Item -LiteralPath $GuardDir -Destination (Join-Path $copyRoot 'hooks\usage-guard') -Recurse
        Copy-Item -LiteralPath $AmLog -Destination (Join-Path $copyRoot 'scripts\lib\am-log.ps1')
        $copyHook = Join-Path $copyRoot 'hooks\usage-guard\adapters\codex-hook.ps1'
        $copyGuard = Join-Path $copyRoot 'hooks\usage-guard\usage-guard.ps1'
        $copyRules = Join-Path $copyRoot 'hooks\usage-guard\RULES.md'
        $s = Join-Path $Root ('st-spaces-' + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json')
        $r = Invoke-CodexHook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso $T0) $h95 $copyHook
        $ctx = Get-Ctx $r
        $shown = $folderName
        if (-not (Test-Ascii $folderName)) { $shown = 'spaces and a non-ASCII letter' }
        Assert-True "folder '$shown' : wrap-up nudge has the quoted usage-guard.ps1 path and -Adapter codex" { $r.Code -eq 0 -and $ctx.Contains('"' + $copyGuard + '" -Status -Adapter codex') } "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
        Assert-True "folder '$shown' : nudge ends with the quoted RULES.md path" { $ctx.EndsWith('"' + $copyRules + '"') } $ctx
        Assert-True "folder '$shown' : 60 words or fewer (a quoted path is one word)" { $ctx -ne '' -and (Get-WordCount $ctx) -le 60 } ("words " + (Get-WordCount $ctx))
        Assert-True "folder '$shown' : output is ASCII only" { $r.Out -ne '' -and (Test-Ascii $r.Out) } $r.Out
    }

    # ------------------------------------------------------------------
    # 13. Output rules over every output of this test
    # ------------------------------------------------------------------
    Assert-True 'outputs: at least 10 outputs were collected' { $script:AllOut.Count -ge 10 } ("count " + $script:AllOut.Count)
    Assert-True 'outputs: none has permissionDecision' { @($script:AllOut | Where-Object { $_ -match '(?i)permissionDecision' }).Count -eq 0 } ''
    Assert-True 'outputs: none has a decision key (no block, no approve)' { @($script:AllOut | Where-Object { $_ -match '"decision"\s*:' }).Count -eq 0 } ''
    Assert-True 'outputs: none has the keys continue or stopReason' { @($script:AllOut | Where-Object { $_ -match '"(continue|stopReason)"\s*:' }).Count -eq 0 } ''
    Assert-True 'outputs: all are ASCII' { @($script:AllOut | Where-Object { -not (Test-Ascii $_) }).Count -eq 0 } ''
    Assert-True 'outputs: all are one compact JSON object with no trailing white space' { @($script:AllOut | Where-Object { $_ -notmatch '^\{.*\}$' -or $_ -match '\s$' }).Count -eq 0 } ''
    Assert-True 'outputs: only the keys systemMessage and hookSpecificOutput at the top' {
        $badTop = 0
        foreach ($o in $script:AllOut) {
            $oj = $o | ConvertFrom-Json
            foreach ($pn in $oj.PSObject.Properties.Name) { if (@('systemMessage', 'hookSpecificOutput') -cnotcontains $pn) { $badTop++ } }
        }
        $badTop -eq 0
    } ''

    # ------------------------------------------------------------------
    # 14. Template providers/codex/usage-guard-hooks.json
    # ------------------------------------------------------------------
    $rawTemplate = ''
    if (Test-Path -LiteralPath $Template) { $rawTemplate = [IO.File]::ReadAllText($Template) }
    $tj = $null
    try { $tj = $rawTemplate | ConvertFrom-Json -ErrorAction Stop } catch { }
    Assert-True 'template: parses as JSON' { $null -ne $tj } 'parse error'
    Assert-True 'template: the top keys are only description and hooks' { ((@($tj.PSObject.Properties.Name) | Sort-Object) -join ',') -ceq 'description,hooks' } ((@($tj.PSObject.Properties.Name)) -join ',')
    Assert-True 'template: events are SessionStart and UserPromptSubmit' { ((@($tj.hooks.PSObject.Properties.Name) | Sort-Object) -join ',') -ceq 'SessionStart,UserPromptSubmit' } ((@($tj.hooks.PSObject.Properties.Name)) -join ',')
    Assert-True 'template: SessionStart has the matcher startup|resume' { @($tj.hooks.SessionStart).Count -eq 1 -and $tj.hooks.SessionStart[0].matcher -ceq 'startup|resume' } ''
    Assert-True 'template: UserPromptSubmit has one entry' { @($tj.hooks.UserPromptSubmit).Count -eq 1 } ''
    $expectedLine = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "<ARCHI_MAGIC_ROOT>\plugins\core\hooks\usage-guard\adapters\codex-hook.ps1"'
    foreach ($evName in @('SessionStart', 'UserPromptSubmit')) {
        $entry = @($tj.hooks.$evName)[0]
        $hk = @($entry.hooks)
        Assert-True "template $evName : one handler of type command with timeout 10" { $hk.Count -eq 1 -and $hk[0].type -ceq 'command' -and $hk[0].timeout -eq 10 } ''
        Assert-True "template $evName : command and commandWindows are both set and equal to the powershell.exe line for codex-hook.ps1" { $hk[0].command -ceq $expectedLine -and $hk[0].commandWindows -ceq $expectedLine } ([string]$hk[0].commandWindows)
        Assert-True "template $evName : the handler has only the keys type, command, commandWindows, timeout" { ((@($hk[0].PSObject.Properties.Name) | Sort-Object) -join ',') -ceq 'command,commandWindows,timeout,type' } ((@($hk[0].PSObject.Properties.Name)) -join ',')
        Assert-True "template $evName : after the placeholder is replaced the script file exists" {
            $line = ([string]$hk[0].commandWindows).Replace('<ARCHI_MAGIC_ROOT>', $RepoRoot)
            $m = [regex]::Match($line, '-File "([^"]+)"')
            $m.Success -and (Test-Path -LiteralPath $m.Groups[1].Value -PathType Leaf) -and $m.Groups[1].Value.EndsWith('codex-hook.ps1')
        } ''
    }
    Assert-True 'template: the raw text holds the escaped backslashes and the placeholder once per line' { ([regex]::Matches($rawTemplate, [regex]::Escape('<ARCHI_MAGIC_ROOT>\\plugins\\core\\hooks\\usage-guard\\adapters\\codex-hook.ps1'))).Count -eq 4 } ''
    Assert-True 'template: no hook output field that blocks, no permissionDecision' { -not ($rawTemplate -match '(?i)permissionDecision|"decision"') } ''

    # ------------------------------------------------------------------
    # 15. README section
    # ------------------------------------------------------------------
    $readme = [IO.File]::ReadAllText($ReadmeFile)
    Assert-True 'README: exactly one "## Usage guard" section' { ([regex]::Matches($readme, '(?m)^## Usage guard\s*$')).Count -eq 1 } ''
    $section = [regex]::Match($readme, '(?ms)^## Usage guard\s*$.*?(?=^## |\z)').Value
    Assert-True 'README: the section names the template, the hooks folder step, /hooks and trust' { $section.Contains('providers/codex/usage-guard-hooks.json') -and $section.Contains('hooks.json') -and $section.Contains('/hooks') -and $section -match '(?i)trust' } ''
    Assert-True 'README: the section names <ARCHI_MAGIC_ROOT>, commandWindows and cmd.exe' { $section.Contains('<ARCHI_MAGIC_ROOT>') -and $section.Contains('commandWindows') -and $section.Contains('cmd.exe') } ''
    Assert-True 'README: the section says percent LEFT and percent USED, and has the unconfirmed mark' { $section.Contains('percent LEFT') -and $section.Contains('percent USED') -and $section.Contains('(unconfirmed)') } ''
    Assert-True 'README: the section has codex resume --last, the opt-out variable and -Disable' { $section.Contains('codex resume --last') -and $section.Contains('ARCHI_MAGIC_NO_USAGE_GUARD=1') -and $section.Contains('-Disable') } ''
    Assert-True 'README: the section says what the hook reads and what it does not read' { $section -match '(?i)no text' -and $section -match '(?i)network' -and $section -match 'auth' } ''
    Assert-True 'README: the file is ASCII only' { Test-Ascii $readme } ''

    # ------------------------------------------------------------------
    # 16. Static checks over the files of this task
    # ------------------------------------------------------------------
    $taskFiles = @($AdapterFile, $ReaderPath, $Hook, $Template, $ReadmeFile, $PSCommandPath)
    $forbidden = 'credential|oauth|Authorization|Invoke-WebRequest|Invoke-RestMethod|api\.anthropic|WebClient|HttpClient|Net\.Sockets|auth\.json|access[_-]?token|refresh[_-]?token|tokens?\.json'
    $commentKind = [System.Management.Automation.Language.TokenKind]::Comment
    function Get-Parsed([string]$path) {
        $tokens = $null; $errors = $null
        [void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
        return @{ Tokens = @($tokens); Errors = @($errors) }
    }
    foreach ($f in $taskFiles) {
        if (-not (Test-Path -LiteralPath $f)) { Assert-True ('static: file exists: ' + $f) { $false } 'missing'; continue }
        $rel = $f.Substring($RepoRoot.Length + 1)
        $bytes = [IO.File]::ReadAllBytes($f)
        $badBytes = @($bytes | Where-Object { $_ -gt 127 }).Count
        Assert-True "static: ASCII only: $rel" { $badBytes -eq 0 } "$badBytes non-ASCII bytes"
        $ext = [IO.Path]::GetExtension($f).ToLowerInvariant()
        if ($ext -eq '.ps1' -or $ext -eq '.psd1') {
            $parsed = Get-Parsed $f
            $msg = ''
            if ($parsed.Errors.Count -gt 0) { $msg = [string]$parsed.Errors[0].Message }
            Assert-True "static: parses with 0 errors: $rel" { $parsed.Errors.Count -eq 0 } $msg
        }
        if ($f -ne $PSCommandPath) {
            $raw = [IO.File]::ReadAllText($f)
            Assert-True "static: no permissionDecision, not even in a comment: $rel" { -not ($raw -match '(?i)permissionDecision') } 'found'
            if ($ext -eq '.ps1' -or $ext -eq '.psd1') {
                $parsed = Get-Parsed $f
                $code = (@($parsed.Tokens | Where-Object { $_.Kind -ne $commentKind } | ForEach-Object { $_.Text }) -join "`n")
                $hit = [regex]::Match($code, $forbidden, [Text.RegularExpressions.RegexOptions]::IgnoreCase)
                $detail = ''
                if ($hit.Success) { $detail = "code has '" + $hit.Value + "'" }
                Assert-True "static: no secret or network word in code: $rel" { -not $hit.Success } $detail
            }
        }
    }
    foreach ($f in @($ReaderPath, $Hook)) {
        $raw = [IO.File]::ReadAllText($f)
        $rel = $f.Substring($RepoRoot.Length + 1)
        Assert-True "static: always exits 0 or is a function file: $rel" { ($f -eq $ReaderPath) -or ($raw -match '(?m)^exit 0\s*$') } ''
    }
    Assert-True 'static: the reader file has no param block at the top level (dot-sourcing runs no code)' {
        $ast = [System.Management.Automation.Language.Parser]::ParseFile($ReaderPath, [ref]$null, [ref]$null)
        ($null -eq $ast.ParamBlock) -and (@($ast.EndBlock.Statements | Where-Object { $_ -isnot [System.Management.Automation.Language.FunctionDefinitionAst] }).Count -eq 0)
    } ''
} finally {
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $origOptOut
    $env:ARCHI_MAGIC_LOG_DIR = $origLog
    $env:CODEX_HOME = $origCodexHome
    try { Remove-Item -Recurse -Force -LiteralPath $Root } catch { }
}
Write-Host ("{0} asserts, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL no asserts ran'; exit 1 }
exit [int]($script:Fail -gt 0)
