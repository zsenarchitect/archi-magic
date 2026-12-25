# Tests for revit-start-state.ps1 with fake titles. No Revit is needed.
$script:Fail = 0
$script:Asserts = 0
function Assert-Equal([string]$Name, $Got, $Want) {
    $script:Asserts++
    if ($Got -ceq $Want) { Write-Host "PASS $Name" } else { $script:Fail++; Write-Host "FAIL $Name : got '$Got', want '$Want'" }
}
$file = Join-Path $PSScriptRoot '../scripts/revit-start-state.ps1'
. $file -RevitPid 0

$open = 'Autodesk Revit 2027.1 - [Project A - Floor Plan: Level 1]'
Assert-Equal 'a model in the title' (Get-RevitStartState $open 20 '' 600) 'model open'
Assert-Equal 'the named model' (Get-RevitStartState $open 20 'project a' 600) 'model open'
Assert-Equal 'another model than the named one' (Get-RevitStartState $open 20 'Project B' 600) 'starting'
Assert-Equal 'a model name with brackets' (Get-RevitStartState 'Autodesk Revit 2026 - [Tower [draft] - 3D View: {3D}]' 20 '[draft]' 600) 'model open'
Assert-Equal 'the home page' (Get-RevitStartState 'Autodesk Revit 2027 - [Home]' 20 '' 600) 'starting'
Assert-Equal 'no title yet' (Get-RevitStartState '' 20 '' 600) 'starting'
Assert-Equal 'a dialog title is not a model' (Get-RevitStartState 'Monitor' 20 '' 600) 'starting'
Assert-Equal 'the time limit' (Get-RevitStartState 'Monitor' 600 '' 600) 'ask the user'
Assert-Equal 'a late model still counts as open' (Get-RevitStartState $open 900 '' 600) 'model open'

$src = [IO.File]::ReadAllText($file)
foreach ($word in 'Stop-Process', 'Start-Process', 'SendMessage', 'PostMessage', 'CloseMainWindow', '.Kill(') {
    Assert-Equal "read-only: no $word" ($src.Contains($word)) $false
}

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0 -or $script:Fail -gt 0) { exit 1 }
exit 0
