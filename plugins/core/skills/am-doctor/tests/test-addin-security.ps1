<#
.SYNOPSIS
  Tests for the READ-ONLY Revit add-in security check (the "Security - Unsigned Add-In" dialog):
  scripts\lib\revit-addin-trust.ps1, scripts\revit-addin-security.ps1, the doctor group
  "-Only addins" and the warning in scripts\revit-auto-test.ps1.

  Hermetic: every folder is a temp folder; signatures, Always Load values and trusted publishers come
  from a JSON fixture or an injected -Reader. It never reads or writes the real registry, certificate
  stores, journals or Addins folders. It never starts Revit and never runs pyrevit.exe (the auto-test
  case uses a .cmd stub).

  A. Library, in-process (cases 1-14): journal parse, newest journal, no journal, Always Load ids,
     signed / untrusted / Autodesk signers, machine vs user scope, journal reconciliation, removed
     manifest, stored Always Load, dialog still open, manifest edge cases, line cap, year parser,
     read-only guards (static text + file hashes), injected -Reader, Set-StrictMode.
  B. Wrapper script revit-addin-security.ps1 in a child process (exit 0 / 1 / 2, -Json).
  C. Doctor -Only addins in a child process.
  D. revit-auto-test.ps1 -WhatIf with a stub pyrevit: the warning never blocks.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-doctor\tests\test-addin-security.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\..\..')).Path
$Lib = Join-Path $Repo 'scripts\lib\revit-addin-trust.ps1'
$Cli = Join-Path $Repo 'scripts\revit-addin-security.ps1'
$Doctor = Join-Path $Repo 'plugins\core\skills\am-doctor\scripts\doctor.ps1'
$AutoTest = Join-Path $Repo 'scripts\revit-auto-test.ps1'
$Root = Join-Path ([IO.Path]::GetTempPath()) ('am-addin-sec-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
$savedFixtureEnv = $env:ARCHI_MAGIC_ADDIN_TRUST_FIXTURE
Remove-Item Env:\ARCHI_MAGIC_ADDIN_TRUST_FIXTURE -ErrorAction SilentlyContinue

# Neutral fixture data.
$Id1 = '11111111-aaaa-4bbb-8ccc-222222222222'
$Id2 = '33333333-aaaa-4bbb-8ccc-444444444444'
$TA = 'A' * 40; $TB = 'B' * 40; $TC = 'C' * 40
$VendorSubject = 'CN="Vendor A, Inc.", O="Vendor A, Inc."'
$AdskSubject = 'CN="Autodesk, Inc.", O="Autodesk, Inc."'
$Dialog = @'
' 0:< TaskDialog "The publisher of this add-in could not be verified. What do you want to do?"
'Id : TaskDialog_Security_Unsigned_File_Loading
'Custom Buttons:
'1001 : Always Load
'1002 : Load Once
'1003 : Do Not Load
'DefaultButton : 1003
'@ -split "`r?`n"

# ---------------------------------------------------------------- helpers
function Assert-True([string]$name, $ok, $ctx = $null) {
    $script:Asserts++
    if ([bool]$ok) { Write-Host "PASS $name"; return }
    $script:Fail++
    $d = if ($ctx -is [string]) { $ctx } elseif ($null -ne $ctx) { ($ctx | ConvertTo-Json -Depth 4) } else { '' }
    Write-Host "FAIL $name`n$d"
}
function Assert-Run([string]$name, $r, [int]$code, [string[]]$want = @(), [string[]]$not = @()) {
    $ok = ($r.Code -eq $code)
    foreach ($p in $want) { if ($r.Out -notmatch $p) { $ok = $false } }
    foreach ($p in $not) { if ($r.Out -match $p) { $ok = $false } }
    Assert-True "$name (exit $($r.Code))" $ok "want exit $code, match: $($want -join ' ; '), not match: $($not -join ' ; ')`n$($r.Out)"
}
function Write-Text([string]$path, [string]$text) {
    New-Item -ItemType Directory -Force (Split-Path -Parent $path) | Out-Null
    [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding $false))
}
# One folder set in the shape of the real ones (Local\Autodesk\Revit\..., Roam\...\Addins\2026, ...).
function New-Layout([string]$name) {
    $b = Join-Path $Root $name
    $l = @{ Base = $b; Local = "$b\local"; Roam = "$b\roam"; PD = "$b\pd"; PF = "$b\pf"; Tmp = "$b\tmp"; Fixture = "$b\fixture.json" }
    $l.JournalRoot = "$b\local\Autodesk\Revit"; $l.Journal = "$($l.JournalRoot)\Autodesk Revit 2026\Journals"
    $l.UserRoot = "$b\roam\Autodesk\Revit\Addins"; $l.User = "$($l.UserRoot)\2026"
    $l.MachineRoot = "$b\pd\Autodesk\Revit\Addins"; $l.Machine = "$($l.MachineRoot)\2026"
    $l.InstallRoot = "$b\pf\Autodesk"; $l.Install = "$($l.InstallRoot)\Revit 2026"
    New-Item -ItemType Directory -Force $l.Install, $l.Tmp | Out-Null
    return $l
}
function Get-LayoutEnv($l) {
    return @{ LOCALAPPDATA = $l.Local; APPDATA = $l.Roam; ProgramData = $l.PD; ProgramFiles = $l.PF; TEMP = $l.Tmp; ARCHI_MAGIC_ADDIN_TRUST_FIXTURE = $l.Fixture }
}
# Signature, Always Load and Trusted Publishers data. An assembly that is not in $sig counts as NotSigned.
function New-Fixture([string]$path, [hashtable]$sig = @{}, [string[]]$always = @(), [string[]]$trusted = @()) {
    $o = [ordered]@{ CodeSigningKeyFound = $true; AlwaysLoadIds = $always; TrustedThumbprints = $trusted; Signatures = $sig }
    Write-Text $path ($o | ConvertTo-Json -Depth 5)
}
$SigVendor = @{ 'Example.dll' = @{ Status = 'Valid'; Thumbprint = $TC; Subject = $VendorSubject } }
function New-AddinDef([string]$asm = 'Example.dll', [string]$name = 'Example Tool', [string]$id = $Id1.ToUpper()) { return @{ Name = $name; Assembly = $asm; Id = $id } }
# One .addin file with one <AddIn> per hashtable (an empty Id leaves the element out), plus a stub assembly.
function Add-Addin([string]$dir, [string]$file, [hashtable[]]$defs, [switch]$NoStub) {
    $x = '<?xml version="1.0" encoding="utf-8"?><RevitAddIns>'
    foreach ($e in $defs) {
        $x += "<AddIn Type=`"Application`"><Name>$($e.Name)</Name><Assembly>$($e.Assembly)</Assembly>"
        if ($e.Id) { $x += "<AddInId>$($e.Id)</AddInId>" }
        $x += '<FullClassName>Example.App</FullClassName><VendorId>VendorA</VendorId></AddIn>'
        if (-not $NoStub) { Write-Text (Join-Path $dir $e.Assembly) 'stub' }
    }
    Write-Text (Join-Path $dir $file) ($x + '</RevitAddIns>')
}
function New-JrnLine([string]$file, [string]$name, [string]$id, [string]$msg, [string]$sign = 'Unsigned') {
    $tail = if ($msg -eq 'LoadCancelled') { "$sign 0Rvt.Attr.AddInLoadFailureMessage: LoadCancelled  , 0.000000 , 2 , 1" }
            else { "$sign 1Rvt.Attr.AddInLoadFailureMessage: $msg  , 0.125000 , 0 , 0" }
    return "' [Jrn.AddInManifest] Rvt.Attr.AddInManifest: $file Rvt.Attr.AddInType: ExternalApplication Rvt.Attr.AddInName: $name Rvt.Attr.AddInId: $id Rvt.Attr.CommandClassName: Example.App Rvt.Attr.AddInVersion: 1.0 Rvt.Attr.CommandVendorId: VendorA Rvt.Attr.CommandVendorDescription: Vendor A Rvt.Attr.AddInCodeSigningStatus: $tail"
}
function New-Journal([string]$dir, [string]$name, [string[]]$lines, [datetime]$time = (Get-Date)) {
    $p = Join-Path $dir $name
    Write-Text $p (($lines -join "`r`n") + "`r`n")
    (Get-Item -LiteralPath $p).LastWriteTime = $time
}
$Cancelled1 = New-JrnLine 'Example.addin' 'Example Tool' $Id1 'LoadCancelled'
$Loaded1 = New-JrnLine 'Example.addin' 'Example Tool' $Id1 'NoError'
# The library with explicit folders. It always gets a fixture, so it can never fall back to the real registry.
function Get-Sec($l, [hashtable]$extra = @{}) {
    if (-not (Test-Path -LiteralPath $l.Fixture)) { New-Fixture $l.Fixture }
    $a = @{ Year = '2026'; JournalDir = $l.Journal; UserAddinsDir = $l.User; MachineAddinsDir = $l.Machine; InstallDir = $l.Install; FixturePath = $l.Fixture }
    foreach ($k in $extra.Keys) { $a[$k] = $extra[$k] }
    return Get-RevitAddinSecurity @a
}
function Get-Text($r) { return ((Format-RevitAddinSecurity -Result $r) -join "`n") }
function Get-Notes($r) { return (@($r.Notes) -join "`n") }
function Invoke-Child([string]$file, [string[]]$argv, [hashtable]$envVars = @{}) {
    $old = @{}
    foreach ($k in $envVars.Keys) { $old[$k] = [Environment]::GetEnvironmentVariable($k); [Environment]::SetEnvironmentVariable($k, $envVars[$k]) }
    $ea = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try {
        $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $file @argv 2>&1 | Out-String
        return @{ Code = $LASTEXITCODE; Out = $out }
    } finally {
        $ErrorActionPreference = $ea
        foreach ($k in $old.Keys) { [Environment]::SetEnvironmentVariable($k, $old[$k]) }
    }
}
function Invoke-Doctor($l, [string[]]$extra = @(), [string]$install = '') {
    if (-not $install) { $install = $l.InstallRoot }
    $argv = @('-AddinsRoot', $l.MachineRoot, '-UserAddinsRoot', $l.UserRoot, '-RevitInstallRoot', $install,
        '-JournalRoot', $l.JournalRoot, '-AddinTrustFixture', $l.Fixture, '-LogDir', "$Root\logs") + $extra
    if ($extra -notcontains '-Only') { $argv = @('-Only', 'addins') + $argv }   # the default group, unless the case names its own
    return Invoke-Child $Doctor $argv @{ ARCHI_MAGIC_LOG_DIR = "$Root\logs" }
}
function Get-CodeText([string]$text) {   # no block comment, no comment line
    $t = [regex]::Replace($text, '(?s)<#.*?#>', '')
    return ((($t -split "`r?`n") | Where-Object { $_ -notmatch '^\s*#' }) -join "`n")
}
$Banned = 'Set-ItemProperty', 'New-ItemProperty', 'Remove-ItemProperty', 'Remove-Item', 'Rename-Item', 'Move-Item', 'Copy-Item', 'Set-Content',
    'Add-Content', 'Out-File', 'New-Item', 'Import-Certificate', 'Import-PfxCertificate', 'certutil', 'SetValue(', 'CreateSubKey(', 'DeleteValue('
function Find-Banned([string]$code) {
    $hits = @($Banned | Where-Object { $code.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
    if ($code -match '(?i)OpenSubKey\([^)]*,\s*(\$true|true|1)\s*[,)]') { $hits += 'OpenSubKey(writable)' }
    if ($code -match '(?i)\[(System\.)?IO\.File\]::Write') { $hits += '[IO.File]::Write*' }
    return $hits
}
function Test-Ascii([string]$path) { return (@([IO.File]::ReadAllBytes($path) | Where-Object { $_ -gt 127 }).Count -eq 0) }
function Get-TreeHash([string]$dir) {   # path -> content hash and time, for every file
    $h = @{}
    foreach ($f in (Get-ChildItem -LiteralPath $dir -Recurse -File)) { $h[$f.FullName] = "$((Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash)|$($f.LastWriteTimeUtc.Ticks)" }
    return (($h.GetEnumerator() | Sort-Object Name | ForEach-Object { "$($_.Name)=$($_.Value)" }) -join "`n")
}

try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    . $Lib

    # ================================================================ A. library
    # 1. Journal parse: one dialog, one LoadCancelled entry -> one confirmed blocker with a fix text.
    $l = New-Layout 'c1'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Cancelled1)
    $r = Get-Sec $l
    $b = @($r.Blockers)[0]
    Assert-True '1: journal found, 1 security dialog, 1 LoadCancelled entry' ($r.Journal.Found -and $r.Journal.DialogCount -eq 1 -and @($r.Cancelled).Count -eq 1) $r
    Assert-True '1: one blocker, confirmed, level warn, user scope, WillPrompt' (@($r.Blockers).Count -eq 1 -and $b.Confirmed -eq $true -and $b.Level -eq 'warn' -and $b.Scope -eq 'user' -and $r.WillPrompt -eq $true) $r
    Assert-True '1: fix names .addin.disabled and Always Load' ($b.Fix -match '\.addin\.disabled' -and $b.Fix -match 'Always Load') $b.Fix
    $t = Get-Text $r
    Assert-True '1: format says Do Not Load is not remembered, names Example.addin' ($t -match 'is not remembered' -and $t -match 'Example\.addin' -and $t -match 'Result: 1 add-in') $t
    $sOk = $false; $sMsg = ''
    try { $rs = & { Set-StrictMode -Version 2; Get-Sec $l }; $sOk = (@($rs.Blockers).Count -eq 1) } catch { $sMsg = $_.Exception.Message }
    Assert-True '1: runs under Set-StrictMode -Version 2' $sOk $sMsg

    # 2. Newest journal wins (by write time, not by name). Manifest is unsigned with a stored Always Load value.
    $l = New-Layout 'c2'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Fixture $l.Fixture @{} @($Id1)
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Cancelled1) (Get-Date).AddDays(-2)
    New-Journal $l.Journal 'journal.0002.txt' @($Loaded1) (Get-Date)
    $r = Get-Sec $l
    Assert-True '2: newer journal.0002.txt is read' ($r.Journal.Name -eq 'journal.0002.txt' -and $r.Journal.DialogCount -eq 0) $r.Journal
    Assert-True '2: no confirmed blocker from the older journal' (@($r.Blockers | Where-Object { $_.Confirmed }).Count -eq 0 -and @($r.Blockers).Count -eq 0) $r
    (Get-Item (Join-Path $l.Journal 'journal.0001.txt')).LastWriteTime = (Get-Date)
    (Get-Item (Join-Path $l.Journal 'journal.0002.txt')).LastWriteTime = (Get-Date).AddDays(-2)
    $r = Get-Sec $l
    Assert-True '2: time swapped -> journal.0001.txt wins, its LoadCancelled is a confirmed blocker' ($r.Journal.Name -eq 'journal.0001.txt' -and @($r.Blockers | Where-Object { $_.Confirmed }).Count -eq 1) $r

    # 3. No journal folder: no exception, the scan alone predicts. No manifest either: not checked.
    $l = New-Layout 'c3'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    $r = Get-Sec $l
    $b = @($r.Blockers)[0]
    Assert-True '3: no journal -> Journal.Found false, scan still ran' ($r.Journal.Found -eq $false -and $r.Checked -eq $true) $r
    Assert-True '3: unsigned manifest -> predicted blocker (not confirmed, warn)' (@($r.Blockers).Count -eq 1 -and $b.Confirmed -eq $false -and $b.Level -eq 'warn' -and $r.WillPrompt) $r
    Assert-True '3: format says No Revit journal found' ((Get-Text $r) -match 'No Revit journal found') (Get-Text $r)
    $r = Get-Sec (New-Layout 'c3b')
    Assert-True '3: no journal and no manifest -> Checked false, "not checked"' ($r.Checked -eq $false -and $r.WillPrompt -eq $false -and (Get-Text $r) -match 'Result: not checked') $r

    # 4. Unsigned assembly and the stored Always Load value (braces + upper case, or plain lower case).
    $l = New-Layout 'c4'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    foreach ($spelling in "{$($Id1.ToUpper())}", $Id1) {
        New-Fixture $l.Fixture @{} @($spelling)
        $r = Get-Sec $l
        Assert-True "4: stored '$spelling' -> UnsignedAlwaysLoad, no blocker" ($r.Records[0].Class -eq 'UnsignedAlwaysLoad' -and @($r.Blockers).Count -eq 0) $r
    }
    New-Fixture $l.Fixture
    $r = Get-Sec $l
    Assert-True '4: nothing stored -> Unsigned, blocker' ($r.Records[0].Class -eq 'Unsigned' -and @($r.Blockers).Count -eq 1) $r
    New-Fixture $l.Fixture @{} @($Id2)
    Assert-True '4: another id stored -> still Unsigned, blocker' ((Get-Sec $l).Records[0].Class -eq 'Unsigned') $null

    # 5. Signed assemblies: publisher trust, Autodesk signer, a Valid status is needed for the Autodesk rule.
    $l5 = New-Layout 'c5'
    Add-Addin $l5.User 'Example.addin' (New-AddinDef)
    function Test-Class([string]$label, [hashtable]$sig, [string[]]$trusted, [string]$class, [bool]$blocks) {
        New-Fixture $l5.Fixture $sig @() $trusted
        $r = Get-Sec $l5
        Assert-True "5: $label -> $class, blocker=$blocks" ($r.Records[0].Class -eq $class -and ((@($r.Blockers).Count -gt 0) -eq $blocks)) $r
    }
    $SigAdsk = @{ 'Example.dll' = @{ Status = 'Valid'; Thumbprint = $TC; Subject = $AdskSubject } }
    $SigAdskBad = @{ 'Example.dll' = @{ Status = 'HashMismatch'; Thumbprint = $TC; Subject = $AdskSubject } }
    Test-Class 'Vendor A, thumbprint not trusted' $SigVendor @($TB) 'SignedUntrusted' $true
    Test-Class 'Vendor A, thumbprint trusted' $SigVendor @($TC) 'SignedTrusted' $false
    Test-Class 'Vendor A, trusted list in lower case' $SigVendor @($TC.ToLower()) 'SignedTrusted' $false
    Test-Class 'Autodesk signer, Valid, not trusted' $SigAdsk @($TB) 'AutodeskSigned' $false
    Test-Class 'Autodesk subject but HashMismatch, not trusted' $SigAdskBad @($TB) 'SignedUntrusted' $true
    Test-Class 'Autodesk subject but HashMismatch, trusted' $SigAdskBad @($TC) 'SignedTrusted' $false
    foreach ($case in @(@('O="Autodesk, Inc."', $true), @('CN="Autodesk, Inc.", O="Autodesk, Inc.", C=US', $true), @('CN="Autodesk, Inc.", O="Vendor A, Inc."', $false),
            @('O="Autodesk, Inc. Fake"', $false), @('OU="Autodesk, Inc."', $false))) {
        Assert-True "5: Test-AutodeskSigner $($case[0]) -> $($case[1])" ((Test-AutodeskSigner $case[0]) -eq $case[1]) $null
    }

    # 6. Scope: a manifest in the machine folder needs IT, one in the user folder can be renamed.
    $l = New-Layout 'c6'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    Add-Addin $l.Machine 'Other.addin' (New-AddinDef 'Other.dll' 'Other Tool' $Id2)
    $r = Get-Sec $l
    $bm = @($r.Blockers | Where-Object { $_.File -eq 'Other.addin' })[0]
    $bu = @($r.Blockers | Where-Object { $_.File -eq 'Example.addin' })[0]
    Assert-True '6: machine-folder add-in -> Scope machine, fix mentions IT, no rename advice' ($bm.Scope -eq 'machine' -and $bm.Fix -match '\bIT\b' -and $bm.Fix -notmatch 'rename') $bm
    Assert-True '6: per-user add-in -> Scope user, fix says rename' ($bu.Scope -eq 'user' -and $bu.Fix -match 'rename') $bu
    Assert-True '6: format names both scopes' ((Get-Text $r) -match 'machine folder' -and (Get-Text $r) -match 'user folder') (Get-Text $r)

    # 7. Reconciliation: the journal is the fact.
    $l = New-Layout 'c7a'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Journal $l.Journal 'journal.0001.txt' @($Loaded1)
    $r = Get-Sec $l
    Assert-True '7: scan predicts a dialog, journal: 0 dialogs + NoError -> no blocker' (@($r.Blockers).Count -eq 0 -and $r.WillPrompt -eq $false) $r
    Assert-True '7: ... and a note names Example.addin and "no dialog"' ((Get-Notes $r) -match 'Example\.addin.*no dialog') (Get-Notes $r)
    $l = New-Layout 'c7b'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Loaded1)
    $r = Get-Sec $l
    $b = @($r.Blockers)[0]
    Assert-True '7: 1 dialog answered, NoError, no LoadCancelled -> weak blocker (info), WillPrompt false' (@($r.Blockers).Count -eq 1 -and $b.Level -eq 'info' -and $b.Confirmed -eq $false -and $r.WillPrompt -eq $false) $r
    Assert-True '7: weak blocker is worded as weak prediction, note counts the answered dialog' ((Get-Text $r) -match 'weak prediction' -and (Get-Notes $r) -match 'answered with Always Load or Load Once') (Get-Text $r)

    # 8. LoadCancelled for a manifest that is gone.
    $l = New-Layout 'c8a'
    Add-Addin $l.User 'Other.addin' (New-AddinDef 'Other.dll' 'Other Tool' $Id2)
    New-Fixture $l.Fixture @{} @($Id2)
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Cancelled1)
    $r = Get-Sec $l
    Assert-True '8: manifest gone, other manifests exist -> not a blocker' (@($r.Blockers).Count -eq 0 -and $r.WillPrompt -eq $false) $r
    Assert-True '8: ... note says probably removed or disabled' ((Get-Notes $r) -match 'Example\.addin.*probably removed or disabled') (Get-Notes $r)
    $l = New-Layout 'c8b'
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Cancelled1)
    $r = Get-Sec $l
    $b = @($r.Blockers)[0]
    Assert-True '8: no manifest anywhere -> stays a confirmed blocker, Scope unknown' (@($r.Blockers).Count -eq 1 -and $b.Scope -eq 'unknown' -and $b.Confirmed -eq $true -and $r.WillPrompt) $r
    Assert-True '8: ... fix tells to find the file by name' ($b.Fix -match 'find the \.addin file named Example\.addin') $b.Fix

    # 9. LoadCancelled although an Always Load value is stored: the journal wins.
    $l = New-Layout 'c9'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Fixture $l.Fixture @{} @($Id1)
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Cancelled1)
    $r = Get-Sec $l
    $b = @($r.Blockers)[0]
    Assert-True '9: stored Always Load + LoadCancelled -> confirmed blocker' (@($r.Blockers).Count -eq 1 -and $b.Confirmed -eq $true -and $b.Level -eq 'warn' -and $b.Kind -eq 'UnsignedAlwaysLoad') $r
    Assert-True '9: Why says an Always Load value is stored' ($b.Why -match 'Always Load value is stored') $b.Why

    # 10. Dialog still open (no result lines yet), and a failure that is not the security dialog.
    $l = New-Layout 'c10a'
    New-Journal $l.Journal 'journal.0001.txt' $Dialog
    $r = Get-Sec $l
    Assert-True '10: dialog but no [Jrn.AddInManifest] lines -> note "may still wait"' ((Get-Notes $r) -match 'may still wait' -and $r.Journal.DialogCount -eq 1 -and @($r.Blockers).Count -eq 0) $r
    $l = New-Layout 'c10b'
    New-Journal $l.Journal 'journal.0001.txt' @((New-JrnLine 'Example.addin' 'Example Tool' $Id1 'AddInFileNotFound'))
    $r = Get-Sec $l
    Assert-True '10: AddInFileNotFound -> OtherFailures, note, no blocker' (@($r.OtherFailures).Count -eq 1 -and (Get-Notes $r) -match 'Example\.addin did not load.*AddInFileNotFound' -and @($r.Blockers).Count -eq 0) $r

    # 11. Manifest edge cases.
    $l = New-Layout 'c11'
    Add-Addin $l.User 'Multi.addin' @((New-AddinDef), (New-AddinDef 'Other.dll' 'Other Tool' $Id2))
    $r = Get-Sec $l
    Assert-True '11: one file with two <AddIn> entries -> two records' (@($r.Records).Count -eq 2 -and @($r.Records | Where-Object { $_.File -eq 'Multi.addin' }).Count -eq 2) $r.Records
    $l = New-Layout 'c11b'
    Write-Text (Join-Path $l.User 'Bad.addin') 'this is <not xml'
    $err = ''; try { $r = Get-Sec $l } catch { $err = $_.Exception.Message }
    Assert-True '11: invalid XML -> Class Unreadable, a note, no exception, no blocker' ($err -eq '' -and $r.Records[0].Class -eq 'Unreadable' -and (Get-Notes $r) -match 'Bad\.addin is not valid XML' -and @($r.Blockers).Count -eq 0) "$err`n$(Get-Notes $r)"
    $l = New-Layout 'c11c'
    Add-Addin $l.User 'Gone.addin' (New-AddinDef 'Missing.dll') -NoStub
    $r = Get-Sec $l
    Assert-True '11: Assembly missing on disk -> AssemblyNotFound, no blocker' ($r.Records[0].Class -eq 'AssemblyNotFound' -and @($r.Blockers).Count -eq 0) $r
    $l = New-Layout 'c11d'
    Add-Addin $l.User 'Rel.addin' (New-AddinDef 'sub\Example.dll')
    Add-Addin $l.User 'Inst.addin' (New-AddinDef 'OnlyInInstall.dll' 'Install Tool' $Id2) -NoStub
    Write-Text (Join-Path $l.Install 'OnlyInInstall.dll') 'stub'
    $r = Get-Sec $l
    $rel = @($r.Records | Where-Object { $_.File -eq 'Rel.addin' })[0]; $ins = @($r.Records | Where-Object { $_.File -eq 'Inst.addin' })[0]
    Assert-True '11: relative Assembly is resolved against the manifest folder' ($rel.Class -eq 'Unsigned') $r.Records
    Assert-True '11: Assembly only in the install folder is found there' ($ins.Class -eq 'Unsigned') $r.Records
    $l = New-Layout 'c11e'
    Add-Addin $l.User 'Example.addin' (New-AddinDef 'Example.dll' 'Example Tool' '')
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Cancelled1)
    $err = ''; try { $r = Get-Sec $l } catch { $err = $_.Exception.Message }
    Assert-True '11: manifest with no AddInId does not crash and is matched by file name' ($err -eq '' -and $r.Records[0].Id -eq '' -and @($r.Blockers)[0].Scope -eq 'user' -and @($r.Blockers)[0].Confirmed) "$err`n$($r | ConvertTo-Json -Depth 3)"

    # 12. -MaxJournalLines: the dialog sits on line 3.
    $l = New-Layout 'c12'
    New-Journal $l.Journal 'journal.0001.txt' (@("' 0:< header", "' 1:< second line", "'Id : TaskDialog_Security_Unsigned_File_Loading") + (1..8 | ForEach-Object { "' padding $_" }))
    $r = Get-Sec $l @{ MaxJournalLines = 2 }
    Assert-True '12: cap 2 -> Truncated, dialog not counted, note says so' ($r.Journal.Truncated -eq $true -and $r.Journal.DialogCount -eq 0 -and $r.Journal.LinesRead -eq 2 -and (Get-Notes $r) -match 'Only the first 2 journal lines') $r.Journal
    $r = Get-Sec $l @{ MaxJournalLines = 3 }
    Assert-True '12: cap 3 -> line 3 is still read, dialog counted' ($r.Journal.DialogCount -eq 1) $r.Journal
    $r = Get-Sec $l
    Assert-True '12: default cap reads all lines, dialog counted, not truncated' ($r.Journal.DialogCount -eq 1 -and $r.Journal.Truncated -eq $false -and $r.Journal.LinesRead -eq 11) $r.Journal

    # 13. ConvertTo-RevitYear.
    foreach ($case in @(@('2026', '2026'), @('C:\Program Files\Autodesk\Revit 2025\Revit.exe', '2025'), @('26.5.10.38', '2026'), @('abc', ''), @('Revit 2027', '2027'), @('', ''))) {
        Assert-True "13: ConvertTo-RevitYear '$($case[0])' -> '$($case[1])'" ((ConvertTo-RevitYear $case[0]) -ceq $case[1]) $null
    }

    # 14. READ-ONLY guards. Static: no write token in the code of the library and the wrapper.
    foreach ($f in $Lib, $Cli) {
        $code = Get-CodeText ([IO.File]::ReadAllText($f))
        $hits = @(Find-Banned $code)
        Assert-True "14: no write or certificate token in $(Split-Path -Leaf $f)" ($hits.Count -eq 0 -and $code.Length -gt 500) ($hits -join ', ')
        Assert-True "14: $(Split-Path -Leaf $f) is ASCII only" (Test-Ascii $f) $f
    }
    Assert-True '14: this test file is ASCII only' (Test-Ascii $PSCommandPath) $PSCommandPath
    $sample = "Set-Content x`n# Remove-Item y`n<# New-Item z #>`n`$k.OpenSubKey('p', `$true)`n[IO.File]::WriteAllText(1,2)"
    Assert-True '14: the guard itself finds real tokens and ignores comments' ((@(Find-Banned (Get-CodeText $sample)) -join ',') -eq 'Set-Content,OpenSubKey(writable),[IO.File]::Write*') (@(Find-Banned (Get-CodeText $sample)) -join ',')
    # Runtime: every fixture file has the same hash (and no file appears) after the library ran.
    $l = New-Layout 'c14'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    Add-Addin $l.Machine 'Other.addin' (New-AddinDef 'Other.dll' 'Other Tool' $Id2)
    New-Fixture $l.Fixture $SigVendor @($Id2) @($TB)
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Cancelled1)
    $before = Get-TreeHash $l.Base
    $r = Get-Sec $l; $null = Get-Text $r; Write-RevitAddinSecurity $r | Out-Null
    Assert-True '14: fixture files are unchanged (hash + time) and no file was added' ($before -eq (Get-TreeHash $l.Base) -and $before.Length -gt 100) $null

    # 15. An injected -Reader replaces the registry, certificate store and signature reads.
    $script:SigPaths = @(); $script:ReaderYear = ''
    $reader = @{
        AlwaysLoadIds = { param($y) $script:ReaderYear = $y; @{ KeyFound = $true; Ids = @() } }
        TrustedThumbprints = { @($TB) }
        Signature = { param($p) $script:SigPaths += $p; @{ Status = 'Valid'; Thumbprint = $TC; Subject = 'CN=Vendor B, O=Vendor B' } }
    }
    $l = New-Layout 'c15'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    $r = Get-RevitAddinSecurity -Year 2026 -JournalDir $l.Journal -UserAddinsDir $l.User -MachineAddinsDir $l.Machine -InstallDir $l.Install -Reader $reader
    Assert-True '15: -Reader is used: signed by Vendor B, not trusted -> SignedUntrusted blocker' ($r.Records[0].Class -eq 'SignedUntrusted' -and @($r.Blockers).Count -eq 1) $r
    Assert-True '15: -Reader got the year and the assembly path of the manifest' ($script:ReaderYear -eq '2026' -and $script:SigPaths.Count -eq 1 -and $script:SigPaths[0] -eq (Join-Path $l.User 'Example.dll')) ($script:SigPaths -join ';')

    # ================================================================ B. wrapper script (child process)
    $lb = New-Layout 'wB'   # blocked: journal says LoadCancelled
    Add-Addin $lb.User 'Example.addin' (New-AddinDef)
    New-Fixture $lb.Fixture
    New-Journal $lb.Journal 'journal.0001.txt' ($Dialog + $Cancelled1)
    $lc = New-Layout 'wC'   # clean: signed by a trusted publisher, loaded with no dialog
    Add-Addin $lc.User 'Example.addin' (New-AddinDef)
    New-Fixture $lc.Fixture $SigVendor @() @($TC)
    New-Journal $lc.Journal 'journal.0001.txt' @($Loaded1)
    $ln = New-Layout 'wN'   # nothing at all (an empty fixture file: no signature, no Always Load value, no trusted publisher)
    Write-Text $ln.Fixture '{}'
    Assert-Run 'B: blocked -> exit 1, "Result: 1 add-in", names Example.addin' (Invoke-Child $Cli @('-RevitYear', '2026') (Get-LayoutEnv $lb)) 1 @('Result: 1 add-in', 'Example\.addin')
    Assert-Run 'B: clean -> exit 0, "no add-in should cause"' (Invoke-Child $Cli @('-RevitYear', '2026') (Get-LayoutEnv $lc)) 0 @('no add-in should cause')
    Assert-Run 'B: no journal and no manifest -> exit 2, "not checked"' (Invoke-Child $Cli @('-RevitYear', '2026') (Get-LayoutEnv $ln)) 2 @('not checked')
    $rj = Invoke-Child $Cli @('-RevitYear', '2026', '-Json') (Get-LayoutEnv $lb)
    $j = $null; $jerr = ''; try { $j = $rj.Out | ConvertFrom-Json } catch { $jerr = $_.Exception.Message }
    Assert-True 'B: -Json prints valid JSON with WillPrompt true, 1 blocker, exit 1' ($rj.Code -eq 1 -and $jerr -eq '' -and $j.WillPrompt -eq $true -and "$($j.Year)" -eq '2026' -and @($j.Blockers).Count -eq 1 -and @($j.Blockers)[0].File -eq 'Example.addin') "$jerr`n$($rj.Out)"
    Assert-Run 'B: no -RevitYear -> the year is found under ProgramFiles\Autodesk' (Invoke-Child $Cli @('-RevitInstallRoot', $lb.InstallRoot) (Get-LayoutEnv $lb)) 1 @('Revit 2026 add-in security check', 'Result: 1 add-in')
    Remove-Item -Recurse -Force $ln.Install
    Assert-Run 'B: no -RevitYear and no installed Revit -> exit 2' (Invoke-Child $Cli @('-RevitInstallRoot', $ln.InstallRoot) (Get-LayoutEnv $ln)) 2 @('No installed Revit year found')

    # ================================================================ C. doctor -Only addins (child process)
    $l = New-Layout 'dA'   # (a) confirmed LoadCancelled
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Fixture $l.Fixture
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Cancelled1)
    Assert-Run 'C(a): confirmed LoadCancelled -> ADDIN_SECURITY_DIALOG warn, exit 1' (Invoke-Doctor $l) 1 @('(?m)^ADDIN_SECURITY_DIALOG \| warn \|.*Example\.addin.*confirmed by the journal', '(?m)^RESULT: .*ADDIN_SECURITY_DIALOG')
    $l = New-Layout 'dB'   # (b) clean
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Fixture $l.Fixture $SigVendor @() @($TC)
    New-Journal $l.Journal 'journal.0001.txt' @($Loaded1)
    Assert-Run 'C(b): clean -> ADDIN_SECURITY ok, exit 0' (Invoke-Doctor $l) 0 @('(?m)^ADDIN_SECURITY \| ok \|', '(?m)^RESULT: healthy') @('ADDIN_SECURITY_DIALOG')
    $l = New-Layout 'dC'   # (c) weak prediction
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Fixture $l.Fixture
    New-Journal $l.Journal 'journal.0001.txt' ($Dialog + $Loaded1)
    Assert-Run 'C(c): weak prediction -> ADDIN_SECURITY_DIALOG info, exit 0' (Invoke-Doctor $l) 0 @('(?m)^ADDIN_SECURITY_DIALOG \| info \|.*weak prediction') @('(?m)^ADDIN_SECURITY_DIALOG \| warn')
    $empty = Join-Path $Root 'dD-empty-install'; New-Item -ItemType Directory -Force $empty | Out-Null
    Assert-Run 'C(d): install root with no Revit folder -> info "no Revit year", exit 0' (Invoke-Doctor $l @() $empty) 0 @('(?m)^ADDIN_SECURITY \| info \|.*no Revit year') @('ADDIN_SECURITY_DIALOG')
    $l = New-Layout 'dE'   # (e) a second year 2027 that never ran here: one info line, exit stays 0
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    Add-Addin "$($l.UserRoot)\2027" 'Other.addin' (New-AddinDef 'Other.dll' 'Other Tool' $Id2)
    New-Item -ItemType Directory -Force "$($l.InstallRoot)\Revit 2027" | Out-Null
    New-Fixture $l.Fixture $SigVendor @() @($TC)
    New-Journal $l.Journal 'journal.0001.txt' @($Loaded1)
    $r = Invoke-Doctor $l
    $n27 = @(($r.Out -split "`r?`n") | Where-Object { $_ -match '^ADDIN_SECURITY \| info \|.*Revit 2027.*no Revit journal' }).Count
    Assert-Run 'C(e): 2027 without journal -> exit 0, 2026 ok, no dialog finding' $r 0 @('(?m)^ADDIN_SECURITY \| ok \|.*Revit 2026') @('ADDIN_SECURITY_DIALOG')
    Assert-True 'C(e): exactly one info line for Revit 2027 naming Other.addin' ($n27 -eq 1 -and $r.Out -match 'Revit 2027.*Other\.addin') $r.Out
    $rf = Invoke-Child $Doctor @('-Fix', 'ADDIN_SECURITY_DIALOG', '-LogDir', "$Root\logs") @{ ARCHI_MAGIC_LOG_DIR = "$Root\logs" }
    Assert-Run 'C(f): -Fix ADDIN_SECURITY_DIALOG -> exit 4, "has no automatic fix"' $rf 4 @('has no automatic fix')
    $bad = Invoke-Child $Doctor @('-Only', 'nonsense') @{ ARCHI_MAGIC_LOG_DIR = "$Root\logs" }
    Assert-Run 'C(g): -Only with an unknown group -> exit 2' $bad 2 @('Unknown -Only value')
    $l = New-Layout 'dG'
    Add-Addin $l.User 'Example.addin' (New-AddinDef)
    New-Fixture $l.Fixture $SigVendor @() @($TC)
    New-Journal $l.Journal 'journal.0001.txt' @($Loaded1)
    $cfg = @('-InstalledPluginsJson', "$Root\none\plugins.json", '-ClaudeSettingsJson', "$Root\none\settings.json", '-KnownMarketplacesJson', "$Root\none\markets.json", '-PersonalSkillsDir', "$Root\none\skills")
    Assert-Run 'C(g): -Only addins,config is accepted and both groups run' (Invoke-Doctor $l (@('-Only', 'addins,config') + $cfg)) 0 @('(?m)^ADDIN_SECURITY \| ok \|', '(?m)^CONFIG \| info \|') @('Unknown -Only')

    # ================================================================ D. revit-auto-test -WhatIf with a stub pyrevit
    # revit-auto-test.ps1 keeps only agent sessions whose pid is a running process named Revit (#519: Windows reuses
    # pids). So the stub names the pid of a renamed copy of cmd.exe that plays Revit.exe and waits.
    $fakeDir = Join-Path $Root 'fakeRevit'
    New-Item -ItemType Directory -Path $fakeDir -Force | Out-Null
    $fakeExe = Join-Path $fakeDir 'Revit.exe'
    Copy-Item -LiteralPath (Join-Path $env:SystemRoot 'System32\cmd.exe') -Destination $fakeExe
    $script:FakeRevit = Start-Process -FilePath $fakeExe -ArgumentList '/c', 'ping -n 120 127.0.0.1 >nul' -WindowStyle Hidden -PassThru
    $fakePid = $script:FakeRevit.Id
    $stub = Join-Path $Root 'Stub.cmd'
    $stubLines = '@echo off', 'if "%1"=="agent" goto agent', 'if "%1"=="configs" goto configs', 'echo unexpected stub call %*', 'exit /b 9',
        ':agent', ('echo [{"pid":' + $fakePid + ',"revit_version":"2026"}]'), 'exit /b 0', ':configs', 'echo Agent policy: ask', 'exit /b 0'
    [IO.File]::WriteAllText($stub, (($stubLines -join "`r`n") + "`r`n"), [Text.Encoding]::ASCII)
    $py = Join-Path $Root 't.py'; Write-Text $py 'result = 1'
    $dOut = Join-Path $Root 'dOut'
    $want = @('WhatIf plan', "pid $fakePid, version 2026")
    $rb = Invoke-Child $AutoTest @('-WhatIf', '-RevitPid', "$fakePid", '-Script', $py, '-PyRevit', $stub, '-OutDir', $dOut) (Get-LayoutEnv $lb)
    Assert-Run 'D: blocked fixture -> warning printed, run NOT blocked (WhatIf plan, exit 0)' $rb 0 ($want + @('WARNING: a Security dialog', 'Example\.addin')) @('CHECK FAILED', 'Add-in security check skipped')
    $rc = Invoke-Child $AutoTest @('-WhatIf', '-RevitPid', "$fakePid", '-Script', $py, '-PyRevit', $stub, '-OutDir', $dOut) (Get-LayoutEnv $lc)
    Assert-Run 'D: clean fixture -> "no add-in should show the Security dialog", exit 0' $rc 0 ($want + @('no add-in should show the Security dialog')) @('WARNING', 'CHECK FAILED', 'Add-in security check skipped')
    Assert-True 'D: nothing was created (WhatIf): no Out folder, no policy marker' (-not (Test-Path -LiteralPath $dOut) -and -not (Test-Path -LiteralPath "$($lb.Local)\archi-magic\auto-test-policy.json")) $null
    $src = [IO.File]::ReadAllText($AutoTest)
    $iLib = $src.IndexOf('lib\revit-addin-trust.ps1'); $iPlan = $src.IndexOf('WhatIf plan (nothing is changed, no run starts)')
    Assert-True 'D: static: the script dot-sources the helper before it prints "WhatIf plan"' ($iLib -gt 0 -and $iPlan -gt $iLib -and $src -match '\.\s+\(Join-Path \$PSScriptRoot ''lib\\revit-addin-trust\.ps1''\)') "lib at $iLib, plan at $iPlan"
} finally {
    if ($savedFixtureEnv) { $env:ARCHI_MAGIC_ADDIN_TRUST_FIXTURE = $savedFixtureEnv }
    if ((Test-Path variable:script:FakeRevit) -and $script:FakeRevit -and -not $script:FakeRevit.HasExited) {
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$($script:FakeRevit.Id)" -ErrorAction SilentlyContinue |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $script:FakeRevit.Id -Force -ErrorAction SilentlyContinue
        $script:FakeRevit.WaitForExit(5000) | Out-Null
    }
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Root
}

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL: no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
