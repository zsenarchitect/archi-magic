<#
.SYNOPSIS
  archi-magic usage guard: reader for the Codex session log. Dot-source it. It defines
  functions only and runs nothing.

.DESCRIPTION
  Codex writes each session to a log file (a "rollout"):
    <Codex home>\sessions\YYYY\MM\DD\rollout-<date and time>-<thread id>.jsonl
  One JSON object per line. A token_count line can hold the plan limits:
    { "type": "event_msg", "payload": { "type": "token_count",
      "rate_limits": { "primary": W, "secondary": W } } }
  W is { used_percent, window_minutes, resets_at } (resets_at: Unix seconds; older Codex
  versions: resets_in_seconds). Any of these fields can be null. used_percent is percent
  USED (the /status screen shows percent LEFT).

  Get-CodexRateLimitReading returns the newest numbers, or $null. The result is a table that
  Invoke-UsageGuardHook accepts as -Reading:
    FiveHour, FiveHourResetsAt, Weekly, WeeklyResetsAt   only the windows that were found.
    Source                                                 always codex-rollout.
  A percent is a number from 0 to 100. A reset time is a UTC [datetime].

  Rules:
    - Only plain rollout-*.jsonl files are read. A .zst file is not read.
    - The reader lists the newest year, month and day folders first. Folder names sort as
      numbers. It goes back over at most 10 day folders, until it has 3 candidate files.
      Then it tries the files from the newest write time. It tries at most 3 files.
    - A file is opened for reading and writing by others (Codex writes it at the same time).
      The reader reads only the last 512 KB. The first line of that part can be cut: it is dropped.
    - Lines are scanned from the end. The first line that has the text "rate_limits" and has
      a rate_limits object in payload decides for that file. An older line is not used. A line
      with rate_limits null is not such a line. A line over 64 KB is not a token_count line: it is skipped.
      The object is also accepted in payload.info, but only when payload.type is token_count.
    - A window is mapped by window_minutes: 240 to 360 is the 5-hour window, 9000 to 11000 is
      the weekly window. A null or other length is skipped. These numbers are typical values
      (unconfirmed: no source states them).
    - A window with no reset time, or with a reset time that is not after Now, is skipped. The
      log has no clock for the numbers, so a window with no reset time is not trusted.
    - A bad line is skipped. Any error gives $null.
    - The reader never prints, returns or logs any text of the log. It makes no network call.
    - The log format has no stability promise (unconfirmed). A new Codex version can change it.
#>

function Get-CodexHomePath {
    # The Codex home folder: the argument, else the CODEX_HOME variable, else .codex in the user home.
    # It only builds the path. It does not read the folder.
    param([string]$CodexHome = '')
    if (-not [string]::IsNullOrWhiteSpace($CodexHome)) { return $CodexHome }
    if (-not [string]::IsNullOrWhiteSpace($env:CODEX_HOME)) { return $env:CODEX_HOME }
    return (Join-Path $HOME '.codex')
}

function ConvertTo-CodexNumber($Value) {
    # A number, or null. A text, a boolean, a list, NaN and infinity give null.
    if ($null -eq $Value) { return $null }
    if ($Value -is [bool]) { return $null }
    if ($Value -is [int] -or $Value -is [long] -or $Value -is [double] -or $Value -is [single] -or
        $Value -is [decimal] -or $Value -is [int16] -or $Value -is [byte] -or $Value -is [uint32] -or $Value -is [uint64]) {
        $d = [double]$Value
        if ([double]::IsNaN($d) -or [double]::IsInfinity($d)) { return $null }
        return $d
    }
    return $null
}

function Get-CodexProp($Object, [string]$Name) {
    # The value of a property of a parsed JSON object, or null.
    if ($Object -isnot [System.Management.Automation.PSCustomObject]) { return $null }
    $prop = $Object.PSObject.Properties[$Name]
    if ($null -eq $prop) { return $null }
    return $prop.Value
}

function Get-CodexNumberedFolders([string]$Parent, [int]$MaxDigits) {
    # The sub folders whose name is a number of 1 to $MaxDigits digits, newest (highest) first.
    $list = @()
    foreach ($dir in [System.IO.Directory]::GetDirectories($Parent)) {
        $leaf = [System.IO.Path]::GetFileName($dir)
        if ($leaf -match ('^[0-9]{1,' + $MaxDigits + '}$')) {
            $list += [pscustomobject]@{ Number = [int]$leaf; Path = $dir }
        }
    }
    return @($list | Sort-Object -Property Number -Descending)
}

function Get-CodexCandidateFiles([string]$SessionsDir) {
    # Plain rollout files from the newest day folders. Stops after 10 day folders, or when 3 files
    # are found. Returns the files, newest write time first.
    $found = New-Object System.Collections.Generic.List[System.IO.FileInfo]
    $dayCount = 0
    $done = $false
    foreach ($year in (Get-CodexNumberedFolders $SessionsDir 4)) {
        if ($done) { break }
        foreach ($month in (Get-CodexNumberedFolders $year.Path 2)) {
            if ($done) { break }
            foreach ($day in (Get-CodexNumberedFolders $month.Path 2)) {
                if ($done) { break }
                $dayCount++
                foreach ($file in [System.IO.Directory]::GetFiles($day.Path)) {
                    if ([System.IO.Path]::GetFileName($file) -match '^rollout-.*\.jsonl$') {
                        $found.Add((New-Object System.IO.FileInfo -ArgumentList $file))
                    }
                }
                if ($found.Count -ge 3 -or $dayCount -ge 10) { $done = $true }
            }
        }
    }
    return @($found | Sort-Object -Property @{ Expression = 'LastWriteTimeUtc'; Descending = $true }, @{ Expression = 'Name'; Descending = $true })
}

function Read-CodexLogTailLines([string]$Path, [int]$MaxBytes = 524288) {
    # The lines of the last $MaxBytes bytes of a file. The file is open for reading and writing by
    # others. When the part does not start at the file start, its first (cut) line is dropped.
    $stream = $null
    $start = 0
    $text = ''
    try {
        $stream = New-Object System.IO.FileStream -ArgumentList $Path, ([System.IO.FileMode]::Open), ([System.IO.FileAccess]::Read), ([System.IO.FileShare]::ReadWrite)
        $length = $stream.Length
        $take = [int][Math]::Min([long]$MaxBytes, $length)
        if ($take -le 0) { return @() }
        $start = $length - $take
        [void]$stream.Seek($start, [System.IO.SeekOrigin]::Begin)
        $buffer = New-Object byte[] $take
        $got = 0
        while ($got -lt $take) {
            $count = $stream.Read($buffer, $got, $take - $got)
            if ($count -le 0) { break }
            $got += $count
        }
        $text = [System.Text.Encoding]::UTF8.GetString($buffer, 0, $got)
    } finally {
        if ($null -ne $stream) { $stream.Dispose() }
    }
    if ($start -gt 0) {
        $cut = $text.IndexOf("`n")
        if ($cut -lt 0) { return @() }
        $text = $text.Substring($cut + 1)
    }
    return $text.Split("`n")
}

function Get-CodexRateLimitsObject([string]$Line) {
    # The rate_limits object of one log line, or null. The line must parse as JSON.
    $obj = $null
    try { $obj = $Line | ConvertFrom-Json -ErrorAction Stop } catch { return $null }
    $payload = Get-CodexProp $obj 'payload'
    if ($payload -isnot [System.Management.Automation.PSCustomObject]) { return $null }
    $limits = Get-CodexProp $payload 'rate_limits'
    if ($limits -is [System.Management.Automation.PSCustomObject]) { return $limits }
    if ((Get-CodexProp $payload 'type') -ceq 'token_count') {
        $limits = Get-CodexProp (Get-CodexProp $payload 'info') 'rate_limits'
        if ($limits -is [System.Management.Automation.PSCustomObject]) { return $limits }
    }
    return $null
}

function ConvertFrom-CodexRateLimits($Limits, [datetime]$Now) {
    # The reading table for one rate_limits object, or null when no window is usable.
    $reading = @{}
    foreach ($key in @('primary', 'secondary')) {
        $window = Get-CodexProp $Limits $key
        if ($window -isnot [System.Management.Automation.PSCustomObject]) { continue }
        $minutes = ConvertTo-CodexNumber (Get-CodexProp $window 'window_minutes')
        $used = ConvertTo-CodexNumber (Get-CodexProp $window 'used_percent')
        if ($null -eq $minutes -or $null -eq $used) { continue }
        $name = ''
        if ($minutes -ge 240 -and $minutes -le 360) { $name = 'FiveHour' }
        elseif ($minutes -ge 9000 -and $minutes -le 11000) { $name = 'Weekly' }
        else { continue }

        $resets = $null
        $at = ConvertTo-CodexNumber (Get-CodexProp $window 'resets_at')
        if ($null -ne $at) {
            if ($at -ge 100000000 -and $at -lt 100000000000) {
                $resets = [DateTimeOffset]::FromUnixTimeSeconds([long][Math]::Floor($at)).UtcDateTime
            }
        }
        else {
            $secondsLeft = ConvertTo-CodexNumber (Get-CodexProp $window 'resets_in_seconds')
            if ($null -ne $secondsLeft -and $secondsLeft -ge 0 -and $secondsLeft -lt 100000000) { $resets = $Now.AddSeconds($secondsLeft) }
        }
        if ($null -eq $resets -or $resets -le $Now) { continue }

        $percent = [Math]::Min(100.0, [Math]::Max(0.0, $used))
        if ($reading.ContainsKey($name) -and $reading[$name] -ge $percent) { continue }
        $reading[$name] = $percent
        $reading[$name + 'ResetsAt'] = $resets
    }
    if (-not ($reading.ContainsKey('FiveHour') -or $reading.ContainsKey('Weekly'))) { return $null }
    $reading['Source'] = 'codex-rollout'
    return $reading
}

function Get-CodexFileReading([string]$Path, [datetime]$Now) {
    # The reading of one log file, or null. The first line from the end that has a rate_limits
    # object decides. An older line is not used.
    $lines = @(Read-CodexLogTailLines $Path)
    for ($i = $lines.Count - 1; $i -ge 0; $i--) {
        $line = [string]$lines[$i]
        if ($line.Length -lt 20 -or $line.Length -gt 65536) { continue }
        if ($line.IndexOf('"rate_limits"', [System.StringComparison]::Ordinal) -lt 0) { continue }
        $limits = Get-CodexRateLimitsObject $line
        if ($null -eq $limits) { continue }
        return (ConvertFrom-CodexRateLimits $limits $Now)
    }
    return $null
}

function Get-CodexRateLimitReading {
    # The newest usable numbers in the Codex session logs, or null. See the header of this file.
    # $CodexHome default: the CODEX_HOME variable, else .codex in the user home.
    # $Now default: the real UTC time.
    param(
        [string]$CodexHome = '',
        [datetime]$Now = [datetime]::MinValue
    )
    try {
        if ($Now -eq [datetime]::MinValue) { $Now = (Get-Date).ToUniversalTime() }
        elseif ($Now.Kind -eq [System.DateTimeKind]::Local) { $Now = $Now.ToUniversalTime() }
        else { $Now = [datetime]::SpecifyKind($Now, [System.DateTimeKind]::Utc) }

        $sessions = Join-Path (Get-CodexHomePath $CodexHome) 'sessions'
        if (-not [System.IO.Directory]::Exists($sessions)) { return $null }

        $files = @(Get-CodexCandidateFiles $sessions | Select-Object -First 3)
        foreach ($file in $files) {
            $reading = $null
            try { $reading = Get-CodexFileReading $file.FullName $Now } catch { $reading = $null }
            if ($null -ne $reading) { return $reading }
        }
        return $null
    } catch {
        return $null
    }
}
