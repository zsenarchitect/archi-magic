<#
.SYNOPSIS
  Test for scripts/run-python-tests.ps1: it must run the tests of mods/*/tests as well as skills/*/tests.
  Each case copies the repo to a temp folder, adds a probe mod, and runs the runner there:
    A (legit)  a passing probe mod test: exit 0 and the label mods/am-zz-probe/tests,
    B (break)  a failing probe mod test: exit 1 and FAIL,
    C          a skill folder still runs (am-doctor): exit 0.
  Never touches this checkout. Needs no network, but needs Python 3 with pytest (as the runner does).

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-run-python-tests.ps1
  Exit 0 = every case behaves as expected.
  Windows PowerShell 5.1 and PowerShell 7. ASCII only.
#>
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Base = Join-Path ([IO.Path]::GetTempPath()) ("am-pytests-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0
$utf8 = New-Object Text.UTF8Encoding $false

function New-Tree([string]$name) {
    $t = Join-Path $Base $name
    # Copy the tracked layout only; skip git data, dependencies and agent worktrees.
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
function Expect([string]$name, $r, [bool]$wantRed, [string]$pattern) {
    $red = $r.Code -ne 0
    $ok = ($red -eq $wantRed) -and ($r.Out -match $pattern)
    if ($ok) { Write-Host ("PASS {0} ({1})" -f $name, $(if ($red) { 'red' } else { 'green' })) }
    else { $script:Fail++; Write-Host ("FAIL {0} : exit {1}, want {2} and /{3}/`n{4}" -f $name, $r.Code, $(if ($wantRed) { 'red' } else { 'green' }), $pattern, $r.Out) }
}

try {
    $a = New-Tree 'a'
    Set-Text (Join-Path $a 'mods\am-zz-probe\tests\test_ok.py') "def test_ok():`n    assert True`n"
    Expect 'A mod test passes and is labelled mods/<name>/tests' (Invoke-Runner $a @('am-zz-probe')) $false 'mods/am-zz-probe/tests'

    $b = New-Tree 'b'
    Set-Text (Join-Path $b 'mods\am-zz-probe\tests\test_bad.py') "def test_bad():`n    assert False`n"
    Expect 'B failing mod test turns the runner red' (Invoke-Runner $b @('am-zz-probe')) $true 'FAIL'

    Expect 'C skill folder still runs' (Invoke-Runner $a @('am-doctor')) $false 'plugins/core/skills/am-doctor/tests'
} finally {
    if (Test-Path -LiteralPath $Base) { Remove-Item -LiteralPath $Base -Recurse -Force -ErrorAction SilentlyContinue }
}
if ($script:Fail -gt 0) { Write-Host "FAIL: $($script:Fail) case(s)."; exit 1 }
Write-Host 'PASS: 3 cases'
exit 0
