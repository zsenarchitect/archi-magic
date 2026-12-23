<#
.SYNOPSIS
  Expose pending feedback privately at SessionStart. Leave unrelated sessions quiet.

.DESCRIPTION
  With no switch, give the agent a static notice. Do not show a user message or
  consume the note. The am-feedback skill reads it only for relevant feedback.
  -Read prints the sanitized note and its digest. -Claim consumes only the
  matching note, after the GitHub duplicate check and before the one offer.
  Claim uses a same-directory rename so two sessions cannot offer the same note.
  A local receipt keeps the same timed incident or identical legacy note quiet.
  The SessionStart path never contacts GitHub and always exits 0.
  A note from a headless session (scheduled routine, SDK run) gives no notice: the
  next interactive session did not start that work (issue #479). -Read still prints
  it, with a context line, for a user who asks for feedback about it.
#>
param(
    [string]$FeedbackFile = '',
    [switch]$Read,
    [string]$Claim = ''
)
$ErrorActionPreference = 'Stop'

function Write-Log([string]$Level, [string]$Message, [hashtable]$Data) {
    try {
        . (Join-Path $PSScriptRoot '..\scripts\lib\am-log.ps1')
        # Write-AmLog warns on a log failure; keep stdout clean for the hook JSON.
        Write-AmLog -Skill 'hooks' -Step 'session-start-feedback' -Level $Level -Message $Message -Data $Data 3>$null
    } catch { }
}

function Get-FeedbackDigest([byte[]]$Bytes) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hash.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $hash.Dispose() }
}

function Get-ReceiptPath([string]$Path, $Note) {
    $key = $Note.note_sha256
    if ($Note.incident_line) {
        $key = Get-FeedbackDigest ([Text.Encoding]::UTF8.GetBytes($Note.incident_line))
    }
    return "$Path.seen-$key"
}

function Register-Incident([string]$ReceiptPath) {
    try {
        $stream = [IO.File]::Open($ReceiptPath, [IO.FileMode]::CreateNew)
    } catch [IO.IOException] {
        if ([IO.File]::Exists($ReceiptPath)) { return $false }
        throw
    }
    $stream.Dispose()
    return $true
}

function Read-SavedNote([string]$Path) {
    if ((Get-Item -LiteralPath $Path).Length -gt 65536) { throw 'Feedback note exceeds 64 KiB.' }
    $bytes = [IO.File]::ReadAllBytes($Path)
    if ($bytes.Length -gt 65536) { throw 'Feedback note exceeds 64 KiB.' }
    $raw = [Text.Encoding]::UTF8.GetString($bytes).TrimStart([char]0xfeff)
    $note = $raw | ConvertFrom-Json
    $titles = [ordered]@{
        pipe_error = 'Revit connection dropped (pipe_error)'
        revit_busy = 'Revit was busy (revit_busy) and blocked the session'
        no_instances_found = 'No Revit instances found'
        tool_failed = 'A tool call failed'
        user_reported_broken = 'Something felt broken in the session'
    }
    $signals = @($titles.Keys | Where-Object { @($note.signals) -ccontains $_ })
    if ($signals.Count -eq 0 -or -not $note.ended_at) { throw 'Feedback signal or date is missing.' }
    $date = [DateTimeOffset]$note.ended_at
    $incident = $null
    $occurred = ConvertTo-IncidentTime $note.occurred_at
    if ($null -ne $occurred) { $incident = $occurred.ToUniversalTime().ToString('o') }
    $activity = switch -CaseSensitive ([string]$note.activity) {
        'revit_query' { 'The session tried a read-only Revit query.' }
        'revit_modify' { 'The session tried a Revit modification.' }
        'revit_context' { 'The session checked Revit availability or context.' }
        'rhino' { 'The session tried a Rhino operation.' }
        default { 'The saved note does not identify the operation.' }
    }
    $origin = 'unknown'
    if ([string]$note.origin -cmatch '^(headless|interactive)$') { $origin = [string]$note.origin }
    $lastTool = $null
    if ([string]$note.last_tool -cmatch '^[A-Za-z0-9_.:-]{1,80}$') { $lastTool = [string]$note.last_tool }
    $revitPid = $null
    if ([string]$note.revit_pid -cmatch '^[0-9]{2,7}$') { $revitPid = [int]$note.revit_pid }
    $since = if ($incident) { $incident } else { $date.ToUniversalTime().ToString('o') }
    $parts = @()
    switch ($origin) {
        'headless' { $parts += 'Saved by a headless session (scheduled routine or SDK run), not by an interactive chat.' }
        'interactive' { $parts += 'Saved by an earlier interactive session.' }
        default { $parts += 'The saved session type is not known; it can be another chat or a routine.' }
    }
    if ($lastTool) { $parts += "Last tool with the signal: $lastTool." }
    if ($revitPid) { $parts += "Revit process id: $revitPid." }
    $parts += "Signal seen since: $since."
    $parts += 'The current user may not have started this work. Do not ask them what they were doing, and do not ask them to act on it as their own work without saying where it came from.'
    $incidentLine = $null
    if ($incident) { $incidentLine = 'Archi Magic incident: ' + $signals[0] + ' at ' + $incident }
    return [ordered]@{
        activity = $activity
        title = $titles[$signals[0]] + ' (' + $since.Substring(0, 10) + ')'
        origin = $origin
        last_tool = $lastTool
        revit_pid = $revitPid
        context_line = ($parts -join ' ')
        signals = $signals
        ended_at = $date.ToUniversalTime().ToString('o')
        occurred_at = $incident
        incident_line = $incidentLine
        note_sha256 = Get-FeedbackDigest $bytes
    }
}

# Returns the saved incident time, or $null when it is missing or not usable. Older notes
# can hold "occurred_at":{} (issue #303), which must read as "no incident time", never as
# year 0001. PowerShell 7 ConvertFrom-Json can already give a DateTime for an ISO string.
function ConvertTo-IncidentTime($Value) {
    if ($null -eq $Value) { return $null }
    $parsed = $null
    if ($Value -is [DateTimeOffset]) { $parsed = $Value }
    elseif ($Value -is [DateTime]) { $parsed = [DateTimeOffset]$Value }
    elseif ($Value -is [string]) {
        if ($Value.Trim() -eq '') { return $null }
        $tmp = [DateTimeOffset]::MinValue
        $styles = [Globalization.DateTimeStyles]::AssumeUniversal
        if (-not [DateTimeOffset]::TryParse($Value, [Globalization.CultureInfo]::InvariantCulture, $styles, [ref]$tmp)) { return $null }
        $parsed = $tmp
    }
    else { return $null }
    if ($parsed -lt [DateTimeOffset]'2000-01-01T00:00:00Z') { return $null }
    return $parsed
}

function Write-Json($Record) {
    [Console]::Out.Write(($Record | ConvertTo-Json -Compress -Depth 4))
}

try {
    if ($Read -and $Claim) { throw 'Use either Read or Claim.' }
    if ($Claim -and $Claim -cnotmatch '^[0-9a-f]{64}$') { throw 'Use the exact SHA-256 returned by Read.' }
    if (-not $FeedbackFile) {
        $base = $env:LOCALAPPDATA
        if (-not $base -and $env:USERPROFILE) { $base = Join-Path $env:USERPROFILE 'AppData\Local' }
        if (-not $base) { exit 0 }
        $FeedbackFile = Join-Path $base 'archi-magic\session-feedback.json'
    }
    if (-not (Test-Path -LiteralPath $FeedbackFile -PathType Leaf)) { exit 0 }
    if ($env:ARCHI_MAGIC_NO_FEEDBACK_NUDGE -eq '1') {
        Remove-Item -Force -LiteralPath $FeedbackFile
        exit 0
    }

    if ($Claim) {
        $claimed = $FeedbackFile + '.claim-' + [Guid]::NewGuid().ToString('N')
        [IO.File]::Move($FeedbackFile, $claimed)
        $consumed = $false
        $offer = $false
        try {
            $note = Read-SavedNote $claimed
            if ($note.note_sha256 -ceq $Claim) {
                $receipt = Get-ReceiptPath $FeedbackFile $note
                $offer = Register-Incident $receipt
                $consumed = $true
            }
        } finally {
            if ($consumed) {
                [IO.File]::Delete($claimed)
            } else {
                try { [IO.File]::Move($claimed, $FeedbackFile) }
                catch { Write-Log 'warn' 'Feedback claim could not be restored; retained a local recovery file' $null }
            }
        }
        if ($offer) {
            Write-Json @{ status = 'claimed'; note_sha256 = $Claim }
            Write-Log 'info' 'Feedback note claimed' $null
        }
        exit 0
    }

    $note = Read-SavedNote $FeedbackFile
    $receipt = Get-ReceiptPath $FeedbackFile $note
    if ([IO.File]::Exists($receipt)) { exit 0 }
    if ($Read) {
        Write-Json $note
        exit 0
    }
    if ($note.origin -eq 'headless') {
        Write-Log 'info' 'Feedback note from a headless session: no notice in this session' $null
        exit 0
    }

    Write-Json @{
        hookSpecificOutput = @{
            hookEventName = 'SessionStart'
            additionalContext = 'A local archi-magic feedback note is pending. Leave it alone in unrelated sessions. It can come from another session or a scheduled routine, so never present it as work the user started. If the user brings up that same incident or asks for feedback about it, follow the Saved session feedback section of am-feedback. Do not ask a filing question at session start.'
        }
    }
} catch {
    Write-Log 'warn' ('Feedback note not used: ' + $_.Exception.Message) $null
}
exit 0
