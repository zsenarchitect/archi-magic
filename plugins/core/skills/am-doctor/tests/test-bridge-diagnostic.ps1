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
    # The one-line check (issue #590).
    [IO.File]::WriteAllText($path, "' 0:< TaskDialog ""Save""`n' Id : TaskDialog_Project_Not_Saved_Recently`n")
    $open = 'bridge dead, dialog open: TaskDialog_Project_Not_Saved_Recently'
    Assert-Equal 'line: open dialog' (Get-AmRevitBridgeLine $tmp) $open
    $doctor = Join-Path $PSScriptRoot '..\scripts\doctor.ps1'
    $hostExe = (Get-Process -Id $PID).Path
    # The doctor's parameter defaults need these (they are unset outside Windows).
    if (-not $env:APPDATA) { $env:APPDATA = Join-Path $tmp 'roaming' }
    if (-not $env:USERPROFILE) { $env:USERPROFILE = Join-Path $tmp 'user' }
    $out = @(& $hostExe -NoProfile -ExecutionPolicy Bypass -File $doctor -BridgeDead -JournalRoot $tmp)
    Assert-Equal 'doctor -BridgeDead prints one line' ($out -join '|') $open
    [IO.File]::AppendAllText($path, " Jrn.Data _`n    ""TaskDialogResult""  , ""Save"", ""Cancel"", ""IDCANCEL""`n")
    Assert-Equal 'line: answered dialog' (Get-AmRevitBridgeLine $tmp) 'bridge dead, no dialog found'
    [IO.File]::AppendAllText($path, "' 0:< TaskDialog ""Other""`n' Id : TaskDialog_Other`n")
    Assert-Equal 'line: next dialog is open' (Get-AmRevitBridgeLine $tmp) 'bridge dead, dialog open: TaskDialog_Other'
    Remove-Item -LiteralPath $path -Force
    Assert-Equal 'line: no journal' (Get-AmRevitBridgeLine $tmp) 'bridge dead, no dialog found (journal check: NoJournal)'
    Write-Host "PASS: $checks journal diagnostic checks"
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
}
