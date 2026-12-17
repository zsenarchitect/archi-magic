<#
.SYNOPSIS
  Optional, local, no-UI route: read the markups of ONE PDF with Bluebeam Revu's
  own ScriptEngine.exe and save them as a text dump that bluebeam_summary.py reads.

.DESCRIPTION
  bluebeam-summary.ps1 -Pdf <file.pdf> -OutDir <folder> [-TimeoutSec 120]
                       [-ScriptEngine <ScriptEngine.exe>] [-PageCount <n>]
                       [-OneBased] [-PrintScript]

  What it does
    1. Finds ScriptEngine.exe: -ScriptEngine, then Revu 21, then other Revu versions
       (newest first) under Program Files.
    2. Copies the PDF into OutDir and lets ScriptEngine open the COPY. The input
       PDF is never opened by the engine, never saved and never changed. The
       script checks the SHA-256 of the input before and after.
    3. Sends one script to ScriptEngine on standard input: Open, one
       MarkupGetExList for each page, Close(false) (do not save), exit.
       Commands are from the Bluebeam Script Reference. See references/bluebeam.md.
    4. Runs ScriptEngine as a child process with a watchdog (-TimeoutSec, default 120).
       On timeout it ends ONLY that child process, by its process id. It never
       touches Revu.exe or any other process.
    5. Saves the output as <name>-markups.txt in OutDir and prints the command
       that turns it into items:  python bluebeam_summary.py <name>-markups.txt

  Bluebeam has no script command for the Markup Summary file itself. The route
  reads the same markup properties through MarkupGetExList. To get the real
  summary file, export it from Revu by hand (Markups list > Summary > CSV or XML).
  bluebeam_summary.py reads that file too.

  Exit codes
    0 ok
    1 bad input (PDF missing, not .pdf, OutDir not usable)
    3 ScriptEngine.exe not found
    4 the Revu licence does not allow scripting (Revu eXtreme or Bluebeam Q needed)
    5 ScriptEngine failed or returned no markup data
    6 timeout: the child process was ended
  Windows PowerShell 5.1, no admin rights, ASCII only.
#>
param(
    [string]$Pdf,
    [string]$OutDir,
    [int]$TimeoutSec = 120,
    [string]$ScriptEngine,
    [int]$PageCount = 0,
    [switch]$OneBased,
    [switch]$PrintScript,
    [string]$EngineArgs = '',     # test hook: arguments for a stub engine
    [switch]$LibraryOnly          # test hook: define the functions, run nothing
)
Set-StrictMode -Version Latest

# Shared watched-process runner (a checked copy of scripts/lib/am-run-watched.ps1).
. (Join-Path $PSScriptRoot 'lib\am-run-watched.ps1')
$ErrorActionPreference = 'Stop'

$ManualHint = 'Export the summary from Revu by hand instead: open the PDF in Revu, open the Markups list, choose Summary, and save it as CSV or XML. Then run: python bluebeam_summary.py <file>. The skill reads that file.'

# Newest Revu first. Returns the full path or $null.
function Find-ScriptEngine([string]$Explicit) {
    if ($Explicit) {
        if (Test-Path -LiteralPath $Explicit -PathType Leaf) { return (Resolve-Path -LiteralPath $Explicit).Path }
        return $null
    }
    $roots = @()
    foreach ($pf in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($pf) { $roots += (Join-Path $pf 'Bluebeam Software\Bluebeam Revu') }
    }
    foreach ($root in $roots) {
        $rev21 = Join-Path $root '21\Revu\ScriptEngine.exe'
        if (Test-Path -LiteralPath $rev21 -PathType Leaf) { return $rev21 }
    }
    $found = @()
    foreach ($root in $roots) {
        if (-not (Test-Path -LiteralPath $root)) { continue }
        foreach ($d in @(Get-ChildItem -LiteralPath $root -Directory -ErrorAction SilentlyContinue)) {
            $exe = Join-Path $d.FullName 'Revu\ScriptEngine.exe'
            if (Test-Path -LiteralPath $exe -PathType Leaf) {
                $ver = 0
                [void][int]::TryParse(($d.Name -replace '[^0-9].*$', ''), [ref]$ver)
                $found += New-Object psobject -Property @{ Version = $ver; Path = $exe }
            }
        }
    }
    if ($found.Count -eq 0) { return $null }
    return (@($found | Sort-Object Version -Descending))[0].Path
}

# Bluebeam strings: the escape character is |. Forward slashes need no escape.
function ConvertTo-BbString([string]$Text) {
    $s = $Text.Replace('\', '/').Replace('|', '||').Replace('"', '|"')
    return '"' + $s + '"'
}

# The script text for ScriptEngine. One command for each line.
# PageIndex is 0-based unless -OneBased (the Script Reference says "Page Index" and
# its examples use both 0 and 1; see references/bluebeam.md, "Not verified").
function New-BluebeamScript([string]$PdfPath, [int]$Pages, [bool]$FirstIsOne) {
    $lines = New-Object System.Collections.Generic.List[string]
    [void]$lines.Add('Open(' + (ConvertTo-BbString $PdfPath) + ')')
    $first = 0
    if ($FirstIsOne) { $first = 1 }
    for ($i = 0; $i -lt $Pages; $i++) {
        [void]$lines.Add('MarkupGetExList(' + ($first + $i) + ')')
    }
    [void]$lines.Add('Close(false)')
    [void]$lines.Add('exit')
    return ($lines -join "`r`n") + "`r`n"
}

function New-PageCountScript([string]$PdfPath) {
    return ('Open(' + (ConvertTo-BbString $PdfPath) + ")`r`nPageCount()`r`nClose(false)`r`nexit`r`n")
}

# Run the engine with the script on standard input. Watchdog: end only the child
# that this function started (shared runner, scripts/lib/am-run-watched.ps1).
# Returns an object: ExitCode, Stdout, Stderr, TimedOut, Pid.
function Invoke-Engine([string]$Exe, [string]$ArgText, [string]$StdinText, [int]$Seconds) {
    $r = Invoke-CliWatched -Exe $Exe -ArgumentString $ArgText -TimeoutSec $Seconds -StdinText $StdinText
    return New-Object psobject -Property @{
        ExitCode = $r.ExitCode; Stdout = $r.Stdout; Stderr = $r.Stderr; TimedOut = $r.TimedOut; Pid = $r.ProcId
    }
}

function Test-LicenceBlock($Result) {
    $all = [string]$Result.Stdout + [string]$Result.Stderr
    return ($all -match 'subscription level' -or $all -match 'advanced scripting')
}

# First whole number on its own line of the output (the answer of PageCount()).
function Get-PageCountFromOutput([string]$Text) {
    foreach ($line in ($Text -split "`r?`n")) {
        $t = $line.Trim()
        if ($t -match '^\d+$') { return [int]$t }
    }
    return 0
}

if ($LibraryOnly) { return }

# ------------------------------------------------------------------ main
if (-not $Pdf -or -not $OutDir) {
    Write-Host 'Usage: bluebeam-summary.ps1 -Pdf <file.pdf> -OutDir <folder> [-TimeoutSec 120]'
    exit 1
}
if (-not (Test-Path -LiteralPath $Pdf -PathType Leaf) -or ([IO.Path]::GetExtension($Pdf)).ToLower() -ne '.pdf') {
    Write-Host "ERROR: not a PDF file: $Pdf"
    exit 1
}
$Pdf = (Resolve-Path -LiteralPath $Pdf).Path
if ($TimeoutSec -lt 5) { $TimeoutSec = 5 }
try {
    if (-not (Test-Path -LiteralPath $OutDir)) { New-Item -ItemType Directory -Path $OutDir -Force | Out-Null }
    $OutDir = (Resolve-Path -LiteralPath $OutDir).Path
} catch {
    Write-Host "ERROR: cannot use the output folder: $OutDir"
    exit 1
}

$engine = Find-ScriptEngine $ScriptEngine
if (-not $engine) {
    Write-Host 'ScriptEngine.exe was not found (Bluebeam Revu 21 or another version).'
    Write-Host $ManualHint
    exit 3
}
Write-Host "ScriptEngine: $engine"

$base = [IO.Path]::GetFileNameWithoutExtension($Pdf)
$work = Join-Path $OutDir ($base + '.bbwork.pdf')
$hashBefore = (Get-FileHash -LiteralPath $Pdf -Algorithm SHA256).Hash
Copy-Item -LiteralPath $Pdf -Destination $work -Force

$exit = 0
try {
    if ($PageCount -le 0) {
        $r = Invoke-Engine $engine $EngineArgs (New-PageCountScript $work) $TimeoutSec
        if ($r.TimedOut) {
            Write-Host "TIMEOUT after $TimeoutSec s. Ended only the ScriptEngine process that this script started (id $($r.Pid))."
            Write-Host $ManualHint
            $exit = 6
        } elseif (Test-LicenceBlock $r) {
            Write-Host 'The Revu licence does not allow scripting. ScriptEngine says:'
            Write-Host ($r.Stdout.Trim())
            Write-Host $ManualHint
            $exit = 4
        } else {
            $PageCount = Get-PageCountFromOutput $r.Stdout
            if ($PageCount -le 0) {
                Write-Host "ERROR: ScriptEngine gave no page count (exit code $($r.ExitCode))."
                if ($r.Stdout.Trim()) { Write-Host $r.Stdout.Trim() }
                if ($r.Stderr.Trim()) { Write-Host $r.Stderr.Trim() }
                Write-Host $ManualHint
                $exit = 5
            }
        }
    }
    if ($exit -eq 0) {
        $script = New-BluebeamScript $work $PageCount ([bool]$OneBased)
        if ($PrintScript) { Write-Host '--- script'; Write-Host $script; Write-Host '---' }
        $r = Invoke-Engine $engine $EngineArgs $script $TimeoutSec
        if ($r.TimedOut) {
            Write-Host "TIMEOUT after $TimeoutSec s. Ended only the ScriptEngine process that this script started (id $($r.Pid))."
            Write-Host $ManualHint
            $exit = 6
        } elseif (Test-LicenceBlock $r) {
            Write-Host 'The Revu licence does not allow scripting. ScriptEngine says:'
            Write-Host ($r.Stdout.Trim())
            Write-Host $ManualHint
            $exit = 4
        } elseif ($r.Stdout.IndexOf('{') -lt 0) {
            Write-Host "ERROR: ScriptEngine returned no markup data (exit code $($r.ExitCode))."
            if ($r.Stdout.Trim()) { Write-Host $r.Stdout.Trim() }
            if ($r.Stderr.Trim()) { Write-Host $r.Stderr.Trim() }
            Write-Host $ManualHint
            $exit = 5
        } else {
            $dump = Join-Path $OutDir ($base + '-markups.txt')
            [IO.File]::WriteAllText($dump, $r.Stdout, (New-Object System.Text.UTF8Encoding($false)))
            Write-Host "Saved: $dump ($PageCount page(s))"
            Write-Host "Next: python bluebeam_summary.py `"$dump`" --json `"$(Join-Path $OutDir ($base + '-summary.json'))`""
        }
    }
} finally {
    Remove-Item -LiteralPath $work -Force -ErrorAction SilentlyContinue
    $hashAfter = (Get-FileHash -LiteralPath $Pdf -Algorithm SHA256).Hash
    if ($hashAfter -ne $hashBefore) {
        Write-Host 'WARNING: the input PDF changed. This must not happen. Restore it from your backup.'
    } else {
        Write-Host 'Input PDF unchanged (SHA-256 checked).'
    }
}
exit $exit
