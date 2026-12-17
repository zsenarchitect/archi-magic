<#
.SYNOPSIS
  Tests for am-welcome language.ps1. Hermetic: temp files only. Never reads or writes the real
  %LOCALAPPDATA%\archi-magic\settings.json. The test source is ASCII only.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-welcome\tests\test-language.ps1
  Exit 0 = all cases pass. Also runs under pwsh (tests\test_language.py starts it in CI).
#>
$ErrorActionPreference = 'Stop'
$Tool = (Resolve-Path (Join-Path (Join-Path $PSScriptRoot '..') (Join-Path 'scripts' 'language.ps1'))).Path
$Shell = (Get-Process -Id $PID).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-language-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
$Zh = [string][char]0x4E2D + [char]0x6587 + ' (Chinese)'

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function Invoke-Tool([string[]]$ToolArgs) {
    $all = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', $Tool) + $ToolArgs
    $ErrorActionPreference = 'Continue'
    $out = & $Shell @all 2>&1 | ForEach-Object { "$_" } | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out.Trim() }
}
function Read-Settings([string]$p) { [IO.File]::ReadAllText($p, [Text.Encoding]::UTF8) | ConvertFrom-Json }

try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $f = Join-Path (Join-Path $Root 'sub') 'settings.json'

    # 1. Nothing saved: not-set, no file made.
    $r = Invoke-Tool @('-Action', 'get', '-File', $f)
    Assert-True 'missing file: get prints not-set' ($r.Code -eq 0 -and $r.Out -eq 'not-set') $r.Out
    Assert-True 'missing file: get makes no file' (-not (Test-Path -LiteralPath $f)) ''

    # 2. Set English with the preset, then Chinese with the preset.
    $r = Invoke-Tool @('-Action', 'set', '-Preset', 'en', '-File', $f)
    Assert-True 'preset en: saved' ($r.Code -eq 0 -and (Read-Settings $f).language -eq 'English') $r.Out
    $bytes = [IO.File]::ReadAllBytes($f)
    Assert-True 'no byte-order mark' (-not ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF)) ''
    $r = Invoke-Tool @('-Action', 'set', '-Preset', 'zh', '-File', $f)
    Assert-True 'preset zh: saved as UTF-8' ($r.Code -eq 0 -and (Read-Settings $f).language -eq $Zh) $r.Out

    # 3. A typed language, and a non-ASCII language through -ValueFile.
    $r = Invoke-Tool @('-Action', 'set', '-Value', 'Deutsch', '-File', $f)
    Assert-True 'set -Value: saved' ($r.Code -eq 0 -and (Read-Settings $f).language -eq 'Deutsch') $r.Out
    $vf = Join-Path $Root 'value.txt'
    $jp = [string][char]0x65E5 + [char]0x672C + [char]0x8A9E
    [IO.File]::WriteAllText($vf, ($jp + "`r`n"), (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Tool @('-Action', 'set', '-ValueFile', $vf, '-File', $f)
    Assert-True 'set -ValueFile: saved, line end trimmed' ($r.Code -eq 0 -and (Read-Settings $f).language -eq $jp) $r.Out
    $r = Invoke-Tool @('-Action', 'set', '-Value', 'Deutsch', '-File', $f)
    $r = Invoke-Tool @('-Action', 'get', '-File', $f)
    Assert-True 'get prints the saved value' ($r.Code -eq 0 -and $r.Out -eq 'Deutsch') $r.Out
    $r = Invoke-Tool @('-Action', 'set', '-ValueFile', $vf, '-File', $f)

    # 4. Invalid values are rejected with exit 2 and the saved value stays.
    $bad = @('German; rm -rf 1', '<German>', 'Ger"man', 'Deutsch 2', ('a' * 41), ('x' * 300), '   ')
    foreach ($b in $bad) {
        $r = Invoke-Tool @('-Action', 'set', '-Value', $b, '-File', $f)
        $label = if ($b.Length -gt 12) { $b.Substring(0, 12) + '...' } else { $b }
        Assert-True "reject '$label'" ($r.Code -eq 2 -and (Read-Settings $f).language -eq $jp) "exit $($r.Code) $($r.Out)"
    }
    $r = Invoke-Tool @('-Action', 'set', '-Value', ('a' * 40), '-File', $f)
    Assert-True 'length 40: accepted' ($r.Code -eq 0) $r.Out
    $r = Invoke-Tool @('-Action', 'set', '-Preset', 'fr', '-File', $f)
    Assert-True 'unknown preset: exit 2' ($r.Code -eq 2) $r.Out

    # 5. Other keys stay. A hand-edited bad value reads as not-set.
    $f2 = Join-Path $Root 'keys.json'
    [IO.File]::WriteAllText($f2, '{"theme":"dark","language":"<x>"}', (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Tool @('-Action', 'get', '-File', $f2)
    Assert-True 'invalid stored value: get prints not-set' ($r.Code -eq 0 -and $r.Out -eq 'not-set') $r.Out
    $r = Invoke-Tool @('-Action', 'set', '-Value', 'Francais', '-File', $f2)
    $j = Read-Settings $f2
    Assert-True 'set keeps other keys' ($r.Code -eq 0 -and $j.theme -eq 'dark' -and $j.language -eq 'Francais') (Get-Content $f2 -Raw)

    # 6. Clear removes only the language.
    $r = Invoke-Tool @('-Action', 'clear', '-File', $f2)
    $j = Read-Settings $f2
    Assert-True 'clear: language gone, other key kept' ($r.Code -eq 0 -and $j.theme -eq 'dark' -and -not $j.language) (Get-Content $f2 -Raw)
    $r = Invoke-Tool @('-Action', 'get', '-File', $f2)
    Assert-True 'get after clear: not-set' ($r.Out -eq 'not-set') $r.Out
    $r = Invoke-Tool @('-Action', 'bogus', '-File', $f2)
    Assert-True 'unknown action: exit 2' ($r.Code -eq 2) $r.Out
}
finally {
    Remove-Item -Recurse -Force $Root -ErrorAction SilentlyContinue
}
Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Fail -gt 0) { exit 1 }
exit 0
