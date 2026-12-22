# Read-only diagnostic for the newest Revit journal. A recorded dialog is not
# proof that the dialog is still open. Never click or change a document.
function Get-AmRevitJournalDialog {
    [CmdletBinding()]
    param([string]$JournalDir)
    $result = [ordered]@{ Status = 'NoJournal'; Id = ''; Journal = ''; Detail = ''; Answered = $false }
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
            # Revit records the answer of a task dialog as "TaskDialogResult" journal data.
            if ($result.Id -and $line.IndexOf('"TaskDialogResult"', [StringComparison]::Ordinal) -ge 0) {
                $result.Answered = $true
                continue
            }
            if ($line -match '^''.*?TaskDialog\s+"[^"]*"\s*$') {
                $pending = $true
                continue
            }
            if ($pending) {
                if ($line -match '^''\s*Id\s*:\s*(TaskDialog_[A-Za-z0-9_]+)') {
                    $result.Id = $Matches[1]
                    $result.Answered = $false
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

# The one line that a worker reports after HTTP 504 or no answer from the bridge (issue #590). Read
# only. "dialog open" means: the newest journal records a dialog and no answer after it.
function Get-AmRevitBridgeLine {
    [CmdletBinding()]
    param([string]$JournalRoot)
    $d = Get-AmRevitBridgeDiagnostic -JournalRoot $JournalRoot
    if ($d.Status -eq 'RecentDialog' -and -not $d.Answered) { return "bridge dead, dialog open: $($d.Id)" }
    if ($d.Status -eq 'NoJournal' -or $d.Status -eq 'Unreadable') { return "bridge dead, no dialog found (journal check: $($d.Status))" }
    return 'bridge dead, no dialog found'
}
