<#
.SYNOPSIS
  Tests for orchestration.ps1. Hermetic: temp settings files only.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-welcome\tests\test-orchestration.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Tool = (Resolve-Path (Join-Path (Join-Path $PSScriptRoot '..') (Join-Path 'scripts' 'orchestration.ps1'))).Path
$Shell = (Get-Process -Id $PID).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-orchestration-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0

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
    $f = Join-Path $Root 'settings.json'

    $r = Invoke-Tool @('-Action', 'get', '-SettingsFile', $f)
    Assert-True 'missing file: default is not-set, no file made' ($r.Code -eq 0 -and $r.Out -eq 'not-set' -and -not (Test-Path -LiteralPath $f)) $r.Out

    [IO.File]::WriteAllText($f, '{"theme":"dark","language":"English"}', (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Tool @('-Action', 'enable', '-SettingsFile', $f)
    $j = Read-Settings $f
    Assert-True 'enable: true saved and other keys kept' ($r.Code -eq 0 -and $j.orchestrator_mode -eq $true -and $j.theme -eq 'dark' -and $j.language -eq 'English') $r.Out
    $bytes = [IO.File]::ReadAllBytes($f)
    Assert-True 'settings stay UTF-8 without BOM' (-not ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF)) ''
    $r = Invoke-Tool @('-Action', 'get', '-SettingsFile', $f)
    Assert-True 'get: enabled' ($r.Code -eq 0 -and $r.Out -eq 'enabled') $r.Out

    $r = Invoke-Tool @('-Action', 'disable', '-SettingsFile', $f)
    $j = Read-Settings $f
    Assert-True 'disable: false saved and other keys kept' ($r.Code -eq 0 -and $j.orchestrator_mode -eq $false -and $j.theme -eq 'dark') $r.Out
    $r = Invoke-Tool @('-Action', 'get', '-SettingsFile', $f)
    Assert-True 'get: disabled' ($r.Code -eq 0 -and $r.Out -eq 'disabled') $r.Out

    $r = Invoke-Tool @('-Action', 'clear', '-SettingsFile', $f)
    $j = Read-Settings $f
    Assert-True 'clear: preference removed, other keys kept' ($r.Code -eq 0 -and -not $j.PSObject.Properties['orchestrator_mode'] -and $j.theme -eq 'dark') $r.Out

    [IO.File]::WriteAllText($f, '{"orchestrator_mode":"yes"}', (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Tool @('-Action', 'get', '-SettingsFile', $f)
    Assert-True 'invalid stored value: default is not-set' ($r.Code -eq 0 -and $r.Out -eq 'not-set') $r.Out

    [IO.File]::WriteAllText($f, '{broken json', (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Tool @('-Action', 'enable', '-SettingsFile', $f)
    Assert-True 'broken file: write fails without overwriting' ($r.Code -eq 1 -and [IO.File]::ReadAllText($f) -eq '{broken json') $r.Out

    $r = Invoke-Tool @('-Action', 'bogus', '-SettingsFile', $f)
    Assert-True 'unknown action: exit 2' ($r.Code -eq 2) $r.Out
}
finally {
    Remove-Item -Recurse -Force $Root -ErrorAction SilentlyContinue
}
Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Fail -gt 0) { exit 1 }
exit 0
