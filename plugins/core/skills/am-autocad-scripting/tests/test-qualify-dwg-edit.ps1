<#
  Tests for scripts/qualify-dwg-edit.ps1. No AutoCAD needed. Windows PowerShell 5.1.
  Run: powershell.exe -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-autocad-scripting\tests\test-qualify-dwg-edit.ps1
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$script = Join-Path (Join-Path (Join-Path $PSScriptRoot '..') 'scripts') 'qualify-dwg-edit.ps1'
. $script -LoadOnly
$pass = 0; $fail = 0
function Assert-That($name, $cond) {
    if ($cond) { $script:pass++; Write-Host "  pass  $name" } else { $script:fail++; Write-Host "  FAIL  $name" }
}
$text = [IO.File]::ReadAllText($script)
Assert-That 'the script is ASCII only' (-not ($text -match '[^\x00-\x7F]'))
Assert-That 'it never starts acad.exe or COM' (-not ($text -match '(?i)start-process|acad\.exe''|ComObject|stop-process'))

$load = @(Get-LoadScr -Dll 'C:\run\plugin\ArchiMagic.AutoCAD.dll')
$joined = $load -join "`n"
Assert-That 'the plug-in folder is trusted with doubled backslashes' ($joined.Contains('C:\\run\\plugin'))
Assert-That 'the old trusted paths come back after the load' ($load[-1] -eq '(setvar "TRUSTEDPATHS" amqtp)' -and $load[-2] -like '*NETLOAD*')
Assert-That 'SECURELOAD does not change' (-not ($joined -match 'SECURELOAD'))

$cases = @(Get-EditCases)
Assert-That 'each case has its own name' (@($cases | ForEach-Object { $_.Name } | Select-Object -Unique).Count -eq 8)
Assert-That 'only one case saves, and to a new file' (@($cases | Where-Object { $_.SaveAs }).Count -eq 1)
foreach ($case in $cases) {
    $scr = Get-CaseScr -Case $case -Dll 'C:\run\plugin\ArchiMagic.AutoCAD.dll' -Folder ([IO.Path]::GetTempPath())
    $lines = @($scr -split "`r`n")
    $at = [Array]::IndexOf($lines, '_.AMCADAPPLYREQUEST')
    Assert-That "$($case.Name): the request path follows the command" ($lines[$at + 1] -like '*/request.json')
    Assert-That "$($case.Name): no QSAVE, and QUIT discards" (-not ($scr -match 'QSAVE') -and $scr.EndsWith("_.QUIT`r`n_Y`r`n"))
    $open = ($scr.ToCharArray() | Where-Object { $_ -eq '(' }).Count; $close = ($scr.ToCharArray() | Where-Object { $_ -eq ')' }).Count
    Assert-That "$($case.Name): parentheses balance" ($open -eq $close)
}
$fixture = Get-EditFixtureScr -Dwg 'C:\run\edit.dwg' -RefDwg 'C:\run\ref\amq_ref.dwg'
Assert-That 'the test drawing has the extra targets before the save' ($fixture.IndexOf('AMQ_VOID') -gt 0 -and $fixture.IndexOf('AMQ_VOID') -lt $fixture.IndexOf('SAVEAS'))

$self = (Get-Process -Id $PID).Path
$o = @(& $self -NoProfile -ExecutionPolicy Bypass -File $script)
Assert-That 'no DLL: exit code 2 and one clear line' ($LASTEXITCODE -eq 2 -and $o.Count -eq 1 -and $o[0] -like 'FAIL: give -PluginDll*')

Write-Host "passed $pass, failed $fail"
if ($fail -gt 0) { exit 1 }
exit 0
