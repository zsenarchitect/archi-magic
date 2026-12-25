<#
.SYNOPSIS
  Write every shared-file copy and shared-part copy listed in scripts/lib/shared-files.ps1 from its
  source, byte for byte. Then remove the files below <skill>/_shared/ that no part explains.
  check-skills.ps1 fails when a copy drifts. Run scripts/sync-design-tokens.ps1 first.

.EXAMPLE
  powershell -File scripts/sync-shared-files.ps1
#>
param([string]$Root = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
. (Join-Path $Root 'scripts/lib/shared-files.ps1')   # $AmSharedFiles, $AmSharedParts
if (@($AmSharedFiles).Count -eq 0) { Write-Host 'FAIL: scripts/lib/shared-files.ps1 lists no files'; exit 1 }
$bad = 0
foreach ($f in @($AmSharedFiles) + @(Get-AmSharedPartFiles $Root)) {
    $src = Join-Path $Root $f.Source
    $dst = Join-Path $Root $f.Copy
    if ((Test-AmSharedLinkPath $Root $f.Source) -or (Test-AmSharedLinkPath $Root $f.Copy)) {
        Write-Host "LINK IN PATH $($f.Source) -> $($f.Copy) : not written"; $bad++; continue
    }
    if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { Write-Host "MISSING SOURCE $($f.Source)"; $bad++; continue }
    $dir = Split-Path -Parent $dst
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $srcBytes = [IO.File]::ReadAllBytes($src)
    $same = (Test-Path -LiteralPath $dst) -and ([Convert]::ToBase64String([IO.File]::ReadAllBytes($dst)) -eq [Convert]::ToBase64String($srcBytes))
    if ($same) { Write-Host "unchanged $($f.Copy)" }
    else { [IO.File]::WriteAllBytes($dst, $srcBytes); Write-Host "updated   $($f.Copy)" }
}
# Old copies. Only paths below a <skill>/_shared/ folder. A link is removed, never its target.
foreach ($o in @(Get-AmSharedOrphans $Root)) {
    $item = Get-Item -LiteralPath (Join-Path $Root $o) -Force
    if ($item.PSIsContainer) { [IO.Directory]::Delete($item.FullName) } else { [IO.File]::Delete($item.FullName) }
    Write-Host "removed   $o"
}
function Remove-EmptyFolder([string]$Dir) {
    foreach ($d in @(Get-ChildItem -LiteralPath $Dir -Directory -Force)) {
        if (Test-AmSharedLink $d) { continue }
        Remove-EmptyFolder $d.FullName
        if (@(Get-ChildItem -LiteralPath $d.FullName -Force).Count -eq 0) { [IO.Directory]::Delete($d.FullName) }
    }
}
foreach ($s in @(Get-ChildItem -Path (Join-Path $Root 'plugins/*/skills/*/_shared') -Directory -Force -ErrorAction SilentlyContinue)) {
    $rel = "plugins/$($s.Parent.Parent.Parent.Name)/skills/$($s.Parent.Name)/_shared"
    if (-not (Test-AmSharedLinkPath $Root $rel)) { Remove-EmptyFolder $s.FullName }
}
if ($bad) { exit 1 }
exit 0
