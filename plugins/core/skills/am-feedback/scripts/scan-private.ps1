<#
.SYNOPSIS
  Private-data scan for am-feedback drafts, for computers without Python (issue #273).

.DESCRIPTION
  The same scan as scan_private.py. Both scripts read the built-in patterns from
  private-patterns.txt next to this script, so no agent copies a backslash through
  a shell. Before the scan, a self-test proves that every pattern finds its own
  test line.

  Inputs:
    -Term           a fixed term, for example a project or client name (several terms:
                     -Term 'a','b' in a PowerShell session; from a shell, use -TermsFile).
    -TermsFile       one fixed term per line (case-insensitive, not a regex),
                     for example the project and client names of the session.
    -TermsRegexFile  one regular expression per line (the local deny list format).
    The local deny list (ARCHI_MAGIC_PRIVATE_TERMS, else
    %LOCALAPPDATA%\archi-magic\private-terms.txt) is read as regexes when it
    exists, unless -NoLocalTerms is given. Blank lines and lines that start
    with "#" are skipped.
    A fixed term of 1 to 4 plain ASCII characters is a hit only as a word of its own ("Lee",
    "Lee's", "Lees", "a.lee", "lee_plan", "Lee2", "LeePlan"). Inside a longer word ("sleeve",
    "leeplan") it is a NOTE, not a hit (issue #700).
    All other arguments are the draft files.

  Output and exit code (not the grep convention):
    <file>:<line>: <pattern name>   one line for each hit
    NOTE <file>:<line>: ...         a short term inside a longer word; read the line
    SCAN CLEAN: ...   exit 0  read every file, self-test passed, no hit
    SCAN HITS: ...    exit 1  at least one hit; fix the draft and scan again
    SCAN ERROR: ...   exit 2  a file, a term file or a pattern could not be used
  A run that printed SCAN ERROR, or no SCAN line at all, is never clean.
  A draft that hides a match behind percent-escapes, fullwidth characters or
  lookalike letters is SCAN ERROR: retype it in plain text. A path split across
  two lines is a hit on its first line; a key with its value on the next line
  is a hit on the key line.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scan-private.ps1 -TermsFile <terms.txt> <draft1.md> <draft2.md>
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$TermsFile = '',
    [string]$TermsRegexFile = '',
    [string[]]$Term = @(),
    [switch]$NoLocalTerms,
    [switch]$SelfTest,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Path = @()
)
$ErrorActionPreference = 'Stop'
$Opts = [Text.RegularExpressions.RegexOptions]::IgnoreCase
$Utf8Strict = New-Object Text.UTF8Encoding($false, $true)
# A draft line longer than this is an error (same number as MAX_LINE in scan_private.py).
$MaxLine = 5000
# Not plain text: same rule as not_plain_text() in scan_private.py. The scan refuses such a file and never
# removes the characters. Refused: NUL and the other C0 controls (not tab, LF, CR), DEL, C1 controls,
# categories Cf Co Cn Zl Zp, a lone surrogate, and the invisible characters outside those categories
# (soft hyphen, which .NET files under Pd, grapheme joiner, Hangul fillers, Khmer inherent vowels, variation selectors). The class is built from
# code points, so this file stays ASCII (Windows PowerShell 5.1 reads a file without a BOM as ANSI).
function Get-CodeEscape([int]$Cp) { return ('\u{0:X4}' -f $Cp) }
$InvisibleBmp = @(@(0x00AD, 0x00AD), @(0x034F, 0x034F), @(0x115F, 0x1160), @(0x17B4, 0x17B5), @(0x3164, 0x3164), @(0xFFA0, 0xFFA0), @(0xFE00, 0xFE0F))
$InvisibleClass = ($InvisibleBmp | ForEach-Object { (Get-CodeEscape $_[0]) + '-' + (Get-CodeEscape $_[1]) }) -join ''
$NotPlainText = '[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]|[' + (Get-CodeEscape 0x80) + '-' + (Get-CodeEscape 0x9F) + ']' +
    '|[' + $InvisibleClass + ']|[\p{Cf}\p{Co}\p{Cn}\p{Zl}\p{Zp}]' +
    '|' + (Get-CodeEscape 0xDB40) + '[' + (Get-CodeEscape 0xDD00) + '-' + (Get-CodeEscape 0xDDEF) + ']' +
    '|[' + (Get-CodeEscape 0xD800) + '-' + (Get-CodeEscape 0xDBFF) + '](?![' + (Get-CodeEscape 0xDC00) + '-' + (Get-CodeEscape 0xDFFF) + '])' +
    '|(?<![' + (Get-CodeEscape 0xD800) + '-' + (Get-CodeEscape 0xDBFF) + '])[' + (Get-CodeEscape 0xDC00) + '-' + (Get-CodeEscape 0xDFFF) + ']'
$SurrogatePair = '[' + (Get-CodeEscape 0xD800) + '-' + (Get-CodeEscape 0xDBFF) + '][' + (Get-CodeEscape 0xDC00) + '-' + (Get-CodeEscape 0xDFFF) + ']'

# Text that the scan refuses by comparison, never by normalising (TODO-9969). Get-FoldedText spells
# a draft the way a reader would: percent-decoding, NFKC compatibility folding, and the Cyrillic,
# Greek and Latin letters that look exactly like ASCII letters. The scan runs on the draft as written;
# when the folded text matches a rule the raw text does not, the run is an error, so the draft is
# retyped in plain text. The class is built from code points, so this file stays ASCII (Windows
# PowerShell 5.1 reads a file without a BOM as ANSI). scan_private.py applies the same rule.
# The map is the IDN-confusable subset that can spell a path, an address or a credential word.
# A Cyrillic U looks like Y, not U, so it maps to Y: "/Ysers" is not a user path.
$Confusables = @{}
foreach ($pair in @(@(0x0410, 'A'), @(0x0430, 'a'), @(0x0412, 'B'), @(0x0432, 'b'), @(0x0415, 'E'), @(0x0435, 'e'),
    @(0x041A, 'K'), @(0x043A, 'k'), @(0x041C, 'M'), @(0x043C, 'm'), @(0x041D, 'H'), @(0x043D, 'h'),
    @(0x041E, 'O'), @(0x043E, 'o'), @(0x0420, 'P'), @(0x0440, 'p'), @(0x0421, 'C'), @(0x0441, 'c'),
    @(0x0422, 'T'), @(0x0442, 't'), @(0x0425, 'X'), @(0x0445, 'x'), @(0x0423, 'Y'), @(0x0443, 'y'),
    @(0x0406, 'I'), @(0x0456, 'i'), @(0x0408, 'J'), @(0x0458, 'j'), @(0x0405, 'S'), @(0x0455, 's'),
    @(0x0474, 'V'), @(0x0475, 'v'), @(0x0417, '3'), @(0x0437, '3'),
    @(0x039F, 'O'), @(0x03BF, 'o'), @(0x03A1, 'P'), @(0x03C1, 'p'), @(0x039D, 'N'), @(0x03BD, 'v'),
    @(0x03A7, 'X'), @(0x03C7, 'x'), @(0x0399, 'I'), @(0x03B9, 'i'), @(0x039A, 'K'), @(0x03BA, 'k'),
    @(0x03BC, 'u'), @(0x03C4, 't'), @(0x03B5, 'e'), @(0x0397, 'n'), @(0x03B7, 'n'), @(0x03C5, 'u'),
    @(0x017F, 's'), @(0x0131, 'i'))) { $Confusables[[char]$pair[0]] = $pair[1] }

function Get-PercentDecoded([string]$Text) {
    # Decode %XX runs, up to three rounds, so %252F is caught too. A run that decodes to a control
    # character loses that character: %0A never smuggles a line break into the folded text.
    $current = $Text
    for ($round = 0; $round -lt 3; $round++) {
        $next = [regex]::Replace($current, '(?:%[0-9A-Fa-f]{2})+', [Text.RegularExpressions.MatchEvaluator] {
            param($m)
            $hex = $m.Value
            $bytes = New-Object byte[] ([int]($hex.Length / 3))
            for ($i = 0; $i -lt $hex.Length; $i += 3) {
                $bytes[[int]($i / 3)] = [Convert]::ToByte($hex.Substring($i + 1, 2), 16)
            }
            $decoded = [Text.Encoding]::UTF8.GetString($bytes)
            $out = ''
            foreach ($ch in $decoded.ToCharArray()) {
                if ([int]$ch -ge 32 -and [int]$ch -ne 127) { $out += $ch }
            }
            return $out
        })
        if ($next -eq $current) { return $current }
        $current = $next
    }
    return $current
}

function Get-FoldedText([string]$Text) {
    # The text spelled the way a reader would: percent-decoded, NFKC-folded, lookalikes mapped.
    $folded = (Get-PercentDecoded $Text).Normalize([Text.NormalizationForm]::FormKC)
    $sb = New-Object Text.StringBuilder
    foreach ($ch in $folded.ToCharArray()) {
        if ($Confusables.ContainsKey($ch)) { [void]$sb.Append($Confusables[$ch]) } else { [void]$sb.Append($ch) }
    }
    return $sb.ToString()
}

function Get-RuleHash([string]$Text) {
    # First 16 hex characters of the SHA-256 of the regex text, as written in the file.
    $sha = [Security.Cryptography.SHA256]::Create()
    $hash = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Text))
    return ([BitConverter]::ToString($hash).Replace('-', '').ToLower()).Substring(0, 16)
}

# The sharp s: scan_private.py compares fixed terms with casefold(), which maps it to "ss".
# OrdinalIgnoreCase does not, so a fixed term is also compared with the sharp s folded to "ss".
$SharpS = [char]0x00DF
$CapitalSharpS = [char]0x1E9E
function Get-TermFolded([string]$Text) {
    return $Text.Replace([string]$SharpS, 'ss').Replace([string]$CapitalSharpS, 'SS')
}

# The path rules also run over the draft with its line breaks removed, so a path split across two
# lines is a hit. They are the only rules that run there: joining lines can only join a path.
$PathRules = @('user-profile-path', 'home-path')

function Test-NotPlainText([string]$Text) {
    if ([regex]::IsMatch($Text, $NotPlainText)) { return $true }
    # A character outside the BMP is a surrogate pair: ask for its category by code point.
    foreach ($m in [regex]::Matches($Text, $SurrogatePair)) {
        $cat = [Globalization.CharUnicodeInfo]::GetUnicodeCategory($Text, $m.Index).ToString()
        if (@('Format', 'PrivateUse', 'OtherNotAssigned', 'Surrogate') -contains $cat) { return $true }
    }
    return $false
}

function Write-Line([string]$Text) { [Console]::Out.WriteLine($Text) }

function Stop-Scan([string]$Message) {
    Write-Line ("SCAN ERROR: {0}. This is not a clean scan." -f $Message)
    exit 2
}

function Read-ScanText([string]$P) {
    if (-not $P -or -not (Test-Path -LiteralPath $P -PathType Leaf)) { Stop-Scan "not a file: $P" }
    $full = (Resolve-Path -LiteralPath $P).ProviderPath
    try { $bytes = [IO.File]::ReadAllBytes($full) } catch { Stop-Scan "cannot read $P" }
    $start = 0
    if ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF) { $start = 3 }
    $text = $null
    try { $text = $Utf8Strict.GetString($bytes, $start, $bytes.Length - $start) } catch { Stop-Scan "not UTF-8 text: $P" }
    if (Test-NotPlainText $text) {
        # Name the file and the reason, never the text.
        Stop-Scan "control or invisible characters (not plain text) in $P"
    }
    return $text
}

function Split-Lines([string]$Text) { return ,([regex]::Split($Text, "\r\n|\n|\r")) }

function Get-TermLines([string]$P) {
    $out = New-Object System.Collections.ArrayList
    $lines = Split-Lines (Read-ScanText $P)
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $s = $lines[$i].Trim()
        if ($s -and -not $s.StartsWith('#')) { [void]$out.Add(@{ N = $i + 1; S = $s }) }
    }
    return ,$out
}

function Get-RegexTerms([string]$P, [string]$Label) {
    $out = New-Object System.Collections.ArrayList
    foreach ($t in (Get-TermLines $P)) {
        try { $rx = New-Object Text.RegularExpressions.Regex($t.S, $Opts) }
        catch { Stop-Scan ("{0} line {1} is not a valid regular expression" -f $Label, $t.N) }
        [void]$out.Add(@{ Label = ("{0} line {1}" -f $Label, $t.N); Rx = $rx })
    }
    return ,$out
}

function Get-MaskedText([string]$Text) {
    # The text with every allow match blanked, at the same length, so text next to it is scanned.
    $masked = $Text
    foreach ($a in $script:Allow) {
        $masked = $a.Rx.Replace($masked, [Text.RegularExpressions.MatchEvaluator] { param($m) ' ' * $m.Value.Length })
    }
    return $masked
}

function Get-PathMatches([string]$Text) {
    # (rule name, match start offset) for the path rules on the text. Offsets are the same as in
    # the unmasked text: masking blanks at the same length.
    $masked = Get-MaskedText $Text
    $out = New-Object System.Collections.ArrayList
    foreach ($d in $script:Deny) {
        if ($PathRules -notcontains $d.Name) { continue }
        foreach ($m in $d.Rx.Matches($masked)) { [void]$out.Add(@{ Name = $d.Name; Start = $m.Index }) }
    }
    return ,$out
}

# Short fixed terms: the same rule as match_term() in scan_private.py.
function Test-CasedLetter([char]$Ch) { return [char]::ToUpperInvariant($Ch) -cne [char]::ToLowerInvariant($Ch) }
function Test-LowerChar([char]$Ch) { return $Ch -ceq [char]::ToLowerInvariant($Ch) }
function Test-RightLimit([string]$Text, [int]$At) {
    if ($At -ge $Text.Length) { return $true }
    if (-not (Test-CasedLetter $Text[$At])) { return $true }
    return ((Test-LowerChar $Text[$At - 1]) -and -not (Test-LowerChar $Text[$At]))
}
function Test-OwnWord([string]$Text, [int]$Start, [int]$End) {
    if ($Start -gt 0 -and (Test-CasedLetter $Text[$Start - 1])) {
        if (-not ((Test-LowerChar $Text[$Start - 1]) -and -not (Test-LowerChar $Text[$Start]))) { return $false }
    }
    if (Test-RightLimit $Text $End) { return $true }
    return (($Text[$End] -ceq [char]'s' -or $Text[$End] -ceq [char]'S') -and (Test-RightLimit $Text ($End + 1)))
}
# 'hit', 'inside' (a short term that is only a part of longer words) or ''.
function Get-TermMatch([string]$Term, [string]$Line) {
    $folded = Get-TermFolded $Line
    if ($folded.IndexOf((Get-TermFolded $Term), [StringComparison]::OrdinalIgnoreCase) -lt 0) { return '' }
    if ($Term -notmatch '\A[A-Za-z0-9](?:[\x20-\x7e]{0,2}[A-Za-z0-9])?\z') { return 'hit' }
    foreach ($text in $Line, $folded) {
        $at = $text.IndexOf($Term, [StringComparison]::OrdinalIgnoreCase)
        while ($at -ge 0) {
            if (Test-OwnWord $text $at ($at + $Term.Length)) { return 'hit' }
            if ($at + 1 -ge $text.Length) { break }
            $at = $text.IndexOf($Term, $at + 1, [StringComparison]::OrdinalIgnoreCase)
        }
    }
    return 'inside'
}

function Get-Hits([string]$Line) {
    $hits = New-Object System.Collections.ArrayList
    $masked = Get-MaskedText $Line
    foreach ($d in $script:Deny) { if ($d.Rx.IsMatch($masked)) { [void]$hits.Add($d.Name) } }
    foreach ($f in $script:Fixed) {
        if ((Get-TermMatch $f.Term $Line) -eq 'hit') { [void]$hits.Add($f.Label) }
    }
    foreach ($r in $script:Regexes) { if ($r.Rx.IsMatch($Line)) { [void]$hits.Add($r.Label) } }
    return ,$hits
}

try {
    # Built-in patterns.
    $script:Deny = New-Object System.Collections.ArrayList
    $script:Allow = New-Object System.Collections.ArrayList
    $script:Multiline = New-Object System.Collections.ArrayList
    $script:Fixed = New-Object System.Collections.ArrayList
    $script:Regexes = New-Object System.Collections.ArrayList
    $pins = @{}
    $patLines = Split-Lines (Read-ScanText (Join-Path $PSScriptRoot 'private-patterns.txt'))
    for ($i = 0; $i -lt $patLines.Count; $i++) {
        $line = $patLines[$i]
        if (-not $line.Trim() -or $line.TrimStart().StartsWith('#')) { continue }
        $parts = $line.Split("`t")
        if ($parts.Count -eq 4 -and $parts[0] -eq 'pin' -and @('deny', 'allow', 'multiline') -contains $parts[1]) {
            if ($pins.ContainsKey($parts[1])) { Stop-Scan ("pattern file has more than one pin line for {0}" -f $parts[1]) }
            $pins[$parts[1]] = @{ Count = $parts[2]; Names = $parts[3] }
            continue
        }
        if ($parts.Count -ne 4 -or @('deny', 'allow', 'multiline') -notcontains $parts[0]) {
            Stop-Scan ("pattern file line {0} is not 'kind<TAB>name<TAB>regex<TAB>canary'" -f ($i + 1))
        }
        try { $rx = New-Object Text.RegularExpressions.Regex($parts[2], $Opts) }
        catch { Stop-Scan ("pattern file line {0} does not compile" -f ($i + 1)) }
        $item = @{ Name = $parts[1]; Rx = $rx; Canary = $parts[3] }
        if ($parts[0] -eq 'deny') { [void]$script:Deny.Add($item) }
        elseif ($parts[0] -eq 'allow') { [void]$script:Allow.Add($item) }
        else { [void]$script:Multiline.Add($item) }
    }
    if ($script:Deny.Count -eq 0) { Stop-Scan 'pattern file has no deny pattern' }

    # Each pin line names every rule of its kind as name=hash. A file whose rules differ from the
    # pin in name or in regex text is an error: a lost rule, a gained allow rule and a weakened
    # deny regex are all caught, not just a renamed rule.
    if ($pins.Count -eq 0) { Stop-Scan 'pattern file has no pin line' }
    foreach ($kind in @('deny', 'allow', 'multiline')) {
        $items = switch ($kind) { 'deny' { $script:Deny } 'allow' { $script:Allow } 'multiline' { $script:Multiline } }
        if ($items.Count -eq 0) {
            if ($pins.ContainsKey($kind)) { Stop-Scan ("pattern file pins a {0} rule but has none" -f $kind) }
            continue
        }
        if (-not $pins.ContainsKey($kind)) { Stop-Scan ("pattern file has no pin line for {0}" -f $kind) }
        $entries = @($pins[$kind].Names -split ',' | Where-Object { $_ })
        $pinCount = 0
        if (-not [int]::TryParse($pins[$kind].Count, [ref]$pinCount) -or $pins[$kind].Count -notmatch '^[0-9]+$' -or
            $pinCount -ne $entries.Count -or @($entries | Select-Object -Unique).Count -ne $entries.Count) {
            Stop-Scan 'pin count does not match its rule list'
        }
        $pinned = @{}
        $pinnedOrder = @()
        foreach ($entry in $entries) {
            if ($entry -notmatch '=') { Stop-Scan ("pin line for {0} is not name=hash pairs" -f $kind) }
            $name, $digest = $entry -split '=', 2
            $pinned[$name] = $digest
            $pinnedOrder += $name
        }
        $actual = @($items | ForEach-Object { $_.Name })
        if (@($actual | Select-Object -Unique).Count -ne $actual.Count) { Stop-Scan 'pattern file has a rule name twice' }
        $lost = @($pinnedOrder | Where-Object { $actual -notcontains $_ })
        if ($lost.Count -gt 0) { Stop-Scan ("pattern file lost rule(s) named in its pin: {0}" -f ($lost -join ', ')) }
        $extra = @($actual | Where-Object { -not $pinned.ContainsKey($_) })
        if ($extra.Count -gt 0) { Stop-Scan ("pattern file has rule(s) that its pin does not name: {0}" -f ($extra -join ', ')) }
        $bad = @($items | Where-Object { (Get-RuleHash $_.Rx.ToString()) -ne $pinned[$_.Name] } | ForEach-Object { $_.Name })
        if ($bad.Count -gt 0) { Stop-Scan ("pattern file rule(s) do not match their pin: {0}" -f ($bad -join ', ')) }
    }

    # Terms.
    $termNo = 0
    foreach ($t in $Term) {
        if ($t.Trim()) {
            $termNo++
            [void]$script:Fixed.Add(@{ Label = ("term {0}" -f $termNo); Term = $t.Trim() })
        }
    }
    if ($TermsFile) {
        $base = Split-Path -Leaf $TermsFile
        foreach ($t in (Get-TermLines $TermsFile)) {
            [void]$script:Fixed.Add(@{ Label = ("term file line {0} ({1})" -f $t.N, $base); Term = $t.S })
        }
    }
    if ($TermsRegexFile) {
        foreach ($r in (Get-RegexTerms $TermsRegexFile ("regex file " + (Split-Path -Leaf $TermsRegexFile)))) { [void]$script:Regexes.Add($r) }
    }
    $localNote = 'local deny list: not used'
    if (-not $NoLocalTerms) {
        $local = $env:ARCHI_MAGIC_PRIVATE_TERMS
        if (-not $local -and $env:LOCALAPPDATA) { $local = Join-Path $env:LOCALAPPDATA 'archi-magic\private-terms.txt' }
        if ($local -and (Test-Path -LiteralPath $local -PathType Leaf)) {
            $found = Get-RegexTerms $local 'local deny list'
            foreach ($r in $found) { [void]$script:Regexes.Add($r) }
            $localNote = "local deny list: $($found.Count) pattern(s)"
        } else { $localNote = 'local deny list: none' }
    }

    # Self-test: every pattern must find its own test line.
    foreach ($d in $script:Deny) {
        if (-not ((Get-Hits $d.Canary) -contains $d.Name)) { Stop-Scan ("self-test: pattern '{0}' missed its test line" -f $d.Name) }
    }
    foreach ($a in $script:Allow) {
        $h = Get-Hits $a.Canary
        if ($h.Count -gt 0) { Stop-Scan ("self-test: allowed text '{0}' still gives a hit ({1})" -f $a.Name, ($h -join ', ')) }
    }
    foreach ($m in $script:Multiline) {
        $canary = $m.Canary.Replace('\n', "`n").Replace('\t', "`t")
        if (-not $m.Rx.IsMatch($canary)) { Stop-Scan ("self-test: pattern '{0}' missed its test line" -f $m.Name) }
    }
    if ((Get-Hits 'plain text with no private data').Count -gt 0) { Stop-Scan 'self-test: a plain line gives a hit' }
    foreach ($f in $script:Fixed) {
        if (-not ((Get-Hits ('x ' + $f.Term + ' x')) -contains $f.Label)) { Stop-Scan ("self-test: {0} does not match itself" -f $f.Label) }
    }
    foreach ($c in @(@('Lee', 'a sleeve', 'inside'), @('Lee', "see Lee's plan", 'hit'), @('Lee', 'a.lee and lee_plan', 'hit'), @('Leeds', 'xleedsx', 'hit'))) {
        if ((Get-TermMatch $c[0] $c[1]) -ne $c[2]) { Stop-Scan 'self-test: the short-term rule is wrong' }
    }
    if ($SelfTest) {
        Write-Line ("SELF-TEST OK: {0} built-in pattern(s), {1} allow rule(s), {2} multi-line rule(s)" -f $script:Deny.Count, $script:Allow.Count, $script:Multiline.Count)
        exit 0
    }

    # Read every draft first: one unreadable or empty draft makes the whole scan an error.
    $Path = @($Path | Where-Object { $_ })
    if ($Path.Count -eq 0) { Stop-Scan 'no draft file given' }
    $texts = New-Object System.Collections.ArrayList
    foreach ($p in $Path) {
        $text = Read-ScanText $p
        if (-not $text.Trim()) { Stop-Scan "empty file: $p" }
        $lineNo = 0
        foreach ($l in (Split-Lines $text)) {
            $lineNo++
            if ($l.Length -gt $MaxLine) {
                # Count characters, not UTF-16 units: a character outside the BMP is one character, as in Python.
                $chars = $l.Length - [regex]::Matches($l, $SurrogatePair).Count
                if ($chars -gt $MaxLine) { Stop-Scan ("line {0} of {1} is longer than {2} characters" -f $lineNo, $p, $MaxLine) }
            }
        }
        [void]$texts.Add(@{ Path = $p; Text = $text })
    }

    # Refuse a draft that hides a match behind an encoding or a lookalike, before any hit is
    # printed: a refused run prints only the error. The scan never runs on the folded text as if
    # it were the draft; a folded-only match is an error.
    foreach ($t in $texts) {
        $lines = Split-Lines $t.Text
        for ($i = 0; $i -lt $lines.Count; $i++) {
            $folded = Get-FoldedText $lines[$i]
            if ($folded -ne $lines[$i]) {
                $raw = Get-Hits $lines[$i]
                $extra = New-Object System.Collections.ArrayList
                foreach ($name in (Get-Hits $folded)) { if ($raw -notcontains $name) { [void]$extra.Add($name) } }
                $extra = @($extra | Select-Object -Unique | Sort-Object)
                if ($extra.Count -gt 0) {
                    Stop-Scan ("line {0} of {1} holds encoded, fullwidth or lookalike characters that hide a match ({2})" -f ($i + 1), $t.Path, ($extra -join ', '))
                }
            }
        }
        $joined = $lines -join ''
        $foldedJoined = Get-FoldedText $joined
        if ($foldedJoined -ne $joined) {
            $raw = New-Object System.Collections.ArrayList
            foreach ($pm in (Get-PathMatches $joined)) { [void]$raw.Add($pm.Name) }
            $extra = New-Object System.Collections.ArrayList
            foreach ($pm in (Get-PathMatches $foldedJoined)) { if ($raw -notcontains $pm.Name) { [void]$extra.Add($pm.Name) } }
            $extra = @($extra | Select-Object -Unique | Sort-Object)
            if ($extra.Count -gt 0) {
                Stop-Scan ("a path split across lines in {0} holds encoded, fullwidth or lookalike characters that hide a match ({1})" -f $t.Path, ($extra -join ', '))
            }
        }
    }

    $hitCount = 0
    foreach ($t in $texts) {
        $lines = Split-Lines $t.Text
        $seen = New-Object System.Collections.Generic.HashSet[string]
        for ($i = 0; $i -lt $lines.Count; $i++) {
            foreach ($name in (Get-Hits $lines[$i])) {
                $key = "$($i + 1):$name"
                if (-not $seen.Add($key)) { continue }
                Write-Line ("{0}:{1}: {2}" -f $t.Path, ($i + 1), $name)
                $hitCount++
            }
            foreach ($f in $script:Fixed) {
                if ((Get-TermMatch $f.Term $lines[$i]) -eq 'inside') {
                    Write-Line ("NOTE {0}:{1}: {2} is only inside a longer word (not counted)" -f $t.Path, ($i + 1), $f.Label)
                }
            }
        }
        # A path split across two lines: the joined text holds it, the lines do not. The hit is
        # reported on the line where the path starts; a path that already hit on its own line is
        # not reported twice.
        $joined = $lines -join ''
        $joinedStarts = @(0)
        foreach ($l in $lines) { $joinedStarts += $joinedStarts[-1] + $l.Length }
        foreach ($pm in (Get-PathMatches $joined)) {
            $n = 1
            for ($k = 0; $k -lt $joinedStarts.Count; $k++) { if ($joinedStarts[$k] -le $pm.Start) { $n = $k + 1 } }
            $key = "${n}:$($pm.Name)"
            if (-not $seen.Add($key)) { continue }
            Write-Line ("{0}:{1}: {2}" -f $t.Path, $n, $pm.Name)
            $hitCount++
        }
        # A key with its value on the next line: the rule runs over the whole draft.
        $starts = @(0)
        foreach ($m in [regex]::Matches($t.Text, "\r\n|\n|\r")) { $starts += $m.Index + $m.Length }
        foreach ($ml in $script:Multiline) {
            foreach ($m in $ml.Rx.Matches($t.Text)) {
                $n = 1
                for ($k = 0; $k -lt $starts.Count; $k++) { if ($starts[$k] -le $m.Index) { $n = $k + 1 } }
                $key = "${n}:$($ml.Name)"
                if (-not $seen.Add($key)) { continue }
                Write-Line ("{0}:{1}: {2}" -f $t.Path, $n, $ml.Name)
                $hitCount++
            }
        }
    }
    $summary = "{0} file(s), {1} built-in pattern(s), {2} fixed term(s), {3} regex term(s), {4} multi-line rule(s), {5}, self-test passed" -f `
        $texts.Count, $script:Deny.Count, $script:Fixed.Count, $script:Regexes.Count, $script:Multiline.Count, $localNote
    if ($hitCount -gt 0) {
        Write-Line ("SCAN HITS: {0} hit(s) in {1}. Fix the drafts and scan again." -f $hitCount, $summary)
        exit 1
    }
    Write-Line "SCAN CLEAN: $summary"
    exit 0
} catch {
    Write-Line ("SCAN ERROR: {0}. This is not a clean scan." -f $_.Exception.Message)
    exit 2
}
