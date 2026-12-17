<#
.SYNOPSIS
  archi-magic meta guard hook (G1, docs/plans/2026-10-24-plugin-split.md). The meta plugin
  archi-magic holds no skills; it only depends on archi-magic-core, archi-magic-revit and
  archi-magic-rhino. An update that skips /reload-plugins can leave the meta installed with
  its dependencies missing, and then no skill and no core hook runs. This hook is the one
  part that still runs in that state: it warns and prints the exact fix.

.DESCRIPTION
  Reads installed_plugins.json and settings.json through scripts/lib/am-plugins.ps1
  (CLAUDE_CONFIG_DIR, else %USERPROFILE%\.claude). Silent when every dependency is
  installed and enabled, and silent on any read error (never block the session).
  Test parameters: -InstalledPluginsJson, -SettingsJson.
#>
param(
    [string]$InstalledPluginsJson = '',
    [string]$SettingsJson = ''
)
$ErrorActionPreference = 'Stop'
try {
    $lib = Join-Path $PSScriptRoot '..\scripts\lib\am-plugins.ps1'
    if (-not (Test-Path -LiteralPath $lib)) { exit 0 }
    . $lib
    if (-not $InstalledPluginsJson) { $InstalledPluginsJson = Get-AmInstalledPluginsPath }
    if (-not $SettingsJson) { $SettingsJson = Get-AmSettingsPath }
    $state = Get-AmDepsState -InstalledPluginsJson $InstalledPluginsJson -SettingsJson $SettingsJson
    $parts = @('archi-magic-core', 'archi-magic-revit', 'archi-magic-rhino')
    $missingParts = @()
    if ($state.State -eq 'missing') {
        $missingParts = @($state.Missing | Where-Object { $parts -contains (($_ -split '@')[0]) })
    }
    # A part that is installed but disabled in settings.json also does not load.
    $disabledParts = @(Get-AmDisabledKeys $SettingsJson | Where-Object { $parts -contains (($_ -split '@')[0]) })
    if ($missingParts.Count -eq 0 -and $disabledParts.Count -eq 0) { exit 0 }
    $lines = @('archi-magic: part of archi-magic is not installed, so its skills do not load.')
    $lines += 'Run /reload-plugins. If the skills are still missing, run:'
    foreach ($k in $missingParts) {
        $name = ($k -split '@')[0]
        $lines += "  /plugin install $name@archi-magic"
    }
    foreach ($k in $disabledParts) {
        $name = ($k -split '@')[0]
        $lines += "  /plugin enable $name@archi-magic"
    }
    $lines += 'Then start a new session.'
    $out = @{ systemMessage = ($lines -join "`n") } | ConvertTo-Json -Compress
    [Console]::Out.Write($out)
} catch { }
exit 0
