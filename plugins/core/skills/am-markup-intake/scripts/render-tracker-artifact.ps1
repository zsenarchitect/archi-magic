<#
.SYNOPSIS
  Build the markup tracker as one self-contained page to publish as a claude.ai artifact, and keep
  the artifact slug and version next to the tracker so a later run publishes to the same URL.

.DESCRIPTION
  Build the page:
    render-tracker-artifact.ps1 -Json <tracker.schedules.json> -Out <page.html> [-Title <text>] [-State <tracker.artifact.json>]

  Add -KeysOut <tracker.artifact-keys.json> to also write the row keys (key, row number, sheet, location).
  Claude reads the statuses that people save on the page from the page database. It uses this file to
  tell which tracker row each database document belongs to.

  Remember a publish (run it after the artifact tool returns slug, version and url):
    render-tracker-artifact.ps1 -State <tracker.artifact.json> -SaveState -Slug <uuid> -Version <id> [-Url <url>] [-Title <text>]

  The input is the "schedules" file that consolidate.py writes (or that you write by hand when there
  is no Python). The script reads the table named "Action tracker" by its column names: "#", "Sheet",
  "Location", "Markup text (verbatim)", "Request (interpreted)", "Type", "Priority", "Confidence",
  "Source", "Next step", "Model check", "Flags". "#", "Sheet" and the verbatim text must exist.

  Each row gets a stable key: a hash of sheet, location and verbatim text. The page stores row status
  and assignee under that key in its database. A rebuilt page keeps the statuses of rows whose sheet,
  location and text did not change. A row number change does not matter.

  The page embeds the rows as JSON text. The script writes that JSON itself and never round-trips it
  through ConvertTo-Json (Windows PowerShell 5.1 escapes and truncates it in ways that differ from
  PowerShell 7). Every "<" in the JSON is written as the JSON escape <, so row text can never
  close the script tag. The page also holds a plain view: the same rows as plain HTML tables. It shows
  when page scripts do not run (for example, a static snapshot in the Browser pane).

  Exit codes: 0 ok, 1 bad input, 2 template missing, 3 the page is over 16 MiB (the artifact limit).
  Windows PowerShell 5.1 and PowerShell 7. ASCII only.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File render-tracker-artifact.ps1 -Json tracker.schedules.json -Out tracker-artifact.html -State tracker.artifact.json
#>
param(
    [string]$Json,
    [string]$Out,
    [string]$Title,
    [string]$State,
    [string]$KeysOut,
    [switch]$SaveState,
    [string]$Slug,
    [string]$Version,
    [string]$Url
)
$ErrorActionPreference = 'Stop'
$utf8 = New-Object Text.UTF8Encoding $false
$LimitBytes = 16MB
$ArtifactCapabilities = '{"db":{},"user":{},"comments":{"composer_only":true},"downloads":true}'

# ---- JSON helpers (no ConvertTo-Json: see the notes above) ----
$script:jsonRx = New-Object System.Text.RegularExpressions.Regex ('[\x00-\x1f<>&' + [char]0x2028 + [char]0x2029 + ']')
function ConvertTo-JsonText($value) {
    $s = [string]$value
    # Common marks first (String.Replace is fast), then one pass for every other control character,
    # "<", ">", "&" and the two line separators, which become a backslash-u escape.
    $s = $s.Replace('\', '\\').Replace('"', '\"').Replace("`b", '\b').Replace("`t", '\t').Replace("`n", '\n').Replace("`f", '\f').Replace("`r", '\r')
    $s = $script:jsonRx.Replace($s, { param($m) '\u' + ([int]$m.Value[0]).ToString('x4') })
    return '"' + $s + '"'
}
function ConvertTo-HtmlText($value) {
    $s = [System.Net.WebUtility]::HtmlEncode([string]$value)
    # "_" as an entity, so row text can never form a template placeholder such as __DATA_JSON__.
    return $s.Replace('_', '&#95;')
}
# Windows PowerShell 5.1 ConvertFrom-Json stops at about 2 MB of text. JavaScriptSerializer has no cap.
# It does not exist in PowerShell 7 on Linux or macOS; then ConvertFrom-Json is used.
$script:ser = $null
try {
    Add-Type -AssemblyName System.Web.Extensions -ErrorAction Stop
    $script:ser = New-Object System.Web.Script.Serialization.JavaScriptSerializer
    $script:ser.MaxJsonLength = [int]::MaxValue
    $script:ser.RecursionLimit = 256
    # A broken serializer fails on the first call (seen on some PS 7 hosts); probe it.
    [void]$script:ser.DeserializeObject('{}')
} catch { $script:ser = $null }
function ConvertFrom-JsonText([string]$text) {
    if ($script:ser) { return , $script:ser.DeserializeObject($text) }
    return , ($text | ConvertFrom-Json)
}
function Get-Field($o, [string]$name) {
    if ($null -eq $o) { return $null }
    if ($o -is [System.Collections.IDictionary]) { if ($o.ContainsKey($name)) { return , $o[$name] } else { return $null } }
    $p = $o.PSObject.Properties[$name]
    if ($p) { return , $p.Value } else { return $null }
}
function Get-List($o, [string]$name) {
    $v = Get-Field $o $name
    if ($null -eq $v) { return , @() }
    return , @($v)
}
function Read-JsonFile([string]$path) {
    $raw = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $path).ProviderPath, $utf8)
    if ($raw.Length -gt 0 -and $raw[0] -eq [char]0xFEFF) { $raw = $raw.Substring(1) }
    return (ConvertFrom-JsonText $raw)
}
function Resolve-OutPath([string]$path) {
    if ([IO.Path]::IsPathRooted($path)) { return [IO.Path]::GetFullPath($path) }
    return [IO.Path]::GetFullPath((Join-Path (Get-Location).ProviderPath $path))
}
function Write-Utf8File([string]$path, [string]$text) {
    $full = Resolve-OutPath $path
    $dir = Split-Path -Parent $full
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    [IO.File]::WriteAllText($full, $text, $utf8)
    return $full
}

# ---- mode 2: remember a publish ----
if ($SaveState) {
    if (-not $State) { Write-Host 'FAIL: give -State <file> with -SaveState'; exit 1 }
    if ($Slug -notmatch '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$') {
        Write-Host 'FAIL: -Slug must be the artifact slug (a UUID such as 123e4567-e89b-12d3-a456-426614174000)'; exit 1
    }
    if (-not $Version -or $Version.Length -gt 200) { Write-Host 'FAIL: give -Version (the version id the publish returned)'; exit 1 }
    if ($Url -and $Url -notmatch '^https://') { Write-Host 'FAIL: -Url must start with https://'; exit 1 }
    $stamp = [DateTime]::UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'")
    $text = '{"kind":"am-artifact-state","skill":"am-markup-intake","slug":' + (ConvertTo-JsonText $Slug.ToLowerInvariant()) +
        ',"version":' + (ConvertTo-JsonText $Version) + ',"url":' + (ConvertTo-JsonText $Url) +
        ',"title":' + (ConvertTo-JsonText $Title) + ',"publishedAt":' + (ConvertTo-JsonText $stamp) +
        ',"capabilities":' + $ArtifactCapabilities + "}`n"
    $full = Write-Utf8File $State $text
    Write-Host "OK: wrote $full"
    exit 0
}

# ---- mode 1: build the page ----
if (-not $Json -or -not $Out) { Write-Host 'FAIL: give -Json <tracker.schedules.json> and -Out <page.html>'; exit 1 }
if (-not (Test-Path -LiteralPath $Json)) { Write-Host "FAIL: JSON file not found: $Json"; exit 1 }
$skillDir = Split-Path -Parent $PSScriptRoot
$template = Join-Path (Join-Path $skillDir 'assets') 'tracker-artifact-template.html'
if (-not (Test-Path -LiteralPath $template)) { Write-Host "FAIL: template not found: $template"; exit 2 }

try { $obj = Read-JsonFile $Json } catch { Write-Host "FAIL: $Json is not valid JSON: $($_.Exception.Message)"; exit 1 }
if ([string](Get-Field $obj 'kind') -ne 'schedules') { Write-Host "FAIL: $Json is not a schedules file (kind must be 'schedules')"; exit 1 }
$sched = $null
$schedList = Get-List $obj 'schedules'
foreach ($s in $schedList) { if ([string](Get-Field $s 'name') -eq 'Action tracker') { $sched = $s; break } }
if ($null -eq $sched) { Write-Host "FAIL: $Json has no table named 'Action tracker'"; exit 1 }

$colList = Get-List $sched 'columns'
$cols = @($colList | ForEach-Object { [string]$_ })
function Find-Col([string]$name) {
    for ($i = 0; $i -lt $cols.Count; $i++) { if ($cols[$i].Trim().ToLowerInvariant() -eq $name.ToLowerInvariant()) { return $i } }
    return -1
}
$ix = @{
    n = Find-Col '#'; sheet = Find-Col 'Sheet'; location = Find-Col 'Location'; text = Find-Col 'Markup text (verbatim)'
    interp = Find-Col 'Request (interpreted)'; type = Find-Col 'Type'; priority = Find-Col 'Priority'
    confidence = Find-Col 'Confidence'; source = Find-Col 'Source'; next = Find-Col 'Next step'
    model = Find-Col 'Model check'; flags = Find-Col 'Flags'
}
foreach ($need in @('n', 'sheet', 'text')) {
    if ($ix[$need] -lt 0) { Write-Host "FAIL: the Action tracker table has no column for '$need' (columns: $($cols -join ', '))"; exit 1 }
}
function Get-Cell($cells, [string]$name) {
    $i = $ix[$name]
    if ($i -lt 0 -or $i -ge $cells.Count -or $null -eq $cells[$i]) { return '' }
    return [string]$cells[$i]
}

$sha = [System.Security.Cryptography.SHA1]::Create()
$seen = @{}
$rows = New-Object System.Collections.Generic.List[object]
$rowList = Get-List $sched 'rows'
foreach ($raw in $rowList) {
    $cells = @($raw)
    $row = [ordered]@{
        n = Get-Cell $cells 'n'; sheet = Get-Cell $cells 'sheet'; location = Get-Cell $cells 'location'; text = Get-Cell $cells 'text'
        interp = Get-Cell $cells 'interp'; type = Get-Cell $cells 'type'; priority = Get-Cell $cells 'priority'
        confidence = Get-Cell $cells 'confidence'; source = Get-Cell $cells 'source'; next = Get-Cell $cells 'next'
        model = Get-Cell $cells 'model'; flags = Get-Cell $cells 'flags'
    }
    $norm = (($row.sheet + '|' + $row.location + '|' + $row.text).ToLowerInvariant() -replace '\s+', ' ')
    $hash = $sha.ComputeHash($utf8.GetBytes($norm))
    $key = 'r' + (($hash[0..4] | ForEach-Object { $_.ToString('x2') }) -join '')
    if ($seen.ContainsKey($key)) { $seen[$key]++; $key = $key + '-' + $seen[$key] } else { $seen[$key] = 1 }
    $row['key'] = $key
    $rows.Add($row)
}
if ($rows.Count -eq 0) { Write-Host 'WARN: the Action tracker table has no rows; the page will be empty' }

if (-not $Title) {
    $Title = 'Markup tracker ' + (Get-Date).ToString('yyyy-MM-dd')
}
$builtAt = [DateTime]::UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'")

# ---- embedded data ----
$fieldOrder = @('key', 'n', 'sheet', 'location', 'text', 'interp', 'type', 'priority', 'confidence', 'source', 'next', 'model', 'flags')
$jsonRows = foreach ($r in $rows) {
    '{' + (($fieldOrder | ForEach-Object { (ConvertTo-JsonText $_) + ':' + (ConvertTo-JsonText $r[$_]) }) -join ',') + '}'
}
$dataJson = '{"title":' + (ConvertTo-JsonText $Title) + ',"builtAt":' + (ConvertTo-JsonText $builtAt) +
    ',"disciplines":[],"rows":[' + (@($jsonRows) -join ',') + ']}'

# ---- plain view ----
$plain = New-Object System.Text.StringBuilder
[void]$plain.Append('<span class="am-micro">markup tracker</span><h1>' + (ConvertTo-HtmlText $Title) + '</h1>')
[void]$plain.Append('<p class="st-note">Plain view. Page scripts did not run here (for example, in a static snapshot of the Browser pane). Open the page on claude.ai to set statuses, assign rows, comment and download the CSV.</p>')
[void]$plain.Append('<p class="st-meta">' + $rows.Count + ' rows. Built ' + $builtAt.Substring(0, 10) + '.</p>')
[void]$plain.Append('<div class="wrap"><table><thead><tr>')
$plainHead = @('#', 'Sheet', 'Location', 'Markup text (verbatim)', 'Request (interpreted)', 'Type', 'Priority', 'Next step', 'Checks and flags')
foreach ($h in $plainHead) { [void]$plain.Append('<th>' + (ConvertTo-HtmlText $h) + '</th>') }
[void]$plain.Append('</tr></thead><tbody>')
foreach ($r in $rows) {
    $notes = (@($r.model, $r.flags) | Where-Object { $_ }) -join ' | '
    [void]$plain.Append('<tr>')
    foreach ($v in @($r.n, $r.sheet, $r.location, $r.text, $r.interp, $r.type, $r.priority, $r.next, $notes)) {
        [void]$plain.Append('<td>' + (ConvertTo-HtmlText $v) + '</td>')
    }
    [void]$plain.Append('</tr>')
}
[void]$plain.Append('</tbody></table></div>')

# ---- fill the template in one pass, so no row text is ever scanned for a marker ----
$html = [IO.File]::ReadAllText($template, $utf8)
$m1 = '__PAGE_TITLE__'; $m2 = '__STATIC_HTML__'; $m3 = '__DATA_JSON__'
$i1 = $html.IndexOf($m1); $i2 = $html.IndexOf($m2); $i3 = $html.IndexOf($m3)
if ($i1 -lt 0 -or $i2 -lt 0 -or $i3 -lt 0 -or -not ($i1 -lt $i2 -and $i2 -lt $i3)) {
    Write-Host "FAIL: the template must hold $m1, $m2 and $m3 once each, in this order"; exit 2
}
$page = $html.Substring(0, $i1) + (ConvertTo-HtmlText $Title) +
    $html.Substring($i1 + $m1.Length, $i2 - $i1 - $m1.Length) + $plain.ToString() +
    $html.Substring($i2 + $m2.Length, $i3 - $i2 - $m2.Length) + $dataJson +
    $html.Substring($i3 + $m3.Length)

$bytes = $utf8.GetByteCount($page)
if ($bytes -gt $LimitBytes) { Write-Host "FAIL: the page is $([math]::Round($bytes / 1MB, 1)) MiB. An artifact page can hold 16 MiB at most. Split the tracker."; exit 3 }
if ($bytes -gt 12MB) { Write-Host "WARN: the page is $([math]::Round($bytes / 1MB, 1)) MiB; the artifact limit is 16 MiB" }
$full = Write-Utf8File $Out $page
$nModel = @($rows | Where-Object { $_.next -match '^model change' }).Count
Write-Host "OK: wrote $full ($($rows.Count) rows, $nModel model changes, $([math]::Round($bytes / 1KB)) KiB)"
Write-Host "CAPABILITIES: $ArtifactCapabilities"

if ($KeysOut) {
    $items = foreach ($r in $rows) {
        (ConvertTo-JsonText $r['key']) + ':{"n":' + (ConvertTo-JsonText $r['n']) + ',"sheet":' + (ConvertTo-JsonText $r['sheet']) +
            ',"location":' + (ConvertTo-JsonText $r['location']) + '}'
    }
    $keysText = '{"kind":"am-artifact-row-keys","skill":"am-markup-intake","title":' + (ConvertTo-JsonText $Title) +
        ',"builtAt":' + (ConvertTo-JsonText $builtAt) + ',"rows":{' + (@($items) -join ',') + "}}`n"
    $keysFull = Write-Utf8File $KeysOut $keysText
    Write-Host "OK: wrote $keysFull ($($rows.Count) keys)"
}

# ---- state of an earlier publish ----
if ($State) {
    $old = $null
    if (Test-Path -LiteralPath $State) {
        try { $old = Read-JsonFile $State } catch { Write-Host "WARN: $State is not valid JSON; treat this as a new artifact"; $old = $null }
    }
    $slug = [string](Get-Field $old 'slug')
    if ($slug) {
        Write-Host "STATE: republish slug=$slug lastVersion=$([string](Get-Field $old 'version')) url=$([string](Get-Field $old 'url'))"
        Write-Host 'STATE: read the live version with get_artifact before you publish; base_version must be the live version.'
    } else {
        Write-Host 'STATE: new artifact (no earlier publish is recorded)'
    }
}
exit 0
