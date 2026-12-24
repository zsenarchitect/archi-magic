<#
  Tests for scripts/qualify-dwg-audit.ps1. No AutoCAD needed. Windows PowerShell 5.1.
  Run: powershell.exe -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-autocad-scripting\tests\test-qualify-dwg-audit.ps1
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$script = Join-Path (Join-Path (Join-Path $PSScriptRoot '..') 'scripts') 'qualify-dwg-audit.ps1'
. $script -LoadOnly
$pass = 0; $fail = 0
function Assert-That($name, $cond) {
    if ($cond) { $script:pass++; Write-Host "  pass  $name" } else { $script:fail++; Write-Host "  FAIL  $name" }
}
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('am-qual-test-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    Write-Host 'script file'
    $text = [IO.File]::ReadAllText($script)
    Assert-That 'qualify-dwg-audit.ps1 is ASCII only' (-not ($text -match '[^\x00-\x7F]'))
    Assert-That 'it never starts acad.exe or COM' (-not ($text -match '(?i)start-process|acad\.exe''|ComObject|stop-process'))

    Write-Host 'version discovery'
    $base = Join-Path $tmp 'Autodesk'
    foreach ($y in 2026, 2027) { $d = Join-Path $base "AutoCAD $y"; New-Item -ItemType Directory -Path $d -Force | Out-Null; Set-Content (Join-Path $d 'accoreconsole.exe') 'x' }
    Assert-That 'year 0 takes the newest' ((Find-AccoreConsole -Base $base) -like '*AutoCAD 2027*')
    Assert-That 'year 2026 takes 2026' ((Find-AccoreConsole -Base $base -Year 2026) -like '*AutoCAD 2026*')
    Assert-That 'absent year returns null' ($null -eq (Find-AccoreConsole -Base $base -Year 2025))

    Write-Host 'missing AutoCAD'
    $self = (Get-Process -Id $PID).Path
    $out = Join-Path $tmp 'run'
    $o = @(& $self -NoProfile -ExecutionPolicy Bypass -File $script -AutodeskFolder (Join-Path $tmp 'none') -AcadYear 2027 -OutputFolder $out)
    Assert-That 'exit code is 2' ($LASTEXITCODE -eq 2)
    Assert-That 'one clear line names the year' ($o.Count -eq 1 -and $o[0] -like 'FAIL: AutoCAD 2027 Core Console*')
    Assert-That 'no run folder is made' (-not (Test-Path -LiteralPath $out))

    Write-Host 'fixture scripts'
    $seeded = Get-FixtureScr -Kind seeded -Dwg 'C:\t dir\seeded.dwg' -RefDwg 'C:\t dir\ref\amq_ref.dwg'
    $control = Get-FixtureScr -Kind control -Dwg 'C:\t\control.dwg'
    $ref = Get-FixtureScr -Kind ref -Dwg 'C:\t\ref\amq_ref.dwg'
    foreach ($s in $seeded, $control, $ref) {
        $code = $s -replace '"[^"]*"', '""'
        Assert-That 'parentheses balance' (([regex]::Matches($code, '\(')).Count -eq ([regex]::Matches($code, '\)')).Count)
        Assert-That 'ASCII, CRLF, ends with QUIT' (-not ($s -match '[^\x00-\x7F]') -and -not ($s -match "[^\r]\n") -and $s.TrimEnd().EndsWith("_.QUIT`r`n_Y"))
    }
    Assert-That 'seeded saves to the quoted path' ($seeded.Contains('(command "_.SAVEAS" "2018" "C:/t dir/seeded.dwg")'))
    Assert-That 'seeded has the three seeds and the unused block' ($seeded.Contains('NonStandard') -and $seeded.Contains('_.-XREF') -and $seeded.Contains('(amq:title "")') -and $seeded.Contains('(amq:block "AMQ_UNUSED"'))
    Assert-That 'seeded restores REFPATHTYPE' ($seeded.Contains('(setvar "REFPATHTYPE" amqold)'))
    Assert-That 'control has no seeds' (-not ($control -match 'NonStandard|-XREF|"AMQ_UNUSED"'))
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "passed $pass, failed $fail"
if ($fail -gt 0) { exit 1 }
