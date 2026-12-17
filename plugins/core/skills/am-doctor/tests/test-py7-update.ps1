<#
.SYNOPSIS
  Tests the doctor's pyRevit update check (PY7_UPDATE, group py7). Hermetic: a fixture release
  file (-ReleaseJson) instead of GitHub, and -Py7Version instead of pyrevit.exe's file version.
    7.0.0 installed, 7.1.0 latest -> PY7_UPDATE info "7.0.0 installed, 7.1.0 available", exit 0.
    7.1.0 installed, 7.1.0 latest -> PY7_UPDATE ok "up to date", exit 0.
    7.1.0 installed, tag only (v7.1.0.26319+1907) -> up to date (version read from the tag).
    offline -> PY7_UPDATE info "update check skipped", exit 0 (never 'unchecked').

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-doctor\tests\test-py7-update.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Doctor = (Resolve-Path (Join-Path $PSScriptRoot '..\scripts\doctor.ps1')).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-doctor-update-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function Invoke-Doctor([string]$version, [string]$release) {
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Doctor -Only py7 -Py7Version $version -ReleaseJson $release -LogDir (Join-Path $Root 'logs') 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}
function Write-Release([string]$name, [bool]$withInstaller) {
    $assets = @(@{ name = 'pyRevit_7.1.0.26319_admin_signed.exe' })
    if ($withInstaller) { $assets += @{ name = 'pyRevit_7.1.0.26319_signed.exe' } }
    $p = Join-Path $Root $name
    [IO.File]::WriteAllText($p, (@{ tag_name = 'v7.1.0.26319+1907'; assets = $assets } | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding $false))
    return $p
}
try {
    New-Item -ItemType Directory -Force (Join-Path $Root 'logs') | Out-Null
    $rel = Write-Release 'release.json' $true
    $tagOnly = Write-Release 'release-tag-only.json' $false

    $r = Invoke-Doctor '7.0.0' $rel
    Assert-True '7.0.0 vs 7.1.0: PY7_UPDATE info, update available' ($r.Out -match 'PY7_UPDATE \| info \| pyRevit 7\.0\.0 installed, 7\.1\.0 available') $r.Out
    Assert-True '7.0.0 vs 7.1.0: exit 0 (info only)' ($r.Code -eq 0) "exit $($r.Code)`n$($r.Out)"
    $r = Invoke-Doctor '7.1.0' $rel
    Assert-True '7.1.0 vs 7.1.0: PY7_UPDATE ok, up to date' ($r.Code -eq 0 -and $r.Out -match 'PY7_UPDATE \| ok \| .*up to date') "exit $($r.Code)`n$($r.Out)"
    $r = Invoke-Doctor '7.1.0' $tagOnly
    Assert-True '7.1.0 vs tag only: up to date' ($r.Out -match 'latest release 7\.1\.0: up to date') $r.Out
    $r = Invoke-Doctor '7.0.0' 'offline'
    Assert-True 'offline: info, skipped, exit 0' ($r.Code -eq 0 -and $r.Out -match 'PY7_UPDATE \| info \| update check skipped') "exit $($r.Code)`n$($r.Out)"
} finally {
    Remove-Item -LiteralPath $Root -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "$($script:Asserts) assertions, $($script:Fail) failed."
if ($script:Asserts -eq 0) { Write-Host 'FAIL no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
