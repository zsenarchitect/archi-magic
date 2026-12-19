# Read-only diagnostic for the newest Revit journal. A recorded dialog is not
# proof that the dialog is still open. Never click or change a document.
function Get-AmRevitJournalDialog {
    [CmdletBinding()]
    param([string]$JournalDir)
    $result = [ordered]@{ Status = 'NoJournal'; Id = ''; Journal = ''; Detail = '' }
    if (-not $JournalDir -or -not (Test-Path -LiteralPath $JournalDir -PathType Container)) {
        return [pscustomobject]$result
    }
    $stream = $null
    $reader = $null
    try {
        $file = Get-ChildItem -LiteralPath $JournalDir -Filter 'journal.*.txt' -File -ErrorAction Stop |
            Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
        if (-not $file) { return [pscustomobject]$result }
        $result.Journal = $file.Name
        $stream = [IO.File]::Open($file.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
        $partial = $stream.Length -gt 131072
        if ($partial) { [void]$stream.Seek(-131072, [IO.SeekOrigin]::End) }
        $reader = New-Object IO.StreamReader($stream)
        if ($partial) { [void]$reader.ReadLine() }
        $pending = $false
        while ($null -ne ($line = $reader.ReadLine())) {
            if ($line -match '^''.*?TaskDialog\s+"[^"]*"\s*$') {
                $pending = $true
                continue
            }
            if ($pending) {
                if ($line -match '^''\s*Id\s*:\s*(TaskDialog_[A-Za-z0-9_]+)') {
                    $result.Id = $Matches[1]
                    $pending = $false
                } elseif ($line -notmatch '^''\s*$') {
                    $pending = $false
                }
            }
        }
        $result.Status = if ($result.Id) { 'RecentDialog' } else { 'NoDialogInTail' }
    } catch {
        $result.Status = 'Unreadable'
        $result.Detail = $_.Exception.GetType().Name
    } finally {
        if ($reader) { $reader.Dispose() }
        if ($stream) { $stream.Dispose() }
    }
    return [pscustomobject]$result
}

# Inspect only the newest journal across installed year folders. Its contents
# cannot identify a currently blocked process; callers must confirm in Revit.
function Get-AmRevitBridgeDiagnostic {
    [CmdletBinding()]
    param([string]$JournalRoot)
    if (-not $JournalRoot -or -not (Test-Path -LiteralPath $JournalRoot -PathType Container)) {
        return [pscustomobject]@{ Status = 'NoJournal'; Id = ''; Journal = ''; Detail = '' }
    }
    try {
        $years = @(Get-ChildItem -LiteralPath $JournalRoot -Directory -Filter 'Autodesk Revit *' -ErrorAction Stop |
            Where-Object { $_.Name -match '^Autodesk Revit \d{4}$' })
        $files = @(foreach ($year in $years) {
            $dir = Join-Path $year.FullName 'Journals'
            if (Test-Path -LiteralPath $dir -PathType Container) {
                Get-ChildItem -LiteralPath $dir -Filter 'journal.*.txt' -File -ErrorAction Stop
            }
        })
        $latest = $files | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
        if (-not $latest) { return [pscustomobject]@{ Status = 'NoJournal'; Id = ''; Journal = ''; Detail = '' } }
        return Get-AmRevitJournalDialog -JournalDir $latest.DirectoryName
    } catch {
        return [pscustomobject]@{ Status = 'Unreadable'; Id = ''; Journal = ''; Detail = $_.Exception.GetType().Name }
    }
}
