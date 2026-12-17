<#
.SYNOPSIS
  archi-magic usage guard: core library. Dot-source it. It defines functions only
  and runs nothing.

.DESCRIPTION
  The guard watches plan usage. This library keeps the state file and makes the
  decisions. It never reads a credential file and never uses the network. A
  reading comes from the model (get_usage) or from a documented statusLine field.
  The caller passes it in.

  State file: %LOCALAPPDATA%\archi-magic\usage-guard.json (UTF-8 without BOM).
  Every time is an ISO 8601 round-trip string in UTC ("o" format). Keys:
    enabled               true or false
    thresholds            { fiveHour, weekly }  percent; a bad value means the default
    checkIntervalMinutes  minutes between checks; a bad value means the default
    lastCheck, lastNudge  time of the last reading, time of the last nudge
    readings              { fiveHour, weekly }, each { percent, resetsAt, source,
                          recordedAt } or null. resetsAt can be null.
    overage               { percent, recordedAt }
    planStatus            ok | not_applicable | unavailable
    planStatusAt          time of planStatus
    pausedUntil           resume time (reset time + buffer), or null
    resumeUnknown         true when the guard is over a limit but no reset time is known
    wrapupAnnouncedAt     time when the wrap-up nudge went out, or null
    overageApproval       { window, windowResetsAt, approvedAt }  one limit window only
    noSourceSession       session id that already got the "no usage source" nudge

  Read-UsageGuardState always returns an object with every key. A missing key
  is null (or the default for enabled and resumeUnknown). Callers never test for
  a missing property. It adds one more property, Unreadable, that is true when
  the file exists but cannot be used.

  The caller picks the weekly reading. The core stores what it is given. The
  weekly percent is the highest weekly window.

  A reading with no resetsAt goes stale. It is stale when recordedAt + max age is at or
  before now. Max age: 5 hours for fiveHour (and for an unknown window name), 7 days for
  weekly. A reading with no resetsAt and no recordedAt does not go stale. A stale reading is
  not current: it is not over a threshold, so the next record clears an unknown-reset pause.

  Save-UsageGuardState writes through a temp file in the same folder, then replaces the
  state file (atomic). It does not overwrite a state file that exists but cannot be read
  (Unreadable), unless -Force is given. The callers treat such a file as "quiet for this run".

  Callers: wrap a call to Get-UsageOverWindows in @() to get an array.
#>

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

function Get-UsageGuardProp($Object, [string]$Name) {
    # Read a property or key. Missing object or missing key gives null.
    if ($null -eq $Object) { return $null }
    if ($Object -is [System.Collections.IDictionary]) {
        if ($Object.Contains($Name)) { return $Object[$Name] }
        return $null
    }
    $prop = $Object.PSObject.Properties[$Name]
    if ($null -eq $prop) { return $null }
    return $prop.Value
}

function ConvertTo-UsageGuardNumber($Value) {
    # A number, a numeric text, or null. A boolean, a list or NaN gives null.
    if ($null -eq $Value) { return $null }
    if ($Value -is [bool]) { return $null }
    $d = 0.0
    if ($Value -is [string]) {
        if (-not [double]::TryParse($Value, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$d)) { return $null }
    }
    elseif ($Value -is [int] -or $Value -is [long] -or $Value -is [double] -or $Value -is [single] -or
            $Value -is [decimal] -or $Value -is [int16] -or $Value -is [byte] -or $Value -is [uint32] -or $Value -is [uint64]) {
        $d = [double]$Value
    }
    else { return $null }
    if ([double]::IsNaN($d) -or [double]::IsInfinity($d)) { return $null }
    return $d
}

function ConvertTo-UsageGuardTime($Value) {
    # A UTC [datetime] (Kind Utc) or null. Accepts:
    #   - a [datetime] (Kind Local is converted, any other Kind is read as UTC) or a [DateTimeOffset];
    #   - a Unix time in seconds: a number ([int], [long], [double], [decimal], [single]) or a text
    #     of 9 to 11 digits with an optional decimal part. The decimal part is dropped. A number
    #     or digit text outside 9 to 11 digits (for example 20261213) is not a time: it gives null;
    #   - an ISO 8601 text. A text with Z or an offset is converted to UTC. A text with no Z and
    #     no offset is UTC.
    # Windows PowerShell 5.1 gives date strings from ConvertFrom-Json, so parse them here.
    if ($null -eq $Value) { return $null }
    if ($Value -is [datetime]) {
        if ($Value.Kind -eq [DateTimeKind]::Local) { return $Value.ToUniversalTime() }
        return [datetime]::SpecifyKind($Value, [DateTimeKind]::Utc)
    }
    if ($Value -is [DateTimeOffset]) { return $Value.UtcDateTime }

    $seconds = $null
    $text = $null
    if ($Value -is [int] -or $Value -is [long] -or $Value -is [double] -or $Value -is [decimal] -or $Value -is [single]) {
        $d = [double]$Value
        if ([double]::IsNaN($d) -or [double]::IsInfinity($d)) { return $null }
        if ($d -lt 100000000 -or $d -ge 100000000000) { return $null }
        $seconds = [long][Math]::Floor($d)
    }
    elseif ($Value -is [string]) {
        $text = $Value.Trim()
        if ($text -eq '') { return $null }
        if ($text -match '^\d{9,11}(\.\d+)?$') { $seconds = [long]($text.Split('.')[0]) }
        elseif ($text -match '^\d+(\.\d+)?$') { return $null }
    }
    else { return $null }

    try {
        if ($null -ne $seconds) { return [DateTimeOffset]::FromUnixTimeSeconds($seconds).UtcDateTime }
        $styles = [Globalization.DateTimeStyles]::AssumeUniversal -bor [Globalization.DateTimeStyles]::AdjustToUniversal
        return [datetime]::Parse($text, [Globalization.CultureInfo]::InvariantCulture, $styles)
    } catch { return $null }
}

function Format-UsageGuardTime($Value) {
    # An ISO 8601 round-trip UTC string, or null.
    $t = ConvertTo-UsageGuardTime $Value
    if ($null -eq $t) { return $null }
    return $t.ToString('o', [Globalization.CultureInfo]::InvariantCulture)
}

function ConvertTo-UsageGuardText($Value) {
    if ($null -eq $Value) { return $null }
    if ($Value -isnot [string] -and $Value -isnot [ValueType]) { return $null }
    $text = [string]$Value
    if ($text -eq '') { return $null }
    return $text
}

function ConvertTo-UsageGuardReading($Raw) {
    # A clean reading { percent, resetsAt, source, recordedAt }, or null when the percent is not a number.
    if ($null -eq $Raw) { return $null }
    $percent = ConvertTo-UsageGuardNumber (Get-UsageGuardProp $Raw 'percent')
    if ($null -eq $percent) { return $null }
    return [pscustomobject][ordered]@{
        percent    = $percent
        resetsAt   = (Format-UsageGuardTime (Get-UsageGuardProp $Raw 'resetsAt'))
        source     = (ConvertTo-UsageGuardText (Get-UsageGuardProp $Raw 'source'))
        recordedAt = (Format-UsageGuardTime (Get-UsageGuardProp $Raw 'recordedAt'))
    }
}

function ConvertTo-UsageGuardState($Raw) {
    # Build a state object that has every key. $Raw can be null, a PSCustomObject or a hashtable.
    # Thresholds and the interval stay as they are: Get-UsageGuardConfig checks them.
    $enabled = $true
    $e = Get-UsageGuardProp $Raw 'enabled'
    if ($e -is [bool]) { $enabled = $e }
    elseif ($e -is [string] -and $e.Trim() -ieq 'false') { $enabled = $false }

    $resumeUnknown = $false
    if ((Get-UsageGuardProp $Raw 'resumeUnknown') -is [bool] -and (Get-UsageGuardProp $Raw 'resumeUnknown')) { $resumeUnknown = $true }

    $th = Get-UsageGuardProp $Raw 'thresholds'
    $rd = Get-UsageGuardProp $Raw 'readings'
    $ov = Get-UsageGuardProp $Raw 'overage'
    $ap = Get-UsageGuardProp $Raw 'overageApproval'
    $overagePercent = ConvertTo-UsageGuardNumber (Get-UsageGuardProp $ov 'percent')

    return [pscustomobject][ordered]@{
        enabled              = $enabled
        thresholds           = [pscustomobject][ordered]@{
            fiveHour = (Get-UsageGuardProp $th 'fiveHour')
            weekly   = (Get-UsageGuardProp $th 'weekly')
        }
        checkIntervalMinutes = (Get-UsageGuardProp $Raw 'checkIntervalMinutes')
        lastCheck            = (Format-UsageGuardTime (Get-UsageGuardProp $Raw 'lastCheck'))
        lastNudge            = (Format-UsageGuardTime (Get-UsageGuardProp $Raw 'lastNudge'))
        readings             = [pscustomobject][ordered]@{
            fiveHour = (ConvertTo-UsageGuardReading (Get-UsageGuardProp $rd 'fiveHour'))
            weekly   = (ConvertTo-UsageGuardReading (Get-UsageGuardProp $rd 'weekly'))
        }
        overage              = [pscustomobject][ordered]@{
            percent    = $overagePercent
            recordedAt = (Format-UsageGuardTime (Get-UsageGuardProp $ov 'recordedAt'))
        }
        planStatus           = (ConvertTo-UsageGuardText (Get-UsageGuardProp $Raw 'planStatus'))
        planStatusAt         = (Format-UsageGuardTime (Get-UsageGuardProp $Raw 'planStatusAt'))
        pausedUntil          = (Format-UsageGuardTime (Get-UsageGuardProp $Raw 'pausedUntil'))
        resumeUnknown        = $resumeUnknown
        wrapupAnnouncedAt    = (Format-UsageGuardTime (Get-UsageGuardProp $Raw 'wrapupAnnouncedAt'))
        overageApproval      = [pscustomobject][ordered]@{
            window         = (ConvertTo-UsageGuardText (Get-UsageGuardProp $ap 'window'))
            windowResetsAt = (Format-UsageGuardTime (Get-UsageGuardProp $ap 'windowResetsAt'))
            approvedAt     = (Format-UsageGuardTime (Get-UsageGuardProp $ap 'approvedAt'))
        }
        noSourceSession      = (ConvertTo-UsageGuardText (Get-UsageGuardProp $Raw 'noSourceSession'))
    }
}

# ---------------------------------------------------------------------------
# Defaults, path, state file, config
# ---------------------------------------------------------------------------

function Get-UsageGuardDefaults {
    return @{
        FiveHourPercent      = 85
        WeeklyPercent        = 90
        CheckIntervalMinutes = 10
        ResumeBufferMinutes  = 2
        InSessionMaxMinutes  = 60
    }
}

function Get-UsageGuardStatePath([string]$Override) {
    # The override, else %LOCALAPPDATA%\archi-magic\usage-guard.json, else an empty string.
    if ($Override) { return $Override }
    $base = $env:LOCALAPPDATA
    if (-not $base) { return '' }
    return (Join-Path $base 'archi-magic\usage-guard.json')
}

function Read-UsageGuardState([string]$Path) {
    # Never throws. A missing file or an empty path gives an empty state.
    # A file that exists but cannot be used (empty, not JSON, not an object,
    # not readable) gives an empty state with Unreadable = true.
    $unreadable = $false
    $raw = $null
    try {
        if ($Path -and (Test-Path -LiteralPath $Path)) {
            $text = [IO.File]::ReadAllText($Path)
            if ([string]::IsNullOrWhiteSpace($text)) { $unreadable = $true }
            else {
                $obj = $text | ConvertFrom-Json -ErrorAction Stop
                # [pscustomobject] is an alias of PSObject and matches every value. Use the real type.
                if ($obj -is [System.Management.Automation.PSCustomObject]) { $raw = $obj } else { $unreadable = $true }
            }
        }
    } catch {
        $unreadable = $true
        $raw = $null
    }
    $state = ConvertTo-UsageGuardState $raw
    $state | Add-Member -NotePropertyName 'Unreadable' -NotePropertyValue $unreadable
    return $state
}

function Save-UsageGuardState([string]$Path, $State, [switch]$Force) {
    # Write the state file. Returns $true when it wrote the file, $false when it skipped.
    # UTF-8 without BOM. Creates the folder.
    #   - An empty path writes nothing and returns $false.
    #   - The target exists but cannot be read (Unreadable: not JSON, empty, a folder, ...):
    #     write nothing, leave the old bytes, return $false. -Force writes anyway. The skip
    #     keeps the user settings (enabled, thresholds) of a file that was edited by hand.
    #   - The write is atomic. The text goes to a temp file in the same folder
    #     (<state>.tmp-<8 hex digits>), then File.Replace (no backup file) puts it over the target (File.Move
    #     when the target does not exist). The temp file is deleted when anything fails.
    #   - A write error is thrown. The caller catches it.
    # Call it as [void](Save-UsageGuardState ...) when the result is not used, so no
    # $true goes to the output.
    if (-not $Path) { return $false }
    if (-not $Force -and (Test-Path -LiteralPath $Path)) {
        if ((Read-UsageGuardState $Path).Unreadable) { return $false }
    }
    $dir = Split-Path -Parent $Path
    if ($dir) { [void][IO.Directory]::CreateDirectory($dir) }
    $clean = ConvertTo-UsageGuardState $State
    $json = $clean | ConvertTo-Json -Depth 6
    $temp = $Path + '.tmp-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
    try {
        [IO.File]::WriteAllText($temp, $json, (New-Object Text.UTF8Encoding $false))
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temp, $Path, [NullString]::Value) }
        else { [IO.File]::Move($temp, $Path) }
    } catch {
        try { if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) } } catch { }
        throw
    }
    return $true
}

function Get-UsageGuardConfig($State) {
    # Defaults, then the state values when they are valid, then the env opt-out.
    # A threshold must be a number from 1 to 100. The interval must be from 1 to 1440.
    $cfg = Get-UsageGuardDefaults
    $cfg['Enabled'] = $true

    $on = Get-UsageGuardProp $State 'enabled'
    if ($on -is [bool] -and -not $on) { $cfg['Enabled'] = $false }

    $th = Get-UsageGuardProp $State 'thresholds'
    $v = ConvertTo-UsageGuardNumber (Get-UsageGuardProp $th 'fiveHour')
    if ($null -ne $v -and $v -ge 1 -and $v -le 100) { $cfg['FiveHourPercent'] = $v }
    $v = ConvertTo-UsageGuardNumber (Get-UsageGuardProp $th 'weekly')
    if ($null -ne $v -and $v -ge 1 -and $v -le 100) { $cfg['WeeklyPercent'] = $v }
    $v = ConvertTo-UsageGuardNumber (Get-UsageGuardProp $State 'checkIntervalMinutes')
    if ($null -ne $v -and $v -ge 1 -and $v -le 1440) { $cfg['CheckIntervalMinutes'] = $v }

    if ($env:ARCHI_MAGIC_NO_USAGE_GUARD -eq '1') { $cfg['Enabled'] = $false }
    return $cfg
}

# ---------------------------------------------------------------------------
# Decisions
# ---------------------------------------------------------------------------

function Get-EffectiveReading($Reading, [datetime]$Now, [string]$Window = '') {
    # The reading, or null when there is none or it is not current.
    # A reading with resetsAt at or before $Now has expired: the window reset.
    # A reading with resetsAt after $Now is current, however old it is.
    # A reading with no resetsAt and a recordedAt goes stale: it is null when
    # recordedAt + max age is at or before $Now. Max age is 7 days for the window
    # weekly, and 5 hours for fiveHour, for an empty name and for an unknown name.
    # A reading with no resetsAt and no recordedAt stays current.
    # Pass the window name (fiveHour or weekly) at every call.
    if ($null -eq $Reading) { return $null }
    if ($null -eq (ConvertTo-UsageGuardNumber (Get-UsageGuardProp $Reading 'percent'))) { return $null }
    $resets = ConvertTo-UsageGuardTime (Get-UsageGuardProp $Reading 'resetsAt')
    if ($null -ne $resets) {
        if ($resets -le $Now) { return $null }
        return $Reading
    }
    $recorded = ConvertTo-UsageGuardTime (Get-UsageGuardProp $Reading 'recordedAt')
    if ($null -ne $recorded) {
        $limits = Get-UsageGuardLimits
        $maxAge = [TimeSpan]::FromHours($limits.NoResetFiveHourHours)
        if ($Window.Trim() -ieq 'weekly') { $maxAge = [TimeSpan]::FromDays($limits.NoResetWeeklyDays) }
        if ($recorded.Add($maxAge) -le $Now) { return $null }
    }
    return $Reading
}

function Test-UsageCheckDue($State, [datetime]$Now) {
    # Due when the later of lastCheck and lastNudge is at least one interval old.
    # With neither time (first run) it is due.
    $cfg = Get-UsageGuardConfig $State
    $anchor = $null
    foreach ($key in @('lastCheck', 'lastNudge')) {
        $t = ConvertTo-UsageGuardTime (Get-UsageGuardProp $State $key)
        if ($null -ne $t -and ($null -eq $anchor -or $t -gt $anchor)) { $anchor = $t }
    }
    if ($null -eq $anchor) { return $true }
    return [bool](($Now - $anchor).TotalMinutes -ge $cfg['CheckIntervalMinutes'])
}

function Get-UsageOverWindows($State, [datetime]$Now) {
    # Names of the windows (fiveHour, weekly) whose effective reading is at or above the threshold.
    # Wrap the call in @() to get an array.
    $cfg = Get-UsageGuardConfig $State
    $readings = Get-UsageGuardProp $State 'readings'
    $limits = [ordered]@{ fiveHour = $cfg['FiveHourPercent']; weekly = $cfg['WeeklyPercent'] }
    foreach ($name in @($limits.Keys)) {
        $r = Get-EffectiveReading (Get-UsageGuardProp $readings $name) $Now $name
        if ($null -eq $r) { continue }
        $percent = ConvertTo-UsageGuardNumber (Get-UsageGuardProp $r 'percent')
        if ($percent -ge $limits[$name]) { $name }
    }
}

function Test-UsageResumeDue($State, [datetime]$Now) {
    # True when pausedUntil is set and it is not later than $Now.
    $until = ConvertTo-UsageGuardTime (Get-UsageGuardProp $State 'pausedUntil')
    if ($null -eq $until) { return $false }
    return [bool]($until -le $Now)
}

function Test-OverageApprovalValid($State, [datetime]$Now) {
    # An approval counts for one limit window only. It is valid when:
    #   the window is fiveHour or weekly,
    #   $Now is before windowResetsAt,
    #   the current effective reading of that window has the same resetsAt.
    # A new window has a new resetsAt, so an old approval does not carry over.
    # Two times are the same window when they are equal to the second (get_usage can jitter).
    $approval = Get-UsageGuardProp $State 'overageApproval'
    $window = [string](Get-UsageGuardProp $approval 'window')
    if ($window -ne 'fiveHour' -and $window -ne 'weekly') { return $false }
    $approvedEnd = ConvertTo-UsageGuardTime (Get-UsageGuardProp $approval 'windowResetsAt')
    if ($null -eq $approvedEnd) { return $false }
    if (-not ($Now -lt $approvedEnd)) { return $false }
    $r = Get-EffectiveReading (Get-UsageGuardProp (Get-UsageGuardProp $State 'readings') $window) $Now $window
    if ($null -eq $r) { return $false }
    $current = ConvertTo-UsageGuardTime (Get-UsageGuardProp $r 'resetsAt')
    if ($null -eq $current) { return $false }
    $perSecond = [TimeSpan]::TicksPerSecond
    return [bool](($current.Ticks - ($current.Ticks % $perSecond)) -eq ($approvedEnd.Ticks - ($approvedEnd.Ticks % $perSecond)))
}

# ---------------------------------------------------------------------------
# Record a reading, pause and resume plan
# ---------------------------------------------------------------------------

function Update-UsageGuardState($State, [hashtable]$Reading, [datetime]$Now) {
    # Return a new state. The input state does not change.
    # $Reading keys, all optional: FiveHour, FiveHourResetsAt, Weekly, WeeklyResetsAt,
    # Overage, PlanStatus, Source. Percents are numbers. A resetsAt is an ISO text, Unix seconds or a [datetime].
    # The caller passes the highest weekly window as Weekly. The core stores what it is given.
    #
    # Plan reading:
    #   - PlanStatus 'unavailable': set lastCheck only. Nothing else changes.
    #   - PlanStatus 'not_applicable': store it, clear the pause, set lastCheck. The
    #     readings in the call are ignored.
    #   - Any other PlanStatus (or none): store the readings. planStatus becomes 'ok'
    #     when PlanStatus is given or a percent is given.
    #   - A window with no valid percent in the call keeps its old reading.
    #
    # Pause rule: when a window is over its threshold and no valid overage approval
    # covers that window, pausedUntil = the latest resetsAt among those windows + the buffer.
    # One approval covers one window (the one it names).
    # If any over window has no resetsAt, pausedUntil is null and resumeUnknown is true.
    # In every other case the pause and the wrap-up mark are cleared.
    # The wrap-up mark is kept when a new pause replaces an old one, so a resume that
    # finds usage still high does not send the wrap-up nudge again.
    if ($null -eq $Reading) { $Reading = @{} }
    $s = ConvertTo-UsageGuardState $State
    $nowText = Format-UsageGuardTime $Now
    $s.lastCheck = $nowText

    $status = ConvertTo-UsageGuardText $Reading['PlanStatus']
    if ($null -ne $status) { $status = $status.Trim().ToLowerInvariant() }
    if ($status -eq 'unavailable') { return $s }
    if ($status -eq 'not_applicable') {
        $s.planStatus = 'not_applicable'
        $s.planStatusAt = $nowText
        $s.pausedUntil = $null
        $s.resumeUnknown = $false
        $s.wrapupAnnouncedAt = $null
        return $s
    }

    $source = ConvertTo-UsageGuardText $Reading['Source']
    $gotPercent = $false
    $windows = @(
        @{ Name = 'fiveHour'; Percent = 'FiveHour'; Resets = 'FiveHourResetsAt' },
        @{ Name = 'weekly'; Percent = 'Weekly'; Resets = 'WeeklyResetsAt' }
    )
    foreach ($w in $windows) {
        $percent = ConvertTo-UsageGuardNumber $Reading[$w.Percent]
        if ($null -eq $percent) { continue }
        $gotPercent = $true
        $s.readings.($w.Name) = [pscustomobject][ordered]@{
            percent    = $percent
            resetsAt   = (Format-UsageGuardTime $Reading[$w.Resets])
            source     = $source
            recordedAt = $nowText
        }
    }
    $overage = ConvertTo-UsageGuardNumber $Reading['Overage']
    if ($null -ne $overage) {
        $s.overage = [pscustomobject][ordered]@{ percent = $overage; recordedAt = $nowText }
    }
    if ($null -ne $status -or $gotPercent) {
        $s.planStatus = 'ok'
        $s.planStatusAt = $nowText
    }

    # A valid approval covers its own window only. The other window can still pause.
    $over = @(Get-UsageOverWindows $s $Now)
    if (Test-OverageApprovalValid $s $Now) {
        $approvedWindow = [string]$s.overageApproval.window
        $over = @($over | Where-Object { $_ -ne $approvedWindow })
    }
    if ($over.Count -gt 0) {
        $cfg = Get-UsageGuardConfig $s
        $latest = $null
        $unknown = $false
        foreach ($name in $over) {
            $r = Get-EffectiveReading (Get-UsageGuardProp $s.readings $name) $Now $name
            $resets = ConvertTo-UsageGuardTime (Get-UsageGuardProp $r 'resetsAt')
            if ($null -eq $resets) { $unknown = $true }
            elseif ($null -eq $latest -or $resets -gt $latest) { $latest = $resets }
        }
        if ($unknown -or $null -eq $latest) {
            $s.pausedUntil = $null
            $s.resumeUnknown = $true
        } else {
            $s.pausedUntil = Format-UsageGuardTime ($latest.AddMinutes($cfg['ResumeBufferMinutes']))
            $s.resumeUnknown = $false
        }
    } else {
        $s.pausedUntil = $null
        $s.resumeUnknown = $false
        $s.wrapupAnnouncedAt = $null
    }
    return $s
}

function Get-ResumePlan($State, [datetime]$Now, $Adapter, [TimeZoneInfo]$TimeZone) {
    # How to resume after a pause. Returns Method, FireAtUtc, FireAtLocalIso, Cron.
    #   wait = pausedUntil - $Now
    #   in-session-timer: the adapter has ResumeInSession and the wait is at most InSessionMaxMinutes
    #   scheduled-task:   else the adapter has ResumeScheduled
    #   notify:           else, and always when pausedUntil is null (no reset time known)
    # $Adapter is a hashtable (or object) with ResumeInSession and ResumeScheduled
    # (text or empty). A missing key counts as empty.
    # FireAtUtc is a UTC [datetime]. It is pausedUntil rounded up to a whole minute, so
    # a cron line never fires early. A pause time that has passed fires 1 minute after $Now.
    # FireAtLocalIso is ISO 8601 with the offset of $TimeZone (default: local zone).
    # Cron is "M H D Mon *" in $TimeZone. These three are set for every method when
    # pausedUntil is known, so the notify text can show the time.
    $plan = [pscustomobject][ordered]@{ Method = 'notify'; FireAtUtc = $null; FireAtLocalIso = $null; Cron = $null }
    $until = ConvertTo-UsageGuardTime (Get-UsageGuardProp $State 'pausedUntil')
    if ($null -eq $until) { return $plan }
    if ($null -eq $TimeZone) { $TimeZone = [TimeZoneInfo]::Local }
    $cfg = Get-UsageGuardDefaults

    $waitMinutes = ($until - $Now).TotalMinutes
    $fire = $until
    if ($fire -le $Now) { $fire = $Now.AddMinutes(1) }
    $remainder = $fire.Ticks % [TimeSpan]::TicksPerMinute
    if ($remainder -ne 0) { $fire = $fire.AddTicks([TimeSpan]::TicksPerMinute - $remainder) }
    $fire = [datetime]::SpecifyKind($fire, [DateTimeKind]::Utc)

    $local = [datetime]::SpecifyKind([TimeZoneInfo]::ConvertTimeFromUtc($fire, $TimeZone), [DateTimeKind]::Unspecified)
    $offset = $TimeZone.GetUtcOffset($fire)
    $withOffset = New-Object DateTimeOffset -ArgumentList $local, $offset
    $plan.FireAtUtc = $fire
    $plan.FireAtLocalIso = $withOffset.ToString("yyyy-MM-dd'T'HH:mm:sszzz", [Globalization.CultureInfo]::InvariantCulture)
    $plan.Cron = ('{0} {1} {2} {3} *' -f $local.Minute, $local.Hour, $local.Day, $local.Month)

    $inSession = [string](Get-UsageGuardProp $Adapter 'ResumeInSession')
    $scheduled = [string](Get-UsageGuardProp $Adapter 'ResumeScheduled')
    if ($inSession.Trim() -ne '' -and $waitMinutes -le $cfg['InSessionMaxMinutes']) { $plan.Method = 'in-session-timer' }
    elseif ($scheduled.Trim() -ne '') { $plan.Method = 'scheduled-task' }
    return $plan
}

# ---------------------------------------------------------------------------
# Adapters, decision and nudge text
# ---------------------------------------------------------------------------
# An adapter is a data file (adapters/<name>.psd1) with these keys. All are required.
#   Name             text, equal to the file name without .psd1
#   HasUsageSource   true or false. True when the provider gives a usage reading.
#   ReadUsage        text for the model: how to read usage. The first sentence is the action.
#   ResumeInSession  text, or empty when the provider has no in-session timer
#   ResumeScheduled  text, or empty when the provider has no scheduled task
#   ResumeNotify     text for the fallback: tell the user
#   Hooks            array of hook event names the adapter uses (can be empty)
# Limits: each text has at most 50 words. The first sentence of ReadUsage has at most 13
# words (a nudge has at most 60 words and must hold the command line, see New-UsageGuardNudge).
# 13 words is the most that fits the resume nudge, which has the most fixed words.
# A text has ASCII characters only.

function Get-UsageGuardLimits {
    return @{ TextWords = 50; NudgeWords = 60; FirstSentenceWords = 13; NoSourceDays = 7; NotApplicableHours = 24; NoResetFiveHourHours = 5; NoResetWeeklyDays = 7 }
}

function Get-UsageGuardWordCount([string]$Text, [switch]$QuotedAsOne) {
    # Count the words of a text (split on white space). With -QuotedAsOne, each
    # double-quoted part counts as ONE word, so a path with spaces is one word.
    if ([string]::IsNullOrWhiteSpace($Text)) { return 0 }
    $t = $Text
    if ($QuotedAsOne) { $t = [regex]::Replace($t, '"[^"]*"', 'Q') }
    return @($t -split '\s+' | Where-Object { $_ -ne '' }).Count
}

function Get-UsageGuardFirstSentence([string]$Text) {
    # The text up to the first . ! or ? that ends a word. The whole text when there is none.
    if ([string]::IsNullOrWhiteSpace($Text)) { return '' }
    $m = [regex]::Match($Text.Trim(), '^.+?[.!?](?=\s|$)')
    if ($m.Success) { return $m.Value.Trim() }
    return $Text.Trim()
}

function Test-UsageGuardAscii([string]$Text) {
    if ($null -eq $Text) { return $true }
    foreach ($c in $Text.ToCharArray()) { if ([int]$c -gt 127) { return $false } }
    return $true
}

function Import-UsageGuardAdapter([string]$Name, [string]$Dir) {
    # Read adapters/<Name>.psd1 as data. $Dir defaults to the adapters folder beside this file.
    # Throws when the name is not a plain name, when the file is missing, or when it is not data.
    if ($Name -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]*$') { throw "bad adapter name: '$Name'" }
    if (-not $Dir) { $Dir = Join-Path $PSScriptRoot 'adapters' }
    $path = Join-Path $Dir ($Name + '.psd1')
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "adapter file not found: $path" }
    return (Import-PowerShellDataFile -LiteralPath $path)
}

function Test-UsageGuardAdapter([hashtable]$Adapter, [string]$ExpectedName) {
    # The list of contract problems. An empty list means the adapter is valid.
    # $ExpectedName (the file name without .psd1) is optional. When it is given, Name must equal it.
    # Wrap the call in @() to get an array.
    $limits = Get-UsageGuardLimits
    $problems = New-Object System.Collections.Generic.List[string]
    if ($null -eq $Adapter -or $Adapter.Count -eq 0) { return @('the adapter is empty') }

    foreach ($key in @('Name', 'HasUsageSource', 'ReadUsage', 'ResumeInSession', 'ResumeScheduled', 'ResumeNotify', 'Hooks')) {
        if (-not $Adapter.ContainsKey($key)) { $problems.Add("missing key $key") }
    }

    if ($Adapter.ContainsKey('Name')) {
        $n = $Adapter['Name']
        if ($n -isnot [string] -or $n -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]*$') { $problems.Add('Name must be a plain name (letters, digits, - and _)') }
        elseif ($ExpectedName -and $n -cne $ExpectedName) { $problems.Add("Name '$n' differs from the file name '$ExpectedName'") }
    }
    if ($Adapter.ContainsKey('HasUsageSource') -and $Adapter['HasUsageSource'] -isnot [bool]) {
        $problems.Add('HasUsageSource must be $true or $false')
    }

    foreach ($key in @('ReadUsage', 'ResumeInSession', 'ResumeScheduled', 'ResumeNotify')) {
        if (-not $Adapter.ContainsKey($key)) { continue }
        $v = $Adapter[$key]
        if ($v -isnot [string]) { $problems.Add("$key must be text"); continue }
        if (($key -eq 'ReadUsage' -or $key -eq 'ResumeNotify') -and [string]::IsNullOrWhiteSpace($v)) { $problems.Add("$key must not be empty"); continue }
        if ((Get-UsageGuardWordCount $v) -gt $limits.TextWords) { $problems.Add("$key has more than $($limits.TextWords) words") }
        if (-not (Test-UsageGuardAscii $v)) { $problems.Add("$key has a non-ASCII character") }
    }
    if ($Adapter.ContainsKey('ReadUsage') -and $Adapter['ReadUsage'] -is [string]) {
        $first = Get-UsageGuardFirstSentence $Adapter['ReadUsage']
        if ((Get-UsageGuardWordCount $first) -gt $limits.FirstSentenceWords) {
            $problems.Add("the first sentence of ReadUsage has more than $($limits.FirstSentenceWords) words")
        }
    }

    if ($Adapter.ContainsKey('Hooks')) {
        $h = $Adapter['Hooks']
        if ($h -isnot [array]) { $problems.Add('Hooks must be an array of event names') }
        else {
            foreach ($item in $h) {
                if ($item -isnot [string] -or [string]::IsNullOrWhiteSpace($item)) { $problems.Add('Hooks must hold event names as text') }
                elseif (-not (Test-UsageGuardAscii $item)) { $problems.Add('Hooks has a non-ASCII character') }
            }
        }
    }
    return $problems.ToArray()
}

function Select-UsageGuardAdapterName([string]$Entrypoint, [string]$Dir) {
    # claude-desktop when the entrypoint text has "desktop" (any case), else claude-cli.
    # An empty or unknown entrypoint gives claude-cli. The entrypoint is a hint only: the
    # claude-cli texts also say to call a get_usage tool when there is one.
    # When $Dir is given and it has no file for the chosen name, the result is claude-cli.
    $name = 'claude-cli'
    if ($Entrypoint -and $Entrypoint -match '(?i)desktop') { $name = 'claude-desktop' }
    if ($Dir -and $name -ne 'claude-cli' -and -not (Test-Path -LiteralPath (Join-Path $Dir ($name + '.psd1')) -PathType Leaf)) { $name = 'claude-cli' }
    return $name
}

function New-UsageGuardDecision([string]$Action, [string]$Reason) {
    return [pscustomobject][ordered]@{ Action = $Action; Reason = $Reason }
}

function Test-UsageGuardNudgeGate($State, [datetime]$Now, $Config) {
    # True when there was no nudge yet, or the last nudge is at least one check interval old.
    $last = ConvertTo-UsageGuardTime (Get-UsageGuardProp $State 'lastNudge')
    if ($null -eq $last) { return $true }
    return [bool](($Now - $last).TotalMinutes -ge $Config['CheckIntervalMinutes'])
}

function Get-UsageGuardDecision($State, [datetime]$Now, $Adapter, [string]$HookEvent, [string]$SessionId) {
    # What the hook does now. Action is none, check, wrapup, paused, resume or nosource.
    # Rules, in this order:
    #   1. The guard is disabled: none.
    #   2. planStatus is not_applicable and planStatusAt is less than 24 hours old: none.
    #      (Without a planStatusAt time the status is not trusted and the guard goes on.)
    #   3. A usage source exists when the adapter says so, or when a reading in the state was
    #      recorded in the last 7 days. Only rule 6 uses this.
    #   4. Resume is due: resume, but only when the nudge gate passed or the event is
    #      PreToolUse. Else none.
    #   5. Paused (pausedUntil is in the future, or resumeUnknown with a window over its limit):
    #      no wrapupAnnouncedAt gives wrapup. Then, when the pause has NO known reset time
    #      (pausedUntil empty and resumeUnknown true), a check is due and a usage source exists:
    #      check (read usage again; this is how an unknown-reset pause ends), on both events.
    #      Else paused on PreToolUse or when the gate passed. Else none.
    #   6. A check is due: with a usage source, check. With none, nosource once per session id
    #      (needs a session id that differs from noSourceSession). Else none.
    #   7. Else none.
    # The nudge gate is open when lastNudge is empty or at least one check interval old.
    $cfg = Get-UsageGuardConfig $State
    if (-not $cfg['Enabled']) { return (New-UsageGuardDecision 'none' 'the guard is disabled') }

    $limits = Get-UsageGuardLimits
    if ((ConvertTo-UsageGuardText (Get-UsageGuardProp $State 'planStatus')) -eq 'not_applicable') {
        $at = ConvertTo-UsageGuardTime (Get-UsageGuardProp $State 'planStatusAt')
        if ($null -ne $at -and ($Now - $at).TotalHours -lt $limits.NotApplicableHours) {
            return (New-UsageGuardDecision 'none' 'the plan has no usage limits (not_applicable)')
        }
    }

    $hasSource = $false
    $flag = Get-UsageGuardProp $Adapter 'HasUsageSource'
    if ($flag -is [bool] -and $flag) { $hasSource = $true }
    if (-not $hasSource) {
        $readings = Get-UsageGuardProp $State 'readings'
        foreach ($name in @('fiveHour', 'weekly')) {
            $when = ConvertTo-UsageGuardTime (Get-UsageGuardProp (Get-UsageGuardProp $readings $name) 'recordedAt')
            if ($null -ne $when -and ($Now - $when).TotalDays -le $limits.NoSourceDays) { $hasSource = $true }
        }
    }

    $gate = Test-UsageGuardNudgeGate $State $Now $cfg

    if (Test-UsageResumeDue $State $Now) {
        if ($gate -or $HookEvent -eq 'PreToolUse') { return (New-UsageGuardDecision 'resume' 'the reset time passed') }
        return (New-UsageGuardDecision 'none' 'resume is due, the last nudge is recent')
    }

    $until = ConvertTo-UsageGuardTime (Get-UsageGuardProp $State 'pausedUntil')
    $paused = ($null -ne $until -and $Now -lt $until)
    if (-not $paused -and (Get-UsageGuardProp $State 'resumeUnknown') -eq $true -and @(Get-UsageOverWindows $State $Now).Count -gt 0) { $paused = $true }
    if ($paused) {
        if ($null -eq (ConvertTo-UsageGuardTime (Get-UsageGuardProp $State 'wrapupAnnouncedAt'))) {
            return (New-UsageGuardDecision 'wrapup' 'a limit is over and the wrap-up was not announced')
        }
        if ($null -eq $until -and (Get-UsageGuardProp $State 'resumeUnknown') -eq $true -and $hasSource -and (Test-UsageCheckDue $State $Now)) {
            return (New-UsageGuardDecision 'check' 'reset time unknown, read usage again')
        }
        if ($HookEvent -eq 'PreToolUse' -or $gate) { return (New-UsageGuardDecision 'paused' 'a limit is over, work is paused') }
        return (New-UsageGuardDecision 'none' 'paused, the last nudge is recent')
    }

    if (Test-UsageCheckDue $State $Now) {
        if ($hasSource) { return (New-UsageGuardDecision 'check' 'a usage check is due') }
        if ($SessionId -and $SessionId -ne (ConvertTo-UsageGuardText (Get-UsageGuardProp $State 'noSourceSession'))) {
            return (New-UsageGuardDecision 'nosource' 'no usage source in this session')
        }
        return (New-UsageGuardDecision 'none' 'no usage source, already told in this session')
    }
    return (New-UsageGuardDecision 'none' 'nothing to do')
}

function Format-UsageGuardPercentText($Reading) {
    # "88%" or "n/a" when there is no reading.
    $p = ConvertTo-UsageGuardNumber (Get-UsageGuardProp $Reading 'percent')
    if ($null -eq $p) { return 'n/a' }
    return ($p.ToString('0.##', [Globalization.CultureInfo]::InvariantCulture) + '%')
}

function Format-UsageGuardLocalMinute($Value, [TimeZoneInfo]$TimeZone) {
    # A time as ISO 8601 with offset in $TimeZone (default: local), rounded up to a whole
    # minute so a shown resume time is never early. Null when there is no time.
    $t = ConvertTo-UsageGuardTime $Value
    if ($null -eq $t) { return $null }
    if ($null -eq $TimeZone) { $TimeZone = [TimeZoneInfo]::Local }
    $remainder = $t.Ticks % [TimeSpan]::TicksPerMinute
    if ($remainder -ne 0) { $t = $t.AddTicks([TimeSpan]::TicksPerMinute - $remainder) }
    $t = [datetime]::SpecifyKind($t, [DateTimeKind]::Utc)
    $local = [datetime]::SpecifyKind([TimeZoneInfo]::ConvertTimeFromUtc($t, $TimeZone), [DateTimeKind]::Unspecified)
    $withOffset = New-Object DateTimeOffset -ArgumentList $local, $TimeZone.GetUtcOffset($t)
    return $withOffset.ToString("yyyy-MM-dd'T'HH:mmzzz", [Globalization.CultureInfo]::InvariantCulture)
}

function New-UsageGuardNudge($Decision, $State, $Adapter, [string]$GuardDir, [TimeZoneInfo]$TimeZone) {
    # The short text for the model. An empty text for none or an unknown action.
    # Limit: 60 words, where a text in double quotes counts as one word (a path can hold spaces).
    # Every nudge ends with the quoted path of RULES.md. check and resume hold the exact
    # -Record command line (it has the quoted path of usage-guard.ps1) and the ReadUsage text
    # of the adapter. wrapup holds the -Status command line: a pause that the status line helper
    # found has no -Record result, so the model needs -Status to get the resume plan.
    # check, resume and nosource use ReadUsage. When the whole text would pass
    # 60 words, only the first sentence of ReadUsage goes in (Test-UsageGuardAdapter limits that
    # sentence so the nudge always fits). $TimeZone (default: local) is for the resume time.
    # The CLI script uses a Claude adapter when no -Adapter is given. So, when the adapter Name
    # is a plain name that does not start with "claude-" (any case), the text " -Adapter <Name>"
    # goes at the END of the -Record line and of the -Status line. For a Claude adapter, an
    # adapter with no Name and an adapter with a Name that is not a plain name, the text does not change.
    $action = [string](Get-UsageGuardProp $Decision 'Action')
    if (@('check', 'wrapup', 'paused', 'resume', 'nosource') -notcontains $action) { return '' }
    if (-not $GuardDir) { $GuardDir = $PSScriptRoot }

    $adapterFlag = ''
    $adapterName = [string](Get-UsageGuardProp $Adapter 'Name')
    if ($adapterName -match '^[A-Za-z0-9][A-Za-z0-9_-]*$' -and $adapterName -notmatch '^claude-') { $adapterFlag = ' -Adapter ' + $adapterName }

    $rules = '"' + (Join-Path $GuardDir 'RULES.md') + '"'
    $command = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $GuardDir 'usage-guard.ps1') +
        '" -Record -FiveHour <pct> -FiveHourResetsAt <iso> -Weekly <pct> -WeeklyResetsAt <iso> -Overage <pct> -Source <tool>' + $adapterFlag
    $statusCommand = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $GuardDir 'usage-guard.ps1') + '" -Status' + $adapterFlag
    $readings = Get-UsageGuardProp $State 'readings'
    $fiveHour = Format-UsageGuardPercentText (Get-UsageGuardProp $readings 'fiveHour')
    $weekly = Format-UsageGuardPercentText (Get-UsageGuardProp $readings 'weekly')
    $until = Format-UsageGuardLocalMinute (Get-UsageGuardProp $State 'pausedUntil') $TimeZone
    $readFull = ([string](Get-UsageGuardProp $Adapter 'ReadUsage')).Trim()
    $readShort = Get-UsageGuardFirstSentence $readFull

    $build = {
        param([string]$read)
        $parts = New-Object System.Collections.Generic.List[string]
        switch ($action) {
            'check' {
                $parts.Add('Usage check is due.')
                if ($read) { $parts.Add($read) }
                $parts.Add('Then run:'); $parts.Add($command)
            }
            'wrapup' {
                $parts.Add("Usage limit reached: 5-hour $fiveHour, weekly $weekly.")
                if ($until) { $parts.Add("Resume at $until.") } else { $parts.Add('Resume time is not known.') }
                $parts.Add('Start no new worker.')
                $parts.Add('Tell running workers to stop at a safe point.')
                $parts.Add('Write the handoff note.')
                $parts.Add('Tell the user.')
                $parts.Add('For the resume plan, run:'); $parts.Add($statusCommand)
            }
            'paused' {
                if ($until) { $parts.Add("Usage is over a limit until $until.") } else { $parts.Add('Usage is over a limit. The reset time is not known.') }
                $parts.Add('Start no subagent and no sub-session.')
            }
            'resume' {
                $parts.Add('Reset time passed.')
                $parts.Add('Read usage first.')
                if ($read) { $parts.Add($read) }
                $parts.Add('Then run:'); $parts.Add($command)
                $parts.Add('Resume only if both limits are below thresholds.')
                $parts.Add('Approved work only.')
                $parts.Add('Leave approvals to the user.')
            }
            'nosource' {
                $parts.Add('No usage source in this session.')
                if ($read) { $parts.Add($read) }
                $parts.Add('If there is none, tell the user once that only the shared rules apply.')
                $parts.Add('Do not guess a reading.')
            }
        }
        $parts.Add("Steps: $rules")
        return ($parts -join ' ')
    }

    $text = & $build $readFull
    if ((Get-UsageGuardWordCount $text -QuotedAsOne) -gt (Get-UsageGuardLimits).NudgeWords -and $readShort -ne $readFull) {
        $text = & $build $readShort
    }
    return $text
}

function Set-UsageGuardNudged($State, $Decision, [datetime]$Now, [string]$SessionId) {
    # Return a new state that records a nudge. The input state does not change.
    #   any action except none: lastNudge = $Now
    #   wrapup:                 also wrapupAnnouncedAt = $Now
    #   nosource:               also noSourceSession = $SessionId
    # For none (or no decision) the result is a copy with no change.
    $s = ConvertTo-UsageGuardState $State
    $action = [string](Get-UsageGuardProp $Decision 'Action')
    if (-not $action -or $action -eq 'none') { return $s }
    $nowText = Format-UsageGuardTime $Now
    $s.lastNudge = $nowText
    if ($action -eq 'wrapup') { $s.wrapupAnnouncedAt = $nowText }
    if ($action -eq 'nosource') { $s.noSourceSession = ConvertTo-UsageGuardText $SessionId }
    return $s
}

# ---------------------------------------------------------------------------
# Hook entry helpers (one call for a hook script of any provider)
# ---------------------------------------------------------------------------

function Invoke-UsageGuardHook {
    # The whole hook flow in one call. Returns [pscustomobject]@{ Action; Reason; Nudge }.
    # Action is none, check, wrapup, paused, resume, nosource or skip. It never prints.
    # skip means: the state file cannot be read, there is no state file path, or a save that
    # was needed did not work. A skip has an empty Nudge and sends no nudge.
    # $Reading is optional. Its keys are the keys of Update-UsageGuardState (FiveHour,
    # FiveHourResetsAt, Weekly, WeeklyResetsAt, Overage, PlanStatus, Source). The hook script
    # reads it from the provider and passes it in. $Adapter is the adapter table.
    # $Now is a UTC time. $TimeZone (default: local) is for the resume time in the nudge.
    #
    # Order (rule D6):
    #   1. Read the state. A state that cannot be read gives skip. The file is not changed.
    #   2. Decide on the OLD state (Get-UsageGuardDecision).
    #   3. The action is resume: build the nudge from the OLD state (so the model still
    #      hears about the resume). Then record the reading (Update-UsageGuardState).
    #      Any other action: record the reading first, then decide again on the NEW state,
    #      then build the nudge.
    #   4. Mark the nudge (Set-UsageGuardNudged) on the state that holds the reading, so the saved
    #      state has both the reading and the nudge marks. Then save it (Save-UsageGuardState).
    #      A save that did not write (false or an error) gives skip and an empty Nudge.
    #   5. The final action is none: when a reading was recorded, save the state. A save
    #      that fails then is not an error. The action stays none.
    #
    # Choices where the plan was not exact (simplest reading):
    #   - An empty $Reading (null or no key) counts as no reading: nothing is recorded.
    #   - A guard that is disabled still records a reading. The decision is then none.
    #   - A save error that is thrown counts as a save that did not write.
    param(
        [string]$HookEvent,
        [string]$SessionId,
        [hashtable]$Adapter,
        [string]$GuardDir,
        [string]$StatePath,
        [datetime]$Now,
        [hashtable]$Reading,
        [TimeZoneInfo]$TimeZone
    )
    $result = {
        param([string]$Action, [string]$Reason, [string]$Nudge)
        return [pscustomobject][ordered]@{ Action = $Action; Reason = $Reason; Nudge = $Nudge }
    }
    if (-not $StatePath) { return (& $result 'skip' 'no state file path' '') }
    if ($null -ne $Now) { $t = ConvertTo-UsageGuardTime $Now; if ($null -ne $t) { $Now = $t } }

    $state = Read-UsageGuardState $StatePath
    if ($state.Unreadable) { return (& $result 'skip' 'the state file cannot be read' '') }

    $haveReading = ($null -ne $Reading -and $Reading.Count -gt 0)
    $decision = Get-UsageGuardDecision $state $Now $Adapter $HookEvent $SessionId
    $work = $state
    $nudge = ''
    if ([string]$decision.Action -eq 'resume') {
        $nudge = New-UsageGuardNudge $decision $state $Adapter $GuardDir $TimeZone
        if ($haveReading) { $work = Update-UsageGuardState $work $Reading $Now }
    }
    else {
        if ($haveReading) { $work = Update-UsageGuardState $work $Reading $Now }
        $decision = Get-UsageGuardDecision $work $Now $Adapter $HookEvent $SessionId
        $nudge = New-UsageGuardNudge $decision $work $Adapter $GuardDir $TimeZone
    }

    # A known action always has a nudge text. An empty text is handled as none.
    if ([string]$decision.Action -eq 'none' -or [string]::IsNullOrEmpty($nudge)) {
        if ($haveReading) { try { [void](Save-UsageGuardState $StatePath $work) } catch { } }
        return (& $result 'none' ([string]$decision.Reason) '')
    }

    $work = Set-UsageGuardNudged $work $decision $Now $SessionId
    $saved = $false
    try { $saved = [bool](Save-UsageGuardState $StatePath $work) } catch { $saved = $false }
    if (-not $saved) { return (& $result 'skip' 'the state file was not written' '') }
    return (& $result ([string]$decision.Action) ([string]$decision.Reason) $nudge)
}

function ConvertTo-UsageGuardAsciiJson([string]$Json) {
    # A JSON text can hold a character above 127 only inside a string. Write each such
    # character as \uXXXX (lower-case hex, 4 digits). A pair of surrogate characters gives two escapes.
    if ([string]::IsNullOrEmpty($Json)) { return '' }
    $sb = New-Object System.Text.StringBuilder
    foreach ($c in $Json.ToCharArray()) {
        if ([int]$c -gt 127) { [void]$sb.Append('\u' + ([int]$c).ToString('x4')) }
        else { [void]$sb.Append($c) }
    }
    return $sb.ToString()
}

function Get-UsageGuardUserLine([string]$Action) {
    # The one fixed line for the user, or an empty text. Only wrapup, paused and resume have one.
    # The three lines are the same as the lines in adapters/claude-code-hook.ps1.
    switch ($Action) {
        'wrapup' { return 'archi-magic usage guard: a plan limit is over. Claude wraps up and plans the resume.' }
        'paused' { return 'archi-magic usage guard: work is paused until the reset.' }
        'resume' { return 'archi-magic usage guard: the reset time passed. Claude checks usage before it resumes.' }
    }
    return ''
}

function Get-UsageGuardHookOutput($Result, [string]$HookEvent, [string]$Style = 'additionalContext') {
    # The text for stdout of a hook script: ONE compact JSON object, ASCII only, no trailing
    # new line. An empty text when $Result has no Nudge (or the style is not known).
    # The output has no field that blocks or allows a tool or a prompt. It is a soft guard.
    #   additionalContext  { systemMessage?, hookSpecificOutput: { hookEventName, additionalContext } }
    #                      systemMessage is the fixed user line, only for wrapup, paused and resume.
    #                      hookEventName is $HookEvent.
    #   injectSteps        { injectSteps: [ { systemMessage: { systemMessage: <nudge> } } ] }
    #                      There is no user line.
    $nudge = [string](Get-UsageGuardProp $Result 'Nudge')
    if ([string]::IsNullOrEmpty($nudge)) { return '' }
    $out = [ordered]@{}
    switch ($Style) {
        'additionalContext' {
            $line = Get-UsageGuardUserLine ([string](Get-UsageGuardProp $Result 'Action'))
            if ($line) { $out['systemMessage'] = $line }
            $out['hookSpecificOutput'] = [ordered]@{ hookEventName = $HookEvent; additionalContext = $nudge }
        }
        'injectSteps' {
            $out['injectSteps'] = @([ordered]@{ systemMessage = [ordered]@{ systemMessage = $nudge } })
        }
        default { return '' }
    }
    $json = New-Object PSObject -Property $out | ConvertTo-Json -Compress -Depth 4
    return (ConvertTo-UsageGuardAsciiJson $json)
}
