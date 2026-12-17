<#
.SYNOPSIS
  Tests for scripts/skp-run.ps1. Hermetic: temp folders and stub "SketchUp" .cmd files.
  No SketchUp is started.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-sketchup-scripting\tests\test-skp-run.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Script = (Resolve-Path (Join-Path $PSScriptRoot '..\scripts\skp-run.ps1')).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am skp test " + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $Root | Out-Null
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function Invoke-Run {
    param([string[]]$RunArgs)
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Script @RunArgs 2>&1 | Out-String
    $code = $LASTEXITCODE
    $ErrorActionPreference = $old
    return @{ Code = $code; Out = $out }
}
function New-Stub([string]$path, [string]$body) {
    [IO.File]::WriteAllText($path, $body, [Text.Encoding]::ASCII)
}

try {
    # Functions, by dot-sourcing (the script does not run Main then).
    . $Script

    # --- argument building and quoting ---
    $a = Build-ArgumentString -RubyFile 'C:\a b\inventory.rb' -SkpCopy 'C:\out dir\m_work.skp'
    Assert-True 'args quote both paths' ($a -eq '-RubyStartup "C:\a b\inventory.rb" "C:\out dir\m_work.skp"') $a
    Assert-True 'trailing backslash doubled' ((Quote-Arg 'C:\x\') -eq '"C:\x\\"') (Quote-Arg 'C:\x\')
    $threw = $false; try { Quote-Arg 'a"b' | Out-Null } catch { $threw = $true }
    Assert-True 'quote char in path throws' $threw ''

    # --- install detection ---
    $pf = Join-Path $Root 'pf'
    foreach ($y in '2024', '2026') {
        $d = Join-Path $pf "SketchUp\SketchUp $y"; New-Item -ItemType Directory -Force $d | Out-Null
        [IO.File]::WriteAllText((Join-Path $d 'SketchUp.exe'), 'stub')
    }
    $best = Find-SketchUp -Root $pf -Year ''
    Assert-True 'newest year wins' ($best.Year -eq 2026) "$($best.Year)"
    $y24 = Find-SketchUp -Root $pf -Year '2024'
    Assert-True '-Year picks that year' ($y24.Year -eq 2024) "$($y24.Year)"
    Assert-True 'missing year gives null' ($null -eq (Find-SketchUp -Root $pf -Year '2020')) ''
    Assert-True 'empty root gives null' ($null -eq (Find-SketchUp -Root (Join-Path $Root 'none') -Year '')) ''

    # --- input files ---
    $src = Join-Path $Root 'src dir'; New-Item -ItemType Directory -Force $src | Out-Null
    $skp = Join-Path $src 'model.skp'; [IO.File]::WriteAllText($skp, 'skp-bytes')
    $hashBefore = (Get-FileHash $skp).Hash
    $empty = Join-Path $Root 'emptypf'; New-Item -ItemType Directory -Force $empty | Out-Null

    # --- not installed ---
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', (Join-Path $Root 'o1'), '-Inventory', '-ProgramFilesRoot', $empty)
    Assert-True 'not installed exits 3' ($r.Code -eq 3) "$($r.Code) $($r.Out)"
    Assert-True 'not installed message' ($r.Out -match 'SketchUp is not installed') $r.Out
    Assert-True 'not installed creates nothing' (-not (Test-Path (Join-Path $Root 'o1'))) ''

    # --- bad arguments ---
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', (Join-Path $Root 'o2'), '-ProgramFilesRoot', $pf)
    Assert-True 'no mode exits 2' ($r.Code -eq 2) "$($r.Code) $($r.Out)"
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', (Join-Path $Root 'o2'), '-Inventory', '-Export', 'ifc', '-ProgramFilesRoot', $pf)
    Assert-True 'both modes exit 2' ($r.Code -eq 2) "$($r.Code) $($r.Out)"
    $txt = Join-Path $src 'a.txt'; [IO.File]::WriteAllText($txt, 'x')
    $r = Invoke-Run @('-InputSkp', $txt, '-OutputDir', (Join-Path $Root 'o2'), '-Inventory', '-ProgramFilesRoot', $pf)
    Assert-True 'non-skp exits 2' ($r.Code -eq 2) "$($r.Code) $($r.Out)"
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', $src, '-Inventory', '-ProgramFilesRoot', $pf)
    Assert-True 'output = source folder exits 2' ($r.Code -eq 2) "$($r.Code) $($r.Out)"
    $full = Join-Path $Root 'full'; New-Item -ItemType Directory -Force $full | Out-Null; [IO.File]::WriteAllText((Join-Path $full 'x'), 'x')
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', $full, '-Inventory', '-ProgramFilesRoot', $pf)
    Assert-True 'non-empty output exits 2' ($r.Code -eq 2) "$($r.Code) $($r.Out)"

    # --- dry run ---
    $o3 = Join-Path $Root 'o3'
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', $o3, '-Export', 'ifc', '-ProgramFilesRoot', $pf, '-DryRun')
    Assert-True 'dry run exits 0' ($r.Code -eq 0) "$($r.Code) $($r.Out)"
    Assert-True 'dry run shows quoted switch' ($r.Out -match '-RubyStartup "[^"]+export\.rb" "[^"]+model_work\.skp"') $r.Out
    Assert-True 'dry run creates nothing' (-not (Test-Path $o3)) ''

    # --- success path with a stub ---
    $ok = Join-Path $Root 'stub-ok.cmd'
    New-Stub $ok "@echo off`r`necho {`"ok`":true,`"mode`":`"%AM_SKP_MODE%`"}> `"%AM_SKP_RESULT%`"`r`necho %*> `"%AM_SKP_OUT%\args.txt`"`r`n"
    $o4 = Join-Path $Root 'o4 out'
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', $o4, '-Inventory', '-SketchUpExe', $ok, '-TimeoutSec', '30')
    Assert-True 'success exits 0' ($r.Code -eq 0) "$($r.Code) $($r.Out)"
    Assert-True 'copy made' (Test-Path (Join-Path $o4 'model_work.skp')) ''
    Assert-True 'source unchanged' ((Get-FileHash $skp).Hash -eq $hashBefore) ''
    Assert-True 'job env reaches the process' ((Get-Content (Join-Path $o4 'result.json') -Raw) -match 'inventory') ''
    Assert-True 'stub got -RubyStartup with a quoted copy path' ((Get-Content (Join-Path $o4 'args.txt') -Raw) -match '-RubyStartup ".*inventory\.rb" ".*o4 out\\model_work\.skp"') (Get-Content (Join-Path $o4 'args.txt') -Raw)

    # --- ok:false result ---
    $bad = Join-Path $Root 'stub-bad.cmd'
    New-Stub $bad "@echo off`r`necho {`"ok`":false,`"error`":`"boom`"}> `"%AM_SKP_RESULT%`"`r`n"
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', (Join-Path $Root 'o5'), '-Inventory', '-SketchUpExe', $bad, '-TimeoutSec', '30')
    Assert-True 'ok:false exits 5' ($r.Code -eq 5) "$($r.Code) $($r.Out)"
    Assert-True 'ok:false shows the error' ($r.Out -match 'boom') $r.Out

    # --- exits with no result ---
    $quit = Join-Path $Root 'stub-quit.cmd'
    New-Stub $quit "@echo off`r`nexit /b 0`r`n"
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', (Join-Path $Root 'o6'), '-Inventory', '-SketchUpExe', $quit, '-TimeoutSec', '30')
    Assert-True 'ended without result exits 5' ($r.Code -eq 5) "$($r.Code) $($r.Out)"

    # --- watchdog timeout ---
    $hang = Join-Path $Root 'stub-hang.cmd'
    New-Stub $hang "@echo off`r`nping -n 40 127.0.0.1 > nul`r`n"
    $r = Invoke-Run @('-InputSkp', $skp, '-OutputDir', (Join-Path $Root 'o7'), '-Export', 'png', '-SketchUpExe', $hang, '-TimeoutSec', '3')
    Assert-True 'timeout exits 4' ($r.Code -eq 4) "$($r.Code) $($r.Out)"
    $m = [regex]::Match($r.Out, 'Ended SketchUp process id (\d+)')
    Assert-True 'timeout names the process' $m.Success $r.Out
    if ($m.Success) {
        $alive = $null -ne (Get-Process -Id ([int]$m.Groups[1].Value) -ErrorAction SilentlyContinue)
        Assert-True 'timeout ended the started process' (-not $alive) ''
    }
    Assert-True 'source still unchanged' ((Get-FileHash $skp).Hash -eq $hashBefore) ''
}
finally {
    Remove-Item -Recurse -Force $Root -ErrorAction SilentlyContinue
}
Write-Host "$($script:Asserts - $script:Fail) of $($script:Asserts) passed"
if ($script:Fail -gt 0) { exit 1 }
exit 0
