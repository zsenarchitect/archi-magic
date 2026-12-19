<#
.SYNOPSIS
  Shared reader and writer for the archi-magic marketplace auto-update setting. Dot-source it, then
  call the Am* functions. Used by scripts\auto-update.ps1 (am-welcome), hooks\update-check.ps1
  (read only) and am-doctor (AUTOUPDATE_OFF).

.DESCRIPTION
  Claude Code reads "autoUpdate": true on an extraKnownMarketplaces.<name> entry in the USER
  settings.json (CLAUDE_CONFIG_DIR when set, else %USERPROFILE%\.claude). Claude Code also writes
  autoUpdate into plugins\known_marketplaces.json itself, for example when the user chooses
  /plugin > Marketplaces > archi-magic > Enable auto-update.

  Read rule (Get-AmAutoUpdateState):
    1. An explicit true or false on extraKnownMarketplaces.<market>.autoUpdate in settings.json wins.
    2. Else the value of <market>.autoUpdate in known_marketplaces.json (read only).
    3. Else off: Claude Code leaves auto-update off for third-party marketplaces.

  Write rule (Set-AmAutoUpdateOn): writes ONLY settings.json. It never writes a file under
  plugins\ (a hand edit there with a byte-order mark stops every plugin from loading). It keeps a
  backup copy, keeps every other key, and writes UTF-8 without a byte-order mark.

  Windows PowerShell 5.1 and PowerShell 7. ASCII only. Every name here starts with Am.
#>

function Get-AmAutoUpdateClaudeDir {
    if ($env:CLAUDE_CONFIG_DIR) { return $env:CLAUDE_CONFIG_DIR }
    return (Join-Path $env:USERPROFILE '.claude')
}
function Get-AmAutoUpdateSettingsPath { return (Join-Path (Get-AmAutoUpdateClaudeDir) 'settings.json') }
function Get-AmAutoUpdateKnownPath { return (Join-Path (Get-AmAutoUpdateClaudeDir) 'plugins\known_marketplaces.json') }

function Read-AmJsonObject([string]$Path) {
    # Returns @{ State = 'missing' | 'unreadable' | 'ok'; Obj; Error }. ReadAllText skips a UTF-8 BOM.
    $r = @{ State = 'missing'; Obj = $null; Error = '' }
    if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $r }
    try {
        $t = ([IO.File]::ReadAllText($Path)).TrimStart([char]0xFEFF)
        if (-not $t.Trim()) { $r.State = 'ok'; $r.Obj = New-Object PSObject; return $r }
        $o = ConvertFrom-Json -InputObject $t -ErrorAction Stop
        if ($null -eq $o -or $o.GetType().FullName -ne 'System.Management.Automation.PSCustomObject') { throw 'not a JSON object' }
        $r.State = 'ok'; $r.Obj = $o
    } catch {
        $r.State = 'unreadable'; $r.Error = $_.Exception.Message
    }
    return $r
}

function Get-AmProp($Obj, [string]$Name) {
    if ($null -eq $Obj -or $Obj -isnot [System.Management.Automation.PSCustomObject]) { return $null }
    $p = $Obj.PSObject.Properties[$Name]
    if ($p) { return $p.Value }
    return $null
}

function Get-AmAutoUpdateValue($Entry) {
    # 'true', 'false' or 'not-set' for an entry's autoUpdate.
    $v = Get-AmProp $Entry 'autoUpdate'
    if ($v -is [bool]) { if ($v) { return 'true' } else { return 'false' } }
    return 'not-set'
}

function Get-AmAutoUpdateState {
    param(
        [string]$SettingsPath = '',
        [string]$KnownPath = '',
        [string]$Market = 'archi-magic'
    )
    if (-not $SettingsPath) { $SettingsPath = Get-AmAutoUpdateSettingsPath }
    if (-not $KnownPath) { $KnownPath = Get-AmAutoUpdateKnownPath }
    # Settings / Known: missing | unreadable | no-entry | true | false | not-set
    $r = @{ On = $false; Settings = 'missing'; Known = 'missing'; MarketKnown = $false; Reason = ''; Market = $Market }

    $s = Read-AmJsonObject $SettingsPath
    if ($s.State -eq 'ok') {
        $e = Get-AmProp (Get-AmProp $s.Obj 'extraKnownMarketplaces') $Market
        if ($null -eq $e) { $r.Settings = 'no-entry' } else { $r.Settings = Get-AmAutoUpdateValue $e }
    } else { $r.Settings = $s.State }

    $k = Read-AmJsonObject $KnownPath
    if ($k.State -eq 'ok') {
        $e = Get-AmProp $k.Obj $Market
        if ($null -eq $e) { $r.Known = 'no-entry' } else { $r.Known = Get-AmAutoUpdateValue $e; $r.MarketKnown = $true }
    } else { $r.Known = $k.State }

    if ($r.Settings -eq 'true') {
        $r.On = $true; $r.Reason = "settings.json has extraKnownMarketplaces.$Market.autoUpdate = true"
    } elseif ($r.Settings -eq 'false') {
        $r.Reason = "settings.json has extraKnownMarketplaces.$Market.autoUpdate = false"
    } elseif ($r.Known -eq 'true') {
        $r.On = $true; $r.Reason = "known_marketplaces.json has $Market.autoUpdate = true (set in the /plugin menu)"
    } elseif ($r.Known -eq 'false') {
        $r.Reason = "known_marketplaces.json has $Market.autoUpdate = false"
    } else {
        $sText = switch ($r.Settings) {
            'missing' { 'settings.json not found' }
            'unreadable' { 'settings.json is not valid JSON' }
            'no-entry' { "settings.json has no extraKnownMarketplaces.$Market entry" }
            default { "settings.json entry $Market has no autoUpdate" }
        }
        $kText = switch ($r.Known) {
            'missing' { 'known_marketplaces.json not found' }
            'unreadable' { 'known_marketplaces.json is not valid JSON' }
            'no-entry' { "known_marketplaces.json has no $Market entry (marketplace not added)" }
            default { "known_marketplaces.json entry $Market has no autoUpdate" }
        }
        $r.Reason = "$sText; $kText. Claude Code leaves auto-update off for third-party marketplaces"
    }
    return $r
}

function Set-AmAutoUpdateOn {
    # Returns @{ Ok; Changed; Backup; Message }. Never throws.
    param(
        [string]$SettingsPath = '',
        [string]$Market = 'archi-magic',
        [string]$Repo = 'zsenarchitect/archi-magic'
    )
    $r = @{ Ok = $false; Changed = $false; Backup = ''; Message = '' }
    if (-not $SettingsPath) { $SettingsPath = Get-AmAutoUpdateSettingsPath }
    try {
        $s = Read-AmJsonObject $SettingsPath
        if ($s.State -eq 'unreadable') {
            $r.Message = "cannot read ${SettingsPath}: $($s.Error). Nothing changed. Fix the JSON first (am-doctor, CONFIG_BAD_JSON)."
            return $r
        }
        $obj = if ($s.State -eq 'ok') { $s.Obj } else { New-Object PSObject }

        $ekm = Get-AmProp $obj 'extraKnownMarketplaces'
        if ($null -ne $ekm -and $ekm -isnot [System.Management.Automation.PSCustomObject]) {
            $r.Message = "extraKnownMarketplaces in $SettingsPath is not a JSON object. Nothing changed."
            return $r
        }
        $entry = Get-AmProp $ekm $Market
        if ($null -ne $entry -and $entry -isnot [System.Management.Automation.PSCustomObject]) {
            $r.Message = "extraKnownMarketplaces.$Market in $SettingsPath is not a JSON object. Nothing changed."
            return $r
        }
        if ((Get-AmAutoUpdateValue $entry) -eq 'true') {
            $r.Ok = $true; $r.Message = "Auto-update is already on in $SettingsPath."
            return $r
        }

        if ($null -eq $ekm) {
            $ekm = New-Object PSObject
            $obj | Add-Member -NotePropertyName 'extraKnownMarketplaces' -NotePropertyValue $ekm -Force
        }
        if ($null -eq $entry) {
            $entry = New-Object PSObject
            $src = New-Object PSObject
            $src | Add-Member -NotePropertyName 'source' -NotePropertyValue 'github'
            $src | Add-Member -NotePropertyName 'repo' -NotePropertyValue $Repo
            $entry | Add-Member -NotePropertyName 'source' -NotePropertyValue $src
            $ekm | Add-Member -NotePropertyName $Market -NotePropertyValue $entry -Force
        }
        $entry | Add-Member -NotePropertyName 'autoUpdate' -NotePropertyValue $true -Force

        $json = ConvertTo-Json -InputObject $obj -Depth 20
        # Check the text before it replaces the file.
        $null = ConvertFrom-Json -InputObject $json -ErrorAction Stop

        if ($s.State -eq 'ok') {
            $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
            $bak = "$SettingsPath.archi-magic-backup-$stamp"; $n = 2
            while (Test-Path -LiteralPath $bak) { $bak = "$SettingsPath.archi-magic-backup-$stamp-$n"; $n++ }
            Copy-Item -LiteralPath $SettingsPath -Destination $bak -Force
            $r.Backup = $bak
        } else {
            $dir = Split-Path -Parent $SettingsPath
            if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
        }
        # UTF-8 without a byte-order mark: Set-Content and Out-File in Windows PowerShell 5.1 add one.
        [IO.File]::WriteAllText($SettingsPath, $json, (New-Object Text.UTF8Encoding $false))
        $r.Ok = $true; $r.Changed = $true
        $r.Message = "Auto-update for $Market is on in $SettingsPath."
    } catch {
        $r.Message = "cannot write ${SettingsPath}: $($_.Exception.Message)"
        if ($r.Backup) { $r.Message += " The backup is $($r.Backup)." }
    }
    return $r
}
