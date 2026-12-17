<#
.SYNOPSIS
  archi-magic usage guard: Claude Code hook entry. It runs on UserPromptSubmit and on
  PreToolUse. It asks the model for a usage check, or tells it to wrap up or to stay paused.

.DESCRIPTION
  Claude Code sends the hook JSON on stdin (hooks/hooks.json passes it in
  -HookInputJson). The script reads three fields: hook_event_name, session_id, tool_name.

  Events:
    UserPromptSubmit  always handled.
    PreToolUse        handled only when tool_name is exactly Agent, Task or
                      mcp__ccd_session__start_session (start of a subagent or of a sub-session).
    Any other event or tool, empty input, or input that is not JSON: no output.

  Flow: pick the adapter from CLAUDE_CODE_ENTRYPOINT (a hint only), read the state file,
  ask Get-UsageGuardDecision. For the action none the script prints nothing and does NOT
  write the state file. For every other action it builds the nudge, saves the new state
  (lastNudge, and the wrap-up or no-source mark) and prints ONE compact JSON object:
    systemMessage       only for wrapup, paused and resume. One fixed short line for the user.
    hookSpecificOutput  { hookEventName, additionalContext }  additionalContext is the nudge.
  There is no systemMessage for check and nosource.

  This is a soft guard. The script never prints a field that blocks or allows a tool.
  It never reads a secret file and never uses the network. It always exits 0.
  Every failure goes to the shared archi-magic log (skill hooks, step usage-guard), and the
  script prints nothing then.

  Env ARCHI_MAGIC_NO_USAGE_GUARD=1: no output, exit 0.

  A state file that exists but cannot be read (not JSON, empty, white space only) means
  "quiet for this run": the script logs one warn line, prints nothing, writes nothing and
  exits 0. It never overwrites that file, because the file can hold the user settings
  (enabled flag, thresholds). The user fixes or deletes it. A missing state file is normal.

  Choices where the plan was not exact (simplest reading):
    - No state file path (no -StateFile and no LOCALAPPDATA): no output. A guard with no
      state file would nudge on every prompt.
    - If the state file cannot be written (or the save is skipped because the file
      became unreadable), the script prints nothing (no nudge that repeats on every prompt).
    - An unparsable -NowUtc means the real UTC time.
    - The output is ASCII only: a character above 127 (for example in a user folder name)
      goes out as a \u escape, so the console code page cannot damage the path in the nudge.

.PARAMETER HookInputJson
  The hook input JSON text. Claude Code gives it on stdin.
.PARAMETER StateFile
  Path of the state file. Default: the core default path.
.PARAMETER NowUtc
  Test clock, an ISO 8601 text. Default: the real UTC time.
.PARAMETER AdaptersDir
  Folder with the adapter .psd1 files. Default: the adapters folder beside this script.
#>
param(
    [string]$HookInputJson = '',
    [string]$StateFile = '',
    [string]$NowUtc = '',
    [string]$AdaptersDir = ''
)
$ErrorActionPreference = 'Stop'

function Write-Log([string]$Level, [string]$Message, [hashtable]$Data) {
    try {
        . (Join-Path $PSScriptRoot '..\..\..\scripts\lib\am-log.ps1')
        # Write-AmLog warns on a log failure; keep stdout clean for the hook JSON.
        Write-AmLog -Skill 'hooks' -Step 'usage-guard' -Level $Level -Message $Message -Data $Data 3>$null
    } catch { }
}

function Get-HookField($Object, [string]$Name) {
    # A text field of the hook JSON, or an empty string.
    if ($Object -isnot [System.Management.Automation.PSCustomObject]) { return '' }
    $prop = $Object.PSObject.Properties[$Name]
    if ($null -eq $prop -or $null -eq $prop.Value) { return '' }
    if ($prop.Value -isnot [string]) { return '' }
    return [string]$prop.Value
}

function ConvertTo-AsciiJson([string]$Json) {
    # A JSON text can hold a character above 127 only inside a string. Write it as a \u escape.
    $sb = New-Object System.Text.StringBuilder
    foreach ($c in $Json.ToCharArray()) {
        if ([int]$c -gt 127) { [void]$sb.Append('\u' + ([int]$c).ToString('x4')) }
        else { [void]$sb.Append($c) }
    }
    return $sb.ToString()
}

# One fixed line for the user. The model gets the nudge text, not these lines.
$UserLines = @{
    wrapup = 'archi-magic usage guard: a plan limit is over. Claude wraps up and plans the resume.'
    paused = 'archi-magic usage guard: work is paused until the reset.'
    resume = 'archi-magic usage guard: the reset time passed. Claude checks usage before it resumes.'
}

try {
    if ($env:ARCHI_MAGIC_NO_USAGE_GUARD -eq '1') { exit 0 }
    if ([string]::IsNullOrWhiteSpace($HookInputJson)) { exit 0 }

    $hookInput = $null
    try { $hookInput = $HookInputJson | ConvertFrom-Json -ErrorAction Stop } catch { $hookInput = $null }
    if ($hookInput -isnot [System.Management.Automation.PSCustomObject]) { exit 0 }

    $hookEvent = Get-HookField $hookInput 'hook_event_name'
    $sessionId = Get-HookField $hookInput 'session_id'
    $toolName = Get-HookField $hookInput 'tool_name'
    $isPrompt = ($hookEvent -ceq 'UserPromptSubmit')
    $isSpawn = (($hookEvent -ceq 'PreToolUse') -and ($toolName -cmatch '^(Agent|Task|mcp__ccd_session__start_session)$'))
    if (-not ($isPrompt -or $isSpawn)) { exit 0 }

    # The guard folder is the parent of this adapters folder.
    $guardDir = Split-Path -Parent $PSScriptRoot
    $adaptersFolder = $AdaptersDir
    if (-not $adaptersFolder) { $adaptersFolder = Join-Path $guardDir 'adapters' }
    . (Join-Path $guardDir 'usage-guard-core.ps1')

    $statePath = Get-UsageGuardStatePath $StateFile
    if (-not $statePath) { exit 0 }

    $now = $null
    if ($NowUtc) { $now = ConvertTo-UsageGuardTime $NowUtc }
    if ($null -eq $now) { $now = (Get-Date).ToUniversalTime() }

    $adapterName = Select-UsageGuardAdapterName $env:CLAUDE_CODE_ENTRYPOINT $adaptersFolder
    $adapter = Import-UsageGuardAdapter $adapterName $adaptersFolder
    $state = Read-UsageGuardState $statePath
    if ($state.Unreadable) {
        Write-Log 'warn' 'Usage guard state file cannot be read. Quiet for this run. Fix or delete the file.' @{ event = $hookEvent }
        exit 0
    }

    $decision = Get-UsageGuardDecision $state $now $adapter $hookEvent $sessionId
    if ($decision.Action -eq 'none') { exit 0 }

    $nudge = New-UsageGuardNudge $decision $state $adapter $guardDir
    if (-not $nudge) { exit 0 }
    $newState = Set-UsageGuardNudged $state $decision $now $sessionId
    if (-not (Save-UsageGuardState $statePath $newState)) {
        Write-Log 'warn' 'Usage guard state file was not written (it cannot be read). No nudge.' @{ event = $hookEvent }
        exit 0
    }

    $out = [ordered]@{}
    if ($UserLines.ContainsKey($decision.Action)) { $out['systemMessage'] = $UserLines[$decision.Action] }
    $out['hookSpecificOutput'] = [ordered]@{ hookEventName = $hookEvent; additionalContext = $nudge }
    $json = New-Object PSObject -Property $out | ConvertTo-Json -Compress -Depth 4
    [Console]::Out.Write((ConvertTo-AsciiJson $json))
    Write-Log 'info' 'Usage guard nudge shown' @{ event = $hookEvent; action = [string]$decision.Action; adapter = $adapterName }
} catch {
    Write-Log 'error' ('Usage guard hook failed: ' + $_.Exception.Message) $null
}
exit 0
