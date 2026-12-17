<#
.SYNOPSIS
  Turn a local HTML or SVG page into a PNG with headless Edge. Safe to repeat.

.DESCRIPTION
  Uses a new temporary profile folder for each run, waits for a limited time,
  stops only the Edge processes that use that profile folder, and removes the folder.
  Exit 0: the PNG exists and is not empty (the path is printed).
  Exit 1: timeout, or Edge wrote no PNG.
  Exit 2: bad arguments (no page, no Edge, bad size).

.PARAMETER Page
  A file path, or a file:/// URL, or an http://127.0.0.1 URL.
.PARAMETER Out
  The PNG file to write. An old file with this name is deleted first.
.PARAMETER Width
  Window width in pixels. Default 1400.
.PARAMETER Height
  Window height in pixels. Default 1000.
.PARAMETER TimeoutSec
  Seconds to wait for Edge. Default 30.
.PARAMETER EdgePath
  Optional path to msedge.exe.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File screenshot-html.ps1 -Page C:\temp\page.html -Out C:\temp\page.png
#>
param(
    [Parameter(Mandatory = $true)][string]$Page,
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$Width = 1400,
    [int]$Height = 1000,
    [int]$TimeoutSec = 30,
    [string]$EdgePath = ''
)

$ErrorActionPreference = 'Stop'

function Find-Edge {
    param([string]$Given)
    if ($Given) {
        if (Test-Path -LiteralPath $Given -PathType Leaf) { return (Resolve-Path -LiteralPath $Given).Path }
        return $null
    }
    $roots = @(${env:ProgramFiles(x86)}, $env:ProgramFiles)
    foreach ($root in $roots) {
        if (-not $root) { continue }
        $candidate = Join-Path $root 'Microsoft\Edge\Application\msedge.exe'
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    }
    $cmd = Get-Command msedge -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Source }
    return $null
}

# --- Check the arguments ---
if ($Width -lt 100 -or $Height -lt 100 -or $TimeoutSec -lt 1) {
    [Console]::Error.WriteLine('screenshot-html: Width and Height must be at least 100, and TimeoutSec at least 1.')
    exit 2
}

$pageUrl = $null
if ($Page -match '^(?i)file:///') {
    $pageUrl = $Page
    $localPath = ([System.Uri]$Page).LocalPath
    if (-not (Test-Path -LiteralPath $localPath -PathType Leaf)) {
        [Console]::Error.WriteLine("screenshot-html: page file not found: $localPath")
        exit 2
    }
}
elseif ($Page -match '^(?i)http://127\.0\.0\.1(:\d+)?(/|$)') {
    $pageUrl = $Page
}
elseif ($Page -match '^(?i)[a-z][a-z0-9+.-]+://') {
    [Console]::Error.WriteLine('screenshot-html: only a file path, a file:/// URL or an http://127.0.0.1 URL is allowed.')
    exit 2
}
else {
    if (-not (Test-Path -LiteralPath $Page -PathType Leaf)) {
        [Console]::Error.WriteLine("screenshot-html: page file not found: $Page")
        exit 2
    }
    $pageUrl = ([System.Uri](Resolve-Path -LiteralPath $Page).Path).AbsoluteUri
}

$edge = Find-Edge -Given $EdgePath
if (-not $edge) {
    [Console]::Error.WriteLine('screenshot-html: msedge.exe not found. Pass -EdgePath.')
    exit 2
}

$outFull = [System.IO.Path]::GetFullPath($Out)
$outDir = Split-Path -Parent $outFull
if (-not (Test-Path -LiteralPath $outDir -PathType Container)) {
    try { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }
    catch {
        [Console]::Error.WriteLine("screenshot-html: cannot create the output folder: $outDir")
        exit 2
    }
}
if (Test-Path -LiteralPath $outFull) { Remove-Item -LiteralPath $outFull -Force }

# --- Run Edge with its own profile folder ---
$profile = Join-Path $env:TEMP ('am-edge-shot-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $profile -Force | Out-Null

$timedOut = $false
try {
    $argList = @(
        '--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-first-run',
        ('--user-data-dir="' + $profile + '"'),
        ('--window-size=' + $Width + ',' + $Height),
        ('--screenshot="' + $outFull + '"'),
        ('"' + $pageUrl + '"')
    )
    $proc = Start-Process -FilePath $edge -ArgumentList $argList -PassThru -WindowStyle Hidden
    if (-not $proc.WaitForExit($TimeoutSec * 1000)) { $timedOut = $true }
}
finally {
    # Stop only the Edge processes that use this run's profile folder.
    try {
        $mine = Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" |
            Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($profile, [System.StringComparison]::OrdinalIgnoreCase) -ge 0 }
        foreach ($p in $mine) {
            try { Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop } catch { }
        }
    } catch { }
    Start-Sleep -Milliseconds 300
    for ($i = 0; $i -lt 5; $i++) {
        try { Remove-Item -LiteralPath $profile -Recurse -Force -ErrorAction Stop; break }
        catch { Start-Sleep -Milliseconds 300 }
    }
}

if ($timedOut) {
    [Console]::Error.WriteLine("screenshot-html: Edge did not finish in $TimeoutSec seconds. The Edge processes of this run were stopped.")
    exit 1
}
if (-not (Test-Path -LiteralPath $outFull -PathType Leaf) -or (Get-Item -LiteralPath $outFull).Length -eq 0) {
    [Console]::Error.WriteLine("screenshot-html: Edge wrote no PNG: $outFull")
    exit 1
}
Write-Output $outFull
exit 0
