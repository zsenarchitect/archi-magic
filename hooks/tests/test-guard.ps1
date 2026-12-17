<#
.SYNOPSIS
  Tests for hooks/guard.ps1 (meta guard hook G1). Hermetic: temp installed_plugins.json
  and settings.json fixtures, temp plugin folders with real manifests.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-guard.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Hook = (Resolve-Path (Join-Path $PSScriptRoot '..\guard.ps1')).Path
$Shell = (Get-Process -Id $PID).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-guard-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function New-Plugin([string]$name, [string[]]$deps) {
    $dir = Join-Path $Root "cache\$name"
    New-Item -ItemType Directory -Force (Join-Path $dir '.claude-plugin') | Out-Null
    $man = [ordered]@{ name = $name; dependencies = $deps }
    [IO.File]::WriteAllText((Join-Path $dir '.claude-plugin\plugin.json'), ($man | ConvertTo-Json -Compress))
    return $dir
}
function Write-Installed([hashtable]$entries) {
    $plugins = [ordered]@{}
    foreach ($k in $entries.Keys) {
        $plugins[$k] = @([ordered]@{ scope = 'user'; installPath = $entries[$k]; version = 'aaaaaaaaaaaa'; gitCommitSha = 'aaaaaaaaaaaa0000000000000000000000000000' })
    }
    $path = Join-Path $Root 'installed_plugins.json'
    [IO.File]::WriteAllText($path, ([ordered]@{ version = 2; plugins = $plugins } | ConvertTo-Json -Depth 6))
    return $path
}
function Invoke-Guard([string]$installed, [string]$settings) {
    $out = & $Shell -NoProfile -ExecutionPolicy Bypass -File $Hook -InstalledPluginsJson $installed -SettingsJson $settings 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out.Trim() }
}

try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $meta = New-Plugin 'archi-magic' @('archi-magic-core', 'archi-magic-revit', 'archi-magic-rhino')
    $core = New-Plugin 'archi-magic-core' @('superpowers', 'frontend-design')
    $revit = New-Plugin 'archi-magic-revit' @('archi-magic-core')
    $rhino = New-Plugin 'archi-magic-rhino' @('archi-magic-core')
    $sp = New-Plugin 'superpowers' @()
    $fd = New-Plugin 'frontend-design' @()
    $noSettings = Join-Path $Root 'no-settings.json'

    # 1. Everything installed: silent, exit 0.
    $json = Write-Installed @{
        'archi-magic@archi-magic' = $meta; 'archi-magic-core@archi-magic' = $core
        'archi-magic-revit@archi-magic' = $revit; 'archi-magic-rhino@archi-magic' = $rhino
        'superpowers@archi-magic' = $sp; 'frontend-design@archi-magic' = $fd
    }
    $r = Invoke-Guard $json $noSettings
    Assert-True 'all installed: silent' ($r.Code -eq 0 -and $r.Out -eq '') "code=$($r.Code) out=$($r.Out)"

    # 2. Core/revit/rhino missing (update without reload): warning with install lines.
    $json = Write-Installed @{ 'archi-magic@archi-magic' = $meta }
    $r = Invoke-Guard $json $noSettings
    Assert-True 'parts missing: warns' ($r.Code -eq 0 -and $r.Out -match 'systemMessage') "code=$($r.Code) out=$($r.Out)"
    Assert-True 'parts missing: core install line' ($r.Out -match '/plugin install archi-magic-core@archi-magic') $r.Out
    Assert-True 'parts missing: revit install line' ($r.Out -match '/plugin install archi-magic-revit@archi-magic') $r.Out
    Assert-True 'parts missing: rhino install line' ($r.Out -match '/plugin install archi-magic-rhino@archi-magic') $r.Out
    Assert-True 'parts missing: reload first' ($r.Out -match '/reload-plugins') $r.Out

    # 3. One part disabled in settings.json: enable line, no install line for it.
    $json = Write-Installed @{
        'archi-magic@archi-magic' = $meta; 'archi-magic-core@archi-magic' = $core
        'archi-magic-revit@archi-magic' = $revit; 'archi-magic-rhino@archi-magic' = $rhino
        'superpowers@archi-magic' = $sp; 'frontend-design@archi-magic' = $fd
    }
    $settings = Join-Path $Root 'settings.json'
    [IO.File]::WriteAllText($settings, '{ "enabledPlugins": { "archi-magic-rhino@archi-magic": false } }')
    $r = Invoke-Guard $json $settings
    Assert-True 'rhino disabled: enable line' ($r.Out -match '/plugin enable archi-magic-rhino@archi-magic') $r.Out
    Assert-True 'rhino disabled: no install line' ($r.Out -notmatch '/plugin install archi-magic-rhino') $r.Out

    # 4. No installed_plugins.json: silent (not a marketplace install).
    $r = Invoke-Guard (Join-Path $Root 'nope.json') $noSettings
    Assert-True 'no installed file: silent' ($r.Code -eq 0 -and $r.Out -eq '') "code=$($r.Code) out=$($r.Out)"

    # 5. Core-only install (no meta): silent. The guard ships with the meta only,
    #    but it must not warn a core-only user if it ever runs.
    $json = Write-Installed @{
        'archi-magic-core@archi-magic' = $core
        'superpowers@archi-magic' = $sp; 'frontend-design@archi-magic' = $fd
    }
    $r = Invoke-Guard $json $noSettings
    Assert-True 'core only: silent' ($r.Code -eq 0 -and $r.Out -eq '') "code=$($r.Code) out=$($r.Out)"
} finally {
    Remove-Item -Recurse -Force $Root -ErrorAction SilentlyContinue
}
Write-Host "$($script:Asserts - $script:Fail)/$($script:Asserts) guard asserts passed"
if ($script:Fail -gt 0) { exit 1 }
exit 0
