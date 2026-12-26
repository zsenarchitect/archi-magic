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
# A full path: .NET reads a relative one from the folder of the process, not from the location.
$Root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Root)
# Escaped: dot-source reads [ ] as a wildcard and can load the file of another folder.
. ([Management.Automation.WildcardPattern]::Escape((Join-Path $Root 'scripts/lib/shared-files.ps1')))   # $AmSharedFiles, $AmSharedParts
if (@($AmSharedFiles).Count -eq 0) { Write-Host 'FAIL: scripts/lib/shared-files.ps1 lists no files'; exit 1 }
$bad = 0
# This checks every entry of both lists, so a bad one stops here.
try { $parts = @(Get-AmSharedPartFiles $Root) } catch { Write-Host "FAIL: $($_.Exception.Message)"; exit 1 }

# Cloud-synced folders often set ReadOnly or Hidden, which can stop a write or a removal. A link is
# left as it is.
function Clear-Protection($Item) {
    if (Test-AmSharedLink $Item) { return }
    $mask = [int][IO.FileAttributes]'ReadOnly, Hidden'
    if ([int]$Item.Attributes -band $mask) { $Item.Attributes = [IO.FileAttributes]([int]$Item.Attributes -band -bnot $mask) }
}
# One line for a removal or a write that fails. The script goes on and exits 1.
function Write-Failure([string]$Path, $Failure) {
    Write-Host ("FAILED {0} : {1}" -f $Path, ($Failure.Exception.GetBaseException().Message -replace '\s+', ' '))
    $script:bad++
}
# A Python cache folder, not a link, with plain files only.
function Test-PythonCache($Item) {
    if ($Item.Name -ne '__pycache__' -or -not $Item.PSIsContainer -or (Test-AmSharedLink $Item)) { return $false }
    return @(Get-ChildItem -LiteralPath $Item.FullName -Force | Where-Object { $_.PSIsContainer -or (Test-AmSharedLink $_) }).Count -eq 0
}
# Remove the empty folders below $Dir. A folder that holds only a Python cache counts as empty.
function Remove-EmptyFolder([string]$Dir, [string]$Rel) {
    if ($unlisted.ContainsKey($Rel)) { return }
    try { $subs = @(Get-ChildItem -LiteralPath $Dir -Directory -Force -ErrorAction Stop) }
    catch { Write-Failure $Rel $_; $unlisted[$Rel] = $true; return }
    foreach ($d in $subs) {
        if (Test-AmSharedLink $d) { continue }
        $r = "$Rel/$($d.Name)"
        Remove-EmptyFolder $d.FullName $r
        if ($unlisted.ContainsKey($r)) { continue }
        try {
            $left = @(Get-ChildItem -LiteralPath $d.FullName -Force)
            if ($left.Count -eq 1 -and -not $unlisted.ContainsKey("$r/$($left[0].Name)") -and (Test-PythonCache $left[0])) {
                foreach ($c in @(Get-ChildItem -LiteralPath $left[0].FullName -Force)) { Clear-Protection $c; [IO.File]::Delete($c.FullName) }
                Clear-Protection $left[0]; [IO.Directory]::Delete($left[0].FullName)
                $left = @()
            }
            if ($left.Count -eq 0) { Clear-Protection $d; [IO.Directory]::Delete($d.FullName) }
        } catch { Write-Failure $r $_ }
    }
}

# Old copies first, so that a rename of only the case gives a copy with the new case. Only paths
# below a <skill>/_shared/ folder. A link is removed, never its target.
# A folder that cannot be listed gets one line here and is left as it is.
$unlisted = @{}
$lost = New-Object 'System.Collections.Generic.List[object]'
$orphans = @(Get-AmSharedOrphans $Root $lost)
foreach ($l in $lost) { Write-Failure $l.Path $l.Failure; $unlisted[$l.Path] = $true }
foreach ($o in $orphans) {
    try {
        $item = Get-Item -LiteralPath (Join-Path $Root $o) -Force
        Clear-Protection $item
        if ($item.PSIsContainer) { [IO.Directory]::Delete($item.FullName) } else { [IO.File]::Delete($item.FullName) }
        Write-Host "removed   $o"
    } catch { Write-Failure $o $_ }
}
# A skills folder that cannot be listed is in $lost already, so this list is not reported again.
foreach ($rel in @(Get-AmSharedFolders $Root (New-Object 'System.Collections.Generic.List[object]'))) { Remove-EmptyFolder (Join-Path $Root $rel) $rel }

foreach ($f in @($AmSharedFiles) + $parts) {
    try {
        $src = Join-Path $Root $f.Source
        $dst = Join-Path $Root $f.Copy
        if ((Test-AmSharedLinkPath $Root $f.Source) -or (Test-AmSharedLinkPath $Root $f.Copy)) {
            Write-Host "LINK IN PATH $($f.Source) -> $($f.Copy) : not written"; $bad++; continue
        }
        if ($f.Missing -or -not (Test-Path -LiteralPath $src -PathType Leaf)) { Write-Host "MISSING SOURCE $($f.Source)"; $bad++; continue }
        $dir = Split-Path -Parent $dst
        if (-not (Test-Path -LiteralPath $dir)) { [IO.Directory]::CreateDirectory($dir) | Out-Null }
        $srcBytes = [IO.File]::ReadAllBytes($src)
        $same = (Test-Path -LiteralPath $dst) -and ([Convert]::ToBase64String([IO.File]::ReadAllBytes($dst)) -eq [Convert]::ToBase64String($srcBytes))
        if ($same) { Write-Host "unchanged $($f.Copy)" }
        else {
            if (Test-Path -LiteralPath $dst) { Clear-Protection (Get-Item -LiteralPath $dst -Force) }
            [IO.File]::WriteAllBytes($dst, $srcBytes); Write-Host "updated   $($f.Copy)"
        }
    } catch { Write-Failure $f.Copy $_ }
}
if ($bad) { exit 1 }
exit 0
