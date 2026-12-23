# Shared read-only helpers for the am-revit-install-doctor scripts.
# Dot-source this file. It opens files for reading only and changes nothing.

$AmOdisLogNames = @('Install.log', 'Setup.log', 'DDA-UI.log')

function Get-AmOdisLogDir {
    param([string]$LogDir)
    if ($LogDir) { return $LogDir }
    if ($env:LOCALAPPDATA) { return (Join-Path $env:LOCALAPPDATA 'Autodesk\ODIS') }
    return ''
}

# Open a log while the installer still writes it.
function Open-AmLogStream {
    param([string]$Path)
    return (New-Object IO.FileStream -ArgumentList $Path, ([IO.FileMode]::Open), ([IO.FileAccess]::Read), ([IO.FileShare]'ReadWrite, Delete'))
}

# UTF-8 or UTF-16, with or without a byte-order mark. Codes and identifiers are ASCII,
# so a log in another locale or code page still matches.
function Get-AmLogEncoding {
    param($Stream)
    $buf = New-Object byte[] 512
    $n = $Stream.Read($buf, 0, $buf.Length)
    $Stream.Position = 0
    if ($n -ge 2 -and $buf[0] -eq 0xFF -and $buf[1] -eq 0xFE) { return [Text.Encoding]::Unicode }
    if ($n -ge 2 -and $buf[0] -eq 0xFE -and $buf[1] -eq 0xFF) { return [Text.Encoding]::BigEndianUnicode }
    $odd = 0; $even = 0
    for ($i = 0; $i -lt $n; $i++) {
        if ($buf[$i] -eq 0) { if ($i % 2) { $odd++ } else { $even++ } }
    }
    if ($odd -gt ($n / 5) -and $odd -gt $even) { return [Text.Encoding]::Unicode }
    if ($even -gt ($n / 5) -and $even -gt $odd) { return [Text.Encoding]::BigEndianUnicode }
    return [Text.Encoding]::UTF8
}

# Log text is data. Remove user names and e-mail addresses, control characters, and cut it short.
function Protect-AmLogText {
    param([string]$Text, [int]$Max = 220)
    if (-not $Text) { return '' }
    $t = $Text -replace '[\x00-\x1F\x7F]', ' '
    $t = $t -replace '(?i)([A-Z]:[\\/]+(?:Users|Documents and Settings)[\\/]+)[^\\/"'']+', '$1<user>'
    $t = $t -replace '[\w.+-]+@[\w-]+(\.[\w-]+)+', '<email>'
    $t = $t -replace '\\\\[^\\\s"'']+\\[^\\\s"'']+', '\\<server>\<share>'
    $t = $t.Trim()
    if ($t.Length -gt $Max) { $t = $t.Substring(0, $Max) + '...' }
    return $t
}
