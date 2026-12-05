<#
.SYNOPSIS
  Read or save the language that archi-magic skills use to talk to this user.

.DESCRIPTION
  One small JSON file on this computer, never in the archi-magic repository:
    %LOCALAPPDATA%\archi-magic\settings.json     {"language": "..."}
  An office can share one file: set ARCHI_MAGIC_SETTINGS to its full path.
  Other keys in the file stay as they are.

  A valid value is a short language name or tag: letters of any script (CJK included),
  spaces, hyphens and parentheses; 1 to 40 characters. Anything else is rejected.

  -Action get                  prints the saved language, or "not-set" (skills then use English).
  -Action set -Value <text>    saves the language.
  -Action set -Preset en|zh    saves "English" or the Chinese preset (no typing of Chinese text needed).
  -Action set -ValueFile <f>   saves the text of a UTF-8 file. Use it for a non-ASCII name that
                               a command line may damage (Windows PowerShell 5.1 code page).
  -Action clear                removes the saved language.
  -Action path                 prints the full path of the file.

  Exit 0 = done. Exit 2 = bad input (not saved). Exit 1 = file problem.
  This file is ASCII only. The Chinese preset is built from code points at run time.

  Test parameter: -File (the JSON file).
#>
param(
    [string]$Action = 'get',
    [string]$Value = '',
    [string]$Preset = '',
    [string]$ValueFile = '',
    [string]$File = ''
)
$ErrorActionPreference = 'Stop'
$MaxLength = 40

function Fail([int]$Code, [string]$Message) {
    [Console]::Error.WriteLine('language: ' + $Message)
    exit $Code
}

function Get-SettingsPath {
    if ($File) { return $File }
    if ($env:ARCHI_MAGIC_SETTINGS) { return $env:ARCHI_MAGIC_SETTINGS }
    $base = $env:LOCALAPPDATA
    if (-not $base -and $env:USERPROFILE) { $base = Join-Path $env:USERPROFILE 'AppData\Local' }
    if (-not $base) { return '' }
    return (Join-Path (Join-Path $base 'archi-magic') 'settings.json')
}

# Same rule as hooks/session-language.ps1. Returns the trimmed value, or $null when invalid.
function Get-ValidLanguage($Text) {
    if ($null -eq $Text -or $Text -isnot [string]) { return $null }
    $t = $Text.Trim()
    if ($t.Length -lt 1 -or $t.Length -gt $MaxLength) { return $null }
    if ($t -notmatch '^[\p{L}\p{M}][\p{L}\p{M} \-()]*\z') { return $null }
    return $t
}

$Action = $Action.Trim().ToLowerInvariant()
if (@('get', 'set', 'clear', 'path') -notcontains $Action) { Fail 2 "unknown -Action '$Action'. Use get, set, clear or path." }
$path = Get-SettingsPath
if (-not $path) { Fail 1 'no file location: LOCALAPPDATA is not set. Give -File or set ARCHI_MAGIC_SETTINGS.' }
if ($Action -eq 'path') { Write-Output $path; exit 0 }

# Read the file into an ordered dictionary. A missing or empty file gives an empty one.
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
        Fail 1 ("cannot read {0}: {1}. Fix or delete the file, then save again." -f $path, $_.Exception.Message)
    }
}

function Save-State {
    $dir = Split-Path -Parent $path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $o = New-Object PSObject
    foreach ($k in $state.Keys) { $o | Add-Member -NotePropertyName $k -NotePropertyValue $state[$k] }
    $json = ConvertTo-Json -InputObject $o -Depth 6
    if ($state.Count -eq 0) { $json = '{}' }
    # UTF-8 without a byte-order mark: Windows PowerShell 5.1 Set-Content would add one.
    [IO.File]::WriteAllText($path, $json, (New-Object Text.UTF8Encoding $false))
}

if ($Action -eq 'get') {
    $v = $null
    if ($state.Contains('language')) { $v = Get-ValidLanguage $state['language'] }
    if ($v) { Write-Output $v } else { Write-Output 'not-set' }
    exit 0
}

if ($Action -eq 'clear') {
    if (-not $state.Contains('language')) { Write-Output 'not-set'; exit 0 }
    $state.Remove('language')
    try { Save-State } catch { Fail 1 ("cannot write {0}: {1}" -f $path, $_.Exception.Message) }
    Write-Output 'Removed language.'
    exit 0
}

# set
$new = $Value
if ($Preset) {
    switch ($Preset.Trim().ToLowerInvariant()) {
        'en' { $new = 'English' }
        'zh' { $new = ([string][char]0x4E2D + [char]0x6587 + ' (Chinese)') }
        default { Fail 2 "unknown -Preset '$Preset'. Use en or zh." }
    }
} elseif ($ValueFile) {
    try { $new = [IO.File]::ReadAllText($ValueFile) } catch { Fail 1 "cannot read -ValueFile: $($_.Exception.Message)" }
}
$clean = Get-ValidLanguage $new
if (-not $clean) {
    Fail 2 "not a valid language. Use a short name or tag (letters, spaces, hyphen, parentheses; 1 to $MaxLength characters). Nothing was saved."
}
$state['language'] = $clean
try { Save-State } catch { Fail 1 ("cannot write {0}: {1}" -f $path, $_.Exception.Message) }
Write-Output ("Saved language: {0}" -f $clean)
exit 0
