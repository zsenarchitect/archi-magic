<#
.SYNOPSIS
  Read or turn on Claude Code auto-update for the archi-magic marketplace.

.DESCRIPTION
  -Action get   Prints "on" or "off" on the first line, then "reason: <why>". Changes nothing.
                Reads extraKnownMarketplaces.archi-magic.autoUpdate in the USER settings.json, and
                archi-magic.autoUpdate in plugins\known_marketplaces.json (read only).
  -Action set   Keeps a backup copy of settings.json (settings.json.archi-magic-backup-<time>,
                next to it), then writes "autoUpdate": true into extraKnownMarketplaces.archi-magic.
                Adds the entry with its GitHub source when it is missing. Keeps every other key.
                Writes UTF-8 without a byte-order mark. Never writes a file under plugins\.
                Run it only after the user says yes.

  The setting applies after a restart of Claude Code or /reload-plugins.
  The menu does the same: /plugin > Marketplaces > archi-magic > Enable auto-update.

  Paths follow CLAUDE_CONFIG_DIR when it is set, else %USERPROFILE%\.claude.
  Test parameters: -SettingsJson, -KnownMarketplacesJson.
  Exit 0 = done. Exit 1 = file problem (nothing changed). Exit 2 = bad input.
  Windows PowerShell 5.1 and PowerShell 7. ASCII only.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\scripts\auto-update.ps1 -Action get
#>
param(
    [string]$Action = 'get',
    [string]$SettingsJson = '',
    [string]$KnownMarketplacesJson = '',
    [string]$Market = 'archi-magic'
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib\am-autoupdate.ps1')

$Action = ([string]$Action).Trim().ToLowerInvariant()
if (@('get', 'set') -notcontains $Action) {
    [Console]::Error.WriteLine("auto-update: unknown -Action '$Action'. Use get or set.")
    exit 2
}

if ($Action -eq 'get') {
    $st = Get-AmAutoUpdateState -SettingsPath $SettingsJson -KnownPath $KnownMarketplacesJson -Market $Market
    if ($st.On) { Write-Output 'on' } else { Write-Output 'off' }
    Write-Output ('reason: ' + $st.Reason)
    exit 0
}

$res = Set-AmAutoUpdateOn -SettingsPath $SettingsJson -Market $Market
if (-not $res.Ok) {
    [Console]::Error.WriteLine('auto-update: ' + $res.Message)
    exit 1
}
Write-Output $res.Message
if ($res.Backup) { Write-Output ('Backup: ' + $res.Backup) }
if ($res.Changed) { Write-Output 'It applies after a restart of Claude Code, or after /reload-plugins.' }
exit 0
