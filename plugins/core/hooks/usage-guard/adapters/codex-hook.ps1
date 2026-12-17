<#
.SYNOPSIS
  archi-magic usage guard: Codex hook entry. It runs on SessionStart and on UserPromptSubmit.
  It reads the rate-limit numbers of the newest Codex session log, records them, and asks the
  model to wrap up, to stay paused or to resume when that is due.

.DESCRIPTION
  Codex sends the hook JSON on stdin. The script reads two fields: hook_event_name and session_id.
  The hook JSON can also come in -HookInputJson (used by the tests).

  Events:
    SessionStart      handled.
    UserPromptSubmit  handled.
    Any other event, empty input, or input that is not JSON: no output.

  Flow:
    1. Read the state file. A state file that exists but cannot be read means "quiet for this
       run": one warn line goes to the log, nothing is printed, nothing is written.
    2. The guard is disabled in the state file: quiet. The Codex log is NOT opened then.
    3. Read the rate-limit numbers (codex-rollout-reader.ps1), at most once per call.
    4. Invoke-UsageGuardHook (core) records the numbers, decides, builds the nudge and saves
       the state. Rule D6: when a resume is due, the nudge is decided on the state before the
       new numbers are recorded.
    5. The script prints ONE compact JSON object (ASCII): hookSpecificOutput with
       hookEventName and additionalContext (the nudge). For wrapup, paused and resume it also
       prints a systemMessage, one fixed short line for the user. For no nudge it prints nothing.

  This is a soft guard. The script never prints a field that blocks a tool or a prompt. It
  reads from the Codex home folder only the rate-limit numbers of the newest session logs: no
  message text, no credential file. It makes no network call. It always exits 0. Every failure
  goes to the shared archi-magic log (skill hooks, step usage-guard), and the script prints
  nothing then.

  Env ARCHI_MAGIC_NO_USAGE_GUARD=1: no output, exit 0. The log is not read.

  Choices where the plan was not exact (simplest reading):
    - The script reads stdin to the end before it checks the opt-out. Codex then never gets a
      broken pipe.
    - No state file path (no -StateFile and no LOCALAPPDATA): no output.
    - If the state file cannot be written, the script prints nothing (skip result of the core).
    - An unparsable -NowUtc means the real UTC time.
    - The reader file is always the file beside this script. -AdaptersDir changes only the
      folder of the adapter data files.

.PARAMETER HookInputJson
  The hook input JSON text. Default: stdin.
.PARAMETER StateFile
  Path of the state file. Default: the core default path.
.PARAMETER NowUtc
  Test clock, an ISO 8601 text. Default: the real UTC time.
.PARAMETER AdaptersDir
  Folder with the adapter .psd1 files. Default: the adapters folder beside this script.
.PARAMETER CodexHome
  The Codex home folder. Default: the CODEX_HOME variable, else .codex in the user home.
#>
param(
    [string]$HookInputJson = '',
    [string]$StateFile = '',
    [string]$NowUtc = '',
    [string]$AdaptersDir = '',
    [string]$CodexHome = ''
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

try {
    if ([string]::IsNullOrWhiteSpace($HookInputJson)) {
        try { $HookInputJson = [Console]::In.ReadToEnd() } catch { $HookInputJson = '' }
    }
    if ($env:ARCHI_MAGIC_NO_USAGE_GUARD -eq '1') { exit 0 }
    if ([string]::IsNullOrWhiteSpace($HookInputJson)) { exit 0 }

    $hookInput = $null
    try { $hookInput = $HookInputJson.TrimStart([char]0xFEFF) | ConvertFrom-Json -ErrorAction Stop } catch { $hookInput = $null }
    if ($hookInput -isnot [System.Management.Automation.PSCustomObject]) { exit 0 }

    $hookEvent = Get-HookField $hookInput 'hook_event_name'
    $sessionId = Get-HookField $hookInput 'session_id'
    if (-not (($hookEvent -ceq 'SessionStart') -or ($hookEvent -ceq 'UserPromptSubmit'))) { exit 0 }

    # The guard folder is the parent of this adapters folder.
    $guardDir = Split-Path -Parent $PSScriptRoot
    $adaptersFolder = $AdaptersDir
    if (-not $adaptersFolder) { $adaptersFolder = Join-Path $guardDir 'adapters' }
    . (Join-Path $guardDir 'usage-guard-core.ps1')
    . (Join-Path $PSScriptRoot 'codex-rollout-reader.ps1')

    $statePath = Get-UsageGuardStatePath $StateFile
    if (-not $statePath) { exit 0 }

    $now = $null
    if ($NowUtc) { $now = ConvertTo-UsageGuardTime $NowUtc }
    if ($null -eq $now) { $now = (Get-Date).ToUniversalTime() }

    $adapter = Import-UsageGuardAdapter 'codex' $adaptersFolder

    # Privacy rule: look at the state first. A disabled guard does not read the Codex log at all.
    $state = Read-UsageGuardState $statePath
    if ($state.Unreadable) {
        Write-Log 'warn' 'Usage guard state file cannot be read. Quiet for this run. Fix or delete the file.' @{ event = $hookEvent }
        exit 0
    }
    if (-not (Get-UsageGuardConfig $state)['Enabled']) { exit 0 }

    $reading = Get-CodexRateLimitReading -CodexHome $CodexHome -Now $now

    $callArgs = @{
        HookEvent = $hookEvent
        SessionId = $sessionId
        Adapter   = $adapter
        GuardDir  = $guardDir
        StatePath = $statePath
        Now       = $now
    }
    if ($null -ne $reading) { $callArgs['Reading'] = $reading }
    $result = Invoke-UsageGuardHook @callArgs

    if ([string]$result.Action -eq 'skip') {
        Write-Log 'warn' ('Usage guard skipped: ' + [string]$result.Reason) @{ event = $hookEvent }
        exit 0
    }
    $out = Get-UsageGuardHookOutput -Result $result -HookEvent $hookEvent -Style 'additionalContext'
    if ($out) {
        [Console]::Out.Write($out)
        Write-Log 'info' 'Usage guard nudge shown' @{ event = $hookEvent; action = [string]$result.Action; adapter = 'codex' }
    }
} catch {
    Write-Log 'error' ('Usage guard hook failed: ' + $_.Exception.Message) $null
}
exit 0
