<#
.SYNOPSIS
  Batch work on DWG files with AutoCAD Core Console (accoreconsole.exe). Windows PowerShell 5.1.

.DESCRIPTION
  Every input DWG is copied into a NEW output folder first. accoreconsole runs on the copy only.
  The source DWG and its xref files are never opened for write. Each run is a child process with a
  watchdog (-TimeoutSec). On timeout the script ends only that accoreconsole child, never acad.exe.
  The script writes a JSON summary (acad-batch-summary.json) into the output folder.

  Modes (give exactly one):
    -Inventory   Minimal read-only inventory of the copy: layers, blocks with counts, xrefs with
                 found/missing state, layouts, units, extents. No save.
    -AuditPurge  AUDIT and PURGE on the copy, then QSAVE the copy. Reads back with an inventory.
    -ToDxf       Write a DXF from the copy. With -CadAudit, run am-model-health dwg_cad_audit.py
                 on the DXF (needs a real Python: py -3).
    -PlotPdf     Plot Model space of the copy to PDF. NOT VERIFIED (prompt order differs by version).

  Write modes (-AuditPurge, -ToDxf, -PlotPdf) only print the plan until you add -Approved.

.EXAMPLE
  .\acad-batch.ps1 -InputFolder C:\work\dwgs -OutputFolder C:\work\dwgs-out -Inventory
  .\acad-batch.ps1 -InputDwg a.dwg,b.dwg -OutputFolder C:\work\out -AuditPurge -Approved
#>
[CmdletBinding()]
param(
    [string[]]$InputDwg = @(),
    [string]$InputFolder = '',
    [string]$OutputFolder = '',
    [switch]$Inventory,
    [switch]$AuditPurge,
    [switch]$ToDxf,
    [switch]$PlotPdf,
    [switch]$CadAudit,
    [switch]$Approved,
    [int]$TimeoutSec = 300,
    [string]$AccoreConsolePath = '',
    [string]$DxfVersion = '2018',
    [string]$PlotPaper = 'ISO A3 (420.00 x 297.00 MM)',
    [switch]$LoadOnly
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Shared watched-process runner (a checked copy of scripts/lib/am-run-watched.ps1).
. (Join-Path $PSScriptRoot 'lib\am-run-watched.ps1')

function Find-AccoreConsole {
    # Newest AutoCAD year first, or only -Year when it is not 0. -Base is a test hook.
    param([string]$Base = '', [int]$Year = 0)
    if (-not $Base) { $Base = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Autodesk' }
    if (-not (Test-Path -LiteralPath $Base)) { return $null }
    $found = @()
    foreach ($d in @(Get-ChildItem -LiteralPath $Base -Directory -ErrorAction SilentlyContinue)) {
        if ($d.Name -match '^AutoCAD\s+(\d{4})' -and ($Year -eq 0 -or [int]$Matches[1] -eq $Year)) {
            $exe = Join-Path $d.FullName 'accoreconsole.exe'
            if (Test-Path -LiteralPath $exe) { $found += [pscustomobject]@{ Year = [int]$Matches[1]; Path = $exe } }
        }
    }
    if ($found.Count -eq 0) { return $null }
    return ($found | Sort-Object Year -Descending | Select-Object -First 1).Path
}

function ConvertTo-ScrArg {
    # One argument for a .scr line or the accoreconsole command line: forward slashes, double quotes.
    param([Parameter(Mandatory)][string]$Path)
    if ($Path.Contains('"')) { throw "A path cannot contain a double quote: $Path" }
    return '"' + ($Path -replace '\\', '/') + '"'
}

function ConvertTo-LispString {
    param([Parameter(Mandatory)][string]$Text)
    if ($Text.Contains('"')) { throw "A path cannot contain a double quote: $Text" }
    return '"' + ($Text -replace '\\', '/') + '"'
}

function Get-InventoryLisp {
    param([string]$OutJson, [string]$SrcDir, [string]$SrcName)
    $lisp = @'
(defun am:esc (s / out i c)
  (setq out "" i 1)
  (while (<= i (strlen s))
    (setq c (substr s i 1))
    (cond ((= c "\"") (setq out (strcat out "\\\"")))
          ((= c "\\") (setq out (strcat out "\\\\")))
          ((< (ascii c) 32) (setq out (strcat out " ")))
          (T (setq out (strcat out c))))
    (setq i (1+ i)))
  out)
(defun am:q (s) (strcat "\"" (am:esc (if s s "")) "\""))
(defun am:join (l / out)
  (setq out "")
  (foreach x l (setq out (if (= out "") x (strcat out "," x))))
  out)
(defun am:bool (b) (if b "true" "false"))
(defun am:num (x) (rtos x 2 4))
(defun am:base (p / i)
  (setq i (strlen p))
  (while (and (> i 0) (not (member (substr p i 1) '("/" "\\")))) (setq i (1- i)))
  (substr p (1+ i)))
(defun am:found (p sd)
  (if (or (findfile p) (findfile (strcat sd p)) (findfile (strcat sd (am:base p)))) T nil))
(defun am:layers (/ r out f)
  (setq r (tblnext "LAYER" T) out nil)
  (while r
    (setq f (cdr (assoc 70 r)))
    (setq out (cons (strcat "{\"name\":" (am:q (cdr (assoc 2 r)))
                            ",\"color\":" (itoa (cdr (assoc 62 r)))
                            ",\"frozen\":" (am:bool (/= 0 (logand 1 f)))
                            ",\"locked\":" (am:bool (/= 0 (logand 4 f))) "}") out))
    (setq r (tblnext "LAYER")))
  (reverse out))
(defun am:counts (/ ss i nm cell counts)
  (setq counts nil ss (ssget "_X" '((0 . "INSERT"))))
  (if ss
    (progn
      (setq i 0)
      (while (< i (sslength ss))
        (setq nm (cdr (assoc 2 (entget (ssname ss i)))))
        (setq cell (assoc nm counts))
        (if cell
          (setq counts (subst (cons nm (1+ (cdr cell))) cell counts))
          (setq counts (cons (cons nm 1) counts)))
        (setq i (1+ i)))))
  counts)
(defun am:blocks (sd / r nm f p counts cell n blocks xrefs anon)
  (setq counts (am:counts) blocks nil xrefs nil anon 0)
  (setq r (tblnext "BLOCK" T))
  (while r
    (setq nm (cdr (assoc 2 r)) f (cdr (assoc 70 r)) p (cdr (assoc 1 r)))
    (setq cell (assoc nm counts))
    (setq n (if cell (cdr cell) 0))
    (cond
      ((/= 0 (logand f 4))
       (setq xrefs (cons (strcat "{\"name\":" (am:q nm) ",\"path\":" (am:q p)
                                 ",\"overlay\":" (am:bool (/= 0 (logand f 8)))
                                 ",\"found\":" (am:bool (am:found (if p p "") sd))
                                 ",\"inserts\":" (itoa n) "}") xrefs)))
      ((= (substr nm 1 1) "*") (setq anon (1+ anon)))
      (T (setq blocks (cons (strcat "{\"name\":" (am:q nm) ",\"count\":" (itoa n) "}") blocks))))
    (setq r (tblnext "BLOCK")))
  (list (reverse blocks) (reverse xrefs) anon))
(defun am:layouts (/ l out)
  (setq l (vl-catch-all-apply 'layoutlist nil) out nil)
  (if (and l (not (vl-catch-all-error-p l)))
    (foreach x l (setq out (cons (am:q x) out))))
  (reverse out))
(defun am:pt (p) (if p (strcat "[" (am:num (car p)) "," (am:num (cadr p)) "]") "null"))
(defun am:run (out sd src / b f)
  (vl-catch-all-apply 'command (list "_.ZOOM" "_E"))
  (setq b (am:blocks sd))
  (setq f (open out "w"))
  (write-line "{" f)
  (write-line (strcat "\"source\":" (am:q src) ",") f)
  (write-line (strcat "\"insunits\":" (itoa (getvar "INSUNITS")) ",\"lunits\":" (itoa (getvar "LUNITS")) ",\"measurement\":" (itoa (getvar "MEASUREMENT")) ",") f)
  (write-line (strcat "\"extmin\":" (am:pt (getvar "EXTMIN")) ",\"extmax\":" (am:pt (getvar "EXTMAX")) ",") f)
  (write-line (strcat "\"layers\":[" (am:join (am:layers)) "],") f)
  (write-line (strcat "\"blocks\":[" (am:join (car b)) "],") f)
  (write-line (strcat "\"xrefs\":[" (am:join (cadr b)) "],") f)
  (write-line (strcat "\"layouts\":[" (am:join (am:layouts)) "],") f)
  (write-line (strcat "\"anonymous_blocks\":" (itoa (caddr b))) f)
  (write-line "}" f)
  (close f)
  (princ))
'@
    $call = '(am:run {0} {1} {2})' -f (ConvertTo-LispString $OutJson), (ConvertTo-LispString ($SrcDir.TrimEnd('\', '/') + '/')), (ConvertTo-LispString $SrcName)
    # Drop blank lines and indentation so the .scr stays short. Open parentheses continue on the next line.
    $lines = @(($lisp -split "`r?`n") | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
    return (($lines + $call) -join "`r`n")
}

function New-ScrText {
    param(
        [Parameter(Mandatory)][ValidateSet('Inventory', 'AuditPurge', 'ToDxf', 'PlotPdf')][string]$Mode,
        [string]$OutJson = '',
        [string]$SrcDir = '',
        [string]$SrcName = '',
        [string]$OutFile = '',
        [string]$DxfVersion = '2018',
        [string]$PlotPaper = ''
    )
    $l = New-Object System.Collections.Generic.List[string]
    switch ($Mode) {
        'Inventory' {
            $l.Add((Get-InventoryLisp -OutJson $OutJson -SrcDir $SrcDir -SrcName $SrcName))
            $l.Add('_.QUIT'); $l.Add('_Y')
        }
        'AuditPurge' {
            $l.Add('_.AUDIT'); $l.Add('_Y')
            foreach ($i in 1..3) { $l.Add('_.-PURGE'); $l.Add('_All'); $l.Add('*'); $l.Add('_No') }
            $l.Add('_.-PURGE'); $l.Add('_Regapps'); $l.Add('*'); $l.Add('_No')
            $l.Add('_.QSAVE'); $l.Add('_.QUIT')
        }
        'ToDxf' {
            # DXFOUT never changes the open drawing. Prompt order: file name, then Version, then the version name.
            $l.Add('_.DXFOUT'); $l.Add((ConvertTo-ScrArg $OutFile)); $l.Add('_Version'); $l.Add($DxfVersion); $l.Add('16')
            $l.Add('_.QUIT'); $l.Add('_Y')
        }
        'PlotPdf' {
            $l.Add('_.-PLOT'); $l.Add('_Yes'); $l.Add('Model'); $l.Add('"DWG To PDF.pc3"'); $l.Add('"' + $PlotPaper + '"')
            $l.Add('_Millimeters'); $l.Add('_Landscape'); $l.Add('_No'); $l.Add('_Extents'); $l.Add('_Fit'); $l.Add('_Center')
            $l.Add('_Yes'); $l.Add('monochrome.ctb'); $l.Add('_Yes'); $l.Add('_As displayed'); $l.Add('_No'); $l.Add('_No')
            $l.Add((ConvertTo-ScrArg $OutFile)); $l.Add('_No'); $l.Add('_Yes')
            $l.Add('_.QUIT'); $l.Add('_Y')
        }
    }
    return (($l -join "`r`n") + "`r`n")
}

function Write-ScrFile {
    # .scr files are read in the ANSI code page. Never UTF-8 with BOM.
    param([string]$Path, [string]$Text)
    [IO.File]::WriteAllText($Path, $Text, [Text.Encoding]::Default)
}

function Copy-InputToOutput {
    # Copies the source into the output folder. Never overwrites. Returns the copy path.
    param([string]$Source, [string]$OutDir)
    $base = [IO.Path]::GetFileNameWithoutExtension($Source)
    $dest = Join-Path $OutDir ($base + '.dwg')
    $n = 1
    while (Test-Path -LiteralPath $dest) { $n++; $dest = Join-Path $OutDir ('{0}_{1}.dwg' -f $base, $n) }
    Copy-Item -LiteralPath $Source -Destination $dest
    return $dest
}

function Test-OutputFolder {
    # Returns a problem text, or '' when the folder is safe: new or empty, and not a source folder.
    param([string]$OutDir, [string[]]$SourceFiles)
    $full = [IO.Path]::GetFullPath($OutDir).TrimEnd('\')
    foreach ($s in $SourceFiles) {
        $sd = [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($s)).TrimEnd('\')
        if ($sd -ieq $full) { return "The output folder is the folder of a source DWG: $sd" }
    }
    if ((Test-Path -LiteralPath $OutDir) -and (@(Get-ChildItem -LiteralPath $OutDir -Force).Count -gt 0)) {
        return "The output folder is not empty: $full. Use a new folder."
    }
    return ''
}

function Invoke-AcadChild {
    # Runs one child process with a watchdog. On timeout, ends that child tree only.
    param([string]$ExePath, [string[]]$Arguments, [string]$LogPath, [int]$TimeoutSec = 300)
    # AutoCAD writes an ErrorReports folder in its start folder. Keep it beside the log.
    $r = Invoke-CliWatched -Exe $ExePath -ArgumentString (@($Arguments) -join ' ') -TimeoutSec $TimeoutSec -StdoutFile $LogPath `
        -WorkingDirectory ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($LogPath)))
    $code = $null
    if (-not $r.TimedOut) { $code = $r.ExitCode }
    return [pscustomobject]@{ ExitCode = $code; TimedOut = $r.TimedOut; Seconds = $r.ElapsedSec; LogPath = $LogPath; Pid = $r.ProcId }
}

function Read-LogProblems {
    # accoreconsole writes UTF-16 to a redirected stdout. Read both encodings.
    param([string]$LogPath)
    if (-not (Test-Path -LiteralPath $LogPath)) { return @('No log file.') }
    $bytes = [IO.File]::ReadAllBytes($LogPath)
    $text = ''
    if ($bytes.Length -ge 2 -and (($bytes[0] -eq 0xFF -and $bytes[1] -eq 0xFE) -or ($bytes.Length -gt 3 -and $bytes[1] -eq 0))) {
        $text = [Text.Encoding]::Unicode.GetString($bytes)
    } else { $text = [Text.Encoding]::Default.GetString($bytes) }
    $out = @()
    foreach ($line in ($text -split "`r?`n")) {
        if ($line -match 'FATAL ERROR|MessageBox|\*Invalid\*|; error:|Unable to|Cannot ') { $out += $line.Trim() }
    }
    return $out
}

function Invoke-AcadScript {
    param([string]$Exe, [string]$Dwg, [string]$ScrText, [string]$Tag, [string]$OutDir, [int]$TimeoutSec)
    $scr = Join-Path $OutDir ('{0}.{1}.scr' -f [IO.Path]::GetFileNameWithoutExtension($Dwg), $Tag)
    $log = Join-Path $OutDir ('{0}.{1}.log' -f [IO.Path]::GetFileNameWithoutExtension($Dwg), $Tag)
    Write-ScrFile -Path $scr -Text $ScrText
    $argv = @('/i', (ConvertTo-ScrArg $Dwg), '/s', (ConvertTo-ScrArg $scr), '/l', 'en-US')
    $r = Invoke-AcadChild -ExePath $Exe -Arguments $argv -LogPath $log -TimeoutSec $TimeoutSec
    $r | Add-Member -NotePropertyName Problems -NotePropertyValue @(Read-LogProblems $log)
    $r | Add-Member -NotePropertyName ScrPath -NotePropertyValue $scr
    return $r
}

function Read-InventoryJson {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    try { return ([IO.File]::ReadAllText($Path, [Text.Encoding]::Default) | ConvertFrom-Json) } catch { return $null }
}

function Write-Summary {
    param([string]$Path, $Summary)
    $json = $Summary | ConvertTo-Json -Depth 8
    [IO.File]::WriteAllText($Path, $json, (New-Object Text.UTF8Encoding $false))
}

function Get-SourceStamp {
    param([string]$Path)
    $i = Get-Item -LiteralPath $Path
    return '{0}|{1}' -f $i.Length, $i.LastWriteTimeUtc.Ticks
}

function Resolve-Inputs {
    param([string[]]$Files, [string]$Folder)
    $out = @()
    foreach ($f in $Files) { if ($f) { $out += (Resolve-Path -LiteralPath $f).Path } }
    if ($Folder) { foreach ($i in @(Get-ChildItem -LiteralPath $Folder -Filter *.dwg -File)) { $out += $i.FullName } }
    return @($out | Select-Object -Unique)
}

function Invoke-Batch {
    param([string]$Mode)
    $inputs = @(Resolve-Inputs -Files $InputDwg -Folder $InputFolder)
    if ($inputs.Count -eq 0) { throw 'No input DWG. Use -InputDwg or -InputFolder.' }
    foreach ($i in $inputs) { if ([IO.Path]::GetExtension($i) -ine '.dwg') { throw "Not a DWG file: $i" } }
    if (-not $OutputFolder) { throw 'Give -OutputFolder (a new folder).' }
    $bad = Test-OutputFolder -OutDir $OutputFolder -SourceFiles $inputs
    if ($bad) { throw $bad }
    $exe = $AccoreConsolePath
    if (-not $exe) { $exe = Find-AccoreConsole }
    if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { throw 'accoreconsole.exe not found. Install AutoCAD or give -AccoreConsolePath.' }
    $isWrite = $Mode -ne 'Inventory'
    if ($isWrite -and -not $Approved) {
        Write-Host "PLAN ($Mode): nothing was run. Add -Approved after the user agrees."
        Write-Host "  accoreconsole: $exe"
        Write-Host "  output folder (new): $OutputFolder"
        foreach ($i in $inputs) { Write-Host "  copy then $Mode : $i" }
        return $null
    }
    New-Item -ItemType Directory -Path $OutputFolder -Force | Out-Null
    $items = @()
    foreach ($src in $inputs) {
        $stamp = Get-SourceStamp $src
        $copy = Copy-InputToOutput -Source $src -OutDir $OutputFolder
        $base = [IO.Path]::GetFileNameWithoutExtension($copy)
        $item = [ordered]@{ source = $src; copy = $copy; status = 'ok'; runs = @(); outputs = @(); problems = @() }
        $runs = @()
        $srcDir = [IO.Path]::GetDirectoryName($src)
        $srcName = [IO.Path]::GetFileName($src)
        $invBefore = Join-Path $OutputFolder ($base + '.inventory.json')
        switch ($Mode) {
            'Inventory' {
                $r = Invoke-AcadScript -Exe $exe -Dwg $copy -Tag 'inventory' -OutDir $OutputFolder -TimeoutSec $TimeoutSec `
                    -ScrText (New-ScrText -Mode Inventory -OutJson $invBefore -SrcDir $srcDir -SrcName $srcName)
                $runs += $r
                $inv = Read-InventoryJson $invBefore
                if ($null -eq $inv) { $item.problems += 'Inventory JSON is missing or not valid.' } else { $item.outputs += $invBefore; $item['inventory'] = $inv }
            }
            'AuditPurge' {
                $before = Join-Path $OutputFolder ($base + '.before.json')
                $after = Join-Path $OutputFolder ($base + '.after.json')
                $runs += Invoke-AcadScript -Exe $exe -Dwg $copy -Tag 'before' -OutDir $OutputFolder -TimeoutSec $TimeoutSec `
                    -ScrText (New-ScrText -Mode Inventory -OutJson $before -SrcDir $srcDir -SrcName $srcName)
                if (-not $runs[-1].TimedOut) {
                    $runs += Invoke-AcadScript -Exe $exe -Dwg $copy -Tag 'auditpurge' -OutDir $OutputFolder -TimeoutSec $TimeoutSec -ScrText (New-ScrText -Mode AuditPurge)
                }
                if (-not $runs[-1].TimedOut) {
                    $runs += Invoke-AcadScript -Exe $exe -Dwg $copy -Tag 'after' -OutDir $OutputFolder -TimeoutSec $TimeoutSec `
                        -ScrText (New-ScrText -Mode Inventory -OutJson $after -SrcDir $srcDir -SrcName $srcName)
                }
                $b = Read-InventoryJson $before; $a = Read-InventoryJson $after
                if ($null -eq $b -or $null -eq $a) { $item.problems += 'Read-back inventory is missing. The purge result is not verified.' }
                else {
                    $item.outputs += @($before, $after)
                    $item['readback'] = [ordered]@{ layers_before = @($b.layers).Count; layers_after = @($a.layers).Count; blocks_before = @($b.blocks).Count; blocks_after = @($a.blocks).Count }
                }
            }
            'ToDxf' {
                $dxf = Join-Path $OutputFolder ($base + '.dxf')
                $runs += Invoke-AcadScript -Exe $exe -Dwg $copy -Tag 'todxf' -OutDir $OutputFolder -TimeoutSec $TimeoutSec `
                    -ScrText (New-ScrText -Mode ToDxf -OutFile $dxf -DxfVersion $DxfVersion)
                if ((Test-Path -LiteralPath $dxf) -and (Get-Item -LiteralPath $dxf).Length -gt 0) {
                    $item.outputs += $dxf
                    if ($CadAudit) { $item['cad_audit'] = Invoke-CadAudit -Dxf $dxf }
                } else { $item.problems += 'The DXF file was not written.' }
            }
            'PlotPdf' {
                $pdf = Join-Path $OutputFolder ($base + '.pdf')
                $runs += Invoke-AcadScript -Exe $exe -Dwg $copy -Tag 'plotpdf' -OutDir $OutputFolder -TimeoutSec $TimeoutSec `
                    -ScrText (New-ScrText -Mode PlotPdf -OutFile $pdf -PlotPaper $PlotPaper)
                if ((Test-Path -LiteralPath $pdf) -and (Get-Item -LiteralPath $pdf).Length -gt 0) { $item.outputs += $pdf } else { $item.problems += 'The PDF file was not written.' }
            }
        }
        $item.runs = @($runs | ForEach-Object { [ordered]@{ exit_code = $_.ExitCode; timed_out = $_.TimedOut; seconds = $_.Seconds; log = $_.LogPath; scr = $_.ScrPath; log_problems = @($_.Problems) } })
        foreach ($r in $runs) {
            if ($r.TimedOut) { $item.status = 'timeout' }
            elseif ($item.status -eq 'ok' -and (@($r.Problems).Count -gt 0 -or ($null -ne $r.ExitCode -and $r.ExitCode -ne 0))) { $item.status = 'failed' }
        }
        if ($item.status -eq 'ok' -and @($item.problems).Count -gt 0) { $item.status = 'failed' }
        $item['source_unchanged'] = ((Get-SourceStamp $src) -eq $stamp)
        if (-not $item['source_unchanged']) { $item.status = 'failed'; $item.problems += 'The source DWG changed. Stop and tell the user.' }
        $items += [pscustomobject]$item
        if ($item.status -eq 'timeout') { Write-Host "TIMEOUT after $TimeoutSec s: $src. Remaining files skipped."; break }
    }
    $summary = [ordered]@{
        tool = 'acad-batch.ps1'; mode = $Mode; accoreconsole = $exe
        accoreconsole_version = (Get-Item -LiteralPath $exe).VersionInfo.FileVersion
        started = (Get-Date).ToString('s'); output_folder = $OutputFolder; timeout_sec = $TimeoutSec
        total = $inputs.Count; processed = $items.Count
        failed = @($items | Where-Object { $_.status -ne 'ok' }).Count
        items = $items
    }
    $sumPath = Join-Path $OutputFolder 'acad-batch-summary.json'
    Write-Summary -Path $sumPath -Summary $summary
    Write-Host "Summary: $sumPath  (processed $($items.Count) of $($inputs.Count), failed $($summary.failed))"
    return $summary
}

function Invoke-CadAudit {
    # Feeds the DXF copy to am-model-health dwg_cad_audit.py. Needs a real Python (py -3).
    param([string]$Dxf)
    $audit = Join-Path $PSScriptRoot 'dwg_cad_audit.py'  # checked copy of the am-model-health audit (shared-files manifest)
    if (-not (Test-Path -LiteralPath $audit)) { return [ordered]@{ status = 'skipped'; reason = 'dwg_cad_audit.py not found' } }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if (-not $py) { return [ordered]@{ status = 'skipped'; reason = 'py.exe not found' } }
    $outJson = $Dxf + '.audit.json'
    # Not -I: it hides the script folder (cad_file_inventory.py) and user packages (ezdxf).
    & $py.Source -3 -E -B $audit $Dxf --output $outJson | Out-Null
    return [ordered]@{ status = $(if ($LASTEXITCODE -in 0, 1, 3) { 'done' } else { 'failed' }); exit_code = $LASTEXITCODE; report = $outJson }
}

if ($LoadOnly) { return }

$modes = @()
if ($Inventory) { $modes += 'Inventory' }
if ($AuditPurge) { $modes += 'AuditPurge' }
if ($ToDxf) { $modes += 'ToDxf' }
if ($PlotPdf) { $modes += 'PlotPdf' }
if ($modes.Count -ne 1) { Write-Host 'Give exactly one mode: -Inventory, -AuditPurge, -ToDxf or -PlotPdf.'; exit 2 }
try {
    $result = Invoke-Batch -Mode $modes[0]
} catch {
    Write-Host "FAIL: $($_.Exception.Message)"
    exit 2
}
if ($null -ne $result) {
    if (@($result.items | Where-Object { $_.status -eq 'timeout' }).Count -gt 0) { exit 4 }
    if ($result.failed -gt 0) { exit 1 }
}
