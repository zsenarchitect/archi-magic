<#
.SYNOPSIS
  Qualify the AutoCAD edit command AMCADAPPLYREQUEST with one command (issue #188, Phase 2).

.DESCRIPTION
  1. Finds AutoCAD Core Console (accoreconsole.exe). It never starts acad.exe and uses no COM.
  2. Copies the plug-in DLL into a NEW run folder under %TEMP%. It installs nothing.
  3. Makes edit.dwg, a small drawing with one target for each kind of edit.
  4. Runs each case on its own copy: target list, Discard, Keep, Keep then Undo, and refusals.
  5. Runs dwg_edit_qualification.py. It checks the receipts, the results and each SHA-256.
  AutoCAD loads a plug-in only from a trusted folder. Each run adds the run folder to TRUSTEDPATHS
  before the load, and restores the old value directly after it. SECURELOAD does not change.
  A separate profile (/isolate) keeps the user profile out of this.
  The script ends only its own accoreconsole child, on timeout. Windows PowerShell 5.1. No admin.

  Exit codes: 0 PASS, 1 FAIL, 2 cannot run.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File qualify-dwg-edit.ps1 -PluginDll C:\work\ArchiMagic.AutoCAD.dll -AcadYear 2027
#>
[CmdletBinding()]
param(
    [string]$PluginDll = '',
    [int]$AcadYear = 0,
    [string]$AccoreConsolePath = '',
    [string]$PythonPath = '',
    [string]$OutputFolder = '',
    [int]$EditTimeoutSec = 300,
    [switch]$LoadOnly
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# The dot-source below declares parameters with the same names, so keep the values first.
$editOpt = @{ Dll = $PluginDll; Year = $AcadYear; Exe = $AccoreConsolePath; Python = $PythonPath; Out = $OutputFolder; Timeout = $EditTimeoutSec; LoadOnly = [bool]$LoadOnly }
. (Join-Path $PSScriptRoot 'qualify-dwg-audit.ps1') -LoadOnly

function Get-EditFixtureScr {
    # The seeded audit drawing plus one target for each remaining kind of edit.
    param([Parameter(Mandatory)][string]$Dwg, [Parameter(Mandatory)][string]$RefDwg, [string]$VersionFile = '')
    $extra = @(
        '(amq:layer "AMQ_RENAME")'
        '(amq:line "AMQ_RENAME" 1700.0)'
        '(amq:layer "AMQ_EMPTY")'
        '(entmake ''((0 . "BLOCK") (8 . "0") (2 . "AMQ_VOID") (70 . 0) (10 0.0 0.0 0.0)))'
        '(entmake ''((0 . "ENDBLK") (8 . "0")))'
        '(entmake ''((0 . "DIMSTYLE") (100 . "AcDbSymbolTableRecord") (100 . "AcDbDimStyleTableRecord") (2 . "AMQ_DIM") (70 . 0)))'
        '(entmake ''((0 . "TEXT") (8 . "A-ANNO") (10 0.0 3000.0 0.0) (40 . 100.0) (1 . "")))'
    )
    $seeded = Get-FixtureScr -Kind seeded -Dwg $Dwg -RefDwg $RefDwg -VersionFile $VersionFile
    $save = '(command "_.SAVEAS"'
    return $seeded.Replace($save, (($extra -join "`r`n") + "`r`n" + $save))
}

function Get-LoadScr {
    # Loads the plug-in. The old TRUSTEDPATHS value comes back directly after the load.
    param([Parameter(Mandatory)][string]$Dll)
    $folder = ($Dll -replace '[\\/][^\\/]+$', '') -replace '\\', '\\'
    return @(
        '(setq amqtp (getvar "TRUSTEDPATHS"))'
        ('(setvar "TRUSTEDPATHS" (if (= amqtp "") "{0}" (strcat amqtp ";{0}")))' -f $folder)
        ('(command "_.NETLOAD" {0})' -f (ConvertTo-LispString $Dll))
        '(setvar "TRUSTEDPATHS" amqtp)'
    )
}

function Get-StateLisp {
    # Writes what the open drawing holds now. The check compares it for Discard and Undo.
    param([Parameter(Mandatory)][string]$Path)
    return @(
        ('(setq amqs (open {0} "w"))' -f (ConvertTo-LispString $Path))
        '(write-line (strcat "dbmod=" (itoa (getvar "DBMOD"))) amqs)'
        '(foreach n (list "AMQ_RENAME" "AMQ_RENAMED" "AMQ_EMPTY") (write-line (strcat "layer " n "=" (if (tblsearch "LAYER" n) "1" "0")) amqs))'
        '(write-line (strcat "block AMQ_VOID=" (if (tblsearch "BLOCK" "AMQ_VOID") "1" "0")) amqs)'
        '(write-line (strcat "dimstyle AMQ_DIM=" (if (tblsearch "DIMSTYLE" "AMQ_DIM") "1" "0")) amqs)'
        '(write-line (strcat "xref path=" (cdr (assoc 1 (tblsearch "BLOCK" "amq_ref")))) amqs)'
        '(setq amqn (ssget "_X" (list (cons 0 "LINE") (cons 8 "NonStandard"))))'
        '(write-line (strcat "lines NonStandard=" (itoa (if amqn (sslength amqn) 0))) amqs)'
        '(close amqs)'
    )
}

function Get-EditCases {
    # Name, request file, script lines after the load. "apply" answers the two questions.
    return @(
        @{ Name = 'discard'; Request = 'good'; Answers = @('_Trial', '_Discard'); Dirty = $false; Undo = $false; SaveAs = $false }
        @{ Name = 'keep'; Request = 'good'; Answers = @('_Trial', '_Keep'); Dirty = $false; Undo = $false; SaveAs = $true }
        @{ Name = 'undo'; Request = 'good'; Answers = @('_Trial', '_Keep'); Dirty = $false; Undo = $true; SaveAs = $false }
        @{ Name = 'cancel'; Request = 'good'; Answers = @('_Cancel'); Dirty = $false; Undo = $false; SaveAs = $false }
        @{ Name = 'refuse-hash'; Request = 'bad-hash'; Answers = @(); Dirty = $false; Undo = $false; SaveAs = $false }
        @{ Name = 'refuse-old-value'; Request = 'bad-before'; Answers = @(); Dirty = $false; Undo = $false; SaveAs = $false }
        @{ Name = 'refuse-escape'; Request = 'bad-path'; Answers = @(); Dirty = $false; Undo = $false; SaveAs = $false }
        @{ Name = 'refuse-dirty'; Request = 'good'; Answers = @(); Dirty = $true; Undo = $false; SaveAs = $false }
    )
}

function Get-CaseScr {
    param([Parameter(Mandatory)]$Case, [Parameter(Mandatory)][string]$Dll, [Parameter(Mandatory)][string]$Folder)
    $l = @(Get-LoadScr -Dll $Dll)
    if ($Case.Dirty) { $l += '(entmake ''((0 . "LINE") (8 . "0") (10 0.0 0.0 0.0) (11 1.0 0.0 0.0)))' }
    $l += '_.AMCADAPPLYREQUEST'
    $l += ((Join-Path $Folder 'request.json') -replace '\\', '/')
    $l += $Case.Answers
    if ($Case.Undo) { $l += '_.U' }
    $l += @(Get-StateLisp -Path (Join-Path $Folder 'state.txt'))
    if ($Case.SaveAs) { $l += '(command "_.SAVEAS" "2018" ' + (ConvertTo-LispString (Join-Path $Folder 'kept.dwg')) + ')' }
    $l += @('_.QUIT', '_Y')
    return (($l -join "`r`n") + "`r`n")
}

function Invoke-EditScript {
    # Runs one script in Core Console with a separate profile. Returns '' or the problem.
    param([string]$Exe, [string]$Dwg, [string]$ScrText, [string]$Folder, [string]$Tag, [string]$ProfileFolder)
    $scr = Join-Path $Folder "$Tag.scr"
    $log = Join-Path $Folder "$Tag.log"
    Write-ScrFile -Path $scr -Text $ScrText
    $argv = @()
    if ($Dwg) { $argv += @('/i', (ConvertTo-ScrArg $Dwg)) }
    $argv += @('/s', (ConvertTo-ScrArg $scr), '/l', 'en-US')
    if ($ProfileFolder) { $argv += @('/isolate', 'amqedit', (ConvertTo-ScrArg $ProfileFolder)) }
    $r = Invoke-AcadChild -ExePath $Exe -Arguments $argv -LogPath $log -TimeoutSec $editOpt.Timeout
    if ($r.TimedOut) { return "timeout after $($editOpt.Timeout) s, log $log" }
    return ''
}

function Invoke-EditQualification {
    if (-not $editOpt.Dll -or -not (Test-Path -LiteralPath $editOpt.Dll)) {
        Write-Host 'FAIL: give -PluginDll, the built ArchiMagic.AutoCAD.dll. Read references/dwg-edit.md.'
        return 2
    }
    $exe = $editOpt.Exe
    if (-not $exe) { $exe = Find-AccoreConsole -Year $editOpt.Year }
    if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { Write-Host 'FAIL: AutoCAD Core Console (accoreconsole.exe) was not found.'; return 2 }
    $py = Find-QualPython -Path $editOpt.Python
    if (-not $py) { Write-Host 'FAIL: Python with ezdxf 1.4.5 was not found. Run: py -3 -m pip install --user ezdxf==1.4.5'; return 2 }
    $run = $editOpt.Out
    if (-not $run) { $run = Join-Path ([IO.Path]::GetTempPath()) ('am-dwg-edit-' + (Get-Date -Format 'yyyyMMdd-HHmmss')) }
    $run = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($run)
    if ((Test-Path -LiteralPath $run) -and (@(Get-ChildItem -LiteralPath $run -Force).Count -gt 0)) { Write-Host "FAIL: the output folder is not empty: $run"; return 2 }
    $null = New-Item -ItemType Directory -Path $run -Force
    # A long path in its true case: the plug-in compares it with the path that Windows reports.
    $run = (Get-Item -LiteralPath $run).FullName
    if ($run -match '\s|~') { Write-Host "FAIL: the run folder must have no space and no short name (~). Give -OutputFolder: $run"; return 2 }
    Write-Host "Run folder: $run"
    $profileFolder = Join-Path $run 'profile'
    $plugin = Join-Path $run 'plugin'
    $null = New-Item -ItemType Directory -Path $profileFolder, $plugin, (Join-Path $run 'ref'), (Join-Path $run 'cases')
    $dll = Join-Path $plugin 'ArchiMagic.AutoCAD.dll'
    Copy-Item -LiteralPath $editOpt.Dll -Destination $dll
    # A downloaded file carries a web mark that stops the load. This is our own copy.
    Unblock-File -LiteralPath $dll

    $ref = Join-Path $run 'ref\amq_ref.dwg'
    $edit = Join-Path $run 'edit.dwg'
    $versionFile = Join-Path $run 'acadver.txt'
    $why = Invoke-EditScript -Exe $exe -Folder $run -Tag 'build-ref' -ScrText (Get-FixtureScr -Kind ref -Dwg $ref -VersionFile $versionFile)
    if (-not $why) { $why = Invoke-EditScript -Exe $exe -Folder $run -Tag 'build-edit' -ScrText (Get-EditFixtureScr -Dwg $edit -RefDwg $ref) }
    if ($why -or -not (Test-Path -LiteralPath $edit)) { Write-Host "FAIL: AutoCAD did not make the test drawing. $why"; return 1 }

    $check = Join-Path $PSScriptRoot 'dwg_edit_qualification.py'
    $targets = Join-Path $run 'targets.json'
    $scr = (@(Get-LoadScr -Dll $dll) + @('_.AMCADTARGETS', ($targets -replace '\\', '/'), '_.QUIT', '_Y')) -join "`r`n"
    $why = Invoke-EditScript -Exe $exe -Dwg $edit -Folder $run -Tag 'targets' -ProfileFolder $profileFolder -ScrText ($scr + "`r`n")
    if ($why -or -not (Test-Path -LiteralPath $targets)) { Write-Host "FAIL: AMCADTARGETS wrote no target list. $why Read the log: $(Join-Path $run 'targets.log')"; return 1 }
    $r = Invoke-CliWatched -Exe $py.Exe -Arguments ($py.Args + @('-E', '-B', $check, 'prepare', $run)) -TimeoutSec 60
    if ($r.ExitCode -ne 0) { Write-Host "FAIL: no request. $($r.Stderr.Trim())"; return 1 }

    foreach ($case in Get-EditCases) {
        # Each case folder has the same relative Xref layout as the run folder.
        $folder = Join-Path (Join-Path $run 'cases') $case.Name
        $null = New-Item -ItemType Directory -Path (Join-Path $folder 'ref')
        Copy-Item -LiteralPath $edit -Destination (Join-Path $folder 'edit.dwg')
        Copy-Item -LiteralPath $ref -Destination (Join-Path $folder 'ref\amq_ref.dwg')
        Copy-Item -LiteralPath (Join-Path $run "request-$($case.Request).json") -Destination (Join-Path $folder 'request.json')
        Write-Host "Case $($case.Name) ..."
        $why = Invoke-EditScript -Exe $exe -Dwg (Join-Path $folder 'edit.dwg') -Folder $folder -Tag 'run' -ProfileFolder $profileFolder `
            -ScrText (Get-CaseScr -Case $case -Dll $dll -Folder $folder)
        if ($why) { Write-Host "  $why" }
    }
    $kept = Join-Path $run 'cases\keep\kept.dwg'
    if (Test-Path -LiteralPath $kept) {
        $null = Invoke-EditScript -Exe $exe -Dwg $kept -Folder (Join-Path $run 'cases\keep') -Tag 'todxf' `
            -ScrText (New-ScrText -Mode ToDxf -OutFile (Join-Path $run 'cases\keep\kept.dxf'))
    }

    $acadVersion = if (Test-Path -LiteralPath $versionFile) { ([IO.File]::ReadAllText($versionFile)).Trim() } else { 'unknown' }
    $r = Invoke-CliWatched -Exe $py.Exe -Arguments ($py.Args + @('-E', '-B', $check, 'check', $run, '--acad-version', $acadVersion)) -TimeoutSec 120
    Write-Host $r.Stdout.TrimEnd()
    if ($r.Stderr.Trim()) { Write-Host $r.Stderr.TrimEnd() }
    Write-Host "Result record: $(Join-Path $run 'result.json')"
    return $r.ExitCode
}

if ($editOpt.LoadOnly) { return }
try { $code = Invoke-EditQualification } catch { Write-Host "FAIL: $($_.Exception.Message)"; $code = 2 }
exit $code
