<#
.SYNOPSIS
  archi-magic usage guard: optional statusLine command for Claude Code in a terminal.
  It prints one short line and records the rate limits that Claude Code sends.

.DESCRIPTION
  Claude Code runs this command as its statusLine and sends one JSON object on
  stdin. The helper reads these fields (official statusLine fields):
    rate_limits.five_hour.used_percentage   0 to 100
    rate_limits.five_hour.resets_at         Unix time in seconds
    rate_limits.seven_day.used_percentage   0 to 100
    rate_limits.seven_day.resets_at         Unix time in seconds
  The whole rate_limits object, or one window, can be absent. This is normal. The
  docs say it is sent for Pro, Max and Ultra plans, and only after the first API
  reply. Other plans (for example Team) are not documented. It is not an error.

  Output: exactly one line on stdout, and nothing else.
    "5h <p>% | 7d <p>%"   rounded whole numbers, "n/a" for a missing window
    "usage n/a"           no window had a valid percent, or the input was not usable

  State: when at least one window has a valid percent, the helper records it with
  Update-UsageGuardState (source "statusline") and saves the state file. It does
  not write the state when:
    - env ARCHI_MAGIC_NO_USAGE_GUARD is 1, or the state says enabled = false;
    - the state file exists but cannot be read (not JSON, empty, white space only). The
      helper never overwrites such a file: it can hold the user settings. It prints its
      line and records nothing, with no message;
    - the state already has a "statusline" reading that is less than 60 seconds old.

  Safety: the helper never changes a Claude Code setting. It does not use the
  network. It does not read any secret file. It never throws and it always exits 0.

  Choices where the plan was not exact (simplest reading):
    - A valid percent is a JSON number from 0 to 100. A text value, null, or a
      number outside 0 to 100 counts as missing.
    - The state keeps the exact percent. Only the printed line is rounded
      (half goes up).
    - A window with a valid percent but no valid resets_at is recorded with
      resetsAt = null. The core handles this case.
    - The throttle looks at both readings. A recordedAt time that is later than
      Now does not throttle.

.PARAMETER StatusJson
  The status JSON text. When empty, the helper reads all of stdin.
.PARAMETER StateFile
  Path of the state file. Default: the core default path.
.PARAMETER NowUtc
  Test clock, an ISO 8601 text. Default: the real UTC time.
#>
param(
    [string]$StatusJson = '',
    [string]$StateFile = '',
    [string]$NowUtc = ''
)

$ErrorActionPreference = 'Stop'

function Get-StatuslineProp($Object, [string]$Name) {
    # A property of a JSON object, or null. Anything that is not an object gives null.
    if ($Object -isnot [System.Management.Automation.PSCustomObject]) { return $null }
    $prop = $Object.PSObject.Properties[$Name]
    if ($null -eq $prop) { return $null }
    return $prop.Value
}

function ConvertTo-StatuslineNumber($Value) {
    # A double or null. Only a JSON number counts. Text, boolean, NaN and infinity give null.
    if ($null -eq $Value) { return $null }
    if ($Value -is [bool] -or $Value -is [string]) { return $null }
    if (-not ($Value -is [int] -or $Value -is [long] -or $Value -is [double] -or $Value -is [decimal] -or
              $Value -is [single] -or $Value -is [int16] -or $Value -is [byte] -or $Value -is [uint32] -or $Value -is [uint64])) { return $null }
    $d = [double]$Value
    if ([double]::IsNaN($d) -or [double]::IsInfinity($d)) { return $null }
    return $d
}

function Read-StatuslineWindow($Window) {
    # Returns @{ Percent; ResetsAt } or null. Percent is 0 to 100. ResetsAt is an ISO UTC text or null.
    $percent = ConvertTo-StatuslineNumber (Get-StatuslineProp $Window 'used_percentage')
    if ($null -eq $percent -or $percent -lt 0 -or $percent -gt 100) { return $null }
    $iso = $null
    $secs = ConvertTo-StatuslineNumber (Get-StatuslineProp $Window 'resets_at')
    if ($null -ne $secs) {
        try {
            $iso = [DateTimeOffset]::FromUnixTimeSeconds([long][Math]::Round($secs)).UtcDateTime.ToString('o', [Globalization.CultureInfo]::InvariantCulture)
        } catch { $iso = $null }
    }
    return @{ Percent = $percent; ResetsAt = $iso }
}

function Format-StatuslinePercent($Window) {
    if ($null -eq $Window) { return 'n/a' }
    return ([Math]::Round([double]$Window.Percent, [MidpointRounding]::AwayFromZero).ToString('0', [Globalization.CultureInfo]::InvariantCulture) + '%')
}

$line = 'usage n/a'
$five = $null
$week = $null

# Step 1: make the line. This step needs no other file.
try {
    $text = $StatusJson
    if ([string]::IsNullOrWhiteSpace($text) -and [Console]::IsInputRedirected) {
        $text = [Console]::In.ReadToEnd()
    }
    if (-not [string]::IsNullOrWhiteSpace($text)) {
        $obj = $text.Trim().TrimStart([char]0xFEFF) | ConvertFrom-Json
        $limits = Get-StatuslineProp $obj 'rate_limits'
        $five = Read-StatuslineWindow (Get-StatuslineProp $limits 'five_hour')
        $week = Read-StatuslineWindow (Get-StatuslineProp $limits 'seven_day')
        if ($null -ne $five -or $null -ne $week) {
            $line = '5h ' + (Format-StatuslinePercent $five) + ' | 7d ' + (Format-StatuslinePercent $week)
        }
    }
} catch {
    $line = 'usage n/a'
    $five = $null
    $week = $null
}

# Step 2: record the readings. A failure here never changes the line.
try {
    if (($null -ne $five -or $null -ne $week) -and $env:ARCHI_MAGIC_NO_USAGE_GUARD -ne '1') {
        . (Join-Path $PSScriptRoot '..\usage-guard-core.ps1')
        $now = ConvertTo-UsageGuardTime $NowUtc
        if ($null -eq $now) { $now = [datetime]::UtcNow }
        $path = Get-UsageGuardStatePath $StateFile
        $state = Read-UsageGuardState $path
        $cfg = Get-UsageGuardConfig $state

        $throttled = $false
        foreach ($name in @('fiveHour', 'weekly')) {
            $r = $state.readings.$name
            if ($null -eq $r -or $r.source -ne 'statusline') { continue }
            $recorded = ConvertTo-UsageGuardTime $r.recordedAt
            if ($null -eq $recorded) { continue }
            $age = ($now - $recorded).TotalSeconds
            if ($age -ge 0 -and $age -lt 60) { $throttled = $true }
        }

        if ($cfg['Enabled'] -and -not $throttled -and $path -and -not $state.Unreadable) {
            $reading = @{ Source = 'statusline' }
            if ($null -ne $five) { $reading['FiveHour'] = $five.Percent; $reading['FiveHourResetsAt'] = $five.ResetsAt }
            if ($null -ne $week) { $reading['Weekly'] = $week.Percent; $reading['WeeklyResetsAt'] = $week.ResetsAt }
            $updated = Update-UsageGuardState $state $reading $now
            [void](Save-UsageGuardState $path $updated)
        }
    }
} catch { }

[Console]::Out.WriteLine($line)
exit 0
