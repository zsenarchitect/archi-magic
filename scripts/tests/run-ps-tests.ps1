<#
.SYNOPSIS
  Run every PowerShell test file in the repo, each in a new process (issue #591).

.DESCRIPTION
  Finds every tests/test-*.ps1 under scripts, hooks, skills, plugins and mods,
  and runs each one in a new "powershell.exe -NoProfile" process. A new test
  file then runs with no workflow edit: the windows-ps51 CI job only has to
  call this runner once (that workflow change is an owner step; see the pull
  request that added this file).

  Every discovered file runs, or it is in the opt-out list below with a
  reason (for example a test that needs a live app or an interactive
  desktop). An opt-out entry with no reason, or one that names no discovered
  file, is an error: the list must not rot.

  The runner runs every file and does not stop at the first failure. It
  prints one PASS, FAIL or SKIP line per file and a summary at the end.

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\run-ps-tests.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\run-ps-tests.ps1 -ListOnly

  -ListOnly     List the discovered files and the opt-out skips. Run nothing.
  -Root         Repo root. Default: the folder two levels above this file.
  -PowerShell   The PowerShell exe for each test. Default: powershell.exe
                (Windows PowerShell 5.1, as CI must prove). A test of this
                runner passes the current exe instead.
  -TimeoutSec   Longest run for one test file. Default 1800. 0 means no limit.
                A test that passes the limit is ended (its process tree only)
                and counts as FAIL.
  -OptOutFile   Read the opt-out list from a file instead of the list below.
                One entry per line: relative/path/test-x.ps1 | reason.
                Blank lines and lines that start with # are skipped.

  Exit codes: 0 every run test passed, 1 a test failed or timed out,
  2 setup error (no test file found, a bad opt-out entry, no PowerShell exe).
  Windows PowerShell 5.1 and PowerShell 7. ASCII only.
#>
param(
    [string]$Root = '',
    [string]$PowerShell = 'powershell.exe',
    [switch]$ListOnly,
    [int]$TimeoutSec = 1800,
    [string]$OptOutFile = ''
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

# Opt-out list: relative path (forward slashes) -> reason. Add an entry only
# when a test cannot run in CI, and say why. Empty today: every test file in
# the repo is hermetic by its own header (temp folders, stubs, no live app;
# the GUI part of test-addin-prompt.ps1 skips itself in CI).
$OptOut = @{
    # 'skills/am-example/tests/test-live.ps1' = 'needs a live Example app; run it by hand'
}

if (-not $Root) { $Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path }
$Root = [IO.Path]::GetFullPath($Root)

if ($OptOutFile) {
    if (-not (Test-Path -LiteralPath $OptOutFile -PathType Leaf)) {
        Write-Host "FAIL: opt-out file not found: $OptOutFile"
        exit 2
    }
    $OptOut = @{}
    foreach ($line in [IO.File]::ReadAllLines([IO.Path]::GetFullPath($OptOutFile))) {
        $s = $line.Trim()
        if (-not $s -or $s.StartsWith('#')) { continue }
        $at = $s.IndexOf('|')
        if ($at -lt 0) {
            Write-Host "FAIL: opt-out line has no reason (want 'path | reason'): $s"
            exit 2
        }
        $path = $s.Substring(0, $at).Trim() -replace '\\', '/'
        $reason = $s.Substring($at + 1).Trim()
        if (-not $path -or -not $reason) {
            Write-Host "FAIL: opt-out line needs a path and a reason: $s"
            exit 2
        }
        if ($OptOut.ContainsKey($path)) {
            Write-Host "FAIL: opt-out path listed twice: $path"
            exit 2
        }
        $OptOut[$path] = $reason
    }
}

# Discovery: tests/test-*.ps1 under the five roots. Nothing else counts: a
# helper next to the tests, or a test-*.ps1 outside a tests folder, is ignored.
$found = New-Object System.Collections.Generic.List[object]
foreach ($top in 'scripts', 'hooks', 'skills', 'plugins', 'mods') {
    $dir = Join-Path $Root $top
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) { continue }
    foreach ($f in @(Get-ChildItem -LiteralPath $dir -Recurse -File -Filter 'test-*.ps1' -ErrorAction SilentlyContinue)) {
        if ($f.FullName -match '[\\/](\.git|node_modules|\.claude)[\\/]') { continue }
        if ((Split-Path -Leaf (Split-Path -Parent $f.FullName)) -ne 'tests') { continue }
        $rel = $f.FullName.Substring($Root.Length).TrimStart('\', '/') -replace '\\', '/'
        $found.Add([pscustomobject]@{ Rel = $rel; Full = $f.FullName })
    }
}
$tests = @($found | Sort-Object Rel)
if ($tests.Count -eq 0) {
    Write-Host "FAIL: no tests/test-*.ps1 file found under $Root (scripts, hooks, skills, plugins, mods)."
    exit 2
}
foreach ($path in @($OptOut.Keys)) {
    if (-not ([string]$OptOut[$path]).Trim()) {
        Write-Host "FAIL: opt-out entry has no reason: $path"
        exit 2
    }
    if (@($tests | Where-Object { $_.Rel -eq $path }).Count -eq 0) {
        Write-Host "FAIL: opt-out entry names no discovered test file (stale entry?): $path"
        exit 2
    }
}

Write-Host ("PowerShell tests discovered: {0} (opt-out: {1})" -f $tests.Count, $OptOut.Count)
if ($ListOnly) {
    foreach ($t in $tests) {
        if ($OptOut.ContainsKey($t.Rel)) { Write-Host "SKIP $($t.Rel) -- $($OptOut[$t.Rel])" }
        else { Write-Host "RUN  $($t.Rel)" }
    }
    exit 0
}

$psExe = $null
if (Test-Path -LiteralPath $PowerShell -PathType Leaf) { $psExe = [IO.Path]::GetFullPath($PowerShell) }
else {
    $cmd = Get-Command $PowerShell -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { $psExe = $cmd.Source }
}
if (-not $psExe) {
    Write-Host "FAIL: PowerShell exe not found: $PowerShell"
    exit 2
}
Write-Host "PowerShell: $psExe"

$passed = 0; $failed = 0; $skipped = 0
foreach ($t in $tests) {
    if ($OptOut.ContainsKey($t.Rel)) {
        $skipped++
        Write-Host "SKIP $($t.Rel) -- $($OptOut[$t.Rel])"
        continue
    }
    Write-Host "== $($t.Rel)"
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $psExe
    $psi.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $t.Full + '"'
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.WorkingDirectory = $Root
    $proc = [System.Diagnostics.Process]::Start($psi)
    $outTask = $proc.StandardOutput.ReadToEndAsync()
    $errTask = $proc.StandardError.ReadToEndAsync()
    $timedOut = $false
    if ($TimeoutSec -gt 0) {
        if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
            $timedOut = $true
            # End only this test process tree, never anything else.
            try { & taskkill.exe /PID $proc.Id /T /F 2>&1 | Out-Null } catch { }
            try { if (-not $proc.HasExited) { $proc.Kill() } } catch { }
            [void]$proc.WaitForExit(5000)
        }
    } else {
        $proc.WaitForExit()
    }
    $out = ''
    try { if ($outTask.Wait(5000)) { $out = $outTask.Result } } catch { }
    try { if ($errTask.Wait(5000) -and $errTask.Result) { $out = $out + $errTask.Result } } catch { }
    if ($out.Trim()) { Write-Host $out.TrimEnd() }
    $code = -1
    if ($proc.HasExited) { $code = $proc.ExitCode }
    $proc.Dispose()
    if ($timedOut) {
        $failed++
        Write-Host "FAIL $($t.Rel) (timeout after $TimeoutSec s; the test process tree was ended)"
    } elseif ($code -eq 0) {
        $passed++
        Write-Host "PASS $($t.Rel)"
    } else {
        $failed++
        Write-Host "FAIL $($t.Rel) (exit $code)"
    }
}
Write-Host ("PowerShell tests: {0} run, {1} passed, {2} failed, {3} skipped (opt-out), {4} discovered" -f ($passed + $failed), $passed, $failed, $skipped, $tests.Count)
if ($failed -gt 0) { exit 1 }
exit 0
