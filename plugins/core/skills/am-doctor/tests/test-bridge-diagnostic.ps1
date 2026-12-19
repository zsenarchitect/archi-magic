# Run with powershell -NoProfile -File this-file.ps1
$ErrorActionPreference = 'Stop'
# Tests live in plugins/core/skills/am-doctor/tests.
 . (Join-Path $PSScriptRoot '..\..\..\scripts\lib\revit-bridge-diagnostic.ps1')
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('am-journal-test-' + [guid]::NewGuid().ToString('N'))
$checks = 0
function Assert-Equal($label, $actual, $expected) {
    $script:checks++
    if ($actual -ne $expected) { throw "$label expected '$expected', got '$actual'" }
}
try {
    $dir = Join-Path $tmp 'Autodesk Revit 2026\Journals'
    [void](New-Item -ItemType Directory -Path $dir -Force)
    Assert-Equal 'no journal' (Get-AmRevitBridgeDiagnostic $tmp).Status 'NoJournal'
    $path = Join-Path $dir 'journal.0001.txt'
    [IO.File]::WriteAllText($path, "' 0:< TaskDialog ""Project Not Saved Recently""\n' Id : TaskDialog_Project_Not_Saved_Recently\n".Replace('\n', [Environment]::NewLine))
    $r = Get-AmRevitBridgeDiagnostic $tmp
    Assert-Equal 'save reminder' $r.Id 'TaskDialog_Project_Not_Saved_Recently'
    Assert-Equal 'status' $r.Status 'RecentDialog'
    [IO.File]::AppendAllText($path, "' 0:< TaskDialog ""Other""\n' Id : TaskDialog_Other\n".Replace('\n', [Environment]::NewLine))
    Assert-Equal 'latest dialog' (Get-AmRevitBridgeDiagnostic $tmp).Id 'TaskDialog_Other'
    [IO.File]::WriteAllText($path, "' Id : TaskDialog_Project_Not_Saved_Recently")
    Assert-Equal 'unpaired id ignored' (Get-AmRevitBridgeDiagnostic $tmp).Status 'NoDialogInTail'
    Write-Host "PASS: $checks journal diagnostic checks"
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
}
