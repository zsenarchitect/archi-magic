<#
.SYNOPSIS
  Tests for hooks/usage-guard/adapters/claude-cli-statusline.ps1. Hermetic: temp
  state files, a fixed clock (-NowUtc). No network, no real Claude Code.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-usage-guard-statusline.ps1
  Exit 0 = all cases pass.

  The helper gets its JSON in two ways. Most cases use -StatusJson. A native
  argument loses its double quotes under Windows PowerShell 5.1, so the test
  escapes each quote with a backslash. One case and the empty-input cases pipe
  the JSON on stdin, as Claude Code does.
#>
$ErrorActionPreference = 'Stop'
$Helper = Join-Path $PSScriptRoot '..\usage-guard\adapters\claude-cli-statusline.ps1'
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-usage-statusline-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
$T0 = [datetime]::Parse('2026-12-13T10:00:00Z', [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::AdjustToUniversal)
$script:N = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function Plus([double]$seconds) { return $T0.AddSeconds($seconds) }
function ToIso([datetime]$t) { return $t.ToString('o', [Globalization.CultureInfo]::InvariantCulture) }
function ToEpoch([datetime]$t) { return [DateTimeOffset]::new([datetime]::SpecifyKind($t, [DateTimeKind]::Utc)).ToUnixTimeSeconds() }
function New-StatePath {
    # A new state file path in a new folder. The folder does not exist yet.
    $script:N++
    return (Join-Path (Join-Path $Root ("case" + $script:N)) 'usage-guard.json')
}
function New-Window([string]$name, $percent, $resets) {
    # One rate-limit window as JSON text. A null argument leaves that field out.
    $parts = @()
    if ($null -ne $percent) { $parts += '"used_percentage":' + [string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0}', $percent) }
    if ($null -ne $resets) { $parts += '"resets_at":' + $resets }
    return '"' + $name + '":{' + ($parts -join ',') + '}'
}
function New-Status($five, $week) {
    # A status JSON like the one Claude Code sends. $five and $week are window texts or null.
    $w = @()
    if ($five) { $w += $five }
    if ($week) { $w += $week }
    return '{"model":{"display_name":"Test"},"cwd":"x","rate_limits":{' + ($w -join ',') + '}}'
}
function Invoke-Helper([string]$json, [string]$state, [datetime]$now, [switch]$Stdin) {
    # Run the helper in a new process. Return exit code, all output lines and the joined output.
    $ErrorActionPreference = 'Continue'
    $nowText = ToIso $now
    if ($Stdin) {
        $raw = $json | & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Helper -StateFile $state -NowUtc $nowText 2>&1
    } else {
        $arg = $json.Replace('"', '\"')
        $raw = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Helper -StatusJson $arg -StateFile $state -NowUtc $nowText 2>&1
    }
    $code = $LASTEXITCODE
    $lines = @($raw | ForEach-Object { [string]$_ })
    return @{ Code = $code; Lines = $lines; Out = ($lines -join "`n") }
}
function Get-State([string]$p) {
    if (-not (Test-Path -LiteralPath $p)) { return $null }
    return ([IO.File]::ReadAllText($p) | ConvertFrom-Json)
}
function Get-Text([string]$p) {
    if (-not (Test-Path -LiteralPath $p)) { return '' }
    return [IO.File]::ReadAllText($p)
}
function Get-Hash([string]$p) {
    if (-not (Test-Path -LiteralPath $p)) { return 'MISSING' }
    return [BitConverter]::ToString([IO.File]::ReadAllBytes($p))
}
function Test-OneAsciiLine($r) {
    return ($r.Lines.Count -eq 1 -and $r.Out -cmatch '^[\x20-\x7E]+$')
}

try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null

    Assert-True 'helper file exists' (Test-Path -LiteralPath $Helper) $Helper

    # 0. Static checks: ASCII, parses, no network, no setting file.
    if (Test-Path -LiteralPath $Helper) {
        $text = [IO.File]::ReadAllText($Helper)
        Assert-True 'static: file is ASCII' ($text -cmatch '^[\x00-\x7F]*$') 'non-ASCII character'
        $errs = $null; $tokens = $null
        [void][Management.Automation.Language.Parser]::ParseFile((Resolve-Path $Helper).Path, [ref]$tokens, [ref]$errs)
        Assert-True 'static: parses' ($errs.Count -eq 0) (($errs | ForEach-Object { $_.Message }) -join '; ')
        Assert-True 'static: no network, no secret file, no setting file' ($text -notmatch '(?i)Invoke-WebRequest|Invoke-RestMethod|WebClient|HttpClient|credential|oauth|Authorization|api\.anthropic|settings\.json') 'forbidden word found'
    }

    # 1. Both windows: line, readings, source, ISO reset times, no BOM, one ASCII line.
    $s = New-StatePath
    $fiveReset = Plus (3 * 3600)
    $weekReset = Plus (4 * 86400)
    $json = New-Status (New-Window 'five_hour' 72 (ToEpoch $fiveReset)) (New-Window 'seven_day' 17 (ToEpoch $weekReset))
    $r = Invoke-Helper $json $s $T0
    Assert-True 'both windows: exit 0 and line' ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d 17%') "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'both windows: exactly one ASCII line' (Test-OneAsciiLine $r) "lines $($r.Lines.Count) out '$($r.Out)'"
    Assert-True 'both windows: state file written (folder created)' (Test-Path -LiteralPath $s) $s
    if (Test-Path -LiteralPath $s) {
        $st = Get-State $s
        Assert-True 'both windows: five-hour reading' ($st.readings.fiveHour.percent -eq 72 -and $st.readings.fiveHour.source -eq 'statusline' -and [string]$st.readings.fiveHour.resetsAt -ceq (ToIso $fiveReset)) ($st.readings.fiveHour | ConvertTo-Json -Compress)
        Assert-True 'both windows: weekly reading' ($st.readings.weekly.percent -eq 17 -and $st.readings.weekly.source -eq 'statusline' -and [string]$st.readings.weekly.resetsAt -ceq (ToIso $weekReset)) ($st.readings.weekly | ConvertTo-Json -Compress)
        Assert-True 'both windows: recordedAt and lastCheck are now' ([string]$st.readings.fiveHour.recordedAt -ceq (ToIso $T0) -and [string]$st.lastCheck -ceq (ToIso $T0)) (Get-Text $s)
        Assert-True 'both windows: below threshold, no pause' ($null -eq $st.pausedUntil) ([string]$st.pausedUntil)
        $b = [IO.File]::ReadAllBytes($s)
        Assert-True 'both windows: state has no BOM' ($b[0] -eq [byte][char]'{') ("first byte $($b[0])")
    }

    # 2. Only one window.
    $s = New-StatePath
    $r = Invoke-Helper (New-Status (New-Window 'five_hour' 72 (ToEpoch $fiveReset)) $null) $s $T0
    Assert-True 'five_hour only: line' ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d n/a') "exit $($r.Code) out '$($r.Out)'"
    if (Test-Path -LiteralPath $s) {
        $st = Get-State $s
        Assert-True 'five_hour only: weekly reading stays null' ($st.readings.fiveHour.percent -eq 72 -and $null -eq $st.readings.weekly) (Get-Text $s)
    } else { Assert-True 'five_hour only: state written' $false 'no state file' }
    $s = New-StatePath
    $r = Invoke-Helper (New-Status $null (New-Window 'seven_day' 17 (ToEpoch $weekReset))) $s $T0
    Assert-True 'seven_day only: line' ($r.Code -eq 0 -and $r.Out -ceq '5h n/a | 7d 17%') "exit $($r.Code) out '$($r.Out)'"
    if (Test-Path -LiteralPath $s) {
        $st = Get-State $s
        Assert-True 'seven_day only: five-hour reading stays null' ($st.readings.weekly.percent -eq 17 -and $null -eq $st.readings.fiveHour) (Get-Text $s)
    } else { Assert-True 'seven_day only: state written' $false 'no state file' }

    # 3. Percent without resets_at: recorded, resetsAt is null.
    $s = New-StatePath
    $r = Invoke-Helper (New-Status (New-Window 'five_hour' 40 $null) $null) $s $T0
    Assert-True 'no resets_at: line' ($r.Code -eq 0 -and $r.Out -ceq '5h 40% | 7d n/a') "exit $($r.Code) out '$($r.Out)'"
    if (Test-Path -LiteralPath $s) {
        $st = Get-State $s
        Assert-True 'no resets_at: percent recorded, resetsAt null' ($st.readings.fiveHour.percent -eq 40 -and $null -eq $st.readings.fiveHour.resetsAt) (Get-Text $s)
    } else { Assert-True 'no resets_at: state written' $false 'no state file' }

    # 4. Rounding: half goes up, state keeps the exact value.
    $s = New-StatePath
    $r = Invoke-Helper (New-Status (New-Window 'five_hour' 71.5 (ToEpoch $fiveReset)) (New-Window 'seven_day' 17.4 (ToEpoch $weekReset))) $s $T0
    Assert-True 'rounding: 71.5 -> 72, 17.4 -> 17' ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d 17%') "exit $($r.Code) out '$($r.Out)'"
    if (Test-Path -LiteralPath $s) {
        Assert-True 'rounding: state keeps 71.5' ((Get-State $s).readings.fiveHour.percent -eq 71.5) (Get-Text $s)
    }

    # 5. Nothing to record: no rate_limits, empty windows, bad percents.
    $none = @(
        @{ Name = 'no rate_limits'; Json = '{"model":{"display_name":"Test"}}' },
        @{ Name = 'empty object'; Json = '{}' },
        @{ Name = 'rate_limits null'; Json = '{"rate_limits":null}' },
        @{ Name = 'empty rate_limits'; Json = '{"rate_limits":{}}' },
        @{ Name = 'empty window'; Json = '{"rate_limits":{"five_hour":{}}}' },
        @{ Name = 'null percent'; Json = '{"rate_limits":{"five_hour":{"used_percentage":null,"resets_at":1}}}' },
        @{ Name = 'text percent'; Json = '{"rate_limits":{"five_hour":{"used_percentage":"abc"}}}' },
        @{ Name = 'percent over 100'; Json = '{"rate_limits":{"five_hour":{"used_percentage":150}}}' },
        @{ Name = 'negative percent'; Json = '{"rate_limits":{"seven_day":{"used_percentage":-5}}}' },
        @{ Name = 'not an object'; Json = '[1,2]' },
        @{ Name = 'a number'; Json = '42' },
        @{ Name = 'invalid JSON'; Json = 'not json' },
        @{ Name = 'cut JSON'; Json = '{"rate_limits":{"five_hour":' }
    )
    foreach ($c in $none) {
        $s = New-StatePath
        $r = Invoke-Helper $c.Json $s $T0
        Assert-True "$($c.Name): 'usage n/a', exit 0" ($r.Code -eq 0 -and $r.Out -ceq 'usage n/a') "exit $($r.Code) out '$($r.Out)'"
        Assert-True "$($c.Name): no state file" (-not (Test-Path -LiteralPath $s)) $s
    }

    # 6. Empty input on stdin: empty text, blank text.
    foreach ($blank in @('', '   ')) {
        $s = New-StatePath
        $r = Invoke-Helper $blank $s $T0 -Stdin
        Assert-True "stdin '$blank': 'usage n/a', exit 0, no state file" ($r.Code -eq 0 -and $r.Out -ceq 'usage n/a' -and -not (Test-Path -LiteralPath $s)) "exit $($r.Code) out '$($r.Out)'"
    }

    # 7. JSON on stdin (the way Claude Code calls it).
    $s = New-StatePath
    $r = Invoke-Helper $json $s $T0 -Stdin
    Assert-True 'stdin JSON: line' ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d 17%' -and (Test-OneAsciiLine $r)) "exit $($r.Code) out '$($r.Out)'"
    if (Test-Path -LiteralPath $s) {
        $st = Get-State $s
        Assert-True 'stdin JSON: both readings recorded with source statusline' ($st.readings.fiveHour.percent -eq 72 -and $st.readings.weekly.percent -eq 17 -and $st.readings.weekly.source -eq 'statusline') (Get-Text $s)
    } else { Assert-True 'stdin JSON: state written' $false 'no state file' }

    # 8. Throttle: 30 s later the state stays the same bytes, the line still prints.
    $s = New-StatePath
    [void](Invoke-Helper $json $s $T0)
    $before = Get-Hash $s
    $json75 = New-Status (New-Window 'five_hour' 75 (ToEpoch $fiveReset)) (New-Window 'seven_day' 17 (ToEpoch $weekReset))
    $r = Invoke-Helper $json75 $s (Plus 30)
    Assert-True 'throttle 30 s: line shows the new value' ($r.Code -eq 0 -and $r.Out -ceq '5h 75% | 7d 17%') "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'throttle 30 s: state bytes unchanged' ((Get-Hash $s) -ceq $before) 'state changed'
    # 59 s: still throttled. 60 s and 61 s after the first write: state updates.
    $r = Invoke-Helper $json75 $s (Plus 59)
    Assert-True 'throttle 59 s: state bytes unchanged' ((Get-Hash $s) -ceq $before) 'state changed'
    $r = Invoke-Helper $json75 $s (Plus 61)
    Assert-True 'throttle 61 s: line prints' ($r.Code -eq 0 -and $r.Out -ceq '5h 75% | 7d 17%') "exit $($r.Code) out '$($r.Out)'"
    $st = Get-State $s
    Assert-True 'throttle 61 s: state updated' ($st.readings.fiveHour.percent -eq 75 -and [string]$st.readings.fiveHour.recordedAt -ceq (ToIso (Plus 61))) (Get-Text $s)
    $s2 = New-StatePath
    [void](Invoke-Helper $json $s2 $T0)
    [void](Invoke-Helper $json75 $s2 (Plus 60))
    Assert-True 'throttle 60 s: state updated (limit is below 60 s)' ((Get-State $s2).readings.fiveHour.percent -eq 75) (Get-Text $s2)

    # 9. A reading from another source does not throttle.
    $s = New-StatePath
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $s))
    [IO.File]::WriteAllText($s, '{"readings":{"fiveHour":{"percent":10,"resetsAt":"' + (ToIso $fiveReset) + '","source":"get_usage","recordedAt":"' + (ToIso (Plus (-10))) + '"}}}')
    [void](Invoke-Helper $json $s $T0)
    Assert-True 'other source 10 s ago: no throttle' ((Get-State $s).readings.fiveHour.percent -eq 72) (Get-Text $s)

    # 10. Over the threshold: the state pauses until after the reset.
    $s = New-StatePath
    $reset2h = Plus 7200
    $r = Invoke-Helper (New-Status (New-Window 'five_hour' 88 (ToEpoch $reset2h)) $null) $s $T0
    Assert-True 'over threshold: line' ($r.Code -eq 0 -and $r.Out -ceq '5h 88% | 7d n/a') "exit $($r.Code) out '$($r.Out)'"
    if (Test-Path -LiteralPath $s) {
        $st = Get-State $s
        $until = $null
        if ($st.pausedUntil) { $until = [datetime]::Parse([string]$st.pausedUntil, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::AdjustToUniversal) }
        Assert-True 'over threshold: pausedUntil set, after the reset' ($null -ne $until -and $until -gt $reset2h) (Get-Text $s)
    } else { Assert-True 'over threshold: state written' $false 'no state file' }

    # 11. Disabled in the state: line printed, state bytes unchanged.
    $s = New-StatePath
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $s))
    [IO.File]::WriteAllText($s, '{"enabled":false}')
    $before = Get-Hash $s
    $r = Invoke-Helper $json $s $T0
    Assert-True 'disabled in state: line printed' ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d 17%') "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'disabled in state: state bytes unchanged' ((Get-Hash $s) -ceq $before) (Get-Text $s)

    # 12. Env opt-out: line printed, no state file, an old state file stays the same.
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '1'
    try {
        $s = New-StatePath
        $r = Invoke-Helper $json $s $T0
        Assert-True 'env opt-out: line printed' ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d 17%') "exit $($r.Code) out '$($r.Out)'"
        Assert-True 'env opt-out: no state file' (-not (Test-Path -LiteralPath $s)) $s
        $s = New-StatePath
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $s))
        [IO.File]::WriteAllText($s, '{"enabled":true}')
        $before = Get-Hash $s
        [void](Invoke-Helper $json $s $T0)
        Assert-True 'env opt-out: old state bytes unchanged' ((Get-Hash $s) -ceq $before) (Get-Text $s)
    } finally { $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null }

    # 13. Unreadable state file (not JSON, empty, white space only): line printed, exit 0, one line,
    # and the helper does not record. The exact bytes stay (the file keeps the user's settings).
    $unreadableContents = [ordered]@{ 'not json' = 'not json'; 'empty' = ''; 'white space only' = "  `r`n " }
    foreach ($label in $unreadableContents.Keys) {
        $s = New-StatePath
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $s))
        [IO.File]::WriteAllText($s, $unreadableContents[$label])
        $before = Get-Hash $s
        $r = Invoke-Helper $json $s $T0
        Assert-True "bad state file ($label): exit 0, one line" ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d 17%' -and (Test-OneAsciiLine $r)) "exit $($r.Code) out '$($r.Out)'"
        Assert-True "bad state file ($label): the exact bytes stay" ((Get-Hash $s) -ceq $before) (Get-Text $s)
        Assert-True "bad state file ($label): no temp file is left" (@(Get-ChildItem -LiteralPath (Split-Path -Parent $s) -Filter '*.tmp-*' -Force).Count -eq 0) ''
    }
    # A state file that was fixed (valid JSON) records again. No temp file is left after a record.
    [IO.File]::WriteAllText($s, '{}')
    $r = Invoke-Helper $json $s $T0
    Assert-True 'fixed state file: line printed and the reading is recorded' ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d 17%' -and (Get-State $s).readings.fiveHour.percent -eq 72) "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'fixed state file: no temp file is left' (@(Get-ChildItem -LiteralPath (Split-Path -Parent $s) -Filter '*.tmp-*' -Force).Count -eq 0) ''

    # 14. State file that cannot be written: line printed, exit 0, no other output.
    $blocker = Join-Path $Root 'blocker.txt'
    [IO.File]::WriteAllText($blocker, 'x')
    $r = Invoke-Helper $json (Join-Path $blocker 'sub\usage-guard.json') $T0
    Assert-True 'write error: line printed, exit 0, no other output' ($r.Code -eq 0 -and $r.Out -ceq '5h 72% | 7d 17%' -and (Test-OneAsciiLine $r)) "exit $($r.Code) out '$($r.Out)'"

    # 15. State path with spaces.
    $s = Join-Path $Root 'dir with space\usage-guard.json'
    $r = Invoke-Helper $json $s $T0
    Assert-True 'path with spaces: state written' ($r.Code -eq 0 -and (Test-Path -LiteralPath $s) -and $r.Out -ceq '5h 72% | 7d 17%') "exit $($r.Code) out '$($r.Out)'"

    # 16. JSON with spaces survives the argument.
    $s = New-StatePath
    $pretty = '{ "rate_limits": { "five_hour": { "used_percentage": 33, "resets_at": ' + (ToEpoch $fiveReset) + ' } } }'
    $r = Invoke-Helper $pretty $s $T0
    Assert-True 'JSON with spaces: line' ($r.Code -eq 0 -and $r.Out -ceq '5h 33% | 7d n/a') "exit $($r.Code) out '$($r.Out)'"
} finally {
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null
    try { Remove-Item -Recurse -Force $Root } catch { }
}
Write-Host ("{0} asserts, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL no asserts ran'; exit 1 }
exit [int]($script:Fail -gt 0)
