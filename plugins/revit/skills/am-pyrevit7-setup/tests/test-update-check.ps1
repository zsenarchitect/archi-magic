<#
.SYNOPSIS
  Tests for the pyRevit update check in pyrevit7-setup.ps1 (-Install and -Verify).
  Hermetic: temp folders, stub pyrevit/claude programs (stub.ps1), and a fixture release file
  (-ReleaseJson) instead of GitHub. Never runs a real installer and never calls GitHub.

  -Install cases:
    7.0.0 installed, 7.1.0 latest  -> "installed, available. Updating."; the install starts.
       The fixture download URL does not exist, so the run stops at the download (exit 3),
       or at the Revit check (exit 2) when Revit runs on the test machine. Both prove the install started.
    7.1.0 installed, 7.1.0 latest  -> "Up to date", no download, exit 0.
    7.2.0 installed, 7.1.0 latest  -> "Up to date", exit 0.
    7.1.0 installed, release with no per-user installer but tag v7.1.0.x+y -> version from the tag, skip.
    7.0.0 installed, GitHub offline -> WARNING, no install, exit 0.
    7.0.0 installed, GitHub offline, -Force -> exit 3 (the installer is needed).
  -Verify cases (MCP registered, policy ask, so the only possible finding is the update check):
    7.0.0 vs 7.1.0 -> "7.0.0 installed, 7.1.0 available", exit 0 (a notice, not a problem).
    7.1.0 vs 7.1.0 -> "Up to date", exit 0.   offline -> "Update check skipped", exit 0.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\revit\skills\am-pyrevit7-setup\tests\test-update-check.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Setup = (Resolve-Path (Join-Path $PSScriptRoot '..\scripts\pyrevit7-setup.ps1')).Path
$Stub = (Resolve-Path (Join-Path $PSScriptRoot 'stub.ps1')).Path
$Base = Join-Path ([IO.Path]::GetTempPath()) ("am-setup-update-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function Invoke-Setup([string[]]$switches, [string]$version, [string]$release) {
    $env:AM_STUB_PY7_VERSION = $version
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Setup @switches -UserAddinsRoot (Join-Path $Base 'user') -MachineAddinsRoot (Join-Path $Base 'machine') -RevitInstallRoot (Join-Path $Base 'install') -Py7Root (Join-Path $Base 'pyRevit-Master') -Py7Exe (Join-Path $Base 'stub\pyrevit.cmd') -ClaudeCli (Join-Path $Base 'stub\claude.cmd') -BackupRoot (Join-Path $Base 'backups') -ReleaseJson $release 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}
function Write-Release([string]$name, [string]$tag, [bool]$withInstaller) {
    $missing = 'file:///' + ((Join-Path $Base 'no-such-folder\pyRevit_x_signed.exe') -replace '\\', '/')
    $assets = @([ordered]@{ name = 'pyRevit_7.1.0.26319_admin_signed.exe'; size = 1048576; digest = ('sha256:' + ('0' * 64)); browser_download_url = $missing })
    if ($withInstaller) { $assets += [ordered]@{ name = 'pyRevit_7.1.0.26319_signed.exe'; size = 1048576; digest = ('sha256:' + ('0' * 64)); browser_download_url = $missing } }
    $p = Join-Path $Base $name
    [IO.File]::WriteAllText($p, ([ordered]@{ tag_name = $tag; assets = $assets } | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))
    return $p
}

try {
    foreach ($d in 'machine', 'user', 'pyRevit-Master', 'install', 'backups', 'stub') { New-Item -ItemType Directory -Force (Join-Path $Base $d) | Out-Null }
    $stubDir = Join-Path $Base 'stub'
    $py7 = Join-Path $stubDir 'pyrevit.cmd'; $claude = Join-Path $stubDir 'claude.cmd'
    "@set `"AM_STUB_ARGS=%*`"`r`n@powershell -NoProfile -ExecutionPolicy Bypass -File `"$Stub`" py7" | Set-Content -LiteralPath $py7 -Encoding Ascii
    "@set `"AM_STUB_ARGS=%*`"`r`n@powershell -NoProfile -ExecutionPolicy Bypass -File `"$Stub`" claude" | Set-Content -LiteralPath $claude -Encoding Ascii
    $state = [ordered]@{ enabled = $true; policy = 'ask'; mcp = [ordered]@{ scope = 'user'; command = $py7; args = 'mcp'; env = @() } }
    [IO.File]::WriteAllText((Join-Path $stubDir 'state.json'), ($state | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))
    $env:AM_STUB_DIR = $stubDir; $env:AM_STUB_PY7 = $py7

    $rel = Write-Release 'release.json' 'v7.1.0.26319+1907' $true
    $relTagOnly = Write-Release 'release-tag-only.json' 'v7.1.0.26319+1907' $false

    # -Install: older installed -> install starts.
    $r = Invoke-Setup @('-Install') '7.0.0.26278' $rel
    Assert-True 'install 7.0.0 vs 7.1.0: says update available' ($r.Out -match 'pyRevit 7\.0\.0 installed, 7\.1\.0 available\. Updating\.') $r.Out
    Assert-True 'install 7.0.0 vs 7.1.0: install started (exit 3 at download, or 2 Revit running)' (($r.Code -eq 3 -and $r.Out -match 'Could not download the pyRevit installer') -or ($r.Code -eq 2 -and $r.Out -match 'Revit is running')) "exit $($r.Code)`n$($r.Out)"
    Assert-True 'install 7.0.0 vs 7.1.0: no skip line' ($r.Out -notmatch 'skipping install') $r.Out

    # -Install: same version -> skip.
    $r = Invoke-Setup @('-Install') '7.1.0.26319' $rel
    Assert-True 'install 7.1.0 vs 7.1.0: exit 0' ($r.Code -eq 0) "exit $($r.Code)`n$($r.Out)"
    Assert-True 'install 7.1.0 vs 7.1.0: up to date, skipped' ($r.Out -match 'Latest release: 7\.1\.0\. Up to date, skipping install') $r.Out
    Assert-True 'install 7.1.0 vs 7.1.0: no download, no installer' ($r.Out -notmatch 'Running installer|Could not download|Revit is running') $r.Out

    # -Install: newer installed -> skip.
    $r = Invoke-Setup @('-Install') '7.2.0.27000' $rel
    Assert-True 'install 7.2.0 vs 7.1.0: exit 0 and skipped' ($r.Code -eq 0 -and $r.Out -match 'Up to date, skipping install') "exit $($r.Code)`n$($r.Out)"

    # -Install: version from the tag when the per-user installer is not in the release.
    $r = Invoke-Setup @('-Install') '7.1.0.26319' $relTagOnly
    Assert-True 'install 7.1.0 vs tag v7.1.0.26319+1907: skipped' ($r.Code -eq 0 -and $r.Out -match 'Latest release: 7\.1\.0\. Up to date') "exit $($r.Code)`n$($r.Out)"

    # -Install: GitHub offline, v7 installed -> warn, continue.
    $r = Invoke-Setup @('-Install') '7.0.0.26278' 'offline'
    Assert-True 'install offline with 7.0.0: exit 0' ($r.Code -eq 0) "exit $($r.Code)`n$($r.Out)"
    Assert-True 'install offline with 7.0.0: WARNING, no install' ($r.Out -match 'WARNING: pyRevit 7\.0\.0 is installed, but the update check failed' -and $r.Out -notmatch 'Running installer') $r.Out

    # -Install -Force offline -> the installer is needed: exit 3.
    $r = Invoke-Setup @('-Install', '-Force') '7.0.0.26278' 'offline'
    Assert-True 'install -Force offline: exit 3' ($r.Code -eq 3 -and $r.Out -match 'Could not read the latest pyRevit release') "exit $($r.Code)`n$($r.Out)"

    # -Verify update check.
    $r = Invoke-Setup @('-Verify') '7.0.0.26278' $rel
    Assert-True 'verify 7.0.0 vs 7.1.0: notice' ($r.Out -match 'pyRevit 7\.0\.0 installed, 7\.1\.0 available\. To update') $r.Out
    Assert-True 'verify 7.0.0 vs 7.1.0: exit 0 (notice, not a problem)' ($r.Code -eq 0) "exit $($r.Code)`n$($r.Out)"
    $r = Invoke-Setup @('-Verify') '7.1.0.26319' $rel
    Assert-True 'verify 7.1.0 vs 7.1.0: up to date, exit 0' ($r.Code -eq 0 -and $r.Out -match 'pyRevit update check: 7\.1\.0 installed, latest release 7\.1\.0\. Up to date') "exit $($r.Code)`n$($r.Out)"
    $r = Invoke-Setup @('-Verify') '7.1.0.26319' 'offline'
    Assert-True 'verify offline: update check skipped, exit 0' ($r.Code -eq 0 -and $r.Out -match 'WARNING: Update check skipped') "exit $($r.Code)`n$($r.Out)"
} finally {
    Remove-Item Env:AM_STUB_PY7_VERSION, Env:AM_STUB_DIR, Env:AM_STUB_PY7 -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $Base -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "$($script:Asserts) assertions, $($script:Fail) failed."
if ($script:Asserts -eq 0) { Write-Host 'FAIL no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
