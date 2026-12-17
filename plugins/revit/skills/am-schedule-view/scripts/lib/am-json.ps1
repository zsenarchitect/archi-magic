# am-json.ps1 - shared JSON helper for Windows PowerShell 5.1 and PowerShell 7.
# Source file: scripts/lib/am-json.ps1. A skill uses a checked copy (see scripts/lib/shared-files.ps1).
# Use it when the JSON can be large. Dot-source it from the script's own folder:
#   . "$PSScriptRoot\lib\am-json.ps1"
# Problems that it solves:
#   - ConvertFrom-Json in Windows PowerShell 5.1 stops at about 2 MB of text.
#     Read-AmJson has no length limit.
#   - A function that returns a list unrolls it. A list with one item becomes one value.
#     Read-AmJson and Get-AmField return the value with a comma, so a list stays a list.
#   - Get-AmField reads a field from a dictionary (JavaScriptSerializer) and from a PSObject.
#   - ConvertTo-AmScriptJson makes JSON text safe inside an HTML <script> tag.
# Use the functions in this file. Do not call ConvertFrom-Json for large data.

$script:AmJsonSerializer = $null
try {
    Add-Type -AssemblyName System.Web.Extensions -ErrorAction Stop
    $script:AmJsonSerializer = New-Object System.Web.Script.Serialization.JavaScriptSerializer
    $script:AmJsonSerializer.MaxJsonLength = [int]::MaxValue
    $script:AmJsonSerializer.RecursionLimit = 256
    # A broken serializer fails on the first call (seen on some PS 7 hosts); probe it.
    [void]$script:AmJsonSerializer.DeserializeObject('{}')
} catch { $script:AmJsonSerializer = $null }

# True when the reader has no 2 MB limit (JavaScriptSerializer is available).
function Test-AmJsonUncapped { return ($null -ne $script:AmJsonSerializer) }

# Parse JSON text. Objects become dictionaries, or PSObjects when only ConvertFrom-Json is available.
function Read-AmJson([string]$Text) {
    if ($script:AmJsonSerializer) { return , $script:AmJsonSerializer.DeserializeObject($Text) }
    return , ($Text | ConvertFrom-Json)
}

# Write an object as JSON text with the same serializer (no length limit). Needs JavaScriptSerializer.
function ConvertTo-AmJson($Value) {
    if (-not $script:AmJsonSerializer) { throw 'JavaScriptSerializer is not available.' }
    return $script:AmJsonSerializer.Serialize($Value)
}

# Read one field from a dictionary or a PSObject. Returns $null when the field is missing.
function Get-AmField($Object, [string]$Name) {
    if ($null -eq $Object) { return $null }
    if ($Object -is [System.Collections.IDictionary]) {
        if ($Object.ContainsKey($Name)) { return , $Object[$Name] } else { return $null }
    }
    $p = $Object.PSObject.Properties[$Name]
    if ($p) { return , $p.Value } else { return $null }
}

# True when the dictionary or PSObject has the field.
function Test-AmField($Object, [string]$Name) {
    if ($null -eq $Object) { return $false }
    if ($Object -is [System.Collections.IDictionary]) { return $Object.ContainsKey($Name) }
    return [bool]$Object.PSObject.Properties[$Name]
}

# Make JSON text safe inside <script type="application/json">. Every "<" in valid JSON is in a string,
# so the JSON escape < keeps the data the same and leaves no "</script" or "<!--".
# String.Replace is fast on large text.
function ConvertTo-AmScriptJson([string]$JsonText) {
    return $JsonText.Replace('<', '\u003c')
}
