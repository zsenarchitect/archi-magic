<#
.SYNOPSIS
  Test for scripts\tests\run-ps-tests.ps1 (issue #591): it must find every
  tests/test-*.ps1 under scripts, hooks, skills, plugins and mods, run each
  one in a new process, skip only the opt-out list (with a reason), and exit
  non-zero when one fails.

  Each case builds a fake repo tree in a temp folder (one pass, one fail, one
  opt-out that would fail if it ran, and files that must be ignored) and runs
  the runner there with the current PowerShell exe. No network, no live app.

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-run-ps-tests.ps1
  Exit 0 = every case behaves as expected. Windows PowerShell 5.1 and
  PowerShell 7. ASCII only.
#>
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Runner = Join-Path $Repo 'scripts\tests\run-ps-tests.ps1'
$Base = Join-Path ([IO.Path]::GetTempPath()) ("am-pstests-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0
$script:Cases = 0
$utf8 = New-Object Text.UTF8Encoding $false
$PsExe = (Get-Process -Id $PID).Path

function Set-Text([string]$path, [string]$text) {
    $d = Split-Path -Parent $path
    if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
    [IO.File]::WriteAllText($path, $text, $utf8)
}
function Invoke-Runner([string[]]$extra) {
    $out = & $PsExe -NoProfile -ExecutionPolicy Bypass -File $Runner -PowerShell $PsExe @extra 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}
function Expect([string]$name, $r, [int]$wantCode, [string]$pattern) {
    $script:Cases++
    $ok = ($r.Code -eq $wantCode) -and ($r.Out -match $pattern)
    if ($ok) { Write-Host ("PASS {0} (exit {1})" -f $name, $r.Code) }
    else { $script:Fail++; Write-Host ("FAIL {0} : exit {1}, want {2} and /{3}/`n{4}" -f $name, $r.Code, $wantCode, $pattern, $r.Out) }
}

try {
    New-Item -ItemType Directory -Force -Path $Base | Out-Null
    $tree = Join-Path $Base 'tree'
    # One pass in each root kind, one fail, one opt-out (fails if it runs).
    Set-Text (Join-Path $tree 'scripts\tests\test-pass.ps1') "Write-Host 'fake pass'`nexit 0`n"
    Set-Text (Join-Path $tree 'hooks\tests\test-fail.ps1') "Write-Host 'fake fail'`nexit 3`n"
    Set-Text (Join-Path $tree 'skills\am-x\tests\test-skip.ps1') "Write-Host 'must not run'`nexit 9`n"
    Set-Text (Join-Path $tree 'mods\am-y\tests\test-mod.ps1') "exit 0`n"
    Set-Text (Join-Path $tree 'plugins\p\skills\s\tests\test-plugin.ps1') "exit 0`n"
    # Ignored: not in a tests folder, and a helper that is not a test file.
    Set-Text (Join-Path $tree 'skills\am-x\test-ignored.ps1') "exit 9`n"
    Set-Text (Join-Path $tree 'scripts\tests\helper.ps1') "exit 9`n"
    $optOut = Join-Path $Base 'optout.txt'
    Set-Text $optOut "# fake opt-out list`nskills/am-x/tests/test-skip.ps1 | needs a live app in this fake tree`n"

    # A. ListOnly: every root is discovered, the opt-out is marked, nothing runs.
    $r = Invoke-Runner @('-Root', $tree, '-OptOutFile', $optOut, '-ListOnly')
    Expect 'A list: exit 0, 5 discovered' $r 0 'discovered: 5 \(opt-out: 1\)'
    Expect 'A list: the opt-out file is SKIP with its reason' $r 0 'SKIP skills/am-x/tests/test-skip\.ps1 -- needs a live app'
    Expect 'A list: mods and plugins tests are discovered' $r 0 '(?s)RUN  mods/am-y/tests/test-mod\.ps1.*RUN  plugins/p/skills/s/tests/test-plugin\.ps1'
    $script:Cases++
    if ($r.Out -match 'test-ignored|helper\.ps1|fake pass') { $script:Fail++; Write-Host "FAIL A list: an ignored file was listed or a test ran`n$($r.Out)" }
    else { Write-Host 'PASS A list: ignored files are not listed and nothing ran' }

    # B. A failing test turns the runner red; the opt-out test does not run.
    $r = Invoke-Runner @('-Root', $tree, '-OptOutFile', $optOut)
    Expect 'B run: exit 1 when one test fails' $r 1 'FAIL hooks/tests/test-fail\.ps1 \(exit 3\)'
    Expect 'B run: summary counts run, passed, failed, skipped, discovered' $r 1 'PowerShell tests: 4 run, 3 passed, 1 failed, 1 skipped \(opt-out\), 5 discovered'
    $script:Cases++
    if ($r.Out -match 'must not run') { $script:Fail++; Write-Host "FAIL B run: the opt-out test ran`n$($r.Out)" }
    else { Write-Host 'PASS B run: the opt-out test did not run' }

    # C. With the failing test gone, the same tree is green.
    Remove-Item -LiteralPath (Join-Path $tree 'hooks\tests\test-fail.ps1') -Force
    $r = Invoke-Runner @('-Root', $tree, '-OptOutFile', $optOut)
    Expect 'C run: exit 0 when every run test passes' $r 0 'PowerShell tests: 3 run, 3 passed, 0 failed, 1 skipped'

    # D. A stale opt-out entry is a setup error, not a silent skip.
    Set-Text $optOut "skills/am-x/tests/test-gone.ps1 | stale entry`n"
    $r = Invoke-Runner @('-Root', $tree, '-OptOutFile', $optOut)
    Expect 'D stale opt-out: exit 2' $r 2 'opt-out entry names no discovered test file'

    # E. An opt-out line with no reason is a setup error.
    Set-Text $optOut "skills/am-x/tests/test-skip.ps1`n"
    $r = Invoke-Runner @('-Root', $tree, '-OptOutFile', $optOut)
    Expect 'E opt-out without a reason: exit 2' $r 2 'opt-out line has no reason'

    # F. An empty tree is a setup error, not a green run of zero tests.
    $empty = Join-Path $Base 'empty'
    New-Item -ItemType Directory -Force -Path $empty | Out-Null
    $r = Invoke-Runner @('-Root', $empty)
    Expect 'F empty tree: exit 2' $r 2 'no tests/test-\*\.ps1 file found'
} finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Base
}

Write-Host ("{0} case(s), {1} failed" -f $script:Cases, $script:Fail)
if ($script:Cases -eq 0) { Write-Host 'FAIL: no cases ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
