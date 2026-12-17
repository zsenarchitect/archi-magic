<#
.SYNOPSIS
  archi-magic usage guard: Antigravity hook entry. It runs on SessionStart and on PreInvocation
  of the agy CLI. It asks the model for a usage check, or tells it to wrap up or to stay paused.

.DESCRIPTION
  Antigravity sends the hook JSON on stdin. The hook command in
  providers/antigravity/usage-guard-hooks.json has no parameter. The script reads two fields:
  hookEventName and conversationId. When -HookInputJson is empty, it reads stdin.

  Events:
    SessionStart, PreInvocation   handled.
    Any other event (PreToolUse has no text injection point), empty input, or input that is
    not JSON: no output, exit 0.

  Flow: load the core and the adapter "antigravity", then call Invoke-UsageGuardHook (no
  reading: the status line helper records the readings, there is no other usage source). The
  core reads the state file, decides, builds the nudge, marks it and saves the state. The
  script prints the nudge as ONE compact JSON object:
    { "injectSteps": [ { "systemMessage": { "systemMessage": "<nudge>" } } ] }
  There is no user line. Antigravity keeps injected steps in the conversation history. So the
  guard prints only when the core says a nudge is due. The core has a time gate of 10 minutes
  (lastNudge), so many PreInvocation calls in a row give at most one nudge.

  Action skip (the state file cannot be read, or it was not written): a warn line goes to the
  shared archi-magic log (skill hooks, step usage-guard), and nothing is printed.

  This is a soft guard. The script never prints a field that blocks or allows a tool or a
  prompt. It never reads a secret file, never uses the network, never starts agy and never
  changes a setting. It always exits 0. Every failure goes to the log, and the script prints
  nothing then.

  Env ARCHI_MAGIC_NO_USAGE_GUARD=1: no output, exit 0.

  A state file that exists but cannot be read (not JSON, empty, white space only) means
  "quiet for this run". The script never overwrites that file, because the file can hold the
  user settings (enabled flag, thresholds). The user fixes or deletes it. A missing state file
  is normal.

  Choices where the plan was not exact (simplest reading):
    - No state file path (no -StateFile and no LOCALAPPDATA): no output. A guard with no
      state file would nudge on every call.
    - An unparsable -NowUtc means the real UTC time.
    - The event name is case sensitive (SessionStart, PreInvocation).
    - The output is ASCII only: the core writes a character above 127 as a \u escape.
    - Without -HookInputJson the script reads stdin only when stdin is redirected, so a
      run in a terminal does not wait for input.

.PARAMETER HookInputJson
  The hook input JSON text. Default: read from stdin.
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

try {
    if ($env:ARCHI_MAGIC_NO_USAGE_GUARD -eq '1') { exit 0 }

    $text = $HookInputJson
    if ([string]::IsNullOrWhiteSpace($text)) {
        try { if ([Console]::IsInputRedirected) { $text = [Console]::In.ReadToEnd() } } catch { $text = '' }
    }
    if ([string]::IsNullOrWhiteSpace($text)) { exit 0 }

    $hookInput = $null
    try { $hookInput = $text.Trim().TrimStart([char]0xFEFF) | ConvertFrom-Json -ErrorAction Stop } catch { $hookInput = $null }
    if ($hookInput -isnot [System.Management.Automation.PSCustomObject]) { exit 0 }

    $hookEvent = Get-HookField $hookInput 'hookEventName'
    $sessionId = Get-HookField $hookInput 'conversationId'
    if (-not (($hookEvent -ceq 'SessionStart') -or ($hookEvent -ceq 'PreInvocation'))) { exit 0 }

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

    $adapter = Import-UsageGuardAdapter 'antigravity' $adaptersFolder
    $result = Invoke-UsageGuardHook -HookEvent $hookEvent -SessionId $sessionId -Adapter $adapter -GuardDir $guardDir -StatePath $statePath -Now $now
    if ([string]$result.Action -eq 'skip') {
        Write-Log 'warn' ('Usage guard skipped: ' + [string]$result.Reason + '. Quiet for this run. Fix or delete the state file.') @{ event = $hookEvent }
        exit 0
    }

    $out = Get-UsageGuardHookOutput -Result $result -HookEvent $hookEvent -Style 'injectSteps'
    if ($out) {
        [Console]::Out.Write($out)
        Write-Log 'info' 'Usage guard nudge shown' @{ event = $hookEvent; action = [string]$result.Action; adapter = 'antigravity' }
    }
} catch {
    Write-Log 'error' ('Usage guard hook failed: ' + $_.Exception.Message) $null
}
exit 0
