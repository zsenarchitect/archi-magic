<#
.SYNOPSIS
  Tests that scripts/run-python-tests.ps1 also runs mods/*/tests (not only skills).
  Copies the repo to a temp folder, adds a probe mod there, and runs the runner with -Skill.
  Never touches this checkout. Needs no network, but needs Python 3 with pytest.

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-run-python-tests.ps1
  Exit 0 = every case behaves as expected.
#>
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Base = Join-Path ([IO.Path]::GetTempPath()) ("am-pytests-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0
$utf8 = New-Object Text.UTF8Encoding $false

function New-Tree([string]$name) {
    $t = Join-Path $Base $name
    # Copy the tracked layout only; skip git data, dependencies and agent folders.
    & robocopy $Repo $t /E /NFL /NDL /NJH /NJS /NP /XD .git node_modules .claude .superpowers | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE) for $name" }
    return $t
}
function Set-Text([string]$path, [string]$text) {
    $d = Split-Path -Parent $path; if (-not (Test-Path $d)) { New-Item -ItemType Directory -Force $d | Out-Null }
    [IO.File]::WriteAllText($path, $text, $utf8)
}
function Invoke-Runner([string]$root, [string[]]$skill) {
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'scripts\run-python-tests.ps1') -Skill ($skill -join ',') 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}
function Expect([string]$name, $r, [int]$wantCode, [string]$pattern) {
    $ok = ($r.Code -eq $wantCode) -and ($r.Out -match $pattern)
    if ($ok) { Write-Host "PASS $name" }
    else { $script:Fail++; Write-Host ("FAIL {0} : exit {1}, want {2} and /{3}/`n{4}" -f $name, $r.Code, $wantCode, $pattern, $r.Out) }
}

try {
    # A: a mod with a passing test runs, and is labelled mods/<name>/tests.
    $a = New-Tree 'a'
    Set-Text (Join-Path $a 'mods\am-zz-probe\tests\test_ok.py') "def test_ok():`n    assert True`n"
    Expect 'A mod test passes and is labelled' (Invoke-Runner $a @('am-zz-probe')) 0 'mods/am-zz-probe/tests'

    # B: the same folder with a failing test turns the runner red.
    $b = New-Tree 'b'
    Set-Text (Join-Path $b 'mods\am-zz-probe\tests\test_bad.py') "def test_bad():`n    assert False`n"
    Expect 'B failing mod test is red' (Invoke-Runner $b @('am-zz-probe')) 1 'FAIL'

    # C: a skill folder still runs.
    $c = New-Tree 'c'
    Expect 'C skill tests still run' (Invoke-Runner $c @('am-doctor')) 0 'skills/am-doctor/tests'
} finally {
    if (Test-Path -LiteralPath $Base) { Remove-Item -LiteralPath $Base -Recurse -Force -ErrorAction SilentlyContinue }
}
if ($script:Fail -gt 0) { Write-Host "FAIL: $($script:Fail) case(s)"; exit 1 }
Write-Host 'PASS: all cases'
exit 0
