<#
.SYNOPSIS
  Tests for the Antigravity and Cursor parts of the usage guard:
    hooks/usage-guard/adapters/antigravity.psd1
    hooks/usage-guard/adapters/antigravity-statusline.ps1   (status line helper)
    hooks/usage-guard/adapters/antigravity-hook.ps1         (hook entry)
    hooks/usage-guard/adapters/cursor.psd1                  (data only, no hook entry)
    providers/antigravity/usage-guard-hooks.json            (hook template)
    the "Usage guard" sections of providers/antigravity/README.md and providers/cursor/README.md

  Hermetic: temp folders, a fixed clock (-NowUtc), every state file is a temp file
  (-StateFile), a temp log folder. Each child process gets a temp LOCALAPPDATA, so
  nothing can reach the real one. No network, no real Antigravity, no real Cursor.

  The scripts run in a child powershell.exe with -File. The JSON goes in on stdin, like
  Antigravity does it. One case for each script passes the JSON as a parameter.

  Choices where the plan was not exact (simplest reading):
    - "nudge has no agent wording of other providers": the nudge (without its quoted
      paths) holds none of the words Claude, Codex, Cursor.
    - The static word check looks at code only (comments dropped) for the network and
      secret words. The word for a blocking field must not be in the files at all, not
      even in a comment, because test-usage-guard-hook.ps1 checks all guard files for it.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-usage-guard-antigravity.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\..')).Path
$GuardDir = Join-Path $RepoRoot 'plugins\core\hooks\usage-guard'
$AdaptersDir = Join-Path $GuardDir 'adapters'
$Core = Join-Path $GuardDir 'usage-guard-core.ps1'
$Cli = Join-Path $GuardDir 'usage-guard.ps1'
$Hook = Join-Path $AdaptersDir 'antigravity-hook.ps1'
$Helper = Join-Path $AdaptersDir 'antigravity-statusline.ps1'
$AdAnti = Join-Path $AdaptersDir 'antigravity.psd1'
$AdCursor = Join-Path $AdaptersDir 'cursor.psd1'
$Template = Join-Path $RepoRoot 'providers\antigravity\usage-guard-hooks.json'
$ReadmeAnti = Join-Path $RepoRoot 'providers\antigravity\README.md'
$ReadmeCursor = Join-Path $RepoRoot 'providers\cursor\README.md'
$AmLog = Join-Path $RepoRoot 'scripts\lib\am-log.ps1'
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-usage-guard-antigravity-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0; $script:StateSeq = 0
$Inv = [Globalization.CultureInfo]::InvariantCulture
$T0 = [datetime]::Parse('2026-12-13T10:00:00Z', $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal)
$Zone = 'Eastern Standard Time'    # UTC-5 on 13 December

function Plus([double]$minutes) { return $T0.AddMinutes($minutes) }
function Iso($when) { return ([datetime]$when).ToString('o', $Inv) }
function Assert-True([string]$name, [bool]$ok, [string]$detail = '') {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function Has-Text($text, [string]$needle) { return ([string]$text).Contains($needle) }
function Get-WordCount([string]$text) {
    # A text in double quotes counts as ONE word (a path can hold spaces).
    $t = [regex]::Replace($text, '"[^"]*"', 'Q')
    return @($t -split '\s+' | Where-Object { $_ -ne '' }).Count
}
function Test-Ascii([string]$text) {
    foreach ($c in $text.ToCharArray()) { if ([int]$c -gt 127) { return $false } }
    return $true
}
function Test-FileAscii([string]$path) {
    return (@([IO.File]::ReadAllBytes($path) | Where-Object { $_ -gt 127 }).Count -eq 0)
}
function New-StatePath {
    $script:StateSeq++
    return (Join-Path $Root ("state-" + $script:StateSeq + ".json"))
}
function Get-StateText([string]$path) {
    if (Test-Path -LiteralPath $path) { return [IO.File]::ReadAllText($path) }
    return $null
}
function Get-State([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    return ([IO.File]::ReadAllText($path) | ConvertFrom-Json)
}
function Get-Hash([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return 'MISSING' }
    return [BitConverter]::ToString([IO.File]::ReadAllBytes($path))
}
function New-StateFile([hashtable]$props) {
    $p = New-StatePath
    [IO.File]::WriteAllText($p, ($props | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
    return $p
}
function New-Reading([double]$percent, [double]$resetsInMinutes, [double]$recordedMinutes) {
    return @{ percent = $percent; resetsAt = (Iso (Plus $resetsInMinutes)); source = 'test'; recordedAt = (Iso (Plus $recordedMinutes)) }
}
function Get-LogText {
    $t = ''
    foreach ($f in @(Get-ChildItem -LiteralPath (Join-Path $Root 'logs') -Filter '*.jsonl' -ErrorAction SilentlyContinue)) { $t += [IO.File]::ReadAllText($f.FullName) }
    return $t
}

# ---------------------------------------------------------------------------
# Child process runner
# ---------------------------------------------------------------------------
function Quote-Arg([string]$s) {
    # One argument for a command line (Windows rules). A double quote becomes a backslash and a quote.
    if ($s -ne '' -and $s -notmatch '[\s"]') { return $s }
    return ('"' + $s.Replace('"', '\"') + '"')
}
function Invoke-Ps {
    # Run a script with powershell.exe -File. The input goes in on stdin. LOCALAPPDATA and the
    # log folder point to temp folders. Env sets (or, for an empty text, sets to empty) more variables.
    param([string]$ScriptPath, [string[]]$ScriptArgs = @(), [string]$Stdin = '', [hashtable]$Env = @{})
    $parts = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', (Quote-Arg $ScriptPath))
    foreach ($a in $ScriptArgs) { $parts += (Quote-Arg $a) }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = 'powershell.exe'
    $psi.Arguments = ($parts -join ' ')
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = New-Object Text.UTF8Encoding $false
    $psi.StandardErrorEncoding = New-Object Text.UTF8Encoding $false
    $psi.EnvironmentVariables['ARCHI_MAGIC_LOG_DIR'] = (Join-Path $Root 'logs')
    $psi.EnvironmentVariables['LOCALAPPDATA'] = (Join-Path $Root 'localappdata')
    if ($psi.EnvironmentVariables.ContainsKey('ARCHI_MAGIC_NO_USAGE_GUARD')) { $psi.EnvironmentVariables.Remove('ARCHI_MAGIC_NO_USAGE_GUARD') }
    foreach ($k in $Env.Keys) { $psi.EnvironmentVariables[[string]$k] = [string]$Env[$k] }
    $p = [System.Diagnostics.Process]::Start($psi)
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($Stdin)
    try { $p.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length) } catch { }
    try { $p.StandardInput.Close() } catch { }
    if (-not $p.WaitForExit(90000)) { try { $p.Kill() } catch { } ; return @{ Code = -1; Out = 'TIMEOUT'; Err = ''; Lines = @('TIMEOUT') } }
    $out = $outTask.Result
    return @{ Code = $p.ExitCode; Out = $out; Err = $errTask.Result; Lines = @($out -split "\r?\n" | Where-Object { $_ -ne '' }) }
}

# --- status line helper ---
function Invoke-Helper([string]$json, [string]$state, [datetime]$now, [switch]$ViaParam, [hashtable]$Env = @{}) {
    $a = @()
    if ($ViaParam) { $a += @('-StatusJson', $json) }
    if ($state) { $a += @('-StateFile', $state) }
    $a += @('-NowUtc', (Iso $now))
    $stdin = $json
    if ($ViaParam) { $stdin = '' }
    return (Invoke-Ps $Helper $a $stdin $Env)
}
function Test-OneAsciiLine($r) { return ($r.Lines.Count -eq 1 -and $r.Out.TrimEnd() -cmatch '^[\x20-\x7E]+$') }
function New-Status([System.Collections.IDictionary]$buckets) {
    # A status JSON like the one Antigravity sends: the quota object is keyed by bucket id.
    $q = [ordered]@{}
    foreach ($k in $buckets.Keys) { $q[$k] = $buckets[$k] }
    return ([ordered]@{ plan_tier = 'Pro'; context_window = @{ used_percentage = 12 }; quota = $q } | ConvertTo-Json -Depth 6 -Compress)
}
function Get-Window($state, [string]$name) {
    if ($null -eq $state -or $null -eq $state.readings) { return $null }
    return $state.readings.$name
}

# --- hook entry ---
function New-HookJson([string]$hookEvent, [string]$conversation = 'c1') {
    $j = '{"hookEventName":"' + $hookEvent + '","conversationId":"' + $conversation + '","cwd":"x","lastUserInput":"hello"'
    if ($hookEvent -like '*Invocation') { $j += ',"invocationNum":3,"initialNumSteps":5' }
    return ($j + '}')
}
function Invoke-HookScript {
    param([string]$Stdin, [string]$State, [datetime]$Now, [string]$HookPath = $Hook, [string]$AdaptersDirectory = '', [switch]$ViaParam, [hashtable]$Env = @{})
    $a = @()
    if ($ViaParam) { $a += @('-HookInputJson', $Stdin) }
    if ($State) { $a += @('-StateFile', $State) }
    if ($Now) { $a += @('-NowUtc', (Iso $Now)) }
    if ($AdaptersDirectory) { $a += @('-AdaptersDir', $AdaptersDirectory) }
    $in = $Stdin
    if ($ViaParam) { $in = '' }
    return (Invoke-Ps $HookPath $a $in $Env)
}
function Get-OutJson($r) { try { return ($r.Out | ConvertFrom-Json -ErrorAction Stop) } catch { return $null } }
function Get-Msg($r) {
    try { return [string]@((Get-OutJson $r).injectSteps)[0].systemMessage.systemMessage } catch { return '' }
}
function Test-InjectShape($r) {
    # Exactly: { "injectSteps": [ { "systemMessage": { "systemMessage": "<text>" } } ] }
    $j = Get-OutJson $r
    if ($null -eq $j) { return $false }
    $top = @($j.PSObject.Properties.Name)
    if ($top.Count -ne 1 -or $top[0] -cne 'injectSteps') { return $false }
    $items = @($j.injectSteps)
    if ($items.Count -ne 1) { return $false }
    $itemKeys = @($items[0].PSObject.Properties.Name)
    if ($itemKeys.Count -ne 1 -or $itemKeys[0] -cne 'systemMessage') { return $false }
    $inner = $items[0].systemMessage
    $innerKeys = @($inner.PSObject.Properties.Name)
    return ($innerKeys.Count -eq 1 -and $innerKeys[0] -ceq 'systemMessage' -and ($inner.systemMessage -is [string]))
}
function Test-Soft($r) {
    # A soft guard: no field that blocks or allows a tool or a prompt.
    return (-not $r.Out.Contains('permissionDecision') -and $r.Out -notmatch '"decision"' -and $r.Out -notmatch '"terminationBehavior"')
}
function Assert-Quiet([string]$name, $r) {
    Assert-True $name ($r.Code -eq 0 -and $r.Out -eq '') "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
}
function Invoke-CliScript([string]$state, [string[]]$cliArgs, [datetime]$now = $T0, [string]$adapter = 'cursor') {
    $a = @($cliArgs) + @('-StateFile', $state, '-NowUtc', (Iso $now), '-Adapter', $adapter, '-TimeZoneId', $Zone)
    $r = Invoke-Ps $Cli $a ''
    $r.Out = $r.Out.Trim()
    return $r
}

$origOptOut = $env:ARCHI_MAGIC_NO_USAGE_GUARD
try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    New-Item -ItemType Directory -Force (Join-Path $Root 'localappdata') | Out-Null
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $null
    . $Core

    # ------------------------------------------------------------------
    # 1. Files exist
    # ------------------------------------------------------------------
    foreach ($f in @($AdAnti, $AdCursor, $Hook, $Helper, $Template)) {
        Assert-True ("file exists: " + $f.Substring($RepoRoot.Length + 1)) (Test-Path -LiteralPath $f -PathType Leaf) $f
    }

    # ------------------------------------------------------------------
    # 2. Adapters: antigravity and cursor
    # ------------------------------------------------------------------
    $anti = $null; $cur = $null
    try { $anti = Import-UsageGuardAdapter 'antigravity' $AdaptersDir } catch { }
    try { $cur = Import-UsageGuardAdapter 'cursor' $AdaptersDir } catch { }
    Assert-True 'adapter antigravity: imports' ($null -ne $anti) 'import failed'
    Assert-True 'adapter cursor: imports' ($null -ne $cur) 'import failed'
    if ($null -eq $anti) { $anti = @{} }
    if ($null -eq $cur) { $cur = @{} }
    $pa = @(); $pc = @()
    try { $pa = @(Test-UsageGuardAdapter $anti 'antigravity') } catch { $pa = @('threw: ' + $_.Exception.Message) }
    try { $pc = @(Test-UsageGuardAdapter $cur 'cursor') } catch { $pc = @('threw: ' + $_.Exception.Message) }
    Assert-True 'adapter antigravity: passes Test-UsageGuardAdapter' ($pa.Count -eq 0) ($pa -join '; ')
    Assert-True 'adapter cursor: passes Test-UsageGuardAdapter' ($pc.Count -eq 0) ($pc -join '; ')

    Assert-True 'antigravity: HasUsageSource is false (the status line helper is the only source)' ($anti.HasUsageSource -eq $false) ''
    $read = [string]$anti.ReadUsage
    Assert-True 'antigravity: ReadUsage names the status line helper as the only source' ((Has-Text $read 'status line helper') -and (Has-Text $read 'Only')) $read
    Assert-True 'antigravity: ReadUsage says to tell the user once and not to guess' ((Has-Text $read 'tell the user once') -and (Has-Text $read 'Do not guess')) $read
    Assert-True 'antigravity: ReadUsage has no agy usage and no agy -p (no model path to usage)' ($read -notmatch 'agy') $read
    Assert-True 'antigravity: first sentence of ReadUsage has 13 words or fewer' ((Get-UsageGuardWordCount (Get-UsageGuardFirstSentence $read)) -le 13) (Get-UsageGuardFirstSentence $read)
    Assert-True 'antigravity: ReadUsage has 50 words or fewer' ((Get-UsageGuardWordCount $read) -le 50) ("words " + (Get-UsageGuardWordCount $read))
    $inSession = [string]$anti.ResumeInSession
    Assert-True 'antigravity: ResumeInSession names the schedule tool, CronExpression and MaxIterations 1' ((Has-Text $inSession 'schedule') -and (Has-Text $inSession 'CronExpression') -and (Has-Text $inSession 'MaxIterations 1')) $inSession
    Assert-True 'antigravity: ResumeInSession has the resume prompt (read usage, RULES.md steps, handoff note)' ((Has-Text $inSession 'read usage') -and (Has-Text $inSession 'RULES.md') -and (Has-Text $inSession 'handoff note')) $inSession
    Assert-True 'antigravity: ResumeInSession says the timer works only while the conversation is open' ($inSession -match 'only while') $inSession
    Assert-True 'antigravity: ResumeScheduled is empty' ([string]$anti.ResumeScheduled -eq '') ([string]$anti.ResumeScheduled)
    $notify = [string]$anti.ResumeNotify
    Assert-True 'antigravity: ResumeNotify names the reset time, the handoff note path and agy -c' ((Has-Text $notify 'reset time') -and (Has-Text $notify 'handoff note path') -and (Has-Text $notify '`agy -c`')) $notify
    Assert-True 'antigravity: Hooks are SessionStart and PreInvocation' ((@($anti.Hooks) -join ',') -ceq 'SessionStart,PreInvocation') ((@($anti.Hooks) -join ','))

    Assert-True 'cursor: HasUsageSource is false' ($cur.HasUsageSource -eq $false) ''
    $curRead = [string]$cur.ReadUsage
    Assert-True 'cursor: ReadUsage asks the user for the numbers of the usage page' ((Has-Text $curRead 'Ask the user') -and ($curRead -match 'usage page')) $curRead
    Assert-True 'cursor: ReadUsage names the settings page and the web dashboard' ((Has-Text $curRead 'settings') -and (Has-Text $curRead 'dashboard')) $curRead
    Assert-True 'cursor: ReadUsage records only a percent that is clearly percent USED, else nothing' ((Has-Text $curRead 'percent USED') -and (Has-Text $curRead 'budget') -and (Has-Text $curRead 'record nothing')) $curRead
    Assert-True 'cursor: ReadUsage says no tool reads the numbers (unconfirmed)' ((Has-Text $curRead 'No tool') -and (Has-Text $curRead 'unconfirmed')) $curRead
    Assert-True 'cursor: first sentence of ReadUsage has 13 words or fewer' ((Get-UsageGuardWordCount (Get-UsageGuardFirstSentence $curRead)) -le 13) (Get-UsageGuardFirstSentence $curRead)
    Assert-True 'cursor: ResumeInSession and ResumeScheduled are empty' (([string]$cur.ResumeInSession -eq '') -and ([string]$cur.ResumeScheduled -eq '')) ''
    Assert-True 'cursor: ResumeNotify names the reset time, the note path and agent resume' ((Has-Text $cur.ResumeNotify 'reset time') -and (Has-Text $cur.ResumeNotify 'handoff note path') -and (Has-Text $cur.ResumeNotify '`agent resume`')) ([string]$cur.ResumeNotify)
    Assert-True 'cursor: Hooks is an empty array (no hook entry)' (($cur.Hooks -is [array]) -and @($cur.Hooks).Count -eq 0) ''
    $cursorHooks = @(Get-ChildItem -LiteralPath $GuardDir -Recurse -File | Where-Object { $_.Name -like 'cursor*-hook.ps1' })
    Assert-True 'cursor: no file named cursor*-hook.ps1 under hooks/usage-guard' ($cursorHooks.Count -eq 0) (($cursorHooks | ForEach-Object { $_.FullName }) -join '; ')

    # Nudge text with the -Adapter words, in a folder with spaces.
    $spacedGuard = Join-Path $Root 'plugin cache\usage guard'
    $demoState = ConvertTo-UsageGuardState @{ readings = @{ weekly = (New-Reading 92 180 -1) }; pausedUntil = (Iso (Plus 182)) }
    foreach ($ad in @(@{ N = 'antigravity'; A = $anti }, @{ N = 'cursor'; A = $cur })) {
        foreach ($action in @('check', 'resume', 'wrapup')) {
            $n = New-UsageGuardNudge ([pscustomobject]@{ Action = $action }) $demoState $ad.A $spacedGuard
            Assert-True "$($ad.N): $action nudge has 60 words or fewer" ((Get-UsageGuardWordCount $n -QuotedAsOne) -ge 1 -and (Get-UsageGuardWordCount $n -QuotedAsOne) -le 60) ("words " + (Get-UsageGuardWordCount $n -QuotedAsOne) + ' : ' + $n)
            Assert-True "$($ad.N): $action nudge has -Adapter $($ad.N)" (Has-Text $n (' -Adapter ' + $ad.N)) $n
        }
    }
    $nCheck = New-UsageGuardNudge ([pscustomobject]@{ Action = 'check' }) $demoState $anti $spacedGuard
    Assert-True 'antigravity: the check nudge holds the whole ReadUsage text' (Has-Text $nCheck $read.Trim()) $nCheck
    # The core cuts a resume nudge to the first sentence of ReadUsage. The helper text must be in it.
    $nResume = New-UsageGuardNudge ([pscustomobject]@{ Action = 'resume' }) $demoState $anti $spacedGuard
    Assert-True 'antigravity: the resume nudge holds the status line helper text (first sentence)' (Has-Text $nResume 'status line helper') $nResume
    Assert-True 'antigravity: the first sentence of ReadUsage names the status line helper' (Has-Text (Get-UsageGuardFirstSentence $read) 'status line helper') (Get-UsageGuardFirstSentence $read)

    # ------------------------------------------------------------------
    # 3. Hook template
    # ------------------------------------------------------------------
    $rawT = ''
    $tj = $null
    if (Test-Path -LiteralPath $Template) {
        $rawT = [IO.File]::ReadAllText($Template)
        try { $tj = $rawT | ConvertFrom-Json -ErrorAction Stop } catch { }
    }
    Assert-True 'template: parses as JSON' ($null -ne $tj) 'parse error'
    Assert-True 'template: ASCII only' (Test-Ascii $rawT) 'non-ASCII character'
    Assert-True 'template: holds the <ARCHI_MAGIC_ROOT> placeholder' (Has-Text $rawT '<ARCHI_MAGIC_ROOT>') ''
    $hookName = 'archi-magic-usage-guard'
    Assert-True 'template: one top-level key, the hook name archi-magic-usage-guard' ($tj -and @($tj.PSObject.Properties.Name).Count -eq 1 -and @($tj.PSObject.Properties.Name)[0] -ceq $hookName) ($tj.PSObject.Properties.Name -join ',')
    $hk = $null
    if ($tj) { $hk = $tj.$hookName }
    $evNames = @()
    if ($hk) { $evNames = @($hk.PSObject.Properties.Name | Sort-Object) }
    Assert-True 'template: events are exactly PreInvocation and SessionStart' (($evNames -join ',') -ceq 'PreInvocation,SessionStart') ($evNames -join ',')
    foreach ($ev in $evNames) {
        $handlers = @($hk.$ev)
        Assert-True "template: $ev lists one handler directly (no matcher)" ($handlers.Count -eq 1 -and ($handlers[0].PSObject.Properties.Name -notcontains 'matcher') -and ($handlers[0].PSObject.Properties.Name -notcontains 'hooks')) ($handlers | ConvertTo-Json -Compress)
        $h = $handlers[0]
        Assert-True "template: $ev handler is type command with timeout 10" ($h.type -ceq 'command' -and $h.timeout -eq 10) ($h | ConvertTo-Json -Compress)
        Assert-True "template: $ev command is powershell.exe -NoProfile -ExecutionPolicy Bypass -File with the quoted hook script" ([string]$h.command -cmatch '^powershell\.exe -NoProfile -ExecutionPolicy Bypass -File "<ARCHI_MAGIC_ROOT>\\plugins\\core\\hooks\\usage-guard\\adapters\\antigravity-hook\.ps1"$') ([string]$h.command)
    }
    # Replace the placeholder with the worktree root (JSON-escaped) and check that the script exists.
    $filled = $rawT.Replace('<ARCHI_MAGIC_ROOT>', $RepoRoot.Replace('\', '\\'))
    $fj = $null
    try { $fj = $filled | ConvertFrom-Json -ErrorAction Stop } catch { }
    Assert-True 'template: parses after the placeholder is replaced' ($null -ne $fj) 'parse error'
    foreach ($ev in $evNames) {
        $cmd = ''
        if ($fj) { $cmd = [string]@($fj.$hookName.$ev)[0].command }
        $m = [regex]::Match($cmd, '-File "([^"]+)"')
        Assert-True "template: $ev command names a script that exists" ($m.Success -and (Test-Path -LiteralPath $m.Groups[1].Value -PathType Leaf)) $cmd
    }

    # ------------------------------------------------------------------
    # 4. Status line helper
    # ------------------------------------------------------------------
    $weekReset = Plus (4 * 24 * 60)
    $fiveReset = Plus 180

    # 4a. weekly bucket
    $s = New-StatePath
    $json = New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.25; reset_time = (Iso $weekReset) } })
    $r = Invoke-Helper $json $s $T0
    Assert-True 'statusline weekly: exit 0 and line' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h n/a | 7d 75%') "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'statusline weekly: exactly one ASCII line' (Test-OneAsciiLine $r) "lines $($r.Lines.Count) out '$($r.Out)'"
    $st = Get-State $s
    $w = Get-Window $st 'weekly'
    Assert-True 'statusline weekly: weekly 75 percent with the reset_time and the source' ($w -and $w.percent -eq 75 -and [string]$w.resetsAt -ceq (Iso $weekReset) -and $w.source -ceq 'antigravity-statusline') (Get-StateText $s)
    Assert-True 'statusline weekly: five-hour reading stays null' ($st -and $null -eq (Get-Window $st 'fiveHour')) (Get-StateText $s)
    Assert-True 'statusline weekly: recordedAt and lastCheck are now' ($w -and [string]$w.recordedAt -ceq (Iso $T0) -and [string]$st.lastCheck -ceq (Iso $T0)) (Get-StateText $s)
    Assert-True 'statusline weekly: no pause at 75 percent' ($st -and $null -eq $st.pausedUntil) (Get-StateText $s)
    if (Test-Path -LiteralPath $s) {
        $b = [IO.File]::ReadAllBytes($s)
        Assert-True 'statusline weekly: state file has no BOM' ($b[0] -eq [byte][char]'{') ("first byte $($b[0])")
    }

    # 4b. five-hour bucket
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'claude-5h' = @{ remaining_fraction = 0.9; reset_time = (Iso $fiveReset) } })) $s $T0
    $st = Get-State $s
    Assert-True 'statusline 5h: line' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h 10% | 7d n/a') "exit $($r.Code) out '$($r.Out)'"
    $f = Get-Window $st 'fiveHour'
    Assert-True 'statusline 5h: five-hour 10 percent (no float noise), reset, source' ($f -and $f.percent -eq 10 -and [string]$f.resetsAt -ceq (Iso $fiveReset) -and $f.source -ceq 'antigravity-statusline') (Get-StateText $s)
    Assert-True 'statusline 5h: weekly reading stays null' ($st -and $null -eq (Get-Window $st 'weekly')) (Get-StateText $s)

    # 4c. both windows
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.25; reset_time = (Iso $weekReset) }; 'claude-5h' = @{ remaining_fraction = 0.9; reset_time = (Iso $fiveReset) } })) $s $T0
    $st = Get-State $s
    Assert-True 'statusline both: line' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h 10% | 7d 75%') "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'statusline both: two readings with their own reset times' ((Get-Window $st 'fiveHour').percent -eq 10 -and (Get-Window $st 'weekly').percent -eq 75 -and [string](Get-Window $st 'fiveHour').resetsAt -ceq (Iso $fiveReset) -and [string](Get-Window $st 'weekly').resetsAt -ceq (Iso $weekReset)) (Get-StateText $s)

    # 4d. two weekly buckets: the highest percent wins, with its own reset time. Order does not matter.
    $resetA = Plus (3 * 24 * 60); $resetB = Plus (5 * 24 * 60)
    foreach ($order in @('a-first', 'b-first')) {
        $s = New-StatePath
        $a = @{ remaining_fraction = 0.25; reset_time = (Iso $resetA) }
        $b = @{ remaining_fraction = 0.6; reset_time = (Iso $resetB) }
        $buckets = [ordered]@{ 'gemini-weekly' = $a; 'claude-weekly' = $b }
        if ($order -eq 'b-first') { $buckets = [ordered]@{ 'claude-weekly' = $b; 'gemini-weekly' = $a } }
        $r = Invoke-Helper (New-Status $buckets) $s $T0
        $w = Get-Window (Get-State $s) 'weekly'
        Assert-True "statusline two weekly ($order): highest percent 75 and its reset time" ($r.Out.TrimEnd() -ceq '5h n/a | 7d 75%' -and $w -and $w.percent -eq 75 -and [string]$w.resetsAt -ceq (Iso $resetA)) "out '$($r.Out)' state: $(Get-StateText $s)"
    }

    # 4e. disabled bucket skipped
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.05; disabled = $true; reset_time = (Iso $weekReset) }; 'claude-weekly' = @{ remaining_fraction = 0.5; reset_time = (Iso $weekReset) } })) $s $T0
    Assert-True 'statusline disabled bucket: skipped, the other weekly bucket counts' ($r.Out.TrimEnd() -ceq '5h n/a | 7d 50%' -and (Get-Window (Get-State $s) 'weekly').percent -eq 50) "out '$($r.Out)' state: $(Get-StateText $s)"
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.05; disabled = $true; reset_time = (Iso $weekReset) } })) $s $T0
    Assert-True 'statusline only a disabled bucket: usage n/a, no state file' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq 'usage n/a' -and -not (Test-Path -LiteralPath $s)) "out '$($r.Out)'"

    # 4f. remaining_amount only: skipped
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_amount = 40; reset_time = (Iso $weekReset) } })) $s $T0
    Assert-True 'statusline remaining_amount only: skipped, usage n/a, no state file' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq 'usage n/a' -and -not (Test-Path -LiteralPath $s)) "out '$($r.Out)'"

    # 4g. unknown bucket ids: skipped. A state file that exists keeps its bytes.
    foreach ($id in @('foo', 'daily', 'monthly', 'credits', 'gemini-pro')) {
        $s = New-StateFile @{ enabled = $true }
        $before = Get-Hash $s
        $r = Invoke-Helper (New-Status ([ordered]@{ $id = @{ remaining_fraction = 0.5; reset_time = (Iso $weekReset) } })) $s $T0
        Assert-True "statusline unknown id '$id': usage n/a, state bytes unchanged" ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq 'usage n/a' -and (Get-Hash $s) -ceq $before) "out '$($r.Out)'"
    }
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'foo' = @{ remaining_fraction = 0.5 }; 'gemini-weekly' = @{ remaining_fraction = 0.3; reset_time = (Iso $weekReset) } })) $s $T0
    Assert-True 'statusline unknown id next to a known id: only the known id counts' ($r.Out.TrimEnd() -ceq '5h n/a | 7d 70%') "out '$($r.Out)'"

    # 4h. id matching: any case; 5h, five, hour
    foreach ($case in @(
            @{ Id = 'Gemini-WEEKLY'; Line = '5h n/a | 7d 60%' },
            @{ Id = 'WEEKLY'; Line = '5h n/a | 7d 60%' },
            @{ Id = 'gemini-5h'; Line = '5h 60% | 7d n/a' },
            @{ Id = 'claude_5_h'; Line = '5h 60% | 7d n/a' },
            @{ Id = 'model 5h'; Line = '5h 60% | 7d n/a' },
            @{ Id = 'five-hour'; Line = '5h 60% | 7d n/a' },
            @{ Id = 'Gemini-FIVE'; Line = '5h 60% | 7d n/a' },
            @{ Id = 'hourly-limit'; Line = '5h 60% | 7d n/a' })) {
        $s = New-StatePath
        $r = Invoke-Helper (New-Status ([ordered]@{ $case.Id = @{ remaining_fraction = 0.4; reset_time = (Iso $weekReset) } })) $s $T0
        Assert-True "statusline id '$($case.Id)'" ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq $case.Line) "out '$($r.Out)'"
    }

    # 4i. reset time: reset_in_seconds only, both given, none
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.25; reset_in_seconds = 3600 } })) $s $T0
    $w = Get-Window (Get-State $s) 'weekly'
    Assert-True 'statusline reset_in_seconds only: reset = now + seconds' ($w -and $w.percent -eq 75 -and [string]$w.resetsAt -ceq (Iso (Plus 60))) (Get-StateText $s)
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.25; reset_time = (Iso $weekReset); reset_in_seconds = 3600 } })) $s $T0
    $w = Get-Window (Get-State $s) 'weekly'
    Assert-True 'statusline reset_time and reset_in_seconds: reset_time wins' ($w -and [string]$w.resetsAt -ceq (Iso $weekReset)) (Get-StateText $s)
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.25 } })) $s $T0
    $w = Get-Window (Get-State $s) 'weekly'
    Assert-True 'statusline no reset time: percent recorded, resetsAt null' ($r.Out.TrimEnd() -ceq '5h n/a | 7d 75%' -and $w -and $w.percent -eq 75 -and $null -eq $w.resetsAt) (Get-StateText $s)
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.25; reset_time = 'not a time'; reset_in_seconds = 7200 } })) $s $T0
    $w = Get-Window (Get-State $s) 'weekly'
    Assert-True 'statusline bad reset_time: falls back to reset_in_seconds' ($w -and [string]$w.resetsAt -ceq (Iso (Plus 120))) (Get-StateText $s)

    # 4j. remaining_fraction out of range clamps
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 1.5; reset_time = (Iso $weekReset) }; 'claude-5h' = @{ remaining_fraction = -0.2; reset_time = (Iso $fiveReset) } })) $s $T0
    $st = Get-State $s
    Assert-True 'statusline clamp: 1.5 left -> 0 percent, -0.2 left -> 100 percent' ($r.Out.TrimEnd() -ceq '5h 100% | 7d 0%' -and (Get-Window $st 'weekly').percent -eq 0 -and (Get-Window $st 'fiveHour').percent -eq 100) "out '$($r.Out)' state: $(Get-StateText $s)"

    # 4k. rounding: half goes up on the line, the state keeps the exact value
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.285; reset_time = (Iso $weekReset) } })) $s $T0
    Assert-True 'statusline rounding: 71.5 prints 72, state keeps 71.5' ($r.Out.TrimEnd() -ceq '5h n/a | 7d 72%' -and (Get-Window (Get-State $s) 'weekly').percent -eq 71.5) "out '$($r.Out)' state: $(Get-StateText $s)"

    # 4l. nothing usable: missing quota, empty, bad JSON
    $none = [ordered]@{
        'no quota'          = '{"plan_tier":"Pro"}'
        'quota null'        = '{"quota":null}'
        'quota empty'       = '{"quota":{}}'
        'quota array'       = '{"quota":[1,2]}'
        'bucket null'       = '{"quota":{"gemini-weekly":null}}'
        'bucket is a number' = '{"quota":{"gemini-weekly":5}}'
        'fraction as text'  = '{"quota":{"gemini-weekly":{"remaining_fraction":"0.5"}}}'
        'fraction null'     = '{"quota":{"gemini-weekly":{"remaining_fraction":null}}}'
        'empty object'      = '{}'
        'JSON array'        = '[1,2]'
        'a number'          = '42'
        'invalid JSON'      = 'not json'
        'cut JSON'          = '{"quota":{"gemini-weekly":'
        'empty stdin'       = ''
        'white space stdin' = '   '
    }
    foreach ($key in $none.Keys) {
        $s = New-StatePath
        $r = Invoke-Helper $none[$key] $s $T0
        Assert-True "statusline $key : usage n/a, exit 0, one line, no state file" ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq 'usage n/a' -and (Test-OneAsciiLine $r) -and -not (Test-Path -LiteralPath $s)) "exit $($r.Code) out '$($r.Out)'"
    }

    # 4m. JSON as a parameter (the test hook of the helper)
    $s = New-StatePath
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.25; reset_time = (Iso $weekReset) } })) $s $T0 -ViaParam
    Assert-True 'statusline -StatusJson parameter: line and reading' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h n/a | 7d 75%' -and (Get-Window (Get-State $s) 'weekly').percent -eq 75) "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"

    # 4n. throttle: 60 seconds
    $s = New-StatePath
    $q = [ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.25; reset_time = (Iso $weekReset) } }
    [void](Invoke-Helper (New-Status $q) $s $T0)
    $before = Get-Hash $s
    $q75 = [ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.2; reset_time = (Iso $weekReset) } }
    $r = Invoke-Helper (New-Status $q75) $s (Plus 0.5)
    Assert-True 'statusline throttle 30 s: line shows the new value, state bytes unchanged' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h n/a | 7d 80%' -and (Get-Hash $s) -ceq $before) "out '$($r.Out)'"
    [void](Invoke-Helper (New-Status $q75) $s $T0.AddSeconds(59))
    Assert-True 'statusline throttle 59 s: state bytes unchanged' ((Get-Hash $s) -ceq $before) 'state changed'
    $r = Invoke-Helper (New-Status $q75) $s $T0.AddSeconds(61)
    Assert-True 'statusline throttle 61 s: state updated' ($r.Code -eq 0 -and (Get-Window (Get-State $s) 'weekly').percent -eq 80 -and [string](Get-Window (Get-State $s) 'weekly').recordedAt -ceq (Iso $T0.AddSeconds(61))) (Get-StateText $s)
    # A reading from another source does not throttle.
    $s = New-StateFile @{ readings = @{ weekly = @{ percent = 10; resetsAt = (Iso $weekReset); source = 'manual'; recordedAt = (Iso $T0.AddSeconds(-10)) } } }
    [void](Invoke-Helper (New-Status $q) $s $T0)
    Assert-True 'statusline other source 10 s ago: no throttle' ((Get-Window (Get-State $s) 'weekly').percent -eq 75) (Get-StateText $s)

    # 4o. over the threshold: pause, and the hook then wraps up (the status line result feeds the hook)
    $s = New-StatePath
    $reset3h = Plus 180
    $r = Invoke-Helper (New-Status ([ordered]@{ 'gemini-weekly' = @{ remaining_fraction = 0.08; reset_time = (Iso $reset3h) } })) $s $T0
    $st = Get-State $s
    $until = $null
    if ($st -and $st.pausedUntil) { $until = [datetime]::Parse([string]$st.pausedUntil, $Inv, [Globalization.DateTimeStyles]::AdjustToUniversal) }
    Assert-True 'statusline over threshold: line and pausedUntil after the reset' ($r.Out.TrimEnd() -ceq '5h n/a | 7d 92%' -and $null -ne $until -and $until -gt $reset3h) (Get-StateText $s)
    $r = Invoke-HookScript (New-HookJson 'PreInvocation') $s (Plus 1)
    $msg = Get-Msg $r
    Assert-True 'status line then hook: the hook wraps up (injectSteps, -Status -Adapter antigravity)' ($r.Code -eq 0 -and (Test-InjectShape $r) -and (Has-Text $msg 'Usage limit reached') -and (Has-Text $msg 'weekly 92%') -and (Has-Text $msg '" -Status -Adapter antigravity')) "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"

    # 4p. disabled state, env opt-out, unreadable state file
    $s = New-StateFile @{ enabled = $false }
    $before = Get-Hash $s
    $r = Invoke-Helper $json $s $T0
    Assert-True 'statusline enabled=false: line printed, state bytes unchanged' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h n/a | 7d 75%' -and (Get-Hash $s) -ceq $before) "out '$($r.Out)'"
    $s = New-StatePath
    $r = Invoke-Helper $json $s $T0 -Env @{ ARCHI_MAGIC_NO_USAGE_GUARD = '1' }
    Assert-True 'statusline env opt-out: line printed, no state file' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h n/a | 7d 75%' -and -not (Test-Path -LiteralPath $s)) "out '$($r.Out)'"
    $s = New-StateFile @{ enabled = $true }
    $before = Get-Hash $s
    [void](Invoke-Helper $json $s $T0 -Env @{ ARCHI_MAGIC_NO_USAGE_GUARD = '1' })
    Assert-True 'statusline env opt-out: an old state file keeps its bytes' ((Get-Hash $s) -ceq $before) (Get-StateText $s)
    $bad = [ordered]@{ 'not json' = 'not json'; 'empty' = ''; 'white space only' = "  `r`n " }
    foreach ($label in $bad.Keys) {
        $s = New-StatePath
        [IO.File]::WriteAllText($s, $bad[$label])
        $before = Get-Hash $s
        $r = Invoke-Helper $json $s $T0
        Assert-True "statusline unreadable state ($label): line printed, exit 0, bytes stay" ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h n/a | 7d 75%' -and (Test-OneAsciiLine $r) -and (Get-Hash $s) -ceq $before) "exit $($r.Code) out '$($r.Out)'"
        Assert-True "statusline unreadable state ($label): no temp file left" (@(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count -eq 0) ''
    }
    [IO.File]::WriteAllText($s, '{}')
    $r = Invoke-Helper $json $s $T0
    Assert-True 'statusline fixed state file: records again' ($r.Code -eq 0 -and (Get-Window (Get-State $s) 'weekly').percent -eq 75) (Get-StateText $s)

    # 4q. a state file that cannot be written, a path with spaces, the default path
    $blocker = Join-Path $Root 'blocker.txt'
    [IO.File]::WriteAllText($blocker, 'x')
    $r = Invoke-Helper $json (Join-Path $blocker 'sub\usage-guard.json') $T0
    Assert-True 'statusline write error: line printed, exit 0, one line' ($r.Code -eq 0 -and $r.Out.TrimEnd() -ceq '5h n/a | 7d 75%' -and (Test-OneAsciiLine $r)) "exit $($r.Code) out '$($r.Out)'"
    $s = Join-Path $Root 'dir with space\usage-guard.json'
    $r = Invoke-Helper $json $s $T0
    Assert-True 'statusline path with spaces: state written' ($r.Code -eq 0 -and (Test-Path -LiteralPath $s)) "exit $($r.Code) out '$($r.Out)'"
    $r = Invoke-Helper $json '' $T0
    $defaultState = Join-Path $Root 'localappdata\archi-magic\usage-guard.json'
    Assert-True 'statusline no -StateFile: the state goes to the default path under LOCALAPPDATA (a temp one here)' ($r.Code -eq 0 -and (Test-Path -LiteralPath $defaultState)) "exit $($r.Code) out '$($r.Out)'"
    Remove-Item -LiteralPath (Join-Path $Root 'localappdata\archi-magic') -Recurse -Force -ErrorAction SilentlyContinue

    # ------------------------------------------------------------------
    # 5. Hook entry
    # ------------------------------------------------------------------
    $guardPs1 = Join-Path $GuardDir 'usage-guard.ps1'
    $rulesMd = Join-Path $GuardDir 'RULES.md'

    # 5a. SessionStart with no state file: a check nudge in the injectSteps shape
    $s = New-StatePath
    $r = Invoke-HookScript (New-HookJson 'SessionStart') $s $T0
    $msg = Get-Msg $r
    Assert-True 'hook SessionStart, no state: exit 0, one JSON object, injectSteps shape' ($r.Code -eq 0 -and (Test-InjectShape $r)) "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'hook SessionStart: raw text starts with the exact injectSteps shape' ($r.Out.StartsWith('{"injectSteps":[{"systemMessage":{"systemMessage":"')) $r.Out
    Assert-True 'hook SessionStart: nudge says No usage source and names the status line helper' ((Has-Text $msg 'No usage source') -and (Has-Text $msg 'status line helper')) $msg
    Assert-True 'hook SessionStart: the no-source nudge has no -Record line and no agy command' ((-not (Has-Text $msg ' -Record ')) -and ($msg -notmatch 'agy')) $msg
    Assert-True 'hook SessionStart: the no-source nudge holds the quoted RULES.md path' (Has-Text $msg ('"' + $rulesMd + '"')) $msg
    Assert-True 'hook SessionStart: nudge has 60 words or fewer' ((Get-WordCount $msg) -le 60) ("words " + (Get-WordCount $msg))
    Assert-True 'hook SessionStart: no blocking field (no permission or decision key)' (Test-Soft $r) $r.Out
    Assert-True 'hook SessionStart: output is ASCII only, no trailing newline' ((Test-Ascii $r.Out) -and $r.Out -notmatch '\s$') $r.Out
    $st = Get-State $s
    Assert-True 'hook SessionStart: state has lastNudge = now' ($st -and ([string]$st.lastNudge) -like '2026-12-13T10:00:00*') (Get-StateText $s)

    # 5b. the time gate: 1 minute later quiet; the no-source nudge comes once per session
    $before = Get-StateText $s
    $r = Invoke-HookScript (New-HookJson 'SessionStart') $s (Plus 1)
    Assert-Quiet 'hook gate: the same call 1 minute later is quiet' $r
    Assert-True 'hook gate: state unchanged' ((Get-StateText $s) -ceq $before) 'state changed'
    $r = Invoke-HookScript (New-HookJson 'PreInvocation') $s (Plus 11)
    Assert-Quiet 'hook gate: PreInvocation 11 minutes later, same session: quiet (said once)' $r
    $r = Invoke-HookScript (New-HookJson 'PreInvocation' 'c2') $s (Plus 11)
    Assert-True 'hook gate: PreInvocation 11 minutes later, a new session: the no-source nudge again' ((Test-InjectShape $r) -and (Has-Text (Get-Msg $r) 'No usage source')) $r.Out
    Assert-True 'hook gate: lastNudge moved to T0 + 11 min' (([string](Get-State $s).lastNudge) -like '2026-12-13T10:11:00*') (Get-StateText $s)

    # 5c. PreInvocation with no state: a nudge
    $s = New-StatePath
    $r = Invoke-HookScript (New-HookJson 'PreInvocation') $s $T0
    Assert-True 'hook PreInvocation, no state: nudge' ($r.Code -eq 0 -and (Test-InjectShape $r) -and (Has-Text (Get-Msg $r) 'status line helper') -and (Test-Soft $r)) "exit $($r.Code) out '$($r.Out)'"

    # 5d. 20 PreInvocation calls within 5 minutes give at most one output
    $s = New-StatePath
    $outputs = 0; $bad = 0
    for ($i = 0; $i -lt 20; $i++) {
        $r = Invoke-HookScript (New-HookJson 'PreInvocation') $s (Plus ($i * 0.25))
        if ($r.Out -ne '') { $outputs++ }
        if ($r.Code -ne 0) { $bad++ }
    }
    Assert-True '20 PreInvocation calls within 5 minutes: at most one output (the time gate)' ($outputs -le 1 -and $bad -eq 0) "outputs $outputs, bad exit codes $bad"
    Assert-True '20 PreInvocation calls within 5 minutes: the first call gives the one nudge' ($outputs -eq 1) "outputs $outputs"

    # 5e. wrap-up: weekly 92 percent, reset in the future
    $s = New-StateFile @{
        lastCheck   = (Iso (Plus -5))
        lastNudge   = (Iso (Plus -5))
        readings    = @{ weekly = (New-Reading 92 180 -5) }
        pausedUntil = (Iso (Plus 182))
    }
    $r = Invoke-HookScript (New-HookJson 'PreInvocation') $s $T0
    $msg = Get-Msg $r
    $plain = [regex]::Replace($msg, '"[^"]*"', 'Q')
    Assert-True 'hook wrap-up: nudge says the limit was reached and tells the handoff note' ((Test-InjectShape $r) -and (Has-Text $msg 'Usage limit reached') -and (Has-Text $msg 'weekly 92%') -and (Has-Text $msg 'Write the handoff note')) "out '$($r.Out)'"
    Assert-True 'hook wrap-up: nudge holds the -Status line with -Adapter antigravity' (Has-Text $msg '" -Status -Adapter antigravity') $msg
    Assert-True 'hook wrap-up: no wording of other providers in the nudge' ($plain -notmatch '(?i)claude|codex|cursor') $plain
    Assert-True 'hook wrap-up: no systemMessage key at the top level, no blocking field' ((-not (@((Get-OutJson $r).PSObject.Properties.Name) -contains 'systemMessage')) -and (Test-Soft $r)) $r.Out
    Assert-True 'hook wrap-up: nudge has 60 words or fewer' ((Get-WordCount $msg) -le 60) ("words " + (Get-WordCount $msg))
    Assert-True 'hook wrap-up: state has wrapupAnnouncedAt = now' (([string](Get-State $s).wrapupAnnouncedAt) -like '2026-12-13T10:00:00*') (Get-StateText $s)
    $before = Get-StateText $s
    $r = Invoke-HookScript (New-HookJson 'PreInvocation') $s (Plus 3)
    Assert-Quiet 'hook wrap-up: 3 minutes later no second nudge' $r
    Assert-True 'hook wrap-up: state unchanged 3 minutes later' ((Get-StateText $s) -ceq $before) 'state changed'
    # The pause is announced and the gate is open again: the short "paused" nudge.
    $r = Invoke-HookScript (New-HookJson 'SessionStart') $s (Plus 12)
    Assert-True 'hook paused: 12 minutes later a short paused nudge (injectSteps, no user line)' ((Test-InjectShape $r) -and (Has-Text (Get-Msg $r) 'over a limit') -and (Has-Text (Get-Msg $r) 'Start no subagent')) $r.Out

    # 5f. resume: the reset time passed
    $s = New-StateFile @{
        lastCheck         = (Iso (Plus -30))
        lastNudge         = (Iso (Plus -30))
        wrapupAnnouncedAt = (Iso (Plus -60))
        pausedUntil       = (Iso (Plus -1))
        readings          = @{ weekly = (New-Reading 92 -3 -60) }
    }
    $r = Invoke-HookScript (New-HookJson 'SessionStart') $s $T0
    $msg = Get-Msg $r
    Assert-True 'hook resume: nudge says the reset time passed, read usage, status line helper' ((Test-InjectShape $r) -and (Has-Text $msg 'Reset time passed') -and (Has-Text $msg 'Read usage first') -and (Has-Text $msg 'status line helper')) "out '$($r.Out)' err '$($r.Err)'"
    Assert-True 'hook resume: nudge holds the -Record line with -Adapter antigravity and the RULES.md path' ((Has-Text $msg ' -Source <tool> -Adapter antigravity') -and (Has-Text $msg ('"' + $rulesMd + '"'))) $msg
    Assert-True 'hook resume: nudge has 60 words or fewer, no blocking field' ((Get-WordCount $msg) -le 60 -and (Test-Soft $r)) ("words " + (Get-WordCount $msg))

    # 5g. quiet inputs: nothing is printed and no state file is made
    $quiet = [ordered]@{
        'empty stdin'        = ''
        'white space stdin'  = "  `r`n"
        'not json'           = 'not json'
        'JSON array'         = '[1,2]'
        'a number'           = '42'
        'JSON without event' = '{"conversationId":"c1"}'
        'event is a number'  = '{"hookEventName":5,"conversationId":"c1"}'
        'unknown event Stop' = (New-HookJson 'Stop')
        'PostInvocation'     = (New-HookJson 'PostInvocation')
        'PostToolUse'        = (New-HookJson 'PostToolUse')
        'lower case event'   = (New-HookJson 'sessionstart')
    }
    foreach ($key in $quiet.Keys) {
        $s = New-StatePath
        $r = Invoke-HookScript $quiet[$key] $s $T0
        Assert-True "hook quiet input ($key): exit 0, no output, no state file" ($r.Code -eq 0 -and $r.Out -eq '' -and -not (Test-Path -LiteralPath $s)) "exit $($r.Code) out '$($r.Out)' state exists: $(Test-Path -LiteralPath $s)"
    }
    # PreToolUse has no injection point: it is ignored, even when a check is due.
    $s = New-StateFile @{ lastCheck = (Iso (Plus -30)); readings = @{ weekly = (New-Reading 40 9000 -30) } }
    $before = Get-Hash $s
    $r = Invoke-HookScript '{"hookEventName":"PreToolUse","conversationId":"c1","toolCall":{"id":"t1","name":"run_command","args":{}},"stepIdx":2}' $s $T0
    Assert-True 'hook PreToolUse: ignored, no output, state bytes unchanged' ($r.Code -eq 0 -and $r.Out -eq '' -and (Get-Hash $s) -ceq $before) "exit $($r.Code) out '$($r.Out)'"

    # 5h. the JSON as a parameter (-HookInputJson). A recent reading and a due check give a check nudge.
    $s = New-StateFile @{ lastCheck = (Iso (Plus -11)); readings = @{ weekly = (New-Reading 10 180 -11) } }
    $r = Invoke-HookScript (New-HookJson 'SessionStart') $s $T0 -ViaParam
    Assert-True 'hook -HookInputJson parameter: nudge' ($r.Code -eq 0 -and (Test-InjectShape $r) -and (Has-Text (Get-Msg $r) 'Usage check')) "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"

    # 5i. opt-out env, disabled state
    $s = New-StateFile @{ lastCheck = (Iso (Plus -30)); readings = @{ weekly = (New-Reading 40 9000 -30) } }
    $before = Get-Hash $s
    $e = @{ ARCHI_MAGIC_NO_USAGE_GUARD = '1' }
    $r1 = Invoke-HookScript (New-HookJson 'SessionStart') $s $T0 -Env $e
    $r2 = Invoke-HookScript (New-HookJson 'PreInvocation') $s $T0 -Env $e
    $s3 = New-StatePath
    $r3 = Invoke-HookScript (New-HookJson 'SessionStart') $s3 $T0 -Env $e
    Assert-True 'hook opt-out env: no output, state unchanged (SessionStart and PreInvocation)' ($r1.Code -eq 0 -and $r1.Out -eq '' -and $r2.Code -eq 0 -and $r2.Out -eq '' -and (Get-Hash $s) -ceq $before) "out '$($r1.Out)' '$($r2.Out)'"
    Assert-True 'hook opt-out env: no state file is created' ($r3.Out -eq '' -and -not (Test-Path -LiteralPath $s3)) "out '$($r3.Out)'"
    $s = New-StateFile @{ enabled = $false; lastCheck = (Iso (Plus -30)); readings = @{ weekly = (New-Reading 40 9000 -30) } }
    $before = Get-Hash $s
    $r = Invoke-HookScript (New-HookJson 'PreInvocation') $s $T0
    Assert-True 'hook enabled=false: no output, state unchanged' ($r.Code -eq 0 -and $r.Out -eq '' -and (Get-Hash $s) -ceq $before) "out '$($r.Out)'"

    # 5j. unreadable state file: quiet for this run, the bytes stay, a warn line goes to the log
    $badStates = [ordered]@{ 'not json' = 'not json'; 'empty' = ''; 'white space only' = "  `r`n  " }
    foreach ($label in $badStates.Keys) {
        $s = New-StatePath
        [IO.File]::WriteAllText($s, $badStates[$label])
        $before = Get-Hash $s
        $warnBefore = ([regex]::Matches((Get-LogText), '"level"\s*:\s*"warn"')).Count
        foreach ($ev in @('SessionStart', 'PreInvocation')) {
            $r = Invoke-HookScript (New-HookJson $ev) $s $T0
            Assert-True "hook unreadable state ($label), $ev : exit 0, no output, bytes stay" ($r.Code -eq 0 -and $r.Out -eq '' -and (Get-Hash $s) -ceq $before) "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
        }
        $warnAfter = ([regex]::Matches((Get-LogText), '"level"\s*:\s*"warn"')).Count
        Assert-True "hook unreadable state ($label): a warn line goes to the log (step usage-guard)" ($warnAfter -gt $warnBefore -and (Get-LogText) -match '"step"\s*:\s*"usage-guard"') "warn lines before $warnBefore after $warnAfter"
        Assert-True "hook unreadable state ($label): no temp file left" (@(Get-ChildItem -LiteralPath $Root -Filter '*.tmp-*' -Force).Count -eq 0) ''
    }
    [IO.File]::WriteAllText($s, '{}')
    $r = Invoke-HookScript (New-HookJson 'SessionStart') $s $T0
    Assert-True 'hook fixed state file (valid JSON): works again' ($r.Code -eq 0 -and (Has-Text (Get-Msg $r) 'No usage source')) "out '$($r.Out)'"

    # 5k. adapter folder with no files: quiet, an error line in the log, no state file
    $emptyAdapters = Join-Path $Root 'no-adapters'
    New-Item -ItemType Directory -Force $emptyAdapters | Out-Null
    $s = New-StatePath
    $r = Invoke-HookScript (New-HookJson 'SessionStart') $s $T0 -AdaptersDirectory $emptyAdapters
    Assert-True 'hook adapter folder with no files: exit 0, no output, no state file' ($r.Code -eq 0 -and $r.Out -eq '' -and -not (Test-Path -LiteralPath $s)) "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'hook adapter failure goes to the archi-magic log' ((Get-LogText) -match '"level"\s*:\s*"error"') (Get-LogText)

    # 5l. the default state path (a temp LOCALAPPDATA), and no path at all
    $r = Invoke-HookScript (New-HookJson 'SessionStart') '' $T0
    Assert-True 'hook no -StateFile: the state goes to the default path under LOCALAPPDATA (a temp one here)' ($r.Code -eq 0 -and (Test-InjectShape $r) -and (Test-Path -LiteralPath $defaultState)) "exit $($r.Code) out '$($r.Out)'"
    Remove-Item -LiteralPath (Join-Path $Root 'localappdata\archi-magic') -Recurse -Force -ErrorAction SilentlyContinue
    $r = Invoke-HookScript (New-HookJson 'SessionStart') '' $T0 -Env @{ LOCALAPPDATA = '' }
    Assert-True 'hook no state path at all: quiet, nothing written' ($r.Code -eq 0 -and $r.Out -eq '' -and -not (Test-Path -LiteralPath (Join-Path $Root 'localappdata\archi-magic'))) "exit $($r.Code) out '$($r.Out)'"

    # 5m. a folder name with spaces (the plugin cache path), and one with a non-ASCII letter
    foreach ($folderName in @('am guard test', ('am g' + [char]0x00FC + 'rd test'))) {
        $copyRoot = Join-Path $Root $folderName
        New-Item -ItemType Directory -Force (Join-Path $copyRoot 'hooks') | Out-Null
        New-Item -ItemType Directory -Force (Join-Path $copyRoot 'scripts\lib') | Out-Null
        Copy-Item -LiteralPath $GuardDir -Destination (Join-Path $copyRoot 'hooks\usage-guard') -Recurse
        Copy-Item -LiteralPath $AmLog -Destination (Join-Path $copyRoot 'scripts\lib\am-log.ps1')
        $copyHook = Join-Path $copyRoot 'hooks\usage-guard\adapters\antigravity-hook.ps1'
        $copyGuard = Join-Path $copyRoot 'hooks\usage-guard\usage-guard.ps1'
        $copyRules = Join-Path $copyRoot 'hooks\usage-guard\RULES.md'
        $s = New-StateFile @{ lastCheck = (Iso (Plus -11)); readings = @{ weekly = (New-Reading 10 180 -11) } }
        $r = Invoke-HookScript (New-HookJson 'SessionStart') $s $T0 -HookPath $copyHook
        $msg = Get-Msg $r
        $label = $folderName
        if (-not (Test-Ascii $folderName)) { $label = 'spaces and a non-ASCII letter' }
        Assert-True "hook folder '$label' : nudge has the quoted usage-guard.ps1 path" ($r.Code -eq 0 -and (Has-Text $msg ('"' + $copyGuard + '"'))) "exit $($r.Code) out '$($r.Out)' err '$($r.Err)'"
        Assert-True "hook folder '$label' : nudge has the quoted RULES.md path and -Adapter antigravity" ((Has-Text $msg ('"' + $copyRules + '"')) -and (Has-Text $msg ' -Adapter antigravity')) $msg
        Assert-True "hook folder '$label' : 60 words or fewer (a quoted path is one word)" ($msg -ne '' -and (Get-WordCount $msg) -le 60) ("words " + (Get-WordCount $msg))
        Assert-True "hook folder '$label' : output is ASCII only" ($r.Out -ne '' -and (Test-Ascii $r.Out)) $r.Out
    }

    # ------------------------------------------------------------------
    # 6. Cursor and Antigravity through the command line (usage-guard.ps1 -Adapter ...)
    # ------------------------------------------------------------------
    $s = New-StatePath
    $r = Invoke-CliScript $s @('-Status') $T0 'cursor'
    $j = $null; try { $j = $r.Out | ConvertFrom-Json } catch { }
    Assert-True 'cli -Status -Adapter cursor: exit 0, one JSON line, resume method notify' ($r.Code -eq 0 -and $null -ne $j -and $r.Lines.Count -eq 1 -and $j.resumePlan.method -ceq 'notify') "exit $($r.Code) out '$($r.Out)'"
    $r = Invoke-CliScript $s @('-Record', '-Weekly', '50', '-WeeklyResetsAt', (Iso (Plus 6000)), '-Source', 'user') $T0 'cursor'
    Assert-True 'cli -Record -Adapter cursor, 50 percent: OK line' ($r.Code -eq 0 -and $r.Lines[0] -ceq 'usage-guard: OK five-hour n/a weekly 50%') "exit $($r.Code) out '$($r.Out)'"
    $s = New-StatePath
    $r = Invoke-CliScript $s @('-Record', '-Weekly', '90', '-WeeklyResetsAt', (Iso (Plus 30)), '-Source', 'user') $T0 'cursor'
    $cursorNotify = ([string]$cur.ResumeNotify -replace '\s+', ' ').Trim()
    Assert-True 'cli -Record -Adapter cursor, weekly 90 with a reset: WRAPUP' ($r.Code -eq 0 -and $r.Lines[0] -ceq 'usage-guard: WRAPUP five-hour n/a weekly 90%') "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'cli WRAPUP -Adapter cursor: method notify (no timer, even for a wait of 30 minutes)' ($r.Lines.Count -ge 4 -and $r.Lines[2] -ceq 'method notify') "out '$($r.Out)'"
    Assert-True 'cli WRAPUP -Adapter cursor: the line after the method is the cursor ResumeNotify text' ($r.Lines.Count -ge 4 -and $r.Lines[3] -ceq $cursorNotify) "out '$($r.Out)'"
    Assert-True 'cli WRAPUP -Adapter cursor: no cron line' (-not ($r.Lines | Where-Object { $_ -like 'cron *' })) "out '$($r.Out)'"
    # Antigravity: a wait of 30 minutes uses the in-session timer, a wait of 3 hours is a notice.
    $s = New-StatePath
    $r = Invoke-CliScript $s @('-Record', '-FiveHour', '90', '-FiveHourResetsAt', (Iso (Plus 30)), '-Source', 'antigravity-statusline') $T0 'antigravity'
    $antiInSession = ([string]$anti.ResumeInSession -replace '\s+', ' ').Trim()
    Assert-True 'cli WRAPUP -Adapter antigravity, wait 30 min: in-session-timer with the schedule text and a cron line' ($r.Code -eq 0 -and $r.Lines[0] -ceq 'usage-guard: WRAPUP five-hour 90% weekly n/a' -and $r.Lines[2] -ceq 'method in-session-timer' -and $r.Lines[3] -ceq $antiInSession -and $r.Lines[4] -ceq 'cron 32 5 13 12 *') "out '$($r.Out)'"
    $s = New-StatePath
    $r = Invoke-CliScript $s @('-Record', '-FiveHour', '90', '-FiveHourResetsAt', (Iso (Plus 180)), '-Source', 'antigravity-statusline') $T0 'antigravity'
    $antiNotify = ([string]$anti.ResumeNotify -replace '\s+', ' ').Trim()
    Assert-True 'cli WRAPUP -Adapter antigravity, wait 3 hours: notify with the agy -c text' ($r.Code -eq 0 -and $r.Lines[2] -ceq 'method notify' -and $r.Lines[3] -ceq $antiNotify) "out '$($r.Out)'"

    # ------------------------------------------------------------------
    # 7. README sections
    # ------------------------------------------------------------------
    foreach ($rd in @(@{ Name = 'antigravity'; Path = $ReadmeAnti; Needles = @('usage-guard-hooks.json', '<ARCHI_MAGIC_ROOT>', '/hooks', 'statusLine', 'stack_with_default', 'antigravity-statusline.ps1', 'agy -c', 'schedule', 'ARCHI_MAGIC_NO_USAGE_GUARD=1', '-Disable', '(unconfirmed)', 'remaining_fraction') },
            @{ Name = 'cursor'; Path = $ReadmeCursor; Needles = @('sessionStart', 'postToolUse', 'beforeSubmitPrompt', 'followup_message', 'archi-magic.mdc', 'AGENTS.md', '-Adapter cursor', 'agent resume', '(unconfirmed)', '/usage') })) {
        $text = [IO.File]::ReadAllText($rd.Path)
        $count = ([regex]::Matches($text, '(?m)^## Usage guard\s*$')).Count
        Assert-True "README $($rd.Name): exactly one '## Usage guard' section" ($count -eq 1) "found $count"
        $m = [regex]::Match($text, '(?ms)^## Usage guard[ \t]*\r?\n.*?(?=^## |\z)')
        $section = $m.Value
        Assert-True "README $($rd.Name): the section is ASCII only" ($m.Success -and (Test-Ascii $section)) 'non-ASCII character in the section'
        foreach ($needle in $rd.Needles) {
            Assert-True "README $($rd.Name): the section holds '$needle'" (Has-Text $section $needle) 'missing'
        }
    }

    # ------------------------------------------------------------------
    # 8. Static checks over the files of this task
    # ------------------------------------------------------------------
    $created = @($AdAnti, $AdCursor, $Hook, $Helper, $Template, $PSCommandPath)
    $commentKind = [System.Management.Automation.Language.TokenKind]::Comment
    function Get-Parsed([string]$path) {
        $tokens = $null; $errors = $null
        [void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
        return @{ Tokens = @($tokens); Errors = @($errors) }
    }
    foreach ($f in $created) {
        if (-not (Test-Path -LiteralPath $f)) { continue }
        $rel = $f.Substring($RepoRoot.Length + 1)
        Assert-True "static: ASCII only: $rel" (Test-FileAscii $f) 'non-ASCII bytes'
    }
    foreach ($f in @($Hook, $Helper, $PSCommandPath)) {
        if (-not (Test-Path -LiteralPath $f)) { continue }
        $parsed = Get-Parsed $f
        $msg = ''
        if ($parsed.Errors.Count -gt 0) { $msg = [string]$parsed.Errors[0].Message }
        Assert-True ("static: parses with 0 errors: " + $f.Substring($RepoRoot.Length + 1)) ($parsed.Errors.Count -eq 0) $msg
    }
    $forbidden = 'Invoke-WebRequest|Invoke-RestMethod|WebClient|api\.anthropic|oauth|auth\.json|permissionDecision'
    foreach ($f in @($Hook, $Helper, $AdAnti, $AdCursor)) {
        if (-not (Test-Path -LiteralPath $f)) { continue }
        $rel = $f.Substring($RepoRoot.Length + 1)
        $parsed = Get-Parsed $f
        $code = (@($parsed.Tokens | Where-Object { $_.Kind -ne $commentKind } | ForEach-Object { $_.Text }) -join "`n")
        $hit = [regex]::Match($code, $forbidden, [Text.RegularExpressions.RegexOptions]::IgnoreCase)
        $detail = ''
        if ($hit.Success) { $detail = "code has '" + $hit.Value + "'" }
        Assert-True "static: no network, secret or blocking word in code: $rel" (-not $hit.Success) $detail
        # test-usage-guard-hook.ps1 wants no permission word in ANY guard file, not even in a comment.
        Assert-True "static: no permission word in the whole file (comments too): $rel" (-not ([IO.File]::ReadAllText($f) -match '(?i)permissionDecision')) 'found'
    }
    # The scripts never write a setting file of Antigravity.
    foreach ($f in @($Hook, $Helper)) {
        if (-not (Test-Path -LiteralPath $f)) { continue }
        $parsed = Get-Parsed $f
        $code = (@($parsed.Tokens | Where-Object { $_.Kind -ne $commentKind } | ForEach-Object { $_.Text }) -join "`n")
        Assert-True ("static: no settings file name in code: " + $f.Substring($RepoRoot.Length + 1)) ($code -notmatch '(?i)settings\.json|hooks\.json|\.gemini') ''
    }
} finally {
    $env:ARCHI_MAGIC_NO_USAGE_GUARD = $origOptOut
    try { Remove-Item -Recurse -Force -LiteralPath $Root } catch { }
}
Write-Host ("{0} asserts, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL no asserts ran'; exit 1 }
exit [int]($script:Fail -gt 0)
