<#
.SYNOPSIS
  Run a Ruby script in SketchUp desktop on a COPY of a .skp file and collect the result JSON.
  NOT VERIFIED ON A LIVE SKETCHUP. See SKILL.md.

.DESCRIPTION
  powershell -NoProfile -ExecutionPolicy Bypass -File skp-run.ps1 -InputSkp <file.skp> -OutputDir <new folder> -Inventory [-DryRun]
  powershell -NoProfile -ExecutionPolicy Bypass -File skp-run.ps1 -InputSkp <file.skp> -OutputDir <new folder> -Export ifc|dae|dwg|obj|png

  The script never writes to the source file. It copies the source to the output folder,
  starts SketchUp with -RubyStartup on the copy, and waits for result.json. The Ruby scripts get
  their job from environment variables (AM_SKP_*). On timeout it ends only the SketchUp process
  that it started.

  Exit codes: 0 done, 1 unexpected error, 2 bad arguments, 3 SketchUp not installed,
  4 timeout, 5 SketchUp ended without a result, or the result says ok=false.
  Windows PowerShell 5.1. ASCII only.
#>
[CmdletBinding()]
param(
    [string]$InputSkp,
    [string]$OutputDir,
    [switch]$Inventory,
    [ValidateSet('ifc', 'dae', 'dwg', 'obj', 'png')][string]$Export,
    [int]$TimeoutSec = 300,
    [string]$SketchUpExe,
    [string]$Year,
    [string]$ProgramFilesRoot,
    [ValidateSet('model', 'inch', 'foot', 'mm', 'cm', 'm')][string]$Units = 'm',
    [int]$QuitWaitSec = 30,
    [switch]$KeepOpen,
    [switch]$DryRun
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Shared watched-process runner (a checked copy of scripts/lib/am-run-watched.ps1).
. (Join-Path $PSScriptRoot 'lib\am-run-watched.ps1')

function Get-SketchUpInstalls {
    param([string]$Root)
    $base = Join-Path $Root 'SketchUp'
    if (-not (Test-Path -LiteralPath $base -PathType Container)) { return }
    foreach ($d in Get-ChildItem -LiteralPath $base -Directory -Filter 'SketchUp *') {
        $exe = Join-Path $d.FullName 'SketchUp.exe'
        if (Test-Path -LiteralPath $exe -PathType Leaf) {
            $y = 0
            if ($d.Name -match '(\d{4})') { $y = [int]$Matches[1] }
            [pscustomobject]@{ Year = $y; Exe = $exe }
        }
    }
}

function Find-SketchUp {
    param([string]$Root, [string]$Year)
    $all = @(Get-SketchUpInstalls -Root $Root)
    if ($Year) { $all = @($all | Where-Object { [string]$_.Year -eq $Year }) }
    if ($all.Count -eq 0) { return $null }
    $best = $all | Sort-Object -Property Year -Descending | Select-Object -First 1
    return $best
}

function Quote-Arg {
    param([string]$Text)
    if ($Text.Contains('"')) { throw "A path with a double quote cannot be passed: $Text" }
    # A trailing backslash would escape the closing quote, so double it.
    $t = $Text -replace '(\\+)$', '$1$1'
    return '"' + $t + '"'
}

function Build-ArgumentString {
    param([string]$RubyFile, [string]$SkpCopy)
    return ('-RubyStartup {0} {1}' -f (Quote-Arg $RubyFile), (Quote-Arg $SkpCopy))
}

function Get-OutputDirProblem {
    param([string]$Dir, [string]$SourceFile)
    $full = [IO.Path]::GetFullPath($Dir).TrimEnd('\')
    $srcDir = [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($SourceFile)).TrimEnd('\')
    if ($full -ieq $srcDir) { return 'The output folder is the folder of the source file. Use a new folder.' }
    if (Test-Path -LiteralPath $Dir) {
        $n = @(Get-ChildItem -LiteralPath $Dir -Force).Count
        if ($n -gt 0) { return 'The output folder is not empty. Use a new folder.' }
    }
    return ''
}

function Get-JobEnv {
    param([string]$Mode, [string]$Format, [string]$SkpCopy, [string]$OutDir, [string]$ResultPath, [string]$Units, [bool]$Quit)
    return @{
        AM_SKP_MODE   = $Mode
        AM_SKP_FORMAT = $Format
        AM_SKP_INPUT  = $SkpCopy
        AM_SKP_OUT    = $OutDir
        AM_SKP_RESULT = $ResultPath
        AM_SKP_UNITS  = $Units
        AM_SKP_QUIT   = $(if ($Quit) { '1' } else { '0' })
    }
}

function Stop-Run {
    param([int]$Code, [string]$Message)
    Write-Host $Message
    exit $Code
}

function Invoke-Main {
    # 1. Arguments
    if ($Inventory -and $Export) { Stop-Run 2 'ERROR: Use -Inventory or -Export, not both.' }
    if (-not $Inventory -and -not $Export) { Stop-Run 2 'ERROR: Give -Inventory or -Export <ifc|dae|dwg|obj|png>.' }
    if (-not $InputSkp -or -not (Test-Path -LiteralPath $InputSkp -PathType Leaf)) { Stop-Run 2 'ERROR: -InputSkp must be an existing file.' }
    if ([IO.Path]::GetExtension($InputSkp).ToLowerInvariant() -ne '.skp') { Stop-Run 2 'ERROR: -InputSkp must be a .skp file.' }
    if (-not $OutputDir) { Stop-Run 2 'ERROR: Give -OutputDir (a new folder).' }
    $problem = Get-OutputDirProblem -Dir $OutputDir -SourceFile $InputSkp
    if ($problem) { Stop-Run 2 ('ERROR: ' + $problem) }

    # 2. SketchUp
    $exe = ''
    if ($SketchUpExe) {
        if (-not (Test-Path -LiteralPath $SketchUpExe -PathType Leaf)) { Stop-Run 3 "ERROR: SketchUp is not installed here: $SketchUpExe does not exist." }
        $exe = $SketchUpExe
    } else {
        $root = $ProgramFilesRoot
        if (-not $root) { $root = $env:ProgramFiles }
        $found = Find-SketchUp -Root $root -Year $Year
        if ($null -eq $found) {
            Stop-Run 3 ("ERROR: SketchUp is not installed. Looked for SketchUp.exe in '$root\SketchUp\SketchUp <year>'. " +
                'Install SketchUp, or give -SketchUpExe <path>.')
        }
        $exe = $found.Exe
    }

    # 3. Plan
    $mode = $(if ($Inventory) { 'inventory' } else { 'export' })
    $format = $(if ($Export) { $Export } else { '' })
    $rubyFile = Join-Path (Join-Path $PSScriptRoot 'ruby') ($mode + '.rb')
    if (-not (Test-Path -LiteralPath $rubyFile -PathType Leaf)) { Stop-Run 1 "ERROR: Ruby script missing: $rubyFile" }
    $copy = Join-Path $OutputDir ([IO.Path]::GetFileNameWithoutExtension($InputSkp) + '_work.skp')
    $resultPath = Join-Path $OutputDir 'result.json'
    $argString = Build-ArgumentString -RubyFile $rubyFile -SkpCopy $copy
    Write-Host 'PLAN (nothing has run yet)'
    Write-Host "  SketchUp : $exe"
    Write-Host "  Source   : $InputSkp (read only, never changed)"
    Write-Host "  Copy     : $copy"
    Write-Host "  Mode     : $mode $format"
    Write-Host "  Result   : $resultPath"
    Write-Host "  Arguments: $argString"
    Write-Host "  Timeout  : $TimeoutSec s"
    if ($DryRun) { Write-Host 'DRYRUN: stopped before any copy or start.'; exit 0 }

    # 4. Run
    New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
    Copy-Item -LiteralPath $InputSkp -Destination $copy
    $job = Get-JobEnv -Mode $mode -Format $format -SkpCopy $copy -OutDir $OutputDir -ResultPath $resultPath -Units $Units -Quit (-not $KeepOpen)
    # The shared runner starts SketchUp with the job variables (its own environment only) and waits.
    # It stops waiting when result.json exists. On timeout it ends only the SketchUp it started.
    $onStart = { param($id) Write-Host "STARTED SketchUp process id $id. Waiting up to $TimeoutSec s." }.GetNewClosure()
    $onPoll = { Test-Path -LiteralPath $resultPath }.GetNewClosure()
    $run = Invoke-CliWatched -Exe $exe -ArgumentString $argString -TimeoutSec $TimeoutSec -Environment $job `
        -RedirectOutput $false -OnPoll $onPoll -PollMs 500 -OnStart $onStart
    $procId = $run.ProcId
    if (-not (Test-Path -LiteralPath $resultPath)) {
        if ($run.TimedOut) {
            Stop-Run 4 ("TIMEOUT: no result after $TimeoutSec s. Ended SketchUp process id $procId (started by this script). " +
                'The source file is unchanged. A dialog (welcome, license, sign-in) may block SketchUp: open SketchUp once by hand, close it, and run again.')
        }
        Start-Sleep -Seconds 1
        if (-not (Test-Path -LiteralPath $resultPath)) {
            Stop-Run 5 'ERROR: SketchUp ended and wrote no result.json. The startup switch may not work in this version.'
        }
    }
    $text = [IO.File]::ReadAllText($resultPath)
    # A regex on the text avoids the 2 MB ConvertFrom-Json limit of Windows PowerShell 5.1.
    $ok = $text -match '"ok"\s*:\s*true'
    if (-not $KeepOpen) {
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($null -ne $proc -and -not $proc.WaitForExit($QuitWaitSec * 1000)) {
            Write-Host "NOTE: SketchUp is still open (process id $procId). Close it yourself and choose Don't Save. This script does not end it."
        }
    }
    Write-Host "RESULT: $resultPath"
    if (-not $ok) {
        $snippet = $text.Substring(0, [Math]::Min(400, $text.Length))
        Stop-Run 5 "ERROR: the Ruby script reported a problem: $snippet"
    }
    Write-Host 'DONE: ok'
    exit 0
}

if ($MyInvocation.InvocationName -ne '.') {
    try { Invoke-Main } catch { Write-Host "ERROR: $($_.Exception.Message)"; exit 1 }
}
