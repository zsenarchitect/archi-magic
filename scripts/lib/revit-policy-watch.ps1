<#
.SYNOPSIS
  Sets the pyRevit agent policy back when a test session stops without doing it.

.DESCRIPTION
  scripts\revit-auto-test.ps1 starts this file in its own hidden process before
  it sets the policy to "auto". It reads the marker file every few seconds:

    - the marker is gone, or it belongs to a later run: this file ends;
    - the time in "expires" passed: it runs revit-auto-test.ps1 -Restore.

  So the policy does not stay "auto" for hours when the calling session loses
  its connection or is closed. It does not help when the computer is off or the
  user signs out; -Restore is then still needed. It touches no Revit.
#>
param(
    [Parameter(Mandatory = $true)][string]$MarkerFile,
    [Parameter(Mandatory = $true)][string]$Token,
    [Parameter(Mandatory = $true)][string]$Helper,
    [string]$PyRevit = '',
    [int]$PollSec = 15
)
$ErrorActionPreference = 'Stop'

# 'end', 'wait' or 'restore'. An unreadable marker is 'wait': a run may be writing it.
function Get-WatchStep([string]$Text, [string]$Token, [datetime]$Now) {
    try { $m = $Text | ConvertFrom-Json } catch { return 'wait' }
    if ($null -eq $m -or -not $m.PSObject.Properties['token'] -or [string]$m.token -ne $Token) { return 'end' }
    if (-not $m.PSObject.Properties['expires_utc']) { return 'end' }
    $limit = [datetime]::ParseExact([string]$m.expires_utc, 'yyyyMMddHHmmss', [Globalization.CultureInfo]::InvariantCulture)
    if ($Now -ge $limit) { return 'restore' }
    return 'wait'
}

# Dot-sourced by the test: only the function is wanted.
if ($MyInvocation.InvocationName -eq '.') { return }

while (Test-Path -LiteralPath $MarkerFile) {
    $text = ''
    try { $text = [IO.File]::ReadAllText($MarkerFile) } catch { $text = '' }
    $step = 'wait'
    if ($text.Trim()) { $step = Get-WatchStep $text $Token ([datetime]::UtcNow) }
    if ($step -eq 'end') { exit 0 }
    if ($step -eq 'restore') {
        $more = @{}
        if ($PyRevit) { $more['PyRevit'] = $PyRevit }
        & $Helper -Restore @more
        exit $LASTEXITCODE
    }
    Start-Sleep -Seconds $PollSec
}
exit 0
