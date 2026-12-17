<#
.SYNOPSIS
  READ-ONLY helper: finds the Revit add-in that blocks Revit start with the
  "Security - Unsigned Add-In" or "Security - Signed Add-In" dialog.

.DESCRIPTION
  Dot-source this file. It defines these functions:

    Get-RevitAddinSecurity   Gather the facts for one Revit year. Returns one object.
    Format-RevitAddinSecurity  Turn that object into plain-English lines.
    Write-RevitAddinSecurity   Print those lines (yellow when an add-in blocks).

  Revit has no switch that turns this dialog off. The dialog appears while
  Revit loads its add-ins, so the Revit API (DialogBoxShowing) cannot catch it.
  A live Revit test that attaches to a running Revit finds the dialog open or
  the add-in already ended with LoadCancelled. This helper tells which add-in
  it is and how to fix it. Two sources:

    1. FACT - the newest Revit journal (%LOCALAPPDATA%\Autodesk\Revit\
       Autodesk Revit <year>\Journals\journal.*.txt). It counts the
       TaskDialog_Security_* dialogs and reads every [Jrn.AddInManifest] line.
       An add-in whose load message is not NoError did not load.
       LoadCancelled means someone clicked Do Not Load.
    2. PREDICTION - the .addin manifests in %APPDATA%\Autodesk\Revit\Addins\<year>
       and %ProgramData%\Autodesk\Revit\Addins\<year>. Each assembly is checked
       with Get-AuthenticodeSignature:
         - unsigned, with no DWORD value named by its AddInId under
           HKCU\Software\Autodesk\Revit\Autodesk Revit <year>\CodeSigning
           -> Revit will probably ask;
         - signed by a publisher that is not Autodesk and whose certificate
           thumbprint is not in Cert:\CurrentUser\TrustedPublisher
           -> Revit will probably ask.
       Revit does not document these rules. The journal wins: an add-in that the
       scan flags, but that loaded at the last start with no dialog, is listed
       as a note, not as a blocker.

  This file NEVER writes the registry, never moves or renames a .addin file and
  never touches a certificate store. It only reads. The test
  plugins/core/skills/am-doctor/tests/test-addin-security.ps1 checks that.

  Test seams: -Reader (a hashtable of script blocks) and -FixturePath (a JSON
  file) replace the registry, certificate store and signature reads. The
  environment variable ARCHI_MAGIC_ADDIN_TRUST_FIXTURE sets a default
  -FixturePath. Fixture JSON:
    { "CodeSigningKeyFound": true,
      "AlwaysLoadIds": ["<AddInId>"],
      "TrustedThumbprints": ["<thumbprint>"],
      "Signatures": { "<assembly file name>": { "Status": "Valid",
                      "Thumbprint": "<thumbprint>", "Subject": "CN=Vendor A, O=Vendor A" } } }
  An assembly that is not in "Signatures" counts as NotSigned.

  Works in Windows PowerShell 5.1, also under Set-StrictMode -Version 2.
#>

function ConvertTo-AddinIdKey([string]$Id) {
    return ([string]$Id).Trim().Trim('{', '}').Trim().ToLowerInvariant()
}

# A Revit year from text: '2026', 'Revit 2026', a path with 'Revit 2026' or a build number such as '26.5.10.38'.
function ConvertTo-RevitYear([string]$Text) {
    $m = [regex]::Match([string]$Text, '(?<!\d)(20\d\d)(?!\d)')
    if ($m.Success) { return $m.Groups[1].Value }
    $m = [regex]::Match([string]$Text, '^\s*(\d{2})\.\d')
    if ($m.Success) { return ('20' + $m.Groups[1].Value) }
    return ''
}

# Default folders for one Revit year. Every one can be replaced by a parameter.
function Get-RevitAddinDefaultPaths([string]$Year) {
    $local = $env:LOCALAPPDATA; $roam = $env:APPDATA; $pd = $env:ProgramData; $pf = $env:ProgramFiles
    if (-not $pd) { $pd = 'C:\ProgramData' }
    if (-not $pf) { $pf = 'C:\Program Files' }
    return @{
        JournalDir       = $(if ($local) { Join-Path $local "Autodesk\Revit\Autodesk Revit $Year\Journals" } else { '' })
        UserAddinsDir    = $(if ($roam) { Join-Path $roam "Autodesk\Revit\Addins\$Year" } else { '' })
        MachineAddinsDir = (Join-Path $pd "Autodesk\Revit\Addins\$Year")
        InstallDir       = (Join-Path $pf "Autodesk\Revit $Year")
    }
}

# Reads the newest journal in a Journals folder (read only, shared read so a running Revit is fine).
# Reads at most -MaxLines lines: the add-in load and its dialogs come at Revit start.
function Read-RevitJournalSecurity {
    [CmdletBinding()]
    param([string]$JournalDir, [int]$MaxLines = 20000)
    $entries = New-Object System.Collections.Generic.List[object]
    $dialogIds = New-Object System.Collections.Generic.List[string]
    $r = [ordered]@{
        Found = $false; Path = ''; Name = ''; LastWrite = $null; LinesRead = 0; Truncated = $false
        DialogCount = 0; DialogIds = @(); Entries = @()
    }
    if (-not $JournalDir -or -not (Test-Path -LiteralPath $JournalDir -PathType Container)) { return [pscustomobject]$r }
    $file = @(Get-ChildItem -LiteralPath $JournalDir -Filter 'journal.*.txt' -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1)
    if ($file.Count -eq 0) { return [pscustomobject]$r }
    $r.Found = $true; $r.Path = $file[0].FullName; $r.Name = $file[0].Name; $r.LastWrite = $file[0].LastWriteTime

    $fs = $null; $sr = $null; $n = 0
    try {
        $fs = New-Object IO.FileStream($file[0].FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
        $sr = New-Object IO.StreamReader($fs)
        while ($true) {
            $line = $sr.ReadLine()
            if ($null -eq $line) { break }
            if ($n -ge $MaxLines) { $r.Truncated = $true; break }
            $n++
            if ($line.IndexOf('TaskDialog_Security_', [StringComparison]::Ordinal) -ge 0) {
                $d = [regex]::Match($line, '^\W*Id\s*:\s*(TaskDialog_Security_\w+)')
                if ($d.Success) { $dialogIds.Add($d.Groups[1].Value) }
            } elseif ($line.IndexOf('[Jrn.AddInManifest]', [StringComparison]::Ordinal) -ge 0) {
                $msg = [regex]::Match($line, 'Rvt\.Attr\.AddInLoadFailureMessage:\s*([A-Za-z0-9_]+)')
                if (-not $msg.Success) { continue }
                $file2 = [regex]::Match($line, 'Rvt\.Attr\.AddInManifest:\s*(.*?)\s+Rvt\.Attr\.AddInType:')
                $nm = [regex]::Match($line, 'Rvt\.Attr\.AddInName:\s*(.*?)\s+Rvt\.Attr\.AddInId:')
                $id = [regex]::Match($line, 'Rvt\.Attr\.AddInId:\s*(\{?[0-9A-Fa-f-]+\}?)')
                $sg = [regex]::Match($line, 'Rvt\.Attr\.AddInCodeSigningStatus:\s*([A-Za-z]+)')
                $entries.Add([pscustomobject]@{
                    File = $file2.Groups[1].Value; Name = $nm.Groups[1].Value
                    Id = (ConvertTo-AddinIdKey $id.Groups[1].Value)
                    Status = $sg.Groups[1].Value; LoadMessage = $msg.Groups[1].Value
                })
            }
        }
    } finally {
        if ($sr) { $sr.Dispose() }
        if ($fs) { $fs.Dispose() }
    }
    $r.LinesRead = $n
    $r.DialogCount = $dialogIds.Count
    $r.DialogIds = @($dialogIds | Select-Object -Unique)
    $r.Entries = $entries.ToArray()
    return [pscustomobject]$r
}

function Get-XmlChildText($node, [string]$tag) {
    $c = $node.SelectSingleNode($tag)
    if ($null -eq $c) { return '' }
    return ([string]$c.InnerText).Trim()
}

# One record for each add-in entry of each .addin file in one folder.
function Get-RevitAddinManifestRecords {
    [CmdletBinding()]
    param([string]$Dir, [string]$Scope, [string]$InstallDir)
    $out = New-Object System.Collections.Generic.List[object]
    if (-not $Dir -or -not (Test-Path -LiteralPath $Dir -PathType Container)) { return @() }
    foreach ($f in @(Get-ChildItem -LiteralPath $Dir -Filter '*.addin' -File -ErrorAction SilentlyContinue | Sort-Object Name)) {
        $doc = New-Object System.Xml.XmlDocument
        $doc.XmlResolver = $null
        # Read the text first: Revit accepts a manifest whose XML declaration names another encoding than the file has.
        try { $doc.LoadXml([IO.File]::ReadAllText($f.FullName)) } catch {
            $out.Add([pscustomobject]@{ Scope = $Scope; File = $f.Name; Path = $f.FullName; Name = ''; Id = ''; Vendor = ''; Assembly = ''; AssemblyPath = ''; Unreadable = $true })
            continue
        }
        foreach ($node in @($doc.SelectNodes('/RevitAddIns/AddIn | /RevitAddIns/ExternalApplication | /RevitAddIns/ExternalCommand'))) {
            $asm = Get-XmlChildText $node 'Assembly'
            $asmPath = ''
            if ($asm) {
                $cands = @()
                try {
                    if ([IO.Path]::IsPathRooted($asm)) { $cands += $asm }
                    else {
                        $cands += (Join-Path $Dir $asm)
                        if ($InstallDir) { $cands += (Join-Path $InstallDir $asm) }
                    }
                } catch { }
                foreach ($c in $cands) { if (Test-Path -LiteralPath $c -PathType Leaf) { $asmPath = $c; break } }
            }
            $out.Add([pscustomobject]@{
                Scope = $Scope; File = $f.Name; Path = $f.FullName
                Name = (Get-XmlChildText $node 'Name'); Id = (ConvertTo-AddinIdKey (Get-XmlChildText $node 'AddInId'))
                Vendor = (Get-XmlChildText $node 'VendorId'); Assembly = $asm; AssemblyPath = $asmPath; Unreadable = $false
            })
        }
    }
    return $out.ToArray()
}

# The three reads that the prediction needs. Each is a script block, so a test can replace it.
function New-RevitAddinTrustReader {
    [CmdletBinding()]
    param([string]$FixturePath)
    if ($FixturePath) {
        $fx = Get-Content -LiteralPath $FixturePath -Raw | ConvertFrom-Json
        $keyFound = $true
        if ($fx.PSObject.Properties['CodeSigningKeyFound']) { $keyFound = [bool]$fx.CodeSigningKeyFound }
        $ids = @()
        if ($fx.PSObject.Properties['AlwaysLoadIds']) { $ids = @($fx.AlwaysLoadIds | ForEach-Object { ([string]$_).Trim().Trim('{', '}').Trim().ToLowerInvariant() }) }
        $thumbs = @()
        if ($fx.PSObject.Properties['TrustedThumbprints']) { $thumbs = @($fx.TrustedThumbprints | ForEach-Object { ([string]$_).ToUpperInvariant() }) }
        $sigs = @{}
        if ($fx.PSObject.Properties['Signatures']) {
            foreach ($p in $fx.Signatures.PSObject.Properties) { $sigs[$p.Name.ToLowerInvariant()] = $p.Value }
        }
        return @{
            AlwaysLoadIds      = { param($y) @{ KeyFound = $keyFound; Ids = $ids } }.GetNewClosure()
            TrustedThumbprints = { $thumbs }.GetNewClosure()
            Signature          = {
                param($path)
                $k = [IO.Path]::GetFileName($path).ToLowerInvariant()
                $o = @{ Status = 'NotSigned'; Thumbprint = ''; Subject = '' }
                if ($sigs.ContainsKey($k)) {
                    $v = $sigs[$k]
                    if ($v.PSObject.Properties['Status']) { $o.Status = [string]$v.Status }
                    if ($v.PSObject.Properties['Thumbprint']) { $o.Thumbprint = ([string]$v.Thumbprint).ToUpperInvariant() }
                    if ($v.PSObject.Properties['Subject']) { $o.Subject = [string]$v.Subject }
                }
                return $o
            }.GetNewClosure()
        }
    }
    return @{
        # Reads HKCU\Software\Autodesk\Revit\Autodesk Revit <year>\CodeSigning: DWORD 1 values named by AddInId.
        AlwaysLoadIds = {
            param($y)
            $res = @{ KeyFound = $false; Ids = @() }
            try {
                $k = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey("Software\Autodesk\Revit\Autodesk Revit $y\CodeSigning")
                if ($null -ne $k) {
                    try {
                        $res.KeyFound = $true
                        foreach ($n in $k.GetValueNames()) {
                            if ($k.GetValueKind($n) -eq [Microsoft.Win32.RegistryValueKind]::DWord -and [int]$k.GetValue($n) -eq 1) {
                                $res.Ids += $n.Trim().Trim('{', '}').Trim().ToLowerInvariant()
                            }
                        }
                    } finally { $k.Dispose() }
                }
            } catch { }
            return $res
        }
        TrustedThumbprints = {
            $t = @()
            try { $t = @(Get-ChildItem -LiteralPath 'Cert:\CurrentUser\TrustedPublisher' -ErrorAction Stop | ForEach-Object { $_.Thumbprint.ToUpperInvariant() }) } catch { }
            return $t
        }
        Signature = {
            param($path)
            $o = @{ Status = 'UnknownError'; Thumbprint = ''; Subject = '' }
            try {
                $s = Get-AuthenticodeSignature -LiteralPath $path -ErrorAction Stop
                $o.Status = [string]$s.Status
                if ($null -ne $s.SignerCertificate) { $o.Thumbprint = [string]$s.SignerCertificate.Thumbprint; $o.Subject = [string]$s.SignerCertificate.Subject }
            } catch { }
            return $o
        }
    }
}

# True when the signer subject names Autodesk, Inc. as organization (O=).
function Test-AutodeskSigner([string]$Subject) {
    return ($Subject -match '(?i)(^|,\s*)O="?Autodesk,\s*Inc\.?"?\s*(,|$)')
}

function Get-RevitAddinSecurity {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$Year,
        [string]$JournalDir,
        [string]$UserAddinsDir,
        [string]$MachineAddinsDir,
        [string]$InstallDir,
        [hashtable]$Reader,
        [string]$FixturePath,
        [int]$MaxJournalLines = 20000
    )
    $def = Get-RevitAddinDefaultPaths $Year
    if (-not $JournalDir) { $JournalDir = $def.JournalDir }
    if (-not $UserAddinsDir) { $UserAddinsDir = $def.UserAddinsDir }
    if (-not $MachineAddinsDir) { $MachineAddinsDir = $def.MachineAddinsDir }
    if (-not $InstallDir) { $InstallDir = $def.InstallDir }
    if (-not $Reader) {
        if (-not $FixturePath -and $env:ARCHI_MAGIC_ADDIN_TRUST_FIXTURE) { $FixturePath = $env:ARCHI_MAGIC_ADDIN_TRUST_FIXTURE }
        $Reader = New-RevitAddinTrustReader -FixturePath $FixturePath
    }

    $journal = Read-RevitJournalSecurity -JournalDir $JournalDir -MaxLines $MaxJournalLines
    $reg = & $Reader.AlwaysLoadIds $Year
    $alwaysIds = @($reg.Ids)
    $thumbs = @(& $Reader.TrustedThumbprints)
    $records = @(@(Get-RevitAddinManifestRecords -Dir $UserAddinsDir -Scope 'user' -InstallDir $InstallDir) +
        @(Get-RevitAddinManifestRecords -Dir $MachineAddinsDir -Scope 'machine' -InstallDir $InstallDir))

    # ---- Prediction: which manifests would make Revit ask? ----
    $scanned = New-Object System.Collections.Generic.List[object]
    foreach ($m in $records) {
        $class = 'Unknown'; $prompt = $false; $signer = ''; $stored = $false
        if ($m.Unreadable) { $class = 'Unreadable' }
        elseif (-not $m.AssemblyPath) { $class = 'AssemblyNotFound' }
        else {
            $sig = & $Reader.Signature $m.AssemblyPath
            $signer = [string]$sig.Subject
            $stored = ($m.Id -and ($alwaysIds -contains $m.Id))
            if ($sig.Thumbprint) {
                if ((Test-AutodeskSigner $signer) -and $sig.Status -eq 'Valid') { $class = 'AutodeskSigned' }
                elseif ($thumbs -contains ([string]$sig.Thumbprint).ToUpperInvariant()) { $class = 'SignedTrusted' }
                else { $class = 'SignedUntrusted'; $prompt = $true }
            } elseif ($sig.Status -eq 'NotSigned') {
                if ($stored) { $class = 'UnsignedAlwaysLoad' } else { $class = 'Unsigned'; $prompt = $true }
            }
        }
        $scanned.Add([pscustomobject]@{
            Scope = $m.Scope; File = $m.File; Path = $m.Path; Name = $m.Name; Id = $m.Id; Vendor = $m.Vendor
            Assembly = $m.Assembly; Class = $class; Prompt = $prompt; Signer = $signer; StoredAlwaysLoad = $stored
        })
    }

    # ---- Reconcile with the journal (the journal is the fact) ----
    $cancelled = @($journal.Entries | Where-Object { $_.LoadMessage -eq 'LoadCancelled' })
    $otherFailures = @($journal.Entries | Where-Object { $_.LoadMessage -ne 'NoError' -and $_.LoadMessage -ne 'LoadCancelled' })
    $unexplained = $journal.DialogCount - $cancelled.Count   # dialogs that someone answered with Always Load or Load Once
    $notes = New-Object System.Collections.Generic.List[string]
    $blockers = New-Object System.Collections.Generic.List[object]
    $seen = @{}

    function Find-ScanRecord($entryId, $entryFile) {
        $hit = @($scanned | Where-Object { $_.Id -and $entryId -and $_.Id -eq $entryId })
        if ($hit.Count -eq 0) { $hit = @($scanned | Where-Object { $_.File -ieq $entryFile }) }
        return $hit
    }

    foreach ($e in $cancelled) {
        $key = "$($e.Id)|$($e.File)".ToLowerInvariant()
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        $hit = @(Find-ScanRecord $e.Id $e.File)
        if ($hit.Count -eq 0 -and $records.Count -gt 0) {
            $notes.Add("$($e.File) ended LoadCancelled at the last start, but its manifest is not in the Addins folders now. It was probably removed or disabled already.")
            continue
        }
        $rec = $null; if ($hit.Count -gt 0) { $rec = $hit[0] }
        $why = 'The last start of Revit showed the dialog for this add-in and it ended LoadCancelled (Do Not Load).'
        $kind = 'Unknown'; $scope = 'unknown'; $path = ''
        if ($null -ne $rec) {
            $kind = $rec.Class; $scope = $rec.Scope; $path = $rec.Path
            switch ($rec.Class) {
                'UnsignedAlwaysLoad' { $why += ' The assembly is unsigned. An Always Load value is stored for its AddInId, but Revit asked anyway.' }
                'Unsigned' { $why += ' The assembly is unsigned and no Always Load value is stored for its AddInId.' }
                'SignedUntrusted' { $why += ' The assembly is signed by a publisher that is not in your Trusted Publishers store.' }
            }
        }
        $blockers.Add([pscustomobject]@{
            File = $e.File; Name = $(if ($e.Name) { $e.Name } else { $e.File }); Id = $e.Id; Scope = $scope; Path = $path
            Kind = $kind; Confirmed = $true; Level = 'warn'; Why = $why; Fix = ''
        })
    }
    foreach ($s in @($scanned | Where-Object { $_.Prompt })) {
        $key = "$($s.Id)|$($s.File)".ToLowerInvariant()
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        $reason = $(if ($s.Class -eq 'Unsigned') { 'The assembly is unsigned and no Always Load value is stored for its AddInId.' }
            else { 'The assembly is signed by a publisher that is not in your Trusted Publishers store.' })
        $je = @($journal.Entries | Where-Object { ($_.Id -and $s.Id -and $_.Id -eq $s.Id) -or $_.File -ieq $s.File })
        $loaded = ($journal.Found -and $je.Count -gt 0 -and $je[0].LoadMessage -eq 'NoError')
        if ($loaded -and $unexplained -le 0) {
            $notes.Add("$($s.File): the scan expects a dialog ($reason) but Revit loaded it at the last start with no dialog. Revit may have a rule that this check does not know. No action unless the dialog shows.")
            continue
        }
        $level = 'warn'
        $why = "The next start of Revit will probably show the dialog. $reason"
        if ($loaded) {
            # A dialog at the last start was answered with Always Load or Load Once, and the journal does not say for which add-in.
            $level = 'info'
            $why = "The scan expects a dialog. $reason It loaded at the last start, and $unexplained dialog(s) there were answered, so it may or may not be the source."
        }
        $blockers.Add([pscustomobject]@{
            File = $s.File; Name = $(if ($s.Name) { $s.Name } else { $s.File }); Id = $s.Id; Scope = $s.Scope; Path = $s.Path
            Kind = $s.Class; Confirmed = $false; Level = $level; Why = $why; Fix = ''
        })
    }
    foreach ($b in $blockers) {
        $needed = 'If you need it: start Revit and click Always Load at the dialog.'
        if ($b.Scope -eq 'user') { $off = "If you do not need it: rename $($b.Path) to end in .addin.disabled (Revit loads only .addin files), then restart Revit." }
        elseif ($b.Scope -eq 'machine') { $off = "If you do not need it: ask IT to remove $($b.Path) (machine-wide folder, admin rights)." }
        else { $off = "If you do not need it: find the .addin file named $($b.File) and disable it (a per-user file can be renamed to end in .addin.disabled; a machine-wide file needs IT)." }
        $b.Fix = "$needed $off"
    }

    if ($journal.Found -and $unexplained -gt 0) {
        $notes.Add("$unexplained dialog(s) at the last start were answered with Always Load or Load Once, so they did not stop the start.")
    }
    if ($journal.Found -and $journal.DialogCount -gt 0 -and $journal.Entries.Count -eq 0) {
        $notes.Add('The journal shows the dialog but no add-in result lines yet. Revit may still wait for a click on the dialog.')
    }
    if ($journal.Truncated) { $notes.Add("Only the first $MaxJournalLines journal lines were read.") }
    foreach ($o in $otherFailures) {
        $notes.Add("$($o.File) did not load at the last start: $($o.LoadMessage). This is not the security dialog.")
    }
    $unreadable = @($scanned | Where-Object { $_.Class -eq 'Unreadable' })
    foreach ($u in $unreadable) { $notes.Add("$($u.File) is not valid XML. This check could not read it.") }

    return [pscustomobject]@{
        Year          = $Year
        Journal       = $journal
        Cancelled     = $cancelled
        OtherFailures = $otherFailures
        Records       = $scanned.ToArray()
        Blockers      = $blockers.ToArray()
        WillPrompt    = (@($blockers.ToArray() | Where-Object { $_.Level -eq 'warn' }).Count -gt 0)
        Notes         = $notes.ToArray()
        Checked       = ($journal.Found -or $records.Count -gt 0)
    }
}

# Plain-English lines for a result object of Get-RevitAddinSecurity. ASCII only.
function Format-RevitAddinSecurity {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)]$Result)
    $lines = New-Object System.Collections.Generic.List[string]
    $j = $Result.Journal
    $lines.Add("Revit $($Result.Year) add-in security check (read only)")
    if ($j.Found) {
        $lines.Add("Journal: $($j.Name), $(([datetime]$j.LastWrite).ToString('yyyy-MM-dd HH:mm')). Security dialogs at that start: $($j.DialogCount).")
    } else {
        $lines.Add('No Revit journal found. Only the manifest scan ran.')
    }
    if (-not $Result.Checked) {
        $lines.Add('Result: not checked. No journal and no .addin file was found for this year.')
        return $lines.ToArray()
    }
    $strong = @($Result.Blockers | Where-Object { $_.Level -eq 'warn' })
    $weak = @($Result.Blockers | Where-Object { $_.Level -ne 'warn' })
    if ($Result.WillPrompt) {
        $lines.Add("Result: $($strong.Count) add-in(s) cause the Security dialog at Revit start.")
    } elseif ($weak.Count -gt 0) {
        $lines.Add("Result: no add-in is sure to cause the Security dialog. $($weak.Count) weak prediction(s) below.")
    } else {
        $lines.Add('Result: no add-in should cause the Security dialog at Revit start.')
    }
    $i = 0
    foreach ($b in @($strong + $weak)) {
        $i++
        $tag = $(if ($b.Confirmed) { 'confirmed by the journal' } elseif ($b.Level -eq 'warn') { 'predicted by the scan' } else { 'weak prediction' })
        $lines.Add("  $i. $($b.File) ($($b.Name)): $tag, $($b.Scope) folder")
        $lines.Add("     Why: $($b.Why)")
        $lines.Add("     Fix: $($b.Fix)")
    }
    if ($Result.Blockers.Count -gt 0) {
        $lines.Add('"Do Not Load" is not remembered, and it is the default button. The dialog comes back at every start until you fix it.')
    }
    if ($Result.Notes.Count -gt 0) {
        $lines.Add('Notes:')
        foreach ($t in $Result.Notes) { $lines.Add("  - $t") }
    }
    return $lines.ToArray()
}

function Write-RevitAddinSecurity {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)]$Result)
    $color = $(if ($Result.WillPrompt) { 'Yellow' } else { 'Gray' })
    foreach ($l in @(Format-RevitAddinSecurity -Result $Result)) {
        if ($l -like 'Result:*') { Write-Host $l -ForegroundColor $color } else { Write-Host $l }
    }
}
