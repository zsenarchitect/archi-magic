<#
.SYNOPSIS
  archi-magic usage guard: optional statusLine command for the Antigravity CLI (agy).
  It prints one short line and records the quota numbers that Antigravity sends.

.DESCRIPTION
  The user adds this command to the CLI settings BY HAND (statusLine object, see
  providers/antigravity/README.md). The guard never edits a settings file. Antigravity runs the
  command and sends one JSON object on stdin. The helper reads only the quota numbers:
    quota                an object keyed by bucket id (for example "gemini-weekly")
    quota.<id>.remaining_fraction   0 to 1, the amount LEFT
    quota.<id>.reset_time           ISO 8601 time
    quota.<id>.reset_in_seconds     seconds until the reset
    quota.<id>.disabled             true: the bucket is off
  The full list of bucket ids is not documented. So the helper trusts only an id that names a
  window. It matches the id, in any case:
    weekly                  -> the weekly window
    5[-_ ]?h|five|hour      -> the five-hour window
  Any other id is skipped. The helper never guesses.

  For each trusted bucket the percent used is (1 - remaining_fraction) * 100, clamped to 0..100
  (and rounded to 4 decimals, so 0.9 left gives 10 and not 9.999999999999998). A bucket with
  no remaining_fraction (for example one with remaining_amount only) is skipped, and so is a
  bucket with disabled true. The highest percent of a window wins. Its reset time is
  reset_time, else now + reset_in_seconds, else none.

  Output: exactly one line on stdout, and nothing else.
    "5h <p>% | 7d <p>%"   rounded whole numbers, "n/a" for a missing window
    "usage n/a"           no window had a usable bucket, or the input was not usable

  State: when at least one window has a reading, the helper records it with
  Update-UsageGuardState (source "antigravity-statusline") and saves the state file. It does
  not write the state when:
    - env ARCHI_MAGIC_NO_USAGE_GUARD is 1, or the state says enabled = false;
    - the state file exists but cannot be read (not JSON, empty, white space only). The
      helper never overwrites such a file: it can hold the user settings. It prints its
      line and records nothing, with no message;
    - the state already has an "antigravity-statusline" reading that is less than 60 seconds old.

  Safety: no network, no secret file, no setting change. It never throws and it always exits 0.
  Antigravity kills a status line command after 5 seconds. The helper does very little work.

  Choices where the plan was not exact (simplest reading):
    - remaining_fraction must be a JSON number. A text value counts as missing.
    - A disabled value of true (or the text "true") skips the bucket.
    - A reset_time that is not a time falls back to reset_in_seconds. A reset_in_seconds that
      is negative or longer than 366 days counts as missing.
    - The state keeps the exact percent (4 decimals). Only the printed line is rounded
      (half goes up).
    - The throttle looks at both readings. A recordedAt time that is later than Now does not
      throttle.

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

function Read-StatuslineQuota($Quota) {
    # Returns @{ fiveHour; weekly }. Each is null or @{ Percent; ResetTime; ResetIn }.
    $result = @{ fiveHour = $null; weekly = $null }
    if ($Quota -isnot [System.Management.Automation.PSCustomObject]) { return $result }
    foreach ($prop in $Quota.PSObject.Properties) {
        $id = [string]$prop.Name
        $bucket = $prop.Value
        if ($bucket -isnot [System.Management.Automation.PSCustomObject]) { continue }

        # Only an id that names a window is trusted. Any other id is skipped.
        $window = $null
        if ($id -match 'weekly') { $window = 'weekly' }
        elseif ($id -match '5[-_ ]?h|five|hour') { $window = 'fiveHour' }
        if ($null -eq $window) { continue }

        $off = Get-StatuslineProp $bucket 'disabled'
        if (($off -is [bool] -and $off) -or ($off -is [string] -and $off.Trim() -ieq 'true')) { continue }

        $fraction = ConvertTo-StatuslineNumber (Get-StatuslineProp $bucket 'remaining_fraction')
        if ($null -eq $fraction) { continue }
        $percent = (1.0 - $fraction) * 100.0
        if ($percent -lt 0.0) { $percent = 0.0 }
        if ($percent -gt 100.0) { $percent = 100.0 }
        $percent = [Math]::Round($percent, 4)

        $current = $result[$window]
        if ($null -ne $current -and $percent -le [double]$current.Percent) { continue }
        $result[$window] = @{
            Percent   = $percent
            ResetTime = (Get-StatuslineProp $bucket 'reset_time')
            ResetIn   = (ConvertTo-StatuslineNumber (Get-StatuslineProp $bucket 'reset_in_seconds'))
        }
    }
    return $result
}

function Format-StatuslinePercent($Window) {
    if ($null -eq $Window) { return 'n/a' }
    return ([Math]::Round([double]$Window.Percent, [MidpointRounding]::AwayFromZero).ToString('0', [Globalization.CultureInfo]::InvariantCulture) + '%')
}

function Get-StatuslineReset($Window, [datetime]$Now) {
    # The reset time as an ISO UTC text, or null. Needs the core (ConvertTo-UsageGuardTime).
    $t = ConvertTo-UsageGuardTime $Window.ResetTime
    if ($null -eq $t) {
        $secs = $Window.ResetIn
        if ($null -ne $secs -and $secs -ge 0 -and $secs -le 31622400) { $t = $Now.AddSeconds($secs) }
    }
    if ($null -eq $t) { return $null }
    return (Format-UsageGuardTime $t)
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
        $found = Read-StatuslineQuota (Get-StatuslineProp $obj 'quota')
        $five = $found.fiveHour
        $week = $found.weekly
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
            if ($null -eq $r -or $r.source -ne 'antigravity-statusline') { continue }
            $recorded = ConvertTo-UsageGuardTime $r.recordedAt
            if ($null -eq $recorded) { continue }
            $age = ($now - $recorded).TotalSeconds
            if ($age -ge 0 -and $age -lt 60) { $throttled = $true }
        }

        if ($cfg['Enabled'] -and -not $throttled -and $path -and -not $state.Unreadable) {
            $reading = @{ Source = 'antigravity-statusline' }
            if ($null -ne $five) { $reading['FiveHour'] = $five.Percent; $reading['FiveHourResetsAt'] = (Get-StatuslineReset $five $now) }
            if ($null -ne $week) { $reading['Weekly'] = $week.Percent; $reading['WeeklyResetsAt'] = (Get-StatuslineReset $week $now) }
            $updated = Update-UsageGuardState $state $reading $now
            [void](Save-UsageGuardState $path $updated)
        }
    }
} catch { }

[Console]::Out.WriteLine($line)
exit 0
