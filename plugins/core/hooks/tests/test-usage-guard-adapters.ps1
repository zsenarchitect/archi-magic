<#
.SYNOPSIS
  Tests for the usage guard adapters: the descriptors in hooks/usage-guard/adapters,
  the decision table and the nudge text. Hermetic: the core is dot-sourced in this
  process, the clock is fixed, temp folders only. No network, no real session.

  The loop over EVERY file in hooks/usage-guard/adapters/*.psd1 is the extension
  point for a new provider. A new valid .psd1 passes with no change to this file.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-usage-guard-adapters.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$GuardDir = (Resolve-Path (Join-Path $PSScriptRoot '..\usage-guard')).Path
$Core = Join-Path $GuardDir 'usage-guard-core.ps1'
$AdaptersDir = Join-Path $GuardDir 'adapters'
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-usage-guard-adapters-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
$Inv = [Globalization.CultureInfo]::InvariantCulture
$T0 = [datetime]::Parse('2026-12-13T10:00:00Z', $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal)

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
function Get-WordCount([string]$text) {
    # Count the words of a nudge: a text in double quotes counts as ONE word (a path can hold spaces).
    $t = [regex]::Replace($text, '"[^"]*"', 'Q')
    return @($t -split '\s+' | Where-Object { $_ -ne '' }).Count
}
function Test-Ascii([string]$text) {
    foreach ($c in $text.ToCharArray()) { if ([int]$c -gt 127) { return $false } }
    return $true
}
function New-State([hashtable]$props) { return (ConvertTo-UsageGuardState $props) }
function New-Reading([double]$percent, $resetsAt, $recordedAt) {
    $r = @{ percent = $percent; source = 'test'; recordedAt = (Iso $recordedAt); resetsAt = $null }
    if ($null -ne $resetsAt) { $r.resetsAt = (Iso $resetsAt) }
    return $r
}
function Get-Act($state, $now, $adapter, [string]$hookEvent = 'UserPromptSubmit', [string]$sid = 's1') {
    return (Get-UsageGuardDecision $state $now $adapter $hookEvent $sid).Action
}
function Write-Descriptor([string]$dir, [string]$name, [string]$body) {
    [IO.File]::WriteAllText((Join-Path $dir ($name + '.psd1')), $body, (New-Object Text.UTF8Encoding $false))
}

$origOptOut = $env:ARCHI_MAGIC_NO_USAGE_GUARD
try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null
    . $Core

    $spaced = Join-Path $Root 'plugin cache\usage guard'
    $rulesPath = Join-Path $spaced 'RULES.md'
    $guardPs1 = Join-Path $spaced 'usage-guard.ps1'
    $cmdLine = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + $guardPs1 + '" -Record -FiveHour <pct> -FiveHourResetsAt <iso> -Weekly <pct> -WeeklyResetsAt <iso> -Overage <pct> -Source <tool>'
    $utcMinus5 = [TimeZoneInfo]::CreateCustomTimeZone('TestMinus5', [TimeSpan]::FromHours(-5), 'TestMinus5', 'TestMinus5')

    # States used by the nudge tests. 5-hour 88 percent, weekly 41 percent, reset in 120 min.
    $pausedState = New-State @{
        lastCheck = (Iso (Plus -1)); lastNudge = (Iso (Plus -1))
        readings = @{ fiveHour = (New-Reading 88 (Plus 120) (Plus -1)); weekly = (New-Reading 41 (Plus 9000) (Plus -1)) }
        pausedUntil = (Iso (Plus 122))
    }
    $unknownState = New-State @{
        readings = @{ fiveHour = (New-Reading 91 $null (Plus -1)) }
        resumeUnknown = $true
    }
    $actions = @('check', 'wrapup', 'paused', 'resume', 'nosource')

    # ------------------------------------------------------------------
    # 1. Every adapter file: contract and nudges (the PR 2 extension point)
    # ------------------------------------------------------------------
    $files = @(Get-ChildItem -LiteralPath $AdaptersDir -Filter '*.psd1' -File)
    Assert-True 'adapters folder: at least two descriptors' { $files.Count -ge 2 } "found $($files.Count)"
    foreach ($file in $files) {
        $name = $file.BaseName
        $ad = $null
        try { $ad = Import-UsageGuardAdapter $name $AdaptersDir } catch { }
        Assert-True "adapter ${name}: imports" { $null -ne $ad } 'import failed'
        if ($null -eq $ad) { continue }
        $problems = @()
        try { $problems = @(Test-UsageGuardAdapter $ad $name) } catch { $problems = @('Test-UsageGuardAdapter threw: ' + $_.Exception.Message) }
        Assert-True "adapter ${name}: contract has no problems" { $problems.Count -eq 0 } ($problems -join '; ')
        Assert-Equal "adapter ${name}: Name equals the file name" { $ad.Name } $name
        Assert-True "adapter ${name}: file is ASCII" { Test-Ascii ([IO.File]::ReadAllText($file.FullName)) } 'non-ASCII character'

        # Do not use $name in a test block: Assert-True has a local variable $name. Use $an and $isClaude.
        $an = $name
        $isClaude = ($name -match '^claude-')
        foreach ($action in $actions) {
            $n = ''
            try { $n = New-UsageGuardNudge ([pscustomobject]@{ Action = $action; Reason = 'test' }) $pausedState $ad $spaced $utcMinus5 } catch { $n = 'error: ' + $_.Exception.Message }
            $words = Get-WordCount $n
            Assert-True "adapter ${name}: $action nudge has 1 to 60 words" { $words -ge 1 -and $words -le 60 } "words $words : $n"
            # The word budget by the core counter (a text in double quotes counts as one word). It holds for every file, with the -Adapter text.
            $coreWords = Get-UsageGuardWordCount $n -QuotedAsOne
            Assert-True "adapter ${name}: $action nudge has 60 words or fewer by Get-UsageGuardWordCount -QuotedAsOne" { $coreWords -ge 1 -and $coreWords -le 60 } "words $coreWords : $n"
            # A Claude adapter gets no -Adapter text. Any other adapter gets -Adapter <name> on the -Record line (check, resume) and on the -Status line (wrapup).
            if ($action -eq 'check' -or $action -eq 'resume') {
                if ($isClaude) { Assert-True "adapter ${name}: $action nudge has no -Adapter text (Claude adapter)" { -not $n.Contains('-Adapter') } $n }
                else { Assert-True "adapter ${name}: $action nudge has -Adapter $name after -Source <tool>" { $n.Contains(' -Source <tool> -Adapter ' + $an) } $n }
            }
            if ($action -eq 'wrapup') {
                if ($isClaude) { Assert-True "adapter ${name}: wrapup nudge has no -Adapter text (Claude adapter)" { -not $n.Contains('-Adapter') } $n }
                else { Assert-True "adapter ${name}: wrapup nudge has -Adapter $name after -Status" { $n.Contains('" -Status -Adapter ' + $an + ' ') } $n }
            }
            Assert-True "adapter ${name}: $action nudge ends with the quoted RULES.md path" { $n.EndsWith('"' + $rulesPath + '"') } $n
            Assert-True "adapter ${name}: $action nudge is ASCII (for an ASCII path)" { Test-Ascii $n } $n
            Assert-True "adapter ${name}: $action nudge is one line" { $n -notmatch "[\r\n]" } $n
            if ($action -eq 'check' -or $action -eq 'resume') {
                Assert-True "adapter ${name}: $action nudge has the quoted CLI path" { $n.Contains('"' + $guardPs1 + '"') } $n
                Assert-True "adapter ${name}: $action nudge has the exact command line" { $n.Contains($cmdLine) } $n
            }
            if ($action -eq 'check' -or $action -eq 'resume' -or $action -eq 'nosource') {
                $first = [regex]::Match($ad.ReadUsage, '^.+?[.!?](\s|$)').Value.Trim()
                if ($first -eq '') { $first = $ad.ReadUsage.Trim() }
                Assert-True "adapter ${name}: $action nudge has the ReadUsage text (whole, or its first sentence)" { $n.Contains($ad.ReadUsage.Trim()) -or $n.Contains($first) } $n
            }
        }
    }

    # ------------------------------------------------------------------
    # 2. The two Claude Code adapters
    # ------------------------------------------------------------------
    $desk = Import-UsageGuardAdapter 'claude-desktop' $AdaptersDir
    $cli = Import-UsageGuardAdapter 'claude-cli' $AdaptersDir
    Assert-True 'desktop adapter: has a usage source' { $desk.HasUsageSource -eq $true } ''
    Assert-True 'cli adapter: has no usage source' { $cli.HasUsageSource -eq $false } ''
    Assert-True 'desktop adapter: ReadUsage names get_usage' { $desk.ReadUsage -match 'mcp__ccd_session_mgmt__get_usage' } $desk.ReadUsage
    Assert-True 'desktop adapter: in-session resume names CronCreate' { $desk.ResumeInSession -match 'CronCreate' } $desk.ResumeInSession
    Assert-True 'desktop adapter: scheduled resume names create_scheduled_task, fireAt, the handoff note' { $desk.ResumeScheduled -match 'create_scheduled_task' -and $desk.ResumeScheduled -match 'fireAt' -and $desk.ResumeScheduled -match 'handoff note' } $desk.ResumeScheduled
    Assert-True 'cli adapter: ReadUsage says to call a get_usage tool if there is one' { $cli.ReadUsage -match 'get_usage' } $cli.ReadUsage
    Assert-Equal 'cli adapter: no scheduled resume text' { $cli.ResumeScheduled } ''
    Assert-True 'desktop adapter: check nudge has the whole ReadUsage text' { (New-UsageGuardNudge ([pscustomobject]@{ Action = 'check' }) $pausedState $desk $spaced).Contains($desk.ReadUsage) } ''
    Assert-True 'desktop adapter: resume nudge has the whole ReadUsage text' { (New-UsageGuardNudge ([pscustomobject]@{ Action = 'resume' }) $pausedState $desk $spaced).Contains($desk.ReadUsage) } ''

    # ------------------------------------------------------------------
    # 3. Entrypoint selection
    # ------------------------------------------------------------------
    Assert-Equal 'entrypoint claude-desktop -> desktop' { Select-UsageGuardAdapterName 'claude-desktop' $AdaptersDir } 'claude-desktop'
    Assert-Equal 'entrypoint Claude-Desktop (case) -> desktop' { Select-UsageGuardAdapterName 'Claude-Desktop' $AdaptersDir } 'claude-desktop'
    Assert-Equal 'entrypoint cli -> cli' { Select-UsageGuardAdapterName 'cli' $AdaptersDir } 'claude-cli'
    Assert-Equal 'entrypoint empty -> cli' { Select-UsageGuardAdapterName '' $AdaptersDir } 'claude-cli'
    Assert-Equal 'entrypoint null -> cli' { Select-UsageGuardAdapterName $null $AdaptersDir } 'claude-cli'
    Assert-Equal 'entrypoint claude-vscode -> cli' { Select-UsageGuardAdapterName 'claude-vscode' $AdaptersDir } 'claude-cli'
    Assert-Equal 'entrypoint desktop, no dir given -> desktop' { Select-UsageGuardAdapterName 'claude-desktop' } 'claude-desktop'
    Assert-Equal 'import: no folder given uses the adapters folder beside the core' { (Import-UsageGuardAdapter 'claude-cli').Name } 'claude-cli'
    $emptyDir = Join-Path $Root 'empty-adapters'
    New-Item -ItemType Directory -Force $emptyDir | Out-Null
    Assert-Equal 'entrypoint desktop but no desktop file in the folder -> cli' { Select-UsageGuardAdapterName 'claude-desktop' $emptyDir } 'claude-cli'

    # ------------------------------------------------------------------
    # 4. Broken descriptors in a temp folder
    # ------------------------------------------------------------------
    $bad = Join-Path $Root 'bad-adapters'
    New-Item -ItemType Directory -Force $bad | Out-Null
    $okBody = @"
@{
    Name = 'good'
    HasUsageSource = `$true
    ReadUsage = 'Call the usage tool.'
    ResumeInSession = ''
    ResumeScheduled = ''
    ResumeNotify = 'Tell the user.'
    Hooks = @('UserPromptSubmit')
}
"@
    Write-Descriptor $bad 'good' $okBody
    $g = Import-UsageGuardAdapter 'good' $bad
    Assert-Equal 'temp descriptor, valid: no problems' { @(Test-UsageGuardAdapter $g 'good').Count } '0'

    Write-Descriptor $bad 'noread' ($okBody -replace "(?m)^\s*ReadUsage.*\r?\n", '' -replace "'good'", "'noread'")
    $p = @(Test-UsageGuardAdapter (Import-UsageGuardAdapter 'noread' $bad) 'noread')
    Assert-True 'temp descriptor, missing ReadUsage: reported' { $p.Count -ge 1 -and ($p -join ' ') -match 'ReadUsage' } ($p -join '; ')

    Write-Descriptor $bad 'other' $okBody
    $p = @(Test-UsageGuardAdapter (Import-UsageGuardAdapter 'other' $bad) 'other')
    Assert-True 'temp descriptor, Name differs from the file name: reported' { $p.Count -ge 1 -and ($p -join ' ') -match 'Name' } ($p -join '; ')

    Write-Descriptor $bad 'wide' ($okBody -replace "'Tell the user.'", "'Tell the user caf$([char]0x00E9).'" -replace "'good'", "'wide'")
    $p = @(Test-UsageGuardAdapter (Import-UsageGuardAdapter 'wide' $bad) 'wide')
    Assert-True 'temp descriptor, non-ASCII text: reported' { $p.Count -ge 1 -and ($p -join ' ') -match 'ASCII' } ($p -join '; ')

    $long = ((1..51) | ForEach-Object { 'word' }) -join ' '
    Write-Descriptor $bad 'long' ($okBody -replace "'Tell the user.'", "'$long'" -replace "'good'", "'long'")
    $p = @(Test-UsageGuardAdapter (Import-UsageGuardAdapter 'long' $bad) 'long')
    Assert-True 'temp descriptor, a text of 51 words: reported' { $p.Count -ge 1 -and ($p -join ' ') -match '50 words' } ($p -join '; ')

    $fifty = ((1..50) | ForEach-Object { 'word' }) -join ' '
    Write-Descriptor $bad 'fifty' ($okBody -replace "'Tell the user.'", "'$fifty'" -replace "'good'", "'fifty'")
    $p = @(Test-UsageGuardAdapter (Import-UsageGuardAdapter 'fifty' $bad) 'fifty')
    Assert-Equal 'temp descriptor, a text of 50 words: no problems' { $p.Count } '0'

    $longFirst = ((1..14) | ForEach-Object { 'word' }) -join ' '
    Write-Descriptor $bad 'longfirst' ($okBody -replace "'Call the usage tool.'", "'$longFirst. Next.'" -replace "'good'", "'longfirst'")
    $p = @(Test-UsageGuardAdapter (Import-UsageGuardAdapter 'longfirst' $bad) 'longfirst')
    Assert-True 'temp descriptor, first sentence of ReadUsage over 13 words: reported' { $p.Count -ge 1 -and ($p -join ' ') -match 'first sentence' } ($p -join '; ')

    Write-Descriptor $bad 'notbool' ($okBody -replace '\$true', "'yes'" -replace "'good'", "'notbool'")
    $p = @(Test-UsageGuardAdapter (Import-UsageGuardAdapter 'notbool' $bad) 'notbool')
    Assert-True 'temp descriptor, HasUsageSource not a bool: reported' { $p.Count -ge 1 -and ($p -join ' ') -match 'HasUsageSource' } ($p -join '; ')

    Write-Descriptor $bad 'hookstr' ($okBody -replace "@\('UserPromptSubmit'\)", "'UserPromptSubmit'" -replace "'good'", "'hookstr'")
    $p = @(Test-UsageGuardAdapter (Import-UsageGuardAdapter 'hookstr' $bad) 'hookstr')
    Assert-True 'temp descriptor, Hooks not an array: reported' { $p.Count -ge 1 -and ($p -join ' ') -match 'Hooks' } ($p -join '; ')

    Assert-True 'import: a missing file throws' { try { Import-UsageGuardAdapter 'nothere' $bad | Out-Null; $false } catch { $true } } ''
    Assert-True 'import: a name with a path part throws' { try { Import-UsageGuardAdapter '..\good' $bad | Out-Null; $false } catch { $true } } ''
    [IO.File]::WriteAllText((Join-Path $bad 'garbage.psd1'), '@{ Name = ', (New-Object Text.UTF8Encoding $false))
    Assert-True 'import: a file with a syntax error throws' { try { Import-UsageGuardAdapter 'garbage' $bad | Out-Null; $false } catch { $true } } ''
    Assert-True 'Test-UsageGuardAdapter: null is reported' { @(Test-UsageGuardAdapter $null).Count -ge 1 } ''
    Assert-True 'Test-UsageGuardAdapter: empty table is reported' { @(Test-UsageGuardAdapter @{}).Count -ge 1 } ''

    # An adapter with a long ReadUsage (valid: 45 words, first sentence short) still gets nudges of 60 words or fewer.
    $wide = @{
        Name = 'wide'; HasUsageSource = $true
        ReadUsage = ('Call the usage tool. ' + (((1..40) | ForEach-Object { 'word' }) -join ' ') + '.')
        ResumeInSession = ''; ResumeScheduled = ''; ResumeNotify = 'Tell the user.'; Hooks = @()
    }
    Assert-Equal 'long ReadUsage adapter: contract has no problems' { @(Test-UsageGuardAdapter $wide 'wide').Count } '0'
    foreach ($action in @('check', 'resume', 'nosource')) {
        $n = New-UsageGuardNudge ([pscustomobject]@{ Action = $action }) $pausedState $wide $spaced
        Assert-True "long ReadUsage adapter: $action nudge has 60 words or fewer" { (Get-WordCount $n) -le 60 } "words $(Get-WordCount $n)"
        Assert-True "long ReadUsage adapter: $action nudge still has the first sentence of ReadUsage" { $n.Contains('Call the usage tool.') } $n
    }

    # Worst case with the -Adapter text: an adapter named codex (the nudge adds " -Adapter codex", 2 words),
    # ReadUsage with a first sentence of exactly 13 words (the contract limit) and 50 words in total. The fallback
    # (first sentence only) must keep the check, resume, wrapup and nosource nudges at 60 words or fewer.
    $worstFirst = (((1..12) | ForEach-Object { 'word' }) -join ' ') + ' tool.'
    $worstRest = (((1..36) | ForEach-Object { 'more' }) -join ' ') + ' end.'
    $worst = @{
        Name = 'codex'; HasUsageSource = $true; ReadUsage = ($worstFirst + ' ' + $worstRest)
        ResumeInSession = ''; ResumeScheduled = ''; ResumeNotify = 'Tell the user.'; Hooks = @()
    }
    Assert-Equal 'worst case codex adapter: the first sentence has 13 words' { Get-UsageGuardWordCount (Get-UsageGuardFirstSentence $worst.ReadUsage) } '13'
    Assert-Equal 'worst case codex adapter: ReadUsage has 50 words' { Get-UsageGuardWordCount $worst.ReadUsage } '50'
    Assert-Equal 'worst case codex adapter: the contract has no problems' { @(Test-UsageGuardAdapter $worst 'codex').Count } '0'
    foreach ($action in @('check', 'resume', 'wrapup', 'nosource')) {
        $n = New-UsageGuardNudge ([pscustomobject]@{ Action = $action }) $pausedState $worst $spaced $utcMinus5
        $coreWords = Get-UsageGuardWordCount $n -QuotedAsOne
        Assert-True "worst case codex adapter: $action nudge has 60 words or fewer" { $coreWords -le 60 } "words $coreWords"
        if ($action -ne 'wrapup') {
            Assert-True "worst case codex adapter: $action nudge uses the first sentence of ReadUsage only (fallback)" { $n.Contains($worstFirst) -and -not $n.Contains($worstRest) } $n
        }
        if ($action -eq 'check') {
            Assert-True 'worst case codex adapter: check nudge has -Adapter codex' { $n.Contains(' -Source <tool> -Adapter codex Steps:') } $n
        }
        if ($action -eq 'resume') {
            Assert-True 'worst case codex adapter: resume nudge has -Adapter codex' { $n.Contains(' -Source <tool> -Adapter codex Resume only') } $n
        }
    }
    # ------------------------------------------------------------------
    # 5. Nudge text, one action at a time (desktop adapter)
    # ------------------------------------------------------------------
    $nCheck = New-UsageGuardNudge ([pscustomobject]@{ Action = 'check' }) $pausedState $desk $spaced $utcMinus5
    Assert-True 'check nudge: says a usage check is due' { $nCheck -match 'usage check' } $nCheck
    Assert-True 'check nudge: has -Record' { $nCheck.Contains(' -Record ') } $nCheck

    $nWrap = New-UsageGuardNudge ([pscustomobject]@{ Action = 'wrapup' }) $pausedState $desk $spaced $utcMinus5
    Assert-True 'wrapup nudge: has the 5-hour percent' { $nWrap.Contains('88%') } $nWrap
    Assert-True 'wrapup nudge: has the weekly percent' { $nWrap.Contains('41%') } $nWrap
    Assert-True 'wrapup nudge: has the resume time in the given zone' { $nWrap.Contains('2026-12-13T07:02-05:00') } $nWrap
    Assert-True 'wrapup nudge: start no new worker' { $nWrap -match 'Start no new worker' } $nWrap
    Assert-True 'wrapup nudge: stop running workers at a safe point' { $nWrap -match 'stop at a safe point' } $nWrap
    Assert-True 'wrapup nudge: write the handoff note' { $nWrap -match 'handoff note' } $nWrap
    Assert-True 'wrapup nudge: tell the user' { $nWrap -match 'Tell the user' } $nWrap
    Assert-True 'wrapup nudge: has the exact -Status command line for the resume plan' { $nWrap.Contains('-File "' + $guardPs1 + '" -Status') } $nWrap
    $nWrapLocal = New-UsageGuardNudge ([pscustomobject]@{ Action = 'wrapup' }) $pausedState $desk $spaced
    Assert-True 'wrapup nudge, no zone given: a local time with an offset' { $nWrapLocal -match '\d{4}-\d\d-\d\dT\d\d:\d\d[+-]\d\d:\d\d' } $nWrapLocal
    $nWrapUnknown = New-UsageGuardNudge ([pscustomobject]@{ Action = 'wrapup' }) $unknownState $desk $spaced $utcMinus5
    Assert-True 'wrapup nudge, no reset time known: says so, shows n/a for the missing percent' { $nWrapUnknown -match 'not known' -and $nWrapUnknown.Contains('91%') -and $nWrapUnknown.Contains('n/a%') -eq $false -and $nWrapUnknown -match 'weekly n/a' } $nWrapUnknown

    $nPaused = New-UsageGuardNudge ([pscustomobject]@{ Action = 'paused' }) $pausedState $desk $spaced $utcMinus5
    Assert-True 'paused nudge: has the time' { $nPaused.Contains('2026-12-13T07:02-05:00') } $nPaused
    Assert-True 'paused nudge: start no subagent or sub-session' { $nPaused -match 'subagent' -and $nPaused -match 'sub-session' } $nPaused

    $nResume = New-UsageGuardNudge ([pscustomobject]@{ Action = 'resume' }) $pausedState $desk $spaced $utcMinus5
    Assert-True 'resume nudge: reset time passed, read usage first' { $nResume -match 'Reset time passed' -and $nResume -match 'Read usage first' } $nResume
    Assert-True 'resume nudge: both limits below the thresholds' { $nResume -match 'both limits are below thresholds' } $nResume
    Assert-True 'resume nudge: approved work only, approvals stay with the user' { $nResume -match 'Approved work only' -and $nResume -match 'Leave approvals to the user' } $nResume

    $nNo = New-UsageGuardNudge ([pscustomobject]@{ Action = 'nosource' }) $pausedState $cli $spaced $utcMinus5
    Assert-True 'nosource nudge: no usage source in this session' { $nNo -match 'No usage source in this session' } $nNo
    Assert-True 'nosource nudge: tell the user once that only the shared rules apply' { $nNo -match 'once' -and $nNo -match 'only the shared rules apply' } $nNo
    Assert-True 'nosource nudge: do not guess' { $nNo -match 'Do not guess' } $nNo

    Assert-Equal 'nudge for none is empty' { New-UsageGuardNudge ([pscustomobject]@{ Action = 'none' }) $pausedState $desk $spaced } ''
    Assert-Equal 'nudge for an unknown action is empty' { New-UsageGuardNudge ([pscustomobject]@{ Action = 'fly' }) $pausedState $desk $spaced } ''
    Assert-Equal 'nudge for a null decision is empty' { New-UsageGuardNudge $null $pausedState $desk $spaced } ''

    # ------------------------------------------------------------------
    # 6. Decision table (fixed clock T0)
    # ------------------------------------------------------------------
    Assert-Equal 'first run, desktop: check' { Get-Act (New-State @{}) $T0 $desk } 'check'
    Assert-Equal 'first run, cli, session s1: nosource' { Get-Act (New-State @{}) $T0 $cli } 'nosource'
    $fresh9 = New-State @{ lastCheck = (Iso (Plus -9)); readings = @{ fiveHour = (New-Reading 40 (Plus 100) (Plus -9)) } }
    $fresh11 = New-State @{ lastCheck = (Iso (Plus -11)); readings = @{ fiveHour = (New-Reading 40 (Plus 100) (Plus -11)) } }
    Assert-Equal 'reading 9 min old: none' { Get-Act $fresh9 $T0 $desk } 'none'
    Assert-Equal 'reading 11 min old: check' { Get-Act $fresh11 $T0 $desk } 'check'
    Assert-Equal 'reading exactly 10 min old: check' { Get-Act (New-State @{ lastCheck = (Iso (Plus -10)) }) $T0 $desk } 'check'

    $wrapState = New-State @{
        lastCheck = (Iso (Plus -2)); lastNudge = (Iso (Plus -3))
        readings = @{ fiveHour = (New-Reading 88 (Plus 58) (Plus -2)) }
        pausedUntil = (Iso (Plus 60))
    }
    Assert-Equal 'paused, not announced: wrapup' { Get-Act $wrapState $T0 $desk } 'wrapup'
    Assert-Equal 'paused, not announced, PreToolUse: wrapup' { Get-Act $wrapState $T0 $desk 'PreToolUse' } 'wrapup'
    $annState = New-State @{
        lastCheck = (Iso (Plus -2)); lastNudge = (Iso (Plus -3)); wrapupAnnouncedAt = (Iso (Plus -3))
        readings = @{ fiveHour = (New-Reading 88 (Plus 58) (Plus -2)) }
        pausedUntil = (Iso (Plus 60))
    }
    Assert-Equal 'paused and announced, gate not passed, UserPromptSubmit: none' { Get-Act $annState $T0 $desk 'UserPromptSubmit' } 'none'
    Assert-Equal 'same state, PreToolUse: paused' { Get-Act $annState $T0 $desk 'PreToolUse' } 'paused'
    $annOld = New-State @{
        lastCheck = (Iso (Plus -12)); lastNudge = (Iso (Plus -11)); wrapupAnnouncedAt = (Iso (Plus -30))
        readings = @{ fiveHour = (New-Reading 88 (Plus 58) (Plus -12)) }
        pausedUntil = (Iso (Plus 60))
    }
    Assert-Equal 'paused and announced, gate passed (11 min), UserPromptSubmit: paused' { Get-Act $annOld $T0 $desk 'UserPromptSubmit' } 'paused'
    Assert-Equal 'paused and announced, gate passed, never nudged: paused' { Get-Act (New-State @{ wrapupAnnouncedAt = (Iso (Plus -30)); pausedUntil = (Iso (Plus 60)) }) $T0 $desk } 'paused'

    $resumeGate = New-State @{ lastNudge = (Iso (Plus -3)); lastCheck = (Iso (Plus -3)); pausedUntil = (Iso (Plus -1)); wrapupAnnouncedAt = (Iso (Plus -90)) }
    $resumeOpen = New-State @{ lastNudge = (Iso (Plus -30)); lastCheck = (Iso (Plus -30)); pausedUntil = (Iso (Plus -1)); wrapupAnnouncedAt = (Iso (Plus -90)) }
    Assert-Equal 'pausedUntil passed, gate passed: resume' { Get-Act $resumeOpen $T0 $desk } 'resume'
    Assert-Equal 'pausedUntil passed, gate not passed, UserPromptSubmit: none' { Get-Act $resumeGate $T0 $desk 'UserPromptSubmit' } 'none'
    Assert-Equal 'pausedUntil passed, gate not passed, PreToolUse: resume' { Get-Act $resumeGate $T0 $desk 'PreToolUse' } 'resume'
    Assert-Equal 'pausedUntil equal to now, never nudged: resume' { Get-Act (New-State @{ pausedUntil = (Iso $T0) }) $T0 $desk } 'resume'
    Assert-Equal 'pausedUntil 1 s ahead: not resume (wrapup)' { Get-Act (New-State @{ pausedUntil = (Iso $T0.AddSeconds(1)) }) $T0 $desk } 'wrapup'

    $s1 = New-State @{}
    Assert-Equal 'cli, no reading, session s1: nosource' { Get-Act $s1 $T0 $cli 'UserPromptSubmit' 's1' } 'nosource'
    $dec = Get-UsageGuardDecision $s1 $T0 $cli 'UserPromptSubmit' 's1'
    $s2 = Set-UsageGuardNudged $s1 $dec $T0 's1'
    Assert-Equal 'cli, after the nudge, same time: none' { Get-Act $s2 $T0 $cli 'UserPromptSubmit' 's1' } 'none'
    Assert-Equal 'cli, 11 min later, same session: none (once per session)' { Get-Act $s2 (Plus 11) $cli 'UserPromptSubmit' 's1' } 'none'
    Assert-Equal 'cli, 11 min later, new session s2: nosource again' { Get-Act $s2 (Plus 11) $cli 'UserPromptSubmit' 's2' } 'nosource'
    Assert-Equal 'cli, 11 min later, empty session id: none' { Get-Act $s2 (Plus 11) $cli 'UserPromptSubmit' '' } 'none'
    Assert-Equal 'cli, first run, empty session id: none' { Get-Act $s1 $T0 $cli 'UserPromptSubmit' '' } 'none'

    $recent = New-State @{ lastCheck = (Iso (Plus -11)); readings = @{ fiveHour = (New-Reading 40 (Plus 100) $T0.AddDays(-3)) } }
    $stale = New-State @{ lastCheck = (Iso (Plus -11)); readings = @{ fiveHour = (New-Reading 40 (Plus 100) $T0.AddDays(-8)) } }
    $weeklyOnly = New-State @{ lastCheck = (Iso (Plus -11)); readings = @{ weekly = (New-Reading 40 (Plus 100) $T0.AddDays(-6)) } }
    Assert-Equal 'cli, reading 3 days old counts as a usage source: check' { Get-Act $recent $T0 $cli } 'check'
    Assert-Equal 'cli, reading 8 days old is no usage source: nosource' { Get-Act $stale $T0 $cli } 'nosource'
    Assert-Equal 'cli, weekly reading 6 days old counts as a usage source: check' { Get-Act $weeklyOnly $T0 $cli } 'check'

    Assert-Equal 'not_applicable 1 h ago: none' { Get-Act (New-State @{ planStatus = 'not_applicable'; planStatusAt = (Iso (Plus -60)) }) $T0 $desk } 'none'
    Assert-Equal 'not_applicable 1 h ago, even when resume is due: none' { Get-Act (New-State @{ planStatus = 'not_applicable'; planStatusAt = (Iso (Plus -60)); pausedUntil = (Iso (Plus -5)) }) $T0 $desk } 'none'
    Assert-Equal 'not_applicable 25 h ago: check again' { Get-Act (New-State @{ planStatus = 'not_applicable'; planStatusAt = (Iso (Plus -1500)) }) $T0 $desk } 'check'
    Assert-Equal 'not_applicable with no time: guard keeps working (check)' { Get-Act (New-State @{ planStatus = 'not_applicable' }) $T0 $desk } 'check'
    Assert-Equal 'planStatus ok 1 h ago: check' { Get-Act (New-State @{ planStatus = 'ok'; planStatusAt = (Iso (Plus -60)) }) $T0 $desk } 'check'
    Assert-Equal 'disabled in state: none' { Get-Act (New-State @{ enabled = $false }) $T0 $desk } 'none'
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '1'
    Assert-Equal 'disabled by the environment: none' { Get-Act (New-State @{}) $T0 $desk } 'none'
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null

    $unknownPaused = New-State @{
        lastCheck = (Iso (Plus -2)); lastNudge = (Iso (Plus -2)); wrapupAnnouncedAt = (Iso (Plus -2))
        readings = @{ fiveHour = (New-Reading 91 $null (Plus -2)) }
        resumeUnknown = $true
    }
    Assert-Equal 'resumeUnknown with a window over the limit, PreToolUse: paused' { Get-Act $unknownPaused $T0 $desk 'PreToolUse' } 'paused'
    Assert-Equal 'resumeUnknown with a window over the limit, not announced: wrapup' { Get-Act (New-State @{ readings = @{ fiveHour = (New-Reading 91 $null (Plus -2)) }; resumeUnknown = $true; lastCheck = (Iso (Plus -2)) }) $T0 $desk } 'wrapup'
    $unknownClear = New-State @{ lastCheck = (Iso (Plus -2)); readings = @{ fiveHour = (New-Reading 40 $null (Plus -2)) }; resumeUnknown = $true }
    Assert-Equal 'resumeUnknown but no window over the limit: not paused (none)' { Get-Act $unknownClear $T0 $desk } 'none'
    # An unknown-reset pause (pausedUntil null, resumeUnknown true) reads usage again when a check is due and a usage source exists.
    $unkDue = New-State @{
        lastCheck = (Iso (Plus -11)); lastNudge = (Iso (Plus -11)); wrapupAnnouncedAt = (Iso (Plus -30))
        readings = @{ fiveHour = (New-Reading 91 $null (Plus -11)) }
        resumeUnknown = $true
    }
    Assert-Equal 'unknown-reset pause, check due, source: check on UserPromptSubmit' { Get-Act $unkDue $T0 $desk 'UserPromptSubmit' } 'check'
    Assert-Equal 'unknown-reset pause, check due, source: check on PreToolUse' { Get-Act $unkDue $T0 $desk 'PreToolUse' } 'check'
    Assert-True 'unknown-reset pause, check due: the reason says the reset time is unknown' { (Get-UsageGuardDecision $unkDue $T0 $desk 'UserPromptSubmit' 's1').Reason -match 'reset time unknown' } ''
    $unkNudged3 = New-State @{
        lastCheck = (Iso (Plus -60)); lastNudge = (Iso (Plus -3)); wrapupAnnouncedAt = (Iso (Plus -30))
        readings = @{ fiveHour = (New-Reading 91 $null (Plus -60)) }
        resumeUnknown = $true
    }
    Assert-Equal 'unknown-reset pause, last nudge 3 min ago (check not due): paused on PreToolUse' { Get-Act $unkNudged3 $T0 $desk 'PreToolUse' } 'paused'
    Assert-Equal 'unknown-reset pause, last nudge 3 min ago (check not due): none on UserPromptSubmit' { Get-Act $unkNudged3 $T0 $desk 'UserPromptSubmit' } 'none'
    Assert-Equal 'unknown-reset pause, check not due, inside the gate: none on UserPromptSubmit' { Get-Act $unknownPaused $T0 $desk 'UserPromptSubmit' } 'none'
    Assert-Equal 'unknown-reset pause, check not due: paused on PreToolUse' { Get-Act $unknownPaused $T0 $desk 'PreToolUse' } 'paused'
    $unkNoSource = New-State @{
        lastCheck = (Iso (Plus -11)); lastNudge = (Iso (Plus -11)); wrapupAnnouncedAt = (Iso (Plus -30))
        readings = @{ fiveHour = @{ percent = 91; resetsAt = $null; source = 'test'; recordedAt = $null } }
        resumeUnknown = $true
    }
    Assert-Equal 'unknown-reset pause, check due, no usage source: paused (old behavior) on UserPromptSubmit' { Get-Act $unkNoSource $T0 $cli 'UserPromptSubmit' } 'paused'
    Assert-Equal 'unknown-reset pause, check due, no usage source: paused (old behavior) on PreToolUse' { Get-Act $unkNoSource $T0 $cli 'PreToolUse' } 'paused'
    Assert-Equal 'unknown-reset pause, check due, cli adapter with a recent reading as source: check' { Get-Act $unkDue $T0 $cli 'PreToolUse' } 'check'
    $unkNotAnnounced = New-State @{
        lastCheck = (Iso (Plus -11)); lastNudge = (Iso (Plus -11))
        readings = @{ fiveHour = (New-Reading 91 $null (Plus -11)) }
        resumeUnknown = $true
    }
    Assert-Equal 'unknown-reset pause, check due, wrap-up not announced: wrapup comes first' { Get-Act $unkNotAnnounced $T0 $desk 'UserPromptSubmit' } 'wrapup'
    $knownDue = New-State @{
        lastCheck = (Iso (Plus -12)); lastNudge = (Iso (Plus -11)); wrapupAnnouncedAt = (Iso (Plus -30))
        readings = @{ fiveHour = (New-Reading 88 (Plus 58) (Plus -12)) }
        pausedUntil = (Iso (Plus 60))
    }
    Assert-Equal 'known-reset pause, check due, source: still paused (no check)' { Get-Act $knownDue $T0 $desk 'UserPromptSubmit' } 'paused'
    Assert-Equal 'known-reset pause, check due, source: still paused on PreToolUse' { Get-Act $knownDue $T0 $desk 'PreToolUse' } 'paused'
    $staleUnknown = New-State @{
        lastCheck = (Iso (Plus -11)); lastNudge = (Iso (Plus -11)); wrapupAnnouncedAt = (Iso (Plus -30))
        readings = @{ fiveHour = (New-Reading 91 $null (Plus -300)) }
        resumeUnknown = $true
    }
    Assert-Equal 'unknown-reset pause with a stale reading (5 h old): not paused, check due' { Get-Act $staleUnknown $T0 $desk 'UserPromptSubmit' } 'check'
    Assert-Equal 'decision has a Reason' { (Get-UsageGuardDecision (New-State @{}) $T0 $desk 'UserPromptSubmit' 's1').Reason.Length -gt 0 } 'True'
    Assert-Equal 'decision for none has a Reason too' { (Get-UsageGuardDecision (New-State @{ enabled = $false }) $T0 $desk 'UserPromptSubmit' 's1').Reason.Length -gt 0 } 'True'

    # ------------------------------------------------------------------
    # 7. Set-UsageGuardNudged
    # ------------------------------------------------------------------
    $base = New-State @{ readings = @{ fiveHour = (New-Reading 40 (Plus 100) (Plus -20)) }; lastCheck = (Iso (Plus -20)) }
    $before = $base | ConvertTo-Json -Depth 6
    $nowX = Plus 5
    $nChk = Set-UsageGuardNudged $base ([pscustomobject]@{ Action = 'check' }) $nowX 's9'
    Assert-Equal 'nudged check: lastNudge = now' { $nChk.lastNudge } (Iso $nowX)
    Assert-True 'nudged check: nothing else set' { $null -eq $nChk.wrapupAnnouncedAt -and $null -eq $nChk.noSourceSession } ''
    Assert-Equal 'nudged check: readings kept' { $nChk.readings.fiveHour.percent } '40'
    Assert-Equal 'nudged: the input state does not change' { $base | ConvertTo-Json -Depth 6 } $before
    $nWr = Set-UsageGuardNudged $base ([pscustomobject]@{ Action = 'wrapup' }) $nowX 's9'
    Assert-True 'nudged wrapup: lastNudge and wrapupAnnouncedAt = now' { $nWr.lastNudge -eq (Iso $nowX) -and $nWr.wrapupAnnouncedAt -eq (Iso $nowX) } ''
    Assert-True 'nudged wrapup: noSourceSession not set' { $null -eq $nWr.noSourceSession } ''
    $nNs = Set-UsageGuardNudged $base ([pscustomobject]@{ Action = 'nosource' }) $nowX 's9'
    Assert-True 'nudged nosource: lastNudge = now, noSourceSession = session id' { $nNs.lastNudge -eq (Iso $nowX) -and $nNs.noSourceSession -eq 's9' } ''
    Assert-True 'nudged nosource: wrapupAnnouncedAt not set' { $null -eq $nNs.wrapupAnnouncedAt } ''
    foreach ($a in @('paused', 'resume')) {
        $x = Set-UsageGuardNudged $base ([pscustomobject]@{ Action = $a }) $nowX 's9'
        Assert-True "nudged ${a}: only lastNudge = now" { $x.lastNudge -eq (Iso $nowX) -and $null -eq $x.wrapupAnnouncedAt -and $null -eq $x.noSourceSession } ''
    }
    $nNone = Set-UsageGuardNudged $base ([pscustomobject]@{ Action = 'none' }) $nowX 's9'
    Assert-True 'nudged none: state unchanged (lastNudge stays empty)' { $null -eq $nNone.lastNudge } ''
    Assert-Equal 'nudged: the input state still does not change' { $base | ConvertTo-Json -Depth 6 } $before
    $nNull = Set-UsageGuardNudged $base $null $nowX 's9'
    Assert-True 'nudged with a null decision: state unchanged' { $null -eq $nNull.lastNudge } ''

    # ------------------------------------------------------------------
    # 8. RULES.md
    # ------------------------------------------------------------------
    $rulesFile = Join-Path $GuardDir 'RULES.md'
    Assert-True 'RULES.md exists' { Test-Path -LiteralPath $rulesFile } $rulesFile
    $rules = ''
    if (Test-Path -LiteralPath $rulesFile) { $rules = [IO.File]::ReadAllText($rulesFile) }
    Assert-True 'RULES.md is ASCII' { Test-Ascii $rules } 'non-ASCII character'
    Assert-True 'RULES.md names 85 and 90' { $rules -match '85%' -and $rules -match '90%' } ''
    Assert-True 'RULES.md names -ApproveOverage' { $rules.Contains('-ApproveOverage') } ''
    Assert-True 'RULES.md says how a reset time is written (ISO 8601 or Unix seconds, no Z and no offset is UTC)' { $rules.Contains('A reset time is an ISO 8601 text or a Unix time in seconds. A time with no Z and no offset is UTC.') } ''
    Assert-True 'RULES.md has under 60 lines' { @($rules -split "\r?\n").Count -lt 60 } "lines $(@($rules -split "\r?\n").Count)"
    $defaults = Get-UsageGuardDefaults
    Assert-True 'core defaults equal 85 and 90, as RULES.md says' { $defaults['FiveHourPercent'] -eq 85 -and $defaults['WeeklyPercent'] -eq 90 } ''
} finally {
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $origOptOut
    try { Remove-Item -Recurse -Force $Root } catch { }
}
Write-Host ("{0} asserts, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL no asserts ran'; exit 1 }
exit [int]($script:Fail -gt 0)
