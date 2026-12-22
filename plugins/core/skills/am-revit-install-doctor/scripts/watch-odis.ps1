<#
.SYNOPSIS
  Read-only, time-limited progress watcher for the Autodesk installer (ODIS).
  It tells a slow install from a stuck one, mainly in the "initializing" phase.

.DESCRIPTION
  Each sample reads the size of the ODIS logs, counts the package lines
  ("Initializing Package", "IsPackageInstalled") and reads the CPU time of the installer
  processes (the CPU heartbeat). It stops after -Minutes. It never ends, suspends or
  starts a process and it changes nothing.

  Verdicts:
    WORKING        the logs grew or the installer used CPU during the watch.
    POSSIBLY_STUCK no CPU use, and the logs are quiet for -StuckMinutes or more.
    NOT_RUNNING    no installer process was seen and the logs did not grow.
    UNKNOWN        not enough evidence. Watch again.
  Exit codes: 0 = watch done, 2 = nothing to watch (no log and no process), 1 = script error.

.PARAMETER StuckMinutes
  Quiet time that counts as stuck. Default 10. One package check took up to 400 s
  (under 7 minutes) in the session that reported this, so do not go below that.
#>
param(
    [string]$LogDir,
    [double]$Minutes = 5,
    [int]$IntervalSeconds = 30,
    [double]$StuckMinutes = 10,
    [string[]]$ProcessName = @('AdODIS*', 'Installer', 'Setup', 'msiexec'),
    [int[]]$ProcessId
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'odis-common.ps1')

$Minutes = [Math]::Min([Math]::Max($Minutes, 0), 60)
$IntervalSeconds = [Math]::Min([Math]::Max($IntervalSeconds, 1), 300)
$rxPackage = [regex]'(?i)Initializing Package|IsPackageInstalled'

function Get-AmLogState {
    param([string]$Dir)
    $state = @{ Files = 0; Bytes = [long]0; Packages = 0; Last = ''; Written = [datetime]::MinValue }
    foreach ($name in $AmOdisLogNames) {
        if (-not $Dir) { break }
        $path = Join-Path $Dir $name
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        $stream = $null; $reader = $null
        try {
            $w = (Get-Item -LiteralPath $path).LastWriteTimeUtc
            $stream = Open-AmLogStream $path
            # The stream length is current. The folder entry of an open file can lag.
            $state.Bytes += $stream.Length
            $reader = New-Object IO.StreamReader -ArgumentList $stream, (Get-AmLogEncoding $stream), $true
            while ($null -ne ($line = $reader.ReadLine())) {
                if ($rxPackage.IsMatch($line)) { $state.Packages++; $state.Last = $line }
            }
            $state.Files++
            if ($w -gt $state.Written) { $state.Written = $w }
        } catch {
        } finally {
            if ($reader) { $reader.Dispose() } elseif ($stream) { $stream.Dispose() }
        }
    }
    return $state
}

# Process id -> CPU seconds, or $null when Windows does not show it. Get-CimInstance can read
# the CPU time of an elevated installer when Get-Process cannot.
function Get-AmCpu {
    $result = @{}
    $procs = @()
    if ($ProcessId) {
        $procs = @(Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)
    } else {
        $procs = @(Get-Process -Name $ProcessName -ErrorAction SilentlyContinue)
    }
    foreach ($p in $procs) {
        $cpu = $null
        if (Get-Command Get-CimInstance -ErrorAction SilentlyContinue) {
            try {
                $c = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.Id)" -ErrorAction Stop
                if ($c) { $cpu = ([double]$c.KernelModeTime + [double]$c.UserModeTime) / 1e7 }
            } catch { }
        }
        if ($null -eq $cpu) {
            try { $cpu = $p.TotalProcessorTime.TotalSeconds } catch { }
        }
        $result["$($p.ProcessName) ($($p.Id))"] = $cpu
    }
    return $result
}

try {
    $dir = Get-AmOdisLogDir $LogDir
    $first = Get-AmLogState $dir
    $prevCpu = Get-AmCpu
    if ($first.Files -eq 0 -and $prevCpu.Count -eq 0) {
        'No ODIS log and no installer process found. There is nothing to watch.'
        'RESULT: NOT_RUNNING'
        exit 2
    }
    "Watching for $Minutes minute(s), one sample each $IntervalSeconds s (read only; no process is ended)."
    $prev = $first
    $start = [datetime]::UtcNow
    $deadline = $start.AddMinutes($Minutes)
    $seen = @{}
    foreach ($k in $prevCpu.Keys) { $seen[$k] = $true }
    $logGrew = $false; $cpuUsed = $false; $cpuUnread = $false
    $lastGrowth = $first.Written
    $cpuTotal = 0.0
    $samples = 0
    while ([datetime]::UtcNow -lt $deadline) {
        $wait = [Math]::Min($IntervalSeconds, ($deadline - [datetime]::UtcNow).TotalSeconds)
        if ($wait -gt 0) { Start-Sleep -Milliseconds ([int]($wait * 1000)) }
        $now = Get-AmLogState $dir
        $cpu = Get-AmCpu
        $delta = 0.0; $unread = 0
        foreach ($k in $cpu.Keys) {
            $seen[$k] = $true
            if ($null -eq $cpu[$k]) { $unread++; continue }
            if ($prevCpu.ContainsKey($k) -and $null -ne $prevCpu[$k]) { $delta += [Math]::Max(0, $cpu[$k] - $prevCpu[$k]) }
        }
        $samples++
        $grew = ($now.Bytes -ne $prev.Bytes)
        if ($grew) { $logGrew = $true; $lastGrowth = [datetime]::UtcNow }
        # Idle processes use a little CPU. Count only more than 0.5 percent of one core.
        $beat = ($delta -gt [Math]::Max(0.1, 0.005 * $wait))
        if ($beat) { $cpuUsed = $true }
        if ($unread -gt 0) { $cpuUnread = $true }
        $cpuTotal += $delta
        "sample ${samples}: log +$($now.Bytes - $prev.Bytes) bytes, package lines $($now.Packages) (+$($now.Packages - $prev.Packages)), processes $($cpu.Count), CPU +$([Math]::Round($delta, 1)) s$(if ($unread) { ", CPU not readable for $unread" })"
        $prev = $now; $prevCpu = $cpu
    }

    $quiet = $null
    if ($lastGrowth -ne [datetime]::MinValue) { $quiet = [Math]::Max(0, ([datetime]::UtcNow - $lastGrowth).TotalMinutes) }
    ''
    "Processes seen: $(if ($seen.Count) { @($seen.Keys | Sort-Object) -join ', ' } else { 'none' })"
    if ($prev.Last) { "Last package line (data): $(Protect-AmLogText $prev.Last)" }
    if ($null -ne $quiet) { "Logs quiet for: $([Math]::Round($quiet, 1)) minute(s)" }
    "CPU used during the watch: $([Math]::Round($cpuTotal, 1)) s"

    # The Windows Installer service (msiexec) can stay idle on a PC with no install.
    $installer = @($seen.Keys | Where-Object { $_ -notlike 'msiexec *' })
    if ($installer.Count -eq 0 -and -not $logGrew -and -not $cpuUsed) {
        'No installer process was seen and the logs did not grow. The installer is probably not running. Run analyze-odis-logs.ps1.'
        'RESULT: NOT_RUNNING'
    } elseif ($logGrew -or $cpuUsed) {
        'The installer works. It can be slow. Do not close it, and do not start a second one.'
        'RESULT: WORKING'
    } elseif ($samples -gt 0 -and -not $cpuUnread -and $installer.Count -gt 0 -and $null -ne $quiet -and $quiet -ge $StuckMinutes) {
        "No CPU use in the watch and no log line for $StuckMinutes minutes or more. It is possibly stuck."
        'This watcher ends nothing. Look for a dialog box. The user decides to close the installer or to wait.'
        'RESULT: POSSIBLY_STUCK'
    } else {
        'Not enough evidence to say slow or stuck. Wait and watch again.'
        if ($cpuUnread) { 'Windows did not show the CPU time of a process. Look at the CPU column in Task Manager.' }
        'RESULT: UNKNOWN'
    }
    exit 0
} catch {
    "SCRIPT_ERROR: $($_.Exception.Message)"
    exit 1
}
