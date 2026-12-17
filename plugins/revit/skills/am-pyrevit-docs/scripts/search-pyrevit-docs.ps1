<#
.SYNOPSIS
  Full-text search of the official pyRevit docs (docs.pyrevitlabs.io) using the site's own
  search index, cached locally for 7 days. When the docs index and the cache both fail, it
  searches the local pyrevitlib source instead.

.EXAMPLE
  .\search-pyrevit-docs.ps1 -Query "output window table"
  .\search-pyrevit-docs.ps1 -Query "agent policy" -Top 5
  .\search-pyrevit-docs.ps1 -Index            # print llms.txt: one line per docs page
  .\search-pyrevit-docs.ps1 -Query "forms" -Refresh

  Every search prints one "Source:" line: docs index, cache, or local source.
  Parameters for tests and special setups: -IndexUrl (search index URL), -CacheDir,
  -SourceRoot (pyrevitlib folder; default %APPDATA%\pyRevit-Master\pyrevitlib).

  Exit codes: 0 found (docs index, cache or local source), 1 nothing matched,
  2 nothing could answer (no docs index, no cache, no local source).
#>
[CmdletBinding()]
param(
    [string]$Query = '',
    [int]$Top = 8,
    [switch]$Index,
    [switch]$Refresh,
    [string]$IndexUrl = '',
    [string]$CacheDir = '',
    [string]$SourceRoot = ''
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
# The docs site serves the current docs under /latest/. The site root still has llms.txt, but its
# search/search_index.json returns 404 (issue #417).
$Base = 'https://docs.pyrevitlabs.io/latest/'
$OldBase = 'https://docs.pyrevitlabs.io/'
if (-not $CacheDir) { $CacheDir = Join-Path $env:LOCALAPPDATA 'archi-magic\cache' }
if (-not $SourceRoot) { $SourceRoot = Join-Path $env:APPDATA 'pyRevit-Master\pyrevitlib' }
New-Item -ItemType Directory -Force $CacheDir | Out-Null

# Shared archi-magic log (optional; missing helper = no log, same behavior).
$amLogPath = Join-Path $PSScriptRoot '..\..\..\scripts\lib\am-log.ps1'
if (Test-Path -LiteralPath $amLogPath) {
    try { . $amLogPath } catch { Write-Warning "archi-magic log helper not loaded: $($_.Exception.Message)" }
}
if (-not (Get-Command Write-AmLog -ErrorAction SilentlyContinue)) { function Write-AmLog { } }

# Returns the path of a file for $url, or $null. Sets $script:CacheState to 'live' (downloaded now)
# or 'cache' (existing file used), and $script:FetchError to the last download error.
function Get-Cached([string]$url, [string]$file) {
    $path = Join-Path $CacheDir $file
    $script:FetchError = ''
    $fresh = (Test-Path $path) -and ((Get-Date) - (Get-Item $path).LastWriteTime).TotalDays -lt 7
    if (-not $Refresh -and $fresh) { $script:CacheState = 'cache'; return $path }
    try {
        Invoke-WebRequest $url -OutFile "$path.tmp" -UseBasicParsing -TimeoutSec 60
        Move-Item "$path.tmp" $path -Force
        $script:CacheState = 'live'
        return $path
    } catch {
        $script:FetchError = $_.Exception.Message
        Remove-Item "$path.tmp" -Force -ErrorAction SilentlyContinue
        if (Test-Path $path) {
            Write-Host "WARNING: could not refresh $url ($($script:FetchError)). Using cached copy from $((Get-Item $path).LastWriteTime)."
            Write-AmLog -Skill 'am-pyrevit-docs' -Step 'cache-refresh' -Level 'warn' -Message "Docs refresh failed; cached copy in use: $url ($($script:FetchError))" -Data @{ file = $file }
            $script:CacheState = 'cache'
            return $path
        }
        return $null
    }
}
function Get-SourceName { if ($script:CacheState -eq 'live') { 'docs index' } else { 'cache' } }

if ($Index) {
    $p = Get-Cached ($Base + 'llms.txt') 'pyrevit-llms.txt'
    if (-not $p) { $p = Get-Cached ($OldBase + 'llms.txt') 'pyrevit-llms.txt' }
    if (-not $p) {
        Write-Host "Docs index unavailable: $($Base)llms.txt ($($script:FetchError)) and no cached copy."
        Write-AmLog -Skill 'am-pyrevit-docs' -Step 'cache-refresh' -Level 'error' -Message "llms.txt unavailable and no cached copy: $($script:FetchError)" -ExitCode 2 -Data @{ file = 'pyrevit-llms.txt' }
        exit 2
    }
    Write-Host "Source: $(Get-SourceName) (llms.txt)"
    Get-Content $p
    exit 0
}
if (-not $Query) { Write-Host 'Give -Query "words" or -Index.'; Write-AmLog -Skill 'am-pyrevit-docs' -Step 'args' -Level 'info' -Message 'No -Query and no -Index given.' -ExitCode 1; exit 1 }

$tokens = @($Query.ToLowerInvariant() -split '\s+' | Where-Object { $_ })

# Find a docs index. Order: the given -IndexUrl, else the current /latest/ path, then the old root path.
$candidates = @()
if ($IndexUrl) { $candidates += , @($IndexUrl, ($IndexUrl -replace 'search/search_index\.json$', '')) }
else {
    $candidates += , @(($Base + 'search/search_index.json'), $Base)
    $candidates += , @(($OldBase + 'search/search_index.json'), $OldBase)
}
$indexPath = $null; $DocBase = $Base; $errors = @()
foreach ($c in $candidates) {
    $indexPath = Get-Cached $c[0] 'pyrevit-search_index.json'
    if ($indexPath) { $DocBase = $c[1]; break }
    $errors += "$($c[0]) ($($script:FetchError))"
}
$si = $null
if ($indexPath) {
    try { $si = [IO.File]::ReadAllText($indexPath) | ConvertFrom-Json }
    catch { $errors += "index file is not valid JSON ($($_.Exception.Message))" }
}

if (-not $si) {
    # Fallback: search the local pyrevitlib source (pyRevit 7 per-user install).
    Write-Host ('Docs index unavailable: ' + ($errors -join '; ') + ' and no cached copy.')
    Write-AmLog -Skill 'am-pyrevit-docs' -Step 'cache-refresh' -Level 'warn' -Message "Docs index and cache unavailable; trying local source: $($errors -join '; ')"
    if (-not (Test-Path -LiteralPath $SourceRoot)) {
        Write-Host "ERROR: no source answered. No docs index, no cache, and no local pyrevitlib folder at $SourceRoot."
        Write-Host 'Install pyRevit 7 with am-pyrevit7-setup, or check your network and try again.'
        Write-AmLog -Skill 'am-pyrevit-docs' -Step 'local-source' -Level 'error' -Message 'No docs index, no cache and no local pyrevitlib folder.' -ExitCode 2
        exit 2
    }
    Write-Host "Source: local source ($SourceRoot). These are file:line matches in *.py, not docs pages. Read each file to confirm."
    $max = 30
    $found = @()
    $files = @(Get-ChildItem -LiteralPath $SourceRoot -Recurse -File -Filter *.py -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
    if ($files.Count -gt 0) {
        $first = @(Select-String -LiteralPath $files -Pattern $tokens[0] -SimpleMatch -ErrorAction SilentlyContinue)
        foreach ($m in $first) {
            $lower = $m.Line.ToLowerInvariant(); $all = $true
            foreach ($t in $tokens) { if (-not $lower.Contains($t)) { $all = $false; break } }
            if ($all) { $found += $m }
        }
    }
    if ($found.Count -eq 0) {
        Write-Host "No line in the local pyrevitlib source contains all of: $($tokens -join ', ')."
        Write-AmLog -Skill 'am-pyrevit-docs' -Step 'local-source' -Level 'info' -Message 'No local source line matched the query.' -ExitCode 1 -Data @{ tokens = $tokens.Count }
        exit 1
    }
    Write-Host "Local source: $($found.Count) line(s) match '$Query'. Showing $([Math]::Min($max, $found.Count))."
    $rootFull = (Resolve-Path -LiteralPath $SourceRoot).Path.TrimEnd('\')
    foreach ($m in ($found | Select-Object -First $max)) {
        $rel = $m.Path
        if ($rel.StartsWith($rootFull, [StringComparison]::OrdinalIgnoreCase)) { $rel = $rel.Substring($rootFull.Length).TrimStart('\') }
        $line = $m.Line.Trim()
        if ($line.Length -gt 200) { $line = $line.Substring(0, 200) }
        Write-Host ('{0}:{1}: {2}' -f $rel, $m.LineNumber, $line)
    }
    Write-Host 'NOTE: the docs index was not reachable, so these results come from the local source only.'
    Write-AmLog -Skill 'am-pyrevit-docs' -Step 'local-source' -Level 'info' -Message 'Answered from the local pyrevitlib source.' -ExitCode 0 -Data @{ matches = $found.Count }
    exit 0
}

Write-Host "Source: $(Get-SourceName) ($DocBase)"
$hits = foreach ($d in $si.docs) {
    $title = [string]$d.title; $text = [string]$d.text
    $tl = $title.ToLowerInvariant(); $xl = $text.ToLowerInvariant()
    $score = 0; $ok = $true
    foreach ($t in $tokens) {
        $inTitle = $tl.Contains($t); $inText = $xl.Contains($t)
        if (-not ($inTitle -or $inText)) { $ok = $false; break }
        if ($inTitle) { $score += 10 }
        if ($inText) { $score += [Math]::Min(5, ([regex]::Matches($xl, [regex]::Escape($t))).Count) }
    }
    if ($ok) { [pscustomobject]@{ Score = $score; Doc = $d } }
}
$hits = @($hits | Sort-Object Score -Descending)
if ($hits.Count -eq 0) {
    Write-Host "No pyRevit docs section contains all of: $($tokens -join ', '). ($($si.docs.Count) sections searched.)"
    Write-Host 'Try fewer or different words, -Index to browse pages, or search the source: %APPDATA%\pyRevit-Master\pyrevitlib'
    Write-AmLog -Skill 'am-pyrevit-docs' -Step 'search' -Level 'info' -Message 'No docs section matched the query.' -ExitCode 1 -Data @{ tokens = $tokens.Count }
    exit 1
}

Write-Host "pyRevit docs: $($hits.Count) section(s) match '$Query'. Showing $([Math]::Min($Top, $hits.Count))."
foreach ($h in ($hits | Select-Object -First $Top)) {
    $d = $h.Doc
    $plain = ([string]$d.text -replace '<[^>]+>', ' ' -replace '\s+', ' ').Trim()
    $at = $plain.ToLowerInvariant().IndexOf($tokens[0])
    $start = [Math]::Max(0, $at - 120)
    $snip = if ($plain.Length -gt 0) { $plain.Substring($start, [Math]::Min(320, $plain.Length - $start)) } else { '' }
    Write-Host ''
    $title = ([string]$d.title -replace '<[^>]+>', '' -replace '\s+', ' ').Trim()
    Write-Host ("{0}  ->  {1}{2}" -f $title, $DocBase, $d.location)
    if ($snip) { Write-Host "  ...$snip..." }
}
exit 0
