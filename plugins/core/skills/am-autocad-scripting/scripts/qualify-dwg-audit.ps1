<#
.SYNOPSIS
  Qualify the Phase 1 DWG audit on a real AutoCAD with one command (issue #188).

.DESCRIPTION
  1. Finds AutoCAD Core Console (accoreconsole.exe). It never starts acad.exe and uses no COM.
  2. Makes seeded.dwg and control.dwg in a NEW folder under %TEMP%.
  3. Records the SHA-256 of both DWG files.
  4. Runs acad-batch.ps1 -ToDxf (copies only).
  5. Runs dwg_audit_qualification.py: the audit on both DXF copies, the comparison, the SHA-256
     check. It writes result.json.
  The script ends only its own accoreconsole child, on timeout. Windows PowerShell 5.1. No admin.

  Exit codes: 0 PASS, 1 FAIL, 2 cannot run (no AutoCAD, no Python with ezdxf 1.4.5, bad folder).

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File qualify-dwg-audit.ps1 -AcadYear 2027
#>
[CmdletBinding()]
param(
    [int]$AcadYear = 0,
    [string]$AccoreConsolePath = '',
    [string]$PythonPath = '',
    [string]$OutputFolder = '',
    [string]$AutodeskFolder = '',
    [int]$TimeoutSec = 300,
    [switch]$LoadOnly
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# The dot-source below declares parameters with the same names, so keep the values first.
$opt = @{ Year = $AcadYear; Exe = $AccoreConsolePath; Python = $PythonPath; Out = $OutputFolder
    Base = $AutodeskFolder; Timeout = $TimeoutSec; LoadOnly = [bool]$LoadOnly }
. (Join-Path $PSScriptRoot 'acad-batch.ps1') -LoadOnly

function Get-FixtureScr {
    # .scr text that makes one fixture DWG from the blank start drawing of Core Console.
    param(
        [Parameter(Mandatory)][ValidateSet('ref', 'seeded', 'control')][string]$Kind,
        [Parameter(Mandatory)][string]$Dwg,
        [string]$RefDwg = '',
        [string]$VersionFile = ''
    )
    $common = @'
(setvar "CMDECHO" 0)
(defun amq:clean (/ ss i)
(setq ss (ssget "_X"))
(if ss (progn (setq i 0) (while (< i (sslength ss)) (entdel (ssname ss i)) (setq i (1+ i)))))
(repeat 3 (command "_.-PURGE" "_All" "*" "_No")))
(defun amq:layer (n)
(entmake (list '(0 . "LAYER") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbLayerTableRecord") (cons 2 n) '(70 . 0) '(62 . 7) '(6 . "Continuous"))))
(defun amq:line (lay y)
(entmake (list '(0 . "LINE") (cons 8 lay) (list 10 0.0 y 0.0) (list 11 1000.0 y 0.0))))
(defun amq:attdef (tag y)
(entmake (list '(0 . "ATTDEF") '(8 . "A-ANNO") (list 10 0.0 y 0.0) '(40 . 100.0) '(1 . "") (cons 3 tag) (cons 2 tag) '(70 . 0))))
(defun amq:attrib (tag val y)
(entmake (list '(0 . "ATTRIB") '(8 . "A-ANNO") (list 10 0.0 y 0.0) '(40 . 100.0) (cons 1 val) (cons 2 tag) '(70 . 0))))
(defun amq:block (name flags tags / y)
(entmake (list '(0 . "BLOCK") '(8 . "A-ANNO") (cons 2 name) (cons 70 flags) '(10 0.0 0.0 0.0)))
(amq:line "A-ANNO" 0.0)
(setq y 200.0)
(foreach tag tags (amq:attdef tag y) (setq y (+ y 200.0)))
(entmake '((0 . "ENDBLK") (8 . "A-ANNO"))))
(defun amq:title (drawn)
(amq:block "AMQ_TITLE" 2 '("SHEET" "DRAWN_BY"))
(entmake '((0 . "INSERT") (8 . "A-ANNO") (66 . 1) (2 . "AMQ_TITLE") (10 0.0 2000.0 0.0)))
(amq:attrib "SHEET" "S-101" 2200.0)
(amq:attrib "DRAWN_BY" drawn 2400.0)
(entmake '((0 . "SEQEND") (8 . "A-ANNO"))))
(amq:clean)
(setvar "INSUNITS" 4)
(setvar "MEASUREMENT" 1)
'@
    $body = New-Object System.Collections.Generic.List[string]
    foreach ($line in ($common -split "`r?`n")) { if ($line.Trim()) { $body.Add($line.Trim()) } }
    if ($VersionFile) {
        $body.Add('(setq amqf (open ' + (ConvertTo-LispString $VersionFile) + ' "w"))')
        $body.Add('(write-line (getvar "ACADVER") amqf)')
        $body.Add('(close amqf)')
    }
    if ($Kind -eq 'ref') {
        # Layer 0 only: other layers would appear in the host as "amq_ref|name".
        $body.Add('(amq:line "0" 0.0)')
    } else {
        $body.Add('(amq:layer "A-WALL")')
        $body.Add('(amq:layer "A-ANNO")')
        $body.Add('(amq:line "A-WALL" 1000.0)')
        if ($Kind -eq 'seeded') {
            $body.Add('(amq:layer "NonStandard")')
            $body.Add('(amq:line "NonStandard" 1500.0)')
            $body.Add('(amq:title "")')
            $body.Add('(amq:block "AMQ_UNUSED" 0 ''())')
            # "No path" keeps only the file name. Restore the user setting at once.
            $body.Add('(setq amqold (getvar "REFPATHTYPE"))')
            $body.Add('(setvar "REFPATHTYPE" 0)')
            $body.Add('(setvar "CLAYER" "A-WALL")')
            $body.Add('(command "_.-XREF" "_Attach" ' + (ConvertTo-LispString $RefDwg) + ' "0,0,0" "1" "1" "0")')
            $body.Add('(setvar "REFPATHTYPE" amqold)')
        } else {
            $body.Add('(amq:title "AM")')
        }
    }
    $body.Add('(command "_.SAVEAS" "2018" ' + (ConvertTo-LispString $Dwg) + ')')
    $body.Add('_.QUIT')
    $body.Add('_Y')
    return (($body -join "`r`n") + "`r`n")
}

function Find-QualPython {
    # A real Python 3 with ezdxf 1.4.5. Returns @{ Exe; Args } or $null.
    param([string]$Path = '')
    $candidates = @()
    if ($Path) { $candidates += , @($Path) }
    else { $candidates += , @('py', '-3'); $candidates += , @('python'); $candidates += , @('python3') }
    foreach ($c in $candidates) {
        $cmd = Get-Command $c[0] -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $cmd) { continue }
        $pre = @($c | Select-Object -Skip 1)
        $r = Invoke-CliWatched -Exe $cmd.Source -Arguments ($pre + @('-c', 'import ezdxf; print(ezdxf.__version__)')) -TimeoutSec 60
        if ($r.ExitCode -eq 0 -and $r.Stdout.Trim() -eq '1.4.5') { return @{ Exe = $cmd.Source; Args = $pre } }
    }
    return $null
}

function Invoke-Qualification {
    $exe = $opt.Exe
    if (-not $exe) { $exe = Find-AccoreConsole -Base $opt.Base -Year $opt.Year }
    if (-not $exe -or -not (Test-Path -LiteralPath $exe)) {
        $want = if ($opt.Year) { "AutoCAD $($opt.Year)" } else { 'AutoCAD' }
        Write-Host "FAIL: $want Core Console (accoreconsole.exe) was not found. Install AutoCAD or give -AccoreConsolePath."
        return 2
    }
    $py = Find-QualPython -Path $opt.Python
    if (-not $py) {
        Write-Host 'FAIL: Python with ezdxf 1.4.5 was not found. Run: py -3 -m pip install --user ezdxf==1.4.5'
        return 2
    }
    $run = $opt.Out
    if (-not $run) { $run = Join-Path ([IO.Path]::GetTempPath()) ('am-dwg-qualify-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 6)) }
    $run = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($run)
    if ((Test-Path -LiteralPath $run) -and (@(Get-ChildItem -LiteralPath $run -Force).Count -gt 0)) {
        Write-Host "FAIL: the output folder is not empty: $run"
        return 2
    }
    New-Item -ItemType Directory -Path $run -Force | Out-Null
    Write-Host "Run folder: $run"

    $refFolder = Join-Path $run 'ref'
    New-Item -ItemType Directory -Path $refFolder | Out-Null
    $ref = Join-Path $refFolder 'amq_ref.dwg'
    $versionFile = Join-Path $run 'acadver.txt'
    foreach ($kind in 'ref', 'seeded', 'control') {
        $dwg = if ($kind -eq 'ref') { $ref } else { Join-Path $run "$kind.dwg" }
        $scr = Join-Path $run "build-$kind.scr"
        $log = Join-Path $run "build-$kind.log"
        Write-ScrFile -Path $scr -Text (Get-FixtureScr -Kind $kind -Dwg $dwg -RefDwg $ref -VersionFile $versionFile)
        Write-Host "AutoCAD makes $kind.dwg ..."
        $r = Invoke-AcadChild -ExePath $exe -Arguments @('/s', (ConvertTo-ScrArg $scr), '/l', 'en-US') -LogPath $log -TimeoutSec $opt.Timeout
        if ($r.TimedOut -or -not (Test-Path -LiteralPath $dwg)) {
            $why = if ($r.TimedOut) { "timeout after $($opt.Timeout) s" } else { "no DWG, exit code $($r.ExitCode)" }
            Write-Host "FAIL: AutoCAD did not make $kind.dwg ($why). Read the log: $log"
            foreach ($p in @(Read-LogProblems $log) | Select-Object -First 5) { Write-Host "  $p" }
            return 1
        }
    }
    # The Xref target goes away: the seeded DWG now has a broken Xref. This file is our own.
    Remove-Item -LiteralPath $ref

    $before = @{}
    foreach ($kind in 'seeded', 'control') { $before[$kind] = (Get-FileHash -LiteralPath (Join-Path $run "$kind.dwg") -Algorithm SHA256).Hash }
    $beforeFile = Join-Path $run 'sha256-before.json'
    Write-Summary -Path $beforeFile -Summary $before

    # acad-batch.ps1 -ToDxf works on copies in a new folder.
    $InputDwg = @((Join-Path $run 'seeded.dwg'), (Join-Path $run 'control.dwg'))
    $InputFolder = ''
    $OutputFolder = Join-Path $run 'dxf'
    $AccoreConsolePath = $exe
    $TimeoutSec = $opt.Timeout
    $Approved = $true
    $CadAudit = $false
    $DxfVersion = '2018'
    $null = Invoke-Batch -Mode 'ToDxf'

    $acadVersion = 'unknown'
    if (Test-Path -LiteralPath $versionFile) { $acadVersion = ([IO.File]::ReadAllText($versionFile)).Trim() }
    $year = 'unknown'
    if ($exe -match 'AutoCAD\s+(\d{4})') { $year = $Matches[1] }
    $exeVersion = [string](Get-Item -LiteralPath $exe).VersionInfo.FileVersion
    if (-not $exeVersion) { $exeVersion = 'unknown' }
    $check = Join-Path $PSScriptRoot 'dwg_audit_qualification.py'
    $argv = $py.Args + @('-E', '-B', $check, $run, '--before', $beforeFile, '--acad-year', $year,
        '--acad-version', $acadVersion, '--accoreconsole-version', $exeVersion)
    $r = Invoke-CliWatched -Exe $py.Exe -Arguments $argv -TimeoutSec $opt.Timeout
    Write-Host $r.Stdout.TrimEnd()
    if ($r.Stderr.Trim()) { Write-Host $r.Stderr.TrimEnd() }
    if ($r.TimedOut) { Write-Host 'FAIL: the check timed out.'; return 1 }
    Write-Host "Result record: $(Join-Path $run 'result.json')"
    return $r.ExitCode
}

if ($opt.LoadOnly) { return }
try {
    $code = Invoke-Qualification
} catch {
    Write-Host "FAIL: $($_.Exception.Message)"
    $code = 2
}
exit $code
