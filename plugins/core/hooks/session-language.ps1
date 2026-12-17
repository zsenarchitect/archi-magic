<#
.SYNOPSIS
  archi-magic hook: after the session rules, add one line when the user set a language
  other than English in am-welcome.

.DESCRIPTION
  Runs on SessionStart. Reads "language" from %LOCALAPPDATA%\archi-magic\settings.json
  (or ARCHI_MAGIC_SETTINGS). Prints nothing when there is no file, no value, an English
  value, or an invalid value. The value is checked again here, so an edited file can never
  put odd text into the session. Valid: letters of any script, spaces, hyphen, parentheses;
  1 to 40 characters (same rule as plugins/core/skills/am-welcome/scripts/language.ps1).

  This file is ASCII only. The output is UTF-8 without a byte-order mark. Always exit 0.
  Test parameter: -SettingsFile.
#>
param([string]$SettingsFile = '')
$ErrorActionPreference = 'Stop'
try {
    if (-not $SettingsFile) { $SettingsFile = $env:ARCHI_MAGIC_SETTINGS }
    if (-not $SettingsFile) {
        $base = $env:LOCALAPPDATA
        if (-not $base -and $env:USERPROFILE) { $base = Join-Path $env:USERPROFILE 'AppData\Local' }
        if (-not $base) { exit 0 }
        $SettingsFile = Join-Path (Join-Path $base 'archi-magic') 'settings.json'
    }
    if (-not (Test-Path -LiteralPath $SettingsFile)) { exit 0 }
    $obj = [IO.File]::ReadAllText($SettingsFile) | ConvertFrom-Json
    if ($null -eq $obj) { exit 0 }
    $v = $obj.language
    if ($v -isnot [string]) { exit 0 }
    $v = $v.Trim()
    if ($v.Length -lt 1 -or $v.Length -gt 40) { exit 0 }
    if ($v -notmatch '^[\p{L}\p{M}][\p{L}\p{M} \-()]*\z') { exit 0 }
    # English (or an en tag) is the default: no extra line.
    if ($v -match '^(?i:en|english)(?:[ \-(].*)?\z') { exit 0 }
    $line = "Language setting (am-welcome): $v. Write to the user in $v, same short-sentence style. Code, file names, tool names, commands, error text and GitHub posts stay in English." + "`n"
    $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($line)
    $out = [Console]::OpenStandardOutput()
    $out.Write($bytes, 0, $bytes.Length)
    $out.Flush()
} catch { }
exit 0
