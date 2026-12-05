<#
.SYNOPSIS
  Open a Word file through Word COM, update every field and table of contents, save,
  and export a PDF. Windows only. Needs desktop Word. Not verified against a real Word here.

.DESCRIPTION
  Run it on a LOCAL COPY, never on the synced file. It stops with a clear message when
  Word is not installed (exit 3), when the file has an Office lock file (exit 4), or
  when the input is missing (exit 2). It never changes the execution policy, and it
  always closes Word at the end. After the save, check the page numbers with
  pdf_toc_check.py.

  Exit codes: 0 done, 2 bad input, 3 Word not found, 4 file locked, 5 Word error.

.EXAMPLE
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\refresh-export-word.ps1 -Docx C:\work\BEP.docx -Pdf C:\work\BEP.pdf
#>
param(
    [Parameter(Mandatory = $true)][string]$Docx,
    [string]$Pdf,
    [switch]$NoSave
)
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $Docx -PathType Leaf)) {
    Write-Host "ERROR: file not found: $Docx"
    exit 2
}
$full = (Resolve-Path -LiteralPath $Docx).ProviderPath
$folder = Split-Path -Parent $full
$name = Split-Path -Leaf $full
if (Test-Path -LiteralPath (Join-Path $folder ('~$' + $name))) {
    Write-Host "STOP: Office lock file next to the document. Somebody has it open. Do not override a lock."
    exit 4
}
if (-not $Pdf) { $Pdf = [IO.Path]::ChangeExtension($full, '.pdf') }

$word = $null
try {
    $word = New-Object -ComObject Word.Application
} catch {
    Write-Host "Word not found: Word desktop is not installed, or COM is blocked. Nothing was changed."
    exit 3
}

$doc = $null
try {
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($full, $false, $false)
    foreach ($toc in @($doc.TablesOfContents)) { $toc.Update() }
    foreach ($tof in @($doc.TablesOfFigures)) { $tof.Update() }
    [void]$doc.Fields.Update()
    $doc.Repaginate()
    foreach ($toc in @($doc.TablesOfContents)) { $toc.UpdatePageNumbers() }
    if (-not $NoSave) { $doc.Save() }
    # 17 = wdExportFormatPDF
    $doc.ExportAsFixedFormat($Pdf, 17)
    Write-Host ("OK: refreshed {0}; PDF {1}; pages {2}" -f $full, $Pdf, $doc.ComputeStatistics(2))
} catch {
    Write-Host ("Word error: " + $_.Exception.Message)
    exit 5
} finally {
    if ($doc) { try { $doc.Close(0) } catch { } }
    if ($word) { try { $word.Quit() } catch { } }
}
exit 0
