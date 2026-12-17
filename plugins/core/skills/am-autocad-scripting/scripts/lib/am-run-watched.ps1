# am-run-watched.ps1 - shared "watched child process" runner for Windows PowerShell 5.1.
# Source file: scripts/lib/am-run-watched.ps1. A skill uses a checked copy (see scripts/lib/shared-files.ps1).
# Dot-source it from the script's own folder:
#   . (Join-Path $PSScriptRoot 'lib\am-run-watched.ps1')
# Functions:
#   ConvertTo-ArgString  one command-line string from an argument list (Windows rules of CommandLineToArgvW).
#   Invoke-CliWatched    run a program as a child process and wait at most TimeoutSec. On timeout it ends
#                        ONLY that child process and its own children (taskkill /PID <child> /T /F). It never
#                        ends the app that the user opened.
# ASCII only. Safe under Set-StrictMode -Version Latest.

# Builds one command-line string from an argument list (Windows rules of
# CommandLineToArgvW). Pure function. An empty argument becomes "".
function ConvertTo-ArgString([string[]]$Arguments) {
    if ($null -eq $Arguments) { return '' }
    $parts = @()
    foreach ($a in @($Arguments)) {
        if ($null -eq $a) { $a = '' }
        if ($a.Length -gt 0 -and $a -notmatch '[\s"]') { $parts += $a; continue }
        $sb = New-Object System.Text.StringBuilder
        [void]$sb.Append('"')
        $slashes = 0
        foreach ($ch in $a.ToCharArray()) {
            if ($ch -eq [char]'\') { $slashes++; continue }
            if ($ch -eq [char]'"') {
                [void]$sb.Append([char]'\', ($slashes * 2 + 1))
                [void]$sb.Append('"')
            } else {
                if ($slashes -gt 0) { [void]$sb.Append([char]'\', $slashes) }
                [void]$sb.Append($ch)
            }
            $slashes = 0
        }
        if ($slashes -gt 0) { [void]$sb.Append([char]'\', $slashes * 2) }
        [void]$sb.Append('"')
        $parts += $sb.ToString()
    }
    return ($parts -join ' ')
}

# Runs a program as a child process and waits at most $TimeoutSec.
#   Exe              the program to start.
#   Arguments        argument list. ConvertTo-ArgString builds the command line.
#   TimeoutSec       longest wait in seconds.
#   OnPoll           scriptblock, called about every 2 s (may be $null). When it returns $true, the wait
#                    ends early (StoppedEarly) and the child is NOT ended.
#   StdinText        optional text that is written to standard input. Then standard input is closed.
#   Environment      optional hashtable. The entries are added to the environment of the child only.
#   WorkingDirectory optional start folder of the child.
#   RedirectOutput   $true (default): read stdout and stderr asynchronously (no pipe deadlock) and
#                    close or feed standard input. $false: for GUI apps, nothing is redirected.
#   ArgumentString   optional. A ready command-line string that is used instead of Arguments.
#   StdoutFile       optional. With RedirectOutput, the raw stdout bytes go to this file (Stdout stays '').
#   PollMs           optional. The OnPoll interval in milliseconds (default 2000).
#   OnStart          optional scriptblock. It is called once with the child process id, right after the start.
# On timeout it ends ONLY the child process tree. Returns ExitCode (-1 when the child still runs),
# Stdout, Stderr, TimedOut, StoppedEarly, ProcId and ElapsedSec.
function Invoke-CliWatched {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [string[]]$Arguments = @(),
        [int]$TimeoutSec = 120,
        [scriptblock]$OnPoll = $null,
        [string]$StdinText = '',
        [hashtable]$Environment = $null,
        [string]$WorkingDirectory = '',
        [bool]$RedirectOutput = $true,
        [string]$ArgumentString = '',
        [string]$StdoutFile = '',
        [int]$PollMs = 2000,
        [scriptblock]$OnStart = $null
    )
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    if ($ArgumentString) { $psi.Arguments = $ArgumentString } else { $psi.Arguments = ConvertTo-ArgString $Arguments }
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    if ($WorkingDirectory) { $psi.WorkingDirectory = $WorkingDirectory }
    if ($null -ne $Environment) {
        foreach ($k in @($Environment.Keys)) { $psi.EnvironmentVariables[[string]$k] = [string]$Environment[$k] }
    }
    if ($RedirectOutput) {
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.RedirectStandardInput = $true
    }
    $proc = [System.Diagnostics.Process]::Start($psi)
    $procId = $proc.Id
    if ($OnStart) { try { & $OnStart $procId } catch { } }
    $outTask = $null
    $errTask = $null
    $outFs = $null
    try {
        if ($RedirectOutput) {
            if ($StdoutFile) {
                $outFs = [System.IO.File]::Create($StdoutFile)
                $outTask = $proc.StandardOutput.BaseStream.CopyToAsync($outFs)
            } else {
                $outTask = $proc.StandardOutput.ReadToEndAsync()
            }
            $errTask = $proc.StandardError.ReadToEndAsync()
            if ($StdinText) {
                try { $proc.StandardInput.Write($StdinText) } catch { }   # the child may end before it reads all input
            }
            try { $proc.StandardInput.Close() } catch { }
        }
        $deadline = (Get-Date).AddSeconds($TimeoutSec)
        $timedOut = $false
        $stoppedEarly = $false
        if ($PollMs -lt 50) { $PollMs = 50 }
        while ($true) {
            $left = [int][Math]::Ceiling(($deadline - (Get-Date)).TotalMilliseconds)
            $wait = [Math]::Max(1, [Math]::Min($PollMs, $left))
            if ($proc.WaitForExit($wait)) { break }
            if ($OnPoll) {
                $pr = @()
                try { $pr = @(& $OnPoll) } catch { $pr = @() }
                if ($pr.Count -gt 0 -and $pr[$pr.Count - 1] -is [bool] -and $pr[$pr.Count - 1]) { $stoppedEarly = $true; break }
            }
            if ((Get-Date) -ge $deadline) { $timedOut = $true; break }
        }
        if ($timedOut) {
            # Child tree only. Never the app that the user opened.
            try { & taskkill.exe /PID $procId /T /F 2>&1 | Out-Null } catch { }
            if (-not $proc.HasExited) { try { $proc.Kill() } catch { } }
            [void]$proc.WaitForExit(5000)
        }
        $stdout = ''
        $stderr = ''
        if ($null -ne $outTask) {
            if ($outTask.Wait(5000)) {
                if ($StdoutFile) { $outFs.Flush() } else { $stdout = $outTask.Result }
            }
        }
        if ($null -ne $errTask -and $errTask.Wait(5000)) { $stderr = $errTask.Result }
        $code = -1
        if ($proc.HasExited) { $code = $proc.ExitCode }
    } finally {
        if ($null -ne $outFs) { $outFs.Dispose() }
        $proc.Dispose()
    }
    return [pscustomobject]@{
        ExitCode     = $code
        Stdout       = $stdout
        Stderr       = $stderr
        TimedOut     = $timedOut
        StoppedEarly = $stoppedEarly
        ProcId       = $procId
        ElapsedSec   = [math]::Round($sw.Elapsed.TotalSeconds, 1)
    }
}
