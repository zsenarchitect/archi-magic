<#
.SYNOPSIS
  Tests for the usage guard hook entry (hooks/usage-guard/adapters/claude-code-hook.ps1),
  for its registration in hooks/hooks.json, and static safety checks over the usage
  guard files. Hermetic: temp folders, a fixed clock (-NowUtc), a temp log folder.
  No network, no real session.

  The hook runs in a child powershell.exe. The hook JSON goes in on stdin, like
  hooks/hooks.json does it. A native argument would lose its double quotes under
  Windows PowerShell 5.1. The child process gets exact stdout, so the test can see
  a trailing newline.

  Static check rules (the plan text was not exact; simplest reading):
    - ASCII only: every file under hooks/usage-guard (ps1, psd1, md) and every
      hooks/tests/test-usage-guard-*.ps1.
    - Parse: every .ps1 parses under Windows PowerShell 5.1 with 0 errors.
    - Words that point to a secret or to the network (credential, oauth,
      Authorization, Invoke-WebRequest, Invoke-RestMethod, api.anthropic,
      WebClient, Net.Sockets): only CODE counts. A comment is not code. The core
      says in a comment that it never reads a credential file. The check uses the
      PowerShell tokens, and it drops every comment token (line comments and
      block comments). It checks .ps1 and .psd1 files. A .md file is prose and is
      not checked for these words.
    - The word permissionDecision: no file under hooks/usage-guard has it, not even
      in a comment or in a .md file. The guard is a soft guard.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-usage-guard-hook.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$GuardDir = Join-Path $RepoRoot 'hooks\usage-guard'
$Hook = Join-Path $GuardDir 'adapters\claude-code-hook.ps1'
$HooksJson = Join-Path $RepoRoot 'hooks\hooks.json'
$AmLog = Join-Path $RepoRoot 'scripts\lib\am-log.ps1'
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-usage-guard-hook-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
$Inv = [Globalization.CultureInfo]::InvariantCulture
$T0 = [datetime]::Parse('2026-12-13T10:00:00Z', $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal)
$Matcher = 'Agent|Task|mcp__ccd_session__start_session'

function Plus([double]$minutes) { return $T0.AddMinutes($minutes) }
function Iso($when) { return ([datetime]$when).ToString('o', $Inv) }
function Assert-True([string]$name, [bool]$ok, [string]$detail = '') {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function Has-Text($text, [string]$needle) {
    return ([string]$text).Contains($needle)
}
function Get-WordCount([string]$text) {
    # A text in double quotes counts as ONE word (a path can hold spaces).
    $t = [regex]::Replace($text, '"[^"]*"', 'Q')
    return @($t -split '\s+' | Where-Object { $_ -ne '' }).Count
}
function Test-Ascii([string]$text) {
    foreach ($c in $text.ToCharArray()) { if ([int]$c -gt 127) { return $false } }
    return $true
}

function New-HookJson([string]$hookEvent, [string]$session = 's1', [string]$tool = '') {
    $j = '{"hook_event_name":"' + $hookEvent + '","session_id":"' + $session + '"'
    if ($tool) { $j += ',"tool_name":"' + $tool + '","tool_input":{}' }
    return ($j + '}')
}

function Invoke-Hook {
    # Run the hook script in a child powershell.exe. The input goes in on stdin.
    param(
        [string]$Stdin,
        [string]$State,
        [string]$Now,
        [string]$HookPath = $Hook,
        [string]$AdaptersDir = '',
        [string]$Entry = 'claude-desktop'
    )
    [Environment]::SetEnvironmentVariable('CLAUDE_CODE_ENTRYPOINT', $Entry, 'Process')
    $q = { param([string]$s) return ("'" + $s.Replace("'", "''") + "'") }
    # No exit code after the call (script missing, parse error) counts as a failure: exit 1.
    $cmd = '$global:LASTEXITCODE = $null; $in = [Console]::In.ReadToEnd(); & ' + (& $q $HookPath) + ' -HookInputJson $in'
    if ($State) { $cmd += ' -StateFile ' + (& $q $State) }
    if ($Now) { $cmd += ' -NowUtc ' + (& $q $Now) }
    if ($AdaptersDir) { $cmd += ' -AdaptersDir ' + (& $q $AdaptersDir) }
    $cmd += '; if ($null -eq $LASTEXITCODE) { exit 1 }; exit $LASTEXITCODE'

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = 'powershell.exe'
    $psi.Arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' + $cmd + '"'
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = New-Object Text.UTF8Encoding $false
    $psi.StandardErrorEncoding = New-Object Text.UTF8Encoding $false
    $p = [System.Diagnostics.Process]::Start($psi)
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    # Send the bytes as ASCII or UTF-8 without a byte-order mark.
    $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($Stdin)
    $p.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
    $p.StandardInput.Close()
    if (-not $p.WaitForExit(90000)) { try { $p.Kill() } catch { } ; return @{ Code = -1; Out = 'TIMEOUT'; Err = '' } }
    return @{ Code = $p.ExitCode; Out = $outTask.Result; Err = $errTask.Result }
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
function Test-HasKey($j, [string]$name) {
    return [bool]($j -and ($j.PSObject.Properties.Name -contains $name))
}

function New-StateFile([string]$name, [hashtable]$props) {
    $p = Join-Path $Root $name
    [IO.File]::WriteAllText($p, ($props | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
    return $p
}
function New-Reading([double]$percent, [double]$resetsInMinutes, [double]$recordedMinutes) {
    return @{ percent = $percent; resetsAt = (Iso (Plus $resetsInMinutes)); source = 'test'; recordedAt = (Iso (Plus $recordedMinutes)) }
}
function Get-StaleState([string]$name) {
    # 5-hour 40 percent, weekly 20 percent, last read 30 minutes before T0: a check is due.
    return (New-StateFile $name @{
        lastCheck = (Iso (Plus -30))
        readings  = @{ fiveHour = (New-Reading 40 120 -30); weekly = (New-Reading 20 9000 -30) }
    })
}
function Get-PausedState([string]$name, [bool]$announced) {
    # 5-hour 90 percent, reset in 58 minutes, paused until 60 minutes after T0.
    $props = @{
        lastCheck  = (Iso (Plus -5))
        lastNudge  = (Iso (Plus -5))
        readings   = @{ fiveHour = (New-Reading 90 58 -5); weekly = (New-Reading 20 9000 -5) }
        pausedUntil = (Iso (Plus 60))
    }
    if ($announced) { $props['wrapupAnnouncedAt'] = (Iso (Plus -5)) }
    return (New-StateFile $name $props)
}
function Get-StateText([string]$path) {
    if (Test-Path -LiteralPath $path) { return [IO.File]::ReadAllText($path) }
    return $null
}
function Get-State([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    return ([IO.File]::ReadAllText($path) | ConvertFrom-Json)
}
function Assert-Quiet([string]$name, $r) {
    Assert-True $name ($r.Code -eq 0 -and $r.Out -eq '') "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
}

$origOptOut = $env:ARCHI_MAGIC_NO_USAGE_GUARD
$origEntry = $env:CLAUDE_CODE_ENTRYPOINT
$origLog = $env:ARCHI_MAGIC_LOG_DIR
try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:ARCHI_MAGIC_LOG_DIR = Join-Path $Root 'logs'
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null

    $guardPs1 = Join-Path $GuardDir 'usage-guard.ps1'
    $rulesMd = Join-Path $GuardDir 'RULES.md'

    # ------------------------------------------------------------------
    # 1. UserPromptSubmit, no state file (desktop adapter): the first check nudge
    # ------------------------------------------------------------------
    $s = Join-Path $Root 'fresh.json'
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0)
    $j = ConvertFrom-Out $r
    $ctx = Get-Ctx $r
    Assert-True 'first prompt: exit 0 and one JSON object' ($r.Code -eq 0 -and $null -ne $j -and $r.Out.TrimStart().StartsWith('{')) "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'first prompt: event is UserPromptSubmit' ((Get-Evt $r) -eq 'UserPromptSubmit') $r.Out
    Assert-True 'first prompt: nudge says Usage check' (Has-Text $ctx 'Usage check') $ctx
    Assert-True 'first prompt: nudge has the quoted path of usage-guard.ps1' (Has-Text $ctx ('"' + $guardPs1 + '"')) $ctx
    Assert-True 'first prompt: nudge has the quoted path of RULES.md' (Has-Text $ctx ('"' + $rulesMd + '"')) $ctx
    Assert-True 'first prompt: nudge has 60 words or fewer' ((Get-WordCount $ctx) -le 60) ("words: " + (Get-WordCount $ctx))
    Assert-True 'first prompt: no systemMessage key for a check' (-not (Test-HasKey $j 'systemMessage')) $r.Out
    Assert-True 'first prompt: no permissionDecision anywhere' (-not $r.Out.Contains('permissionDecision')) $r.Out
    Assert-True 'first prompt: no trailing newline after the JSON' ($r.Out -notmatch '\s$') ("out ends with '" + $r.Out.Substring([Math]::Max(0, $r.Out.Length - 3)) + "'")
    Assert-True 'first prompt: output is ASCII only' (Test-Ascii $r.Out) $r.Out
    $st = Get-State $s
    Assert-True 'first prompt: state file has lastNudge = now' ($null -ne $st -and ([string]$st.lastNudge) -like '2026-12-13T10:00:00*') ([string](Get-StateText $s))

    # ------------------------------------------------------------------
    # 2. Same call 3 minutes later: the time gate holds. 11 minutes later: nudge again
    # ------------------------------------------------------------------
    $before = Get-StateText $s
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso (Plus 3))
    Assert-Quiet 'gate: 3 minutes later, no output' $r
    Assert-True 'gate: state unchanged' ((Get-StateText $s) -ceq $before) 'state changed'
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso (Plus 11))
    Assert-True 'gate: 11 minutes later, nudge again' ((Get-Evt $r) -eq 'UserPromptSubmit' -and (Has-Text (Get-Ctx $r) 'Usage check')) $r.Out
    Assert-True 'gate: lastNudge moved to T0 + 11 min' (([string](Get-State $s).lastNudge) -like '2026-12-13T10:11:00*') ([string](Get-StateText $s))

    # ------------------------------------------------------------------
    # 3. PreToolUse: only the subagent and sub-session tools
    # ------------------------------------------------------------------
    foreach ($tool in @('Agent', 'Task', 'mcp__ccd_session__start_session')) {
        $s = Get-StaleState ("stale-$tool.json")
        $r = Invoke-Hook (New-HookJson 'PreToolUse' 's1' $tool) $s (Iso $T0)
        $j = ConvertFrom-Out $r
        Assert-True "pre-tool $tool : nudge with event PreToolUse" ($r.Code -eq 0 -and (Get-Evt $r) -eq 'PreToolUse' -and (Has-Text (Get-Ctx $r) 'Usage check')) "exit $($r.Code) out '$($r.Out)'"
        Assert-True "pre-tool $tool : no systemMessage, no permissionDecision" ((-not (Test-HasKey $j 'systemMessage')) -and (-not $r.Out.Contains('permissionDecision'))) $r.Out
        Assert-True "pre-tool $tool : state has lastNudge = now" (([string](Get-State $s).lastNudge) -like '2026-12-13T10:00:00*') ([string](Get-StateText $s))
    }
    foreach ($tool in @('Read', 'Bash', 'mcp__other__tool', 'AgentX', 'mcp__ccd_session_mgmt__get_usage', 'mcp__ccd_session__start_session_x')) {
        $s = Get-StaleState ("other-$tool.json")
        $before = Get-StateText $s
        $r = Invoke-Hook (New-HookJson 'PreToolUse' 's1' $tool) $s (Iso $T0)
        Assert-True "pre-tool $tool : no output, state unchanged" ($r.Code -eq 0 -and $r.Out -eq '' -and (Get-StateText $s) -ceq $before) "exit $($r.Code) out '$($r.Out)'"
    }
    $s = Get-StaleState 'pre-no-tool.json'
    $r = Invoke-Hook (New-HookJson 'PreToolUse') $s (Iso $T0)
    Assert-Quiet 'pre-tool with no tool_name: no output' $r

    # ------------------------------------------------------------------
    # 4. Pause, wrap-up and resume
    # ------------------------------------------------------------------
    $s = Get-PausedState 'paused.json' $true
    $r = Invoke-Hook (New-HookJson 'PreToolUse' 's1' 'Agent') $s (Iso $T0)
    $j = ConvertFrom-Out $r
    $ctx = Get-Ctx $r
    Assert-True 'paused: pre-tool nudge mentions the pause' ((Get-Evt $r) -eq 'PreToolUse' -and (Has-Text $ctx 'over a limit') -and (Has-Text $ctx 'Start no subagent')) $r.Out
    Assert-True 'paused: has a systemMessage that says paused' ($j -and (Has-Text $j.systemMessage 'paused')) $r.Out
    Assert-True 'paused: no blocking field' (-not $r.Out.Contains('permissionDecision')) $r.Out
    Assert-True 'paused: nudge has the quoted RULES.md path' (Has-Text $ctx ('"' + $rulesMd + '"')) $ctx
    Assert-True 'paused: state has lastNudge = now' (([string](Get-State $s).lastNudge) -like '2026-12-13T10:00:00*') ([string](Get-StateText $s))

    $s = Get-PausedState 'wrapup.json' $false
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0)
    $j = ConvertFrom-Out $r
    $ctx = Get-Ctx $r
    Assert-True 'wrap-up: nudge says the limit was reached' ((Get-Evt $r) -eq 'UserPromptSubmit' -and (Has-Text $ctx 'Usage limit reached') -and (Has-Text $ctx 'Write the handoff note')) $r.Out
    Assert-True 'wrap-up: has a systemMessage' ($j -and (Has-Text $j.systemMessage 'plan limit is over')) $r.Out
    Assert-True 'wrap-up: nudge has 60 words or fewer' ((Get-WordCount $ctx) -le 60) ("words: " + (Get-WordCount $ctx))
    $st = Get-State $s
    Assert-True 'wrap-up: state has wrapupAnnouncedAt = now' ($null -ne $st -and ([string]$st.wrapupAnnouncedAt) -like '2026-12-13T10:00:00*') ([string](Get-StateText $s))
    $before = Get-StateText $s
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso (Plus 3))
    Assert-True 'wrap-up: 3 minutes later on a prompt, no second wrap-up' ($r.Code -eq 0 -and $r.Out -eq '' -and (Get-StateText $s) -ceq $before) "out '$($r.Out)'"

    $s = New-StateFile 'resume.json' @{
        lastCheck         = (Iso (Plus -30))
        lastNudge         = (Iso (Plus -30))
        wrapupAnnouncedAt = (Iso (Plus -60))
        pausedUntil       = (Iso (Plus -1))
        readings          = @{ fiveHour = (New-Reading 90 -3 -60) }
    }
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0)
    $j = ConvertFrom-Out $r
    $ctx = Get-Ctx $r
    Assert-True 'resume: nudge says the reset time passed' ((Get-Evt $r) -eq 'UserPromptSubmit' -and (Has-Text $ctx 'Reset time passed') -and (Has-Text $ctx 'Read usage first')) $r.Out
    Assert-True 'resume: has a systemMessage' ($j -and (Has-Text $j.systemMessage 'reset time passed')) $r.Out
    Assert-True 'resume: nudge has the quoted usage-guard.ps1 path' (Has-Text $ctx ('"' + $guardPs1 + '"')) $ctx
    Assert-True 'resume: no blocking field' (-not $r.Out.Contains('permissionDecision')) $r.Out

    # ------------------------------------------------------------------
    # 5. The entrypoint picks the adapter (a hint only)
    # ------------------------------------------------------------------
    $s = New-StateFile 'desktop-empty.json' @{ enabled = $true }
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0) -Entry 'claude-desktop'
    Assert-True 'desktop, no readings: check nudge names get_usage' ((Has-Text (Get-Ctx $r) 'Usage check') -and (Has-Text (Get-Ctx $r) 'mcp__ccd_session_mgmt__get_usage')) $r.Out

    foreach ($entry in @('cli', '')) {
        $label = $entry
        if (-not $label) { $label = '(empty)' }
        $s = Join-Path $Root ("nosource-" + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json')
        $r = Invoke-Hook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso $T0) -Entry $entry
        $j = ConvertFrom-Out $r
        Assert-True "entrypoint $label , no readings: nosource nudge for s1" ($r.Code -eq 0 -and (Has-Text (Get-Ctx $r) 'No usage source') -and (Has-Text (Get-Ctx $r) ('"' + $rulesMd + '"'))) "exit $($r.Code) out '$($r.Out)'"
        Assert-True "entrypoint $label : nosource has no systemMessage" (-not (Test-HasKey $j 'systemMessage')) $r.Out
        Assert-True "entrypoint $label : state has noSourceSession s1" (([string](Get-State $s).noSourceSession) -ceq 's1') ([string](Get-StateText $s))
        $r = Invoke-Hook (New-HookJson 'UserPromptSubmit' 's1') $s (Iso (Plus 11)) -Entry $entry
        Assert-Quiet "entrypoint $label : s1 again after the gate, no output" $r
        $r = Invoke-Hook (New-HookJson 'UserPromptSubmit' 's2') $s (Iso (Plus 11)) -Entry $entry
        Assert-True "entrypoint $label : new session s2 gets a nudge" ((Has-Text (Get-Ctx $r) 'No usage source') -and ([string](Get-State $s).noSourceSession) -ceq 's2') "out '$($r.Out)'"
    }

    # ------------------------------------------------------------------
    # 6. Quiet cases: empty input, not JSON, unknown event, no event
    # ------------------------------------------------------------------
    $quiet = [ordered]@{
        'empty stdin'      = ''
        'whitespace stdin' = "  `r`n"
        'not json'         = 'not json'
        'unknown event Stop' = (New-HookJson 'Stop')
        'JSON without event' = '{"session_id":"s1","tool_name":"Agent"}'
        'JSON array'       = '[1,2]'
        'SessionStart'     = (New-HookJson 'SessionStart')
    }
    foreach ($key in $quiet.Keys) {
        $s = Join-Path $Root ("quiet-" + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json')
        $r = Invoke-Hook $quiet[$key] $s (Iso $T0)
        Assert-True "quiet input ($key): exit 0, no output, no state file" ($r.Code -eq 0 -and $r.Out -eq '' -and -not (Test-Path -LiteralPath $s)) "exit $($r.Code) out '$($r.Out)' state exists: $(Test-Path -LiteralPath $s)"
    }

    # ------------------------------------------------------------------
    # 7. Opt-out and a disabled state
    # ------------------------------------------------------------------
    $s = Get-StaleState 'optout.json'
    $before = Get-StateText $s
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = '1'
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0)
    $r2 = Invoke-Hook (New-HookJson 'PreToolUse' 's1' 'Agent') $s (Iso $T0)
    $s3 = Join-Path $Root 'optout-new.json'
    $r3 = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s3 (Iso $T0)
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null
    Assert-True 'opt-out env: no output, state unchanged (prompt and pre-tool)' ($r.Code -eq 0 -and $r.Out -eq '' -and $r2.Code -eq 0 -and $r2.Out -eq '' -and (Get-StateText $s) -ceq $before) "out '$($r.Out)' '$($r2.Out)'"
    Assert-True 'opt-out env: no state file is created' ($r3.Out -eq '' -and -not (Test-Path -LiteralPath $s3)) "out '$($r3.Out)'"

    $s = New-StateFile 'disabled.json' @{
        enabled   = $false
        lastCheck = (Iso (Plus -30))
        readings  = @{ fiveHour = (New-Reading 40 120 -30) }
    }
    $before = Get-StateText $s
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0)
    Assert-True 'state enabled=false: no output, state unchanged' ($r.Code -eq 0 -and $r.Out -eq '' -and (Get-StateText $s) -ceq $before) "out '$($r.Out)'"

    # ------------------------------------------------------------------
    # 8. Bad state file, and a failure that goes to the log
    # ------------------------------------------------------------------
    # An unreadable state file (not JSON, empty, white space only) means: quiet for this run.
    # No output, exit 0, the exact bytes stay, and a warn line goes to the log. The old file keeps
    # the user's enabled flag and thresholds, so the hook never overwrites it.
    function Get-LogText {
        $t = ''
        foreach ($f in @(Get-ChildItem -LiteralPath $env:ARCHI_MAGIC_LOG_DIR -Filter '*.jsonl' -ErrorAction SilentlyContinue)) { $t += [IO.File]::ReadAllText($f.FullName) }
        return $t
    }
    $badStates = [ordered]@{ 'not json' = 'not json'; 'empty' = ''; 'white space only' = "  `r`n  " }
    foreach ($label in $badStates.Keys) {
        $s = Join-Path $Root ('bad-state-' + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json')
        [IO.File]::WriteAllText($s, $badStates[$label])
        $before = [BitConverter]::ToString([IO.File]::ReadAllBytes($s))
        $warnBefore = ([regex]::Matches((Get-LogText), '"level"\s*:\s*"warn"')).Count
        foreach ($call in @(@('UserPromptSubmit', ''), @('PreToolUse', 'Agent'))) {
            $r = Invoke-Hook (New-HookJson $call[0] 's1' $call[1]) $s (Iso $T0)
            Assert-True "unreadable state file ($label), $($call[0]) : exit 0, no output" ($r.Code -eq 0 -and $r.Out -eq '') "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
            Assert-True "unreadable state file ($label), $($call[0]) : the exact bytes stay" (([BitConverter]::ToString([IO.File]::ReadAllBytes($s))) -ceq $before) 'the file changed'
        }
        $warnAfter = ([regex]::Matches((Get-LogText), '"level"\s*:\s*"warn"')).Count
        Assert-True "unreadable state file ($label) : a warn line goes to the log (step usage-guard)" ($warnAfter -gt $warnBefore -and (Get-LogText) -match '"step"\s*:\s*"usage-guard"') "warn lines before $warnBefore after $warnAfter"
        Assert-True "unreadable state file ($label) : no temp file is left" (@(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count -eq 0) ''
    }
    $s = Join-Path $Root 'bad-state-fixed.json'
    [IO.File]::WriteAllText($s, '{}')
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0)
    Assert-True 'a state file that was fixed (valid JSON): the hook works again' ($r.Code -eq 0 -and (Has-Text (Get-Ctx $r) 'Usage check')) "exit $($r.Code) out '$($r.Out)'"
    $s = Join-Path $Root 'no-state-file-yet.json'
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0)
    Assert-True 'a missing state file is normal: nudge and the file is created' ($r.Code -eq 0 -and (Has-Text (Get-Ctx $r) 'Usage check') -and (Test-Path -LiteralPath $s)) "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'the created state file leaves no temp file' (@(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count -eq 0) ''

    $emptyAdapters = Join-Path $Root 'no-adapters'
    New-Item -ItemType Directory -Force $emptyAdapters | Out-Null
    $s = Join-Path $Root 'adapter-fail.json'
    $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0) -AdaptersDir $emptyAdapters
    $logText = ''
    foreach ($f in @(Get-ChildItem -LiteralPath $env:ARCHI_MAGIC_LOG_DIR -Filter '*.jsonl' -ErrorAction SilentlyContinue)) { $logText += [IO.File]::ReadAllText($f.FullName) }
    Assert-True 'adapter folder with no files: exit 0, no output, no state file' ($r.Code -eq 0 -and $r.Out -eq '' -and -not (Test-Path -LiteralPath $s)) "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'adapter failure goes to the archi-magic log (step usage-guard)' ($logText -match '"step"\s*:\s*"usage-guard"' -and $logText -match '"level"\s*:\s*"error"') "log: $logText"

    # ------------------------------------------------------------------
    # 9. A folder name with spaces (the plugin cache path): the command path stays quoted
    # ------------------------------------------------------------------
    foreach ($folderName in @('am guard test', ('am g' + [char]0x00FC + 'rd test'))) {
        $copyRoot = Join-Path $Root $folderName
        New-Item -ItemType Directory -Force (Join-Path $copyRoot 'hooks') | Out-Null
        New-Item -ItemType Directory -Force (Join-Path $copyRoot 'scripts\lib') | Out-Null
        Copy-Item -LiteralPath $GuardDir -Destination (Join-Path $copyRoot 'hooks\usage-guard') -Recurse
        Copy-Item -LiteralPath $AmLog -Destination (Join-Path $copyRoot 'scripts\lib\am-log.ps1')
        $copyHook = Join-Path $copyRoot 'hooks\usage-guard\adapters\claude-code-hook.ps1'
        $copyGuard = Join-Path $copyRoot 'hooks\usage-guard\usage-guard.ps1'
        $copyRules = Join-Path $copyRoot 'hooks\usage-guard\RULES.md'
        $s = Join-Path $Root ("spaces-" + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json')
        $r = Invoke-Hook (New-HookJson 'UserPromptSubmit') $s (Iso $T0) -HookPath $copyHook
        $ctx = Get-Ctx $r
        $label = $folderName
        if (-not (Test-Ascii $folderName)) { $label = 'spaces and a non-ASCII letter' }
        Assert-True "folder '$label' : nudge has the quoted usage-guard.ps1 path" ($r.Code -eq 0 -and (Has-Text $ctx ('"' + $copyGuard + '"'))) "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
        Assert-True "folder '$label' : nudge has the quoted RULES.md path" (Has-Text $ctx ('"' + $copyRules + '"')) $ctx
        Assert-True "folder '$label' : 60 words or fewer (a quoted path is one word)" ($ctx -ne '' -and (Get-WordCount $ctx) -le 60) ("words: " + (Get-WordCount $ctx))
        Assert-True "folder '$label' : output is ASCII only" ($r.Out -ne '' -and (Test-Ascii $r.Out)) $r.Out
    }

    # ------------------------------------------------------------------
    # 10. hooks/hooks.json
    # ------------------------------------------------------------------
    $rawJson = [IO.File]::ReadAllText($HooksJson)
    $hj = $null
    try { $hj = $rawJson | ConvertFrom-Json -ErrorAction Stop } catch { }
    Assert-True 'hooks.json: parses as JSON' ($null -ne $hj) 'parse error'
    Assert-True 'hooks.json: CRLF line endings kept, no bare LF' ($rawJson.Contains("`r`n") -and $rawJson -notmatch "(?<!\r)\n") 'line endings'
    Assert-True 'hooks.json: description names the usage guard hook' ($hj -and (Has-Text $hj.description 'hooks/usage-guard/adapters/claude-code-hook.ps1') -and (Has-Text $hj.description 'PreToolUse') -and (Has-Text $hj.description 'UserPromptSubmit')) ([string]$hj.description)

    function Get-HookEntries($eventArray) {
        # Flat list of @{ Matcher; Type; Timeout; Text } for every command in an event array.
        $list = @()
        foreach ($entry in @($eventArray)) {
            foreach ($h in @($entry.hooks)) {
                $m = $null
                if ($entry.PSObject.Properties.Name -contains 'matcher') { $m = [string]$entry.matcher }
                $list += , @{ Matcher = $m; Type = [string]$h.type; Command = [string]$h.command; Timeout = $h.timeout; Text = ((@($h.command) + @($h.args)) -join ' ') }
            }
        }
        return $list
    }
    $ups = @(Get-HookEntries $hj.hooks.UserPromptSubmit)
    $pre = @(Get-HookEntries $hj.hooks.PreToolUse)
    $upsGuard = @($ups | Where-Object { $_.Text -match 'claude-code-hook\.ps1' -and $_.Text -match "'usage-guard'" })
    $preGuard = @($pre | Where-Object { $_.Matcher -ceq $Matcher -and $_.Text -match 'claude-code-hook\.ps1' -and $_.Text -match "'usage-guard'" })
    Assert-True 'hooks.json: UserPromptSubmit has the usage guard command, once' ($upsGuard.Count -eq 1) "found $($upsGuard.Count)"
    Assert-True 'hooks.json: PreToolUse has one entry with the exact matcher' ($preGuard.Count -eq 1 -and @($hj.hooks.PreToolUse).Count -eq 1) "found $($preGuard.Count); entries $(@($hj.hooks.PreToolUse).Count)"
    $both = @($upsGuard + $preGuard)
    Assert-True 'hooks.json: usage guard commands: powershell.exe, type command, timeout 10, reads stdin' (($both.Count -eq 2) -and (@($both | Where-Object { $_.Command -eq 'powershell.exe' -and $_.Type -eq 'command' -and $_.Timeout -eq 10 -and $_.Text -match '\[Console\]::In\.ReadToEnd\(\)' -and $_.Text -match '-HookInputJson \$in' -and $_.Text -match 'exit 0' }).Count -eq 2)) 'command shape'
    Assert-True 'hooks.json: the feedback scout hook is kept (UserPromptSubmit once, SessionStart once)' ((@($ups | Where-Object { $_.Text -match 'feedback-scout-nudge\.ps1' }).Count -eq 1) -and (@(Get-HookEntries $hj.hooks.SessionStart | Where-Object { $_.Text -match 'feedback-scout-nudge\.ps1' }).Count -eq 1)) 'scout entries'

    # Every hooks/usage-guard/...ps1 path in hooks.json must exist.
    $named = New-Object System.Collections.Generic.List[string]
    foreach ($eventName in @($hj.hooks.PSObject.Properties.Name)) {
        foreach ($e in @(Get-HookEntries $hj.hooks.$eventName)) {
            foreach ($m in [regex]::Matches($e.Text, 'Combine\(\$env:CLAUDE_PLUGIN_ROOT,\s*((?:''[^'']+''(?:,\s*)?)+)\)')) {
                $segments = @([regex]::Matches($m.Groups[1].Value, '''([^'']+)''') | ForEach-Object { $_.Groups[1].Value })
                if ($segments.Count -ge 3 -and $segments[0] -eq 'hooks' -and $segments[1] -eq 'usage-guard') { $named.Add(($segments -join '\')) }
            }
            foreach ($m in [regex]::Matches($e.Text, 'hooks[\\/]usage-guard[\\/][^\s''"]+\.ps1')) { $named.Add(($m.Value -replace '/', '\')) }
        }
    }
    Assert-True 'hooks.json: names a hooks/usage-guard script at least twice' ($named.Count -ge 2) "named $($named.Count)"
    foreach ($rel in @($named | Sort-Object -Unique)) {
        Assert-True "hooks.json: named path exists: $rel" (Test-Path -LiteralPath (Join-Path $RepoRoot $rel) -PathType Leaf) (Join-Path $RepoRoot $rel)
    }

    # The rules hook (reads session-rules.md) stays in SessionStart, exactly once in the whole file.
    $rulesHooks = @()
    foreach ($eventName in @($hj.hooks.PSObject.Properties.Name)) {
        foreach ($e in @(Get-HookEntries $hj.hooks.$eventName)) {
            if ($e.Text -match 'session-rules\.md') { $rulesHooks += $eventName }
        }
    }
    Assert-True 'hooks.json: the rules hook (session-rules.md) appears once, in SessionStart' ($rulesHooks.Count -eq 1 -and $rulesHooks[0] -eq 'SessionStart') ("found: " + ($rulesHooks -join ','))

    # ------------------------------------------------------------------
    # 11. Static checks
    # ------------------------------------------------------------------
    $guardFiles = @(Get-ChildItem -LiteralPath $GuardDir -Recurse -File | Where-Object { @('.ps1', '.psd1', '.md') -contains $_.Extension.ToLowerInvariant() })
    $testFiles = @(Get-ChildItem -LiteralPath $PSScriptRoot -Filter 'test-usage-guard-*.ps1' -File)
    Assert-True 'static: found the usage guard files and the usage guard tests' ($guardFiles.Count -ge 5 -and $testFiles.Count -ge 1) "guard files $($guardFiles.Count), tests $($testFiles.Count)"

    $forbidden = 'credential|oauth|Authorization|Invoke-WebRequest|Invoke-RestMethod|api\.anthropic|WebClient|Net\.Sockets'
    $commentKind = [System.Management.Automation.Language.TokenKind]::Comment
    function Get-Parsed([string]$path) {
        $tokens = $null; $errors = $null
        [void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
        return @{ Tokens = @($tokens); Errors = @($errors) }
    }
    $allFiles = @($guardFiles + $testFiles)
    foreach ($f in $allFiles) {
        $rel = $f.FullName.Substring($RepoRoot.Length + 1)
        $bytes = [IO.File]::ReadAllBytes($f.FullName)
        $bad = @($bytes | Where-Object { $_ -gt 127 }).Count
        Assert-True "static: ASCII only: $rel" ($bad -eq 0) "$bad non-ASCII bytes"
        if ($f.Extension -ieq '.ps1' -or $f.Extension -ieq '.psd1') {
            $parsed = Get-Parsed $f.FullName
            $msg = ''
            if ($parsed.Errors.Count -gt 0) { $msg = [string]$parsed.Errors[0].Message }
            Assert-True "static: parses with 0 errors: $rel" ($parsed.Errors.Count -eq 0) $msg
        }
    }
    foreach ($f in $guardFiles) {
        $rel = $f.FullName.Substring($RepoRoot.Length + 1)
        $raw = [IO.File]::ReadAllText($f.FullName)
        Assert-True "static: no permissionDecision: $rel" (-not ($raw -match '(?i)permissionDecision')) 'found permissionDecision'
        if ($f.Extension -ieq '.ps1' -or $f.Extension -ieq '.psd1') {
            $parsed = Get-Parsed $f.FullName
            $code = (@($parsed.Tokens | Where-Object { $_.Kind -ne $commentKind } | ForEach-Object { $_.Text }) -join "`n")
            $hit = [regex]::Match($code, $forbidden, [Text.RegularExpressions.RegexOptions]::IgnoreCase)
            $detail = ''
            if ($hit.Success) { $detail = "code has '" + $hit.Value + "'" }
            Assert-True "static: no secret or network word in code: $rel" (-not $hit.Success) $detail
        }
    }
} finally {
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $origOptOut
    [Environment]::SetEnvironmentVariable('CLAUDE_CODE_ENTRYPOINT', $origEntry, 'Process')
    $env:ARCHI_MAGIC_LOG_DIR = $origLog
    try { Remove-Item -Recurse -Force -LiteralPath $Root } catch { }
}
Write-Host ("{0} asserts, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL no asserts ran'; exit 1 }
exit [int]($script:Fail -gt 0)
