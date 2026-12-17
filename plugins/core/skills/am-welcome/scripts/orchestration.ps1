<#
.SYNOPSIS
  Read or save this user's local orchestrator-mode preference.

.DESCRIPTION
  Stores orchestrator_mode as a Boolean in the per-user settings file:
    %LOCALAPPDATA%\archi-magic\settings.json
  It preserves other keys. It never writes to an office-shared settings file.

  -Action get       prints enabled, disabled, or not-set (default is disabled).
  -Action enable    saves true.
  -Action disable   saves false.
  -Action clear     removes only this preference.
  -Action path      prints the settings path.

  Exit 0 = done. Exit 1 = file problem. Exit 2 = bad input.
  This file is ASCII only. Test parameter: -SettingsFile.
#>
param(
    [string]$Action = 'get',
    [string]$SettingsFile = ''
)
$ErrorActionPreference = 'Stop'

function Fail([int]$Code, [string]$Message) {
    [Console]::Error.WriteLine('orchestration: ' + $Message)
    exit $Code
}

function Get-SettingsPath {
    if ($SettingsFile) { return $SettingsFile }
    $base = $env:LOCALAPPDATA
    if (-not $base -and $env:USERPROFILE) { $base = Join-Path $env:USERPROFILE 'AppData\Local' }
    if (-not $base) { return '' }
    return (Join-Path (Join-Path $base 'archi-magic') 'settings.json')
}

$Action = $Action.Trim().ToLowerInvariant()
if (@('get', 'enable', 'disable', 'clear', 'path') -notcontains $Action) {
    Fail 2 "unknown -Action '$Action'. Use get, enable, disable, clear or path."
}
$path = Get-SettingsPath
if (-not $path) { Fail 1 'no per-user settings path: LOCALAPPDATA is not set. Give -SettingsFile for a test.' }
if ($Action -eq 'path') { Write-Output $path; exit 0 }

$state = [ordered]@{}
if (Test-Path -LiteralPath $path) {
    try {
        $text = [IO.File]::ReadAllText($path)
        if ($text.Trim()) {
            $obj = $text | ConvertFrom-Json
            if ($null -eq $obj -or $obj.GetType().FullName -ne 'System.Management.Automation.PSCustomObject') { throw 'not a JSON object' }
            foreach ($p in $obj.PSObject.Properties) { $state[$p.Name] = $p.Value }
        }
    } catch {
        if ($Action -eq 'get') { Write-Output 'not-set'; exit 0 }
        Fail 1 ("cannot read {0}: {1}. Fix or back up the file, then try again." -f $path, $_.Exception.Message)
    }
}

function Save-State {
    $dir = Split-Path -Parent $path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $o = New-Object PSObject
    foreach ($k in $state.Keys) { $o | Add-Member -NotePropertyName $k -NotePropertyValue $state[$k] }
    $json = if ($state.Count -eq 0) { '{}' } else { ConvertTo-Json -InputObject $o -Depth 8 }
    [IO.File]::WriteAllText($path, $json, (New-Object Text.UTF8Encoding $false))
}

if ($Action -eq 'get') {
    if (-not $state.Contains('orchestrator_mode') -or $state['orchestrator_mode'] -isnot [bool]) {
        Write-Output 'not-set'; exit 0
    }
    if ($state['orchestrator_mode']) { Write-Output 'enabled' } else { Write-Output 'disabled' }
    exit 0
}

if ($Action -eq 'clear') {
    if (-not $state.Contains('orchestrator_mode')) { Write-Output 'not-set'; exit 0 }
    $state.Remove('orchestrator_mode')
    try { Save-State } catch { Fail 1 ("cannot write {0}: {1}" -f $path, $_.Exception.Message) }
    Write-Output 'Removed orchestrator-mode preference.'
    exit 0
}

$state['orchestrator_mode'] = ($Action -eq 'enable')
try { Save-State } catch { Fail 1 ("cannot write {0}: {1}" -f $path, $_.Exception.Message) }
if ($Action -eq 'enable') { Write-Output 'Enabled orchestrator mode for this user.' }
else { Write-Output 'Disabled orchestrator mode for this user.' }
exit 0
