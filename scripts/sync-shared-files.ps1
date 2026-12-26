<#
.SYNOPSIS
  Write every shared-file copy and shared-part copy listed in scripts/lib/shared-files.ps1 from its
  source, byte for byte. Before that, remove the files below <skill>/_shared/ that no part explains.
  A bad list entry stops the script before any file changes.
  check-skills.ps1 fails when a copy drifts. Run scripts/sync-design-tokens.ps1 first.

.EXAMPLE
  powershell -File scripts/sync-shared-files.ps1
#>
param([string]$Root = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
. (Join-Path $Root 'scripts/lib/shared-files.ps1')   # $AmSharedFiles, $AmSharedParts
if (@($AmSharedFiles).Count -eq 0) { Write-Host 'FAIL: scripts/lib/shared-files.ps1 lists no files'; exit 1 }
$bad = 0
# This checks every part entry, so a bad one stops here.
try { $parts = @(Get-AmSharedPartFiles $Root) } catch { Write-Host "FAIL: $($_.Exception.Message)"; exit 1 }

# Cloud-synced folders often set ReadOnly. A link is left as it is.
function Clear-ReadOnly($Item) {
    if (Test-AmSharedLink $Item) { return }
    if ($Item.Attributes -band [IO.FileAttributes]::ReadOnly) { $Item.Attributes = $Item.Attributes -bxor [IO.FileAttributes]::ReadOnly }
}
function Remove-EmptyFolder([string]$Dir) {
    foreach ($d in @(Get-ChildItem -LiteralPath $Dir -Directory -Force)) {
        if (Test-AmSharedLink $d) { continue }
        Remove-EmptyFolder $d.FullName
        if (@(Get-ChildItem -LiteralPath $d.FullName -Force).Count -eq 0) { Clear-ReadOnly $d; [IO.Directory]::Delete($d.FullName) }
    }
}

# Old copies first, so that a rename of only the case gives a copy with the new case. Only paths
# below a <skill>/_shared/ folder. A link is removed, never its target.
foreach ($o in @(Get-AmSharedOrphans $Root)) {
    $item = Get-Item -LiteralPath (Join-Path $Root $o) -Force
    Clear-ReadOnly $item
    if ($item.PSIsContainer) { [IO.Directory]::Delete($item.FullName) } else { [IO.File]::Delete($item.FullName) }
    Write-Host "removed   $o"
}
foreach ($s in @(Get-ChildItem -Path (Join-Path $Root 'plugins/*/skills/*/_shared') -Directory -Force -ErrorAction SilentlyContinue)) {
    $rel = "plugins/$($s.Parent.Parent.Parent.Name)/skills/$($s.Parent.Name)/_shared"
    if (-not (Test-AmSharedLinkPath $Root $rel)) { Remove-EmptyFolder $s.FullName }
}

foreach ($f in @($AmSharedFiles) + $parts) {
    $src = Join-Path $Root $f.Source
    $dst = Join-Path $Root $f.Copy
    if ((Test-AmSharedLinkPath $Root $f.Source) -or (Test-AmSharedLinkPath $Root $f.Copy)) {
        Write-Host "LINK IN PATH $($f.Source) -> $($f.Copy) : not written"; $bad++; continue
    }
    if ($f.Missing -or -not (Test-Path -LiteralPath $src -PathType Leaf)) { Write-Host "MISSING SOURCE $($f.Source)"; $bad++; continue }
    $dir = Split-Path -Parent $dst
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $srcBytes = [IO.File]::ReadAllBytes($src)
    $same = (Test-Path -LiteralPath $dst) -and ([Convert]::ToBase64String([IO.File]::ReadAllBytes($dst)) -eq [Convert]::ToBase64String($srcBytes))
    if ($same) { Write-Host "unchanged $($f.Copy)" }
    else {
        if (Test-Path -LiteralPath $dst) { Clear-ReadOnly (Get-Item -LiteralPath $dst -Force) }
        [IO.File]::WriteAllBytes($dst, $srcBytes); Write-Host "updated   $($f.Copy)"
    }
}
if ($bad) { exit 1 }
exit 0
