<#
.SYNOPSIS
  Tests for search-pyrevit-docs.ps1 (issue #417): the docs index fails (nothing listens on the
  test URL) and the script falls back to the cache or to a local pyrevitlib source.
  Hermetic: a temp folder holds the fake cache and the fake pyrevitlib source. The test URL points
  to a closed local port, so no real network call happens.

  Cases:
    1. Index URL fails, no cache, fake source has a match -> exit 0, "Source: local source",
       file:line lines, and a note.
    2. Index URL fails, no cache, fake source has no match -> exit 1, "Source: local source".
    3. Index URL fails, no cache, no source folder -> exit 2 with a clear ERROR line.
    4. Index URL fails, but a (stale) cached index exists -> exit 0, "Source: cache", docs format.
    5. Index URL works (file:// copy of a tiny index) -> exit 0, "Source: docs index".

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\revit\skills\am-pyrevit-docs\tests\test-search-fallback.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Script = (Resolve-Path (Join-Path $PSScriptRoot '..\scripts\search-pyrevit-docs.ps1')).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-pyrevit-docs-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0
function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function Invoke-Search([string[]]$ArgList) {
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Script @ArgList 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}

try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:ARCHI_MAGIC_LOG_DIR = Join-Path $Root 'logs'
    $bad = 'http://127.0.0.1:1/search/search_index.json'   # port 1: connection refused
    $src = Join-Path $Root 'pyrevitlib\pyrevit\revit'
    New-Item -ItemType Directory -Force $src | Out-Null
    Set-Content -LiteralPath (Join-Path $src 'events.py') -Encoding Ascii -Value @('# fake source', 'class FailuresProcessingEvent(object):', '    pass')
    $srcRoot = Join-Path $Root 'pyrevitlib'
    $emptyCache = Join-Path $Root 'cache-empty'

    $r = Invoke-Search @('-Query', 'failuresprocessing', '-IndexUrl', $bad, '-CacheDir', $emptyCache, '-SourceRoot', $srcRoot)
    Assert-True '1: no index, no cache -> local source answers, exit 0' ($r.Code -eq 0 -and $r.Out -match 'Source: local source' -and $r.Out -match 'pyrevit\\revit\\events\.py:2:' -and $r.Out -match 'NOTE:') "exit $($r.Code)`n$($r.Out)"

    $r = Invoke-Search @('-Query', 'nosuchwordanywhere', '-IndexUrl', $bad, '-CacheDir', $emptyCache, '-SourceRoot', $srcRoot)
    Assert-True '2: local source has no match -> exit 1, source line printed' ($r.Code -eq 1 -and $r.Out -match 'Source: local source') "exit $($r.Code)`n$($r.Out)"

    $r = Invoke-Search @('-Query', 'forms', '-IndexUrl', $bad, '-CacheDir', $emptyCache, '-SourceRoot', (Join-Path $Root 'missing'))
    Assert-True '3: nothing can answer -> exit 2 with ERROR line' ($r.Code -eq 2 -and $r.Out -match 'ERROR: no source answered') "exit $($r.Code)`n$($r.Out)"

    # A tiny docs index, used as a stale cache and as the "live" index.
    $idx = '{"config":{},"docs":[{"location":"forms/","title":"Forms","text":"<p>Select views with forms.</p>"}]}'
    $cache = Join-Path $Root 'cache-stale'
    New-Item -ItemType Directory -Force $cache | Out-Null
    $cf = Join-Path $cache 'pyrevit-search_index.json'
    Set-Content -LiteralPath $cf -Encoding Ascii -Value $idx
    (Get-Item $cf).LastWriteTime = (Get-Date).AddDays(-30)
    $r = Invoke-Search @('-Query', 'forms', '-IndexUrl', $bad, '-CacheDir', $cache, '-SourceRoot', $srcRoot)
    Assert-True '4: stale cache is used when the index fails -> Source: cache' ($r.Code -eq 0 -and $r.Out -match 'Source: cache' -and $r.Out -match 'Forms  ->' -and $r.Out -notmatch 'Source: local source') "exit $($r.Code)`n$($r.Out)"

    $liveFile = Join-Path $Root 'live\search\search_index.json'
    New-Item -ItemType Directory -Force (Split-Path -Parent $liveFile) | Out-Null
    Set-Content -LiteralPath $liveFile -Encoding Ascii -Value $idx
    $liveUrl = ([Uri]$liveFile).AbsoluteUri
    $r = Invoke-Search @('-Query', 'forms', '-IndexUrl', $liveUrl, '-CacheDir', (Join-Path $Root 'cache-live'), '-SourceRoot', $srcRoot)
    Assert-True '5: working index -> Source: docs index, docs output format' ($r.Code -eq 0 -and $r.Out -match 'Source: docs index' -and $r.Out -match 'pyRevit docs: 1 section' -and $r.Out -match 'Forms  ->  .*forms/') "exit $($r.Code)`n$($r.Out)"
}
finally {
    Remove-Item Env:\ARCHI_MAGIC_LOG_DIR -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $Root) { Remove-Item -LiteralPath $Root -Recurse -Force -ErrorAction SilentlyContinue }
}
if ($script:Fail -gt 0) { Write-Host "$($script:Fail) case(s) failed."; exit 1 }
Write-Host 'All cases passed.'
exit 0
