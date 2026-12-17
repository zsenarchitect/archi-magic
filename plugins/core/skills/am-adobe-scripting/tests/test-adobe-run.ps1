<#
.SYNOPSIS
  Tests for plugins/core/skills/am-adobe-scripting/scripts/adobe-run.ps1 and the JSX files. Hermetic: no Adobe app is
  started or touched. Windows PowerShell 5.1.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-adobe-scripting\tests\test-adobe-run.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$SkillRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Script = Join-Path $SkillRoot 'scripts\adobe-run.ps1'
$JsxDir = Join-Path $SkillRoot 'scripts\jsx'
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function Assert-Eq([string]$name, $actual, $expected) {
    Assert-True $name ($actual -ceq $expected) ("expected [$expected] got [$actual]")
}

# Dot-source: the entry point does not run.
. $Script

# ---- 1. JSX literal escaping
Assert-Eq 'literal plain' (ConvertTo-JsxLiteral 'abc') '"abc"'
Assert-Eq 'literal quote and backslash' (ConvertTo-JsxLiteral 'a"b\c') '"a\"b\\c"'
Assert-Eq 'literal newline tab' (ConvertTo-JsxLiteral "a`nb`tc`r") '"a\nb\tc\r"'
Assert-Eq 'literal windows path' (ConvertTo-JsxLiteral 'C:\Temp\out folder') '"C:\\Temp\\out folder"'
Assert-Eq 'literal non-ascii' (ConvertTo-JsxLiteral ('a' + [char]0x00e9 + [char]0x4e2d)) '"a\u00e9\u4e2d"'
Assert-Eq 'literal null' (ConvertTo-JsxLiteral $null) 'null'
Assert-Eq 'literal empty' (ConvertTo-JsxLiteral '') '""'
Assert-Eq 'literal u2028' (ConvertTo-JsxLiteral ([string][char]0x2028)) '"\u2028"'
$inj = ConvertTo-JsxLiteral '"; app.quit(); "'
Assert-True 'literal injection stays inside the string' ($inj -ceq '"\"; app.quit(); \""') $inj

# ---- 2. Args
Assert-Eq 'args line empty' (ConvertTo-JsxArgsLine @()) 'var ARGS = [];'
Assert-Eq 'args line two' (ConvertTo-JsxArgsLine @('a', 'b\c')) 'var ARGS = ["a","b\\c"];'
$ex = Expand-AdobeArgs @('C:\in|C:\out|2000', '85')
Assert-Eq 'expand count' $ex.Count 4
Assert-Eq 'expand first' $ex[0] 'C:\in'
Assert-Eq 'expand last' $ex[3] '85'
$ex0 = Expand-AdobeArgs @()
Assert-Eq 'expand empty' @($ex0).Count 0

# ---- 3. Payload
$lib = 'function __errJson(e){return "E";}'
$pl = New-JsxPayload -Body 'return "x";' -Values @('1') -Lib $lib
Assert-True 'payload has lib' ($pl.StartsWith($lib)) $pl
Assert-True 'payload has args' ($pl.Contains('var ARGS = ["1"];')) $pl
Assert-True 'payload wraps in try' ($pl.Contains('try {') -and $pl.Contains('catch (e) { return __errJson(e); }')) $pl
Assert-True 'payload ends with the result value' ($pl.TrimEnd().EndsWith('__out;')) $pl
$allAscii = $true
foreach ($ch in $pl.ToCharArray()) { if ([int]$ch -gt 126) { $allAscii = $false } }
Assert-True 'payload ascii' $allAscii 'non-ascii in payload'

# ---- 4. Result parse
$r = ConvertFrom-AdobeResult '{"a":1,"b":[1,2]}'
Assert-True 'parse ok' ($r.Ok -and $r.Data.a -eq 1 -and @($r.Data.b).Count -eq 2) 'bad parse'
$r = ConvertFrom-AdobeResult '{"error":"no document is open","line":3}'
Assert-True 'parse error key' ((-not $r.Ok) -and $r.Error -ceq 'no document is open') ($r | Out-String)
$r = ConvertFrom-AdobeResult 'plain text'
Assert-True 'parse text' ($r.Ok -and $null -eq $r.Data -and $r.Text -ceq 'plain text') ($r | Out-String)
$r = ConvertFrom-AdobeResult '{broken'
Assert-True 'parse broken json' ((-not $r.Ok) -and $r.Error -like '*not valid JSON*') ($r | Out-String)
$r = ConvertFrom-AdobeResult ''
Assert-True 'parse empty' ((-not $r.Ok) -and $r.Error -ceq 'empty result') ($r | Out-String)
$r = ConvertFrom-AdobeResult $null
Assert-True 'parse null' (-not $r.Ok) ($r | Out-String)
$r = ConvertFrom-AdobeResult '[{"x":1}]'
Assert-True 'parse array' ($r.Ok -and @($r.Data).Count -eq 1) ($r | Out-String)

# ---- 5. Watchdog: a stub child that sleeps is ended; the parent is not blocked
$psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$t0 = Get-Date
$w = Invoke-Watchdog -FilePath $psExe -Arguments '-NoProfile -Command "Start-Sleep -Seconds 60"' -TimeoutSec 3
$secs = ((Get-Date) - $t0).TotalSeconds
Assert-True 'watchdog timed out' $w.TimedOut ($w | Out-String)
Assert-True 'watchdog returned fast' ($secs -lt 30) "took $secs s"
$still = Get-Process -Id $w.ChildId -ErrorAction SilentlyContinue
Assert-True 'watchdog ended the child' ($null -eq $still) 'child is still running'
$w2 = Invoke-Watchdog -FilePath $psExe -Arguments '-NoProfile -Command "exit 7"' -TimeoutSec 30
Assert-True 'watchdog no timeout and exit code' ((-not $w2.TimedOut) -and $w2.ExitCode -eq 7) ($w2 | Out-String)

# ---- 6. The entry point, run as the skill runs it, with the app not running (skip when it is running)
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('am-adobe-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $tmp | Out-Null
try {
    $stub = Join-Path $tmp 'stub.jsx'
    [IO.File]::WriteAllText($stub, 'return "{}";')
    foreach ($appName in @('Illustrator', 'Photoshop')) {
        if (Test-AdobeRunning -ProcessName $appName) { Write-Host "SKIP entry point for $appName (it is running; the tests never touch a running app)"; continue }
        $o = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Script -App $appName -Probe | Out-String
        $c = $LASTEXITCODE
        $j = $o.Trim() | ConvertFrom-Json
        Assert-True "probe closed $appName exit 0" ($c -eq 0 -and $j.ok -and (-not $j.alreadyRunning) -and (-not $j.startedByHelper)) $o
        $o = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Script -App $appName -Jsx $stub | Out-String
        $c = $LASTEXITCODE
        $j = $o.Trim() | ConvertFrom-Json
        Assert-True "jsx closed $appName exit 3, no start" ($c -eq 3 -and (-not $j.ok) -and (-not (Test-AdobeRunning -ProcessName $appName))) $o
    }
    $o = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Script -App Photoshop -Jsx (Join-Path $tmp 'missing.jsx') | Out-String
    Assert-True 'missing jsx file is an error' (($LASTEXITCODE -eq 1) -and $o -like '*not found*') $o
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

# ---- 7. Static checks on the JSX files
$forbidden = @('.save(', 'saveAs(', 'SaveOptions.SAVECHANGES', '.remove(', 'exportFile(', '.close(', '.rename(', 'File.copy', '.copy(', '.create(', 'app.quit', 'app.open(', 'app.documents.add', '.flatten(', 'resizeImage(', 'convertProfile(', 'changeMode(', 'executeAction', 'system(')
$readOnly = @('ai-inventory.jsx', 'ps-inventory.jsx', 'lib-json.jsx')
foreach ($n in $readOnly) {
    $p = Join-Path $JsxDir $n
    Assert-True "exists $n" (Test-Path -LiteralPath $p) $p
    $txt = [IO.File]::ReadAllText($p)
    foreach ($f in $forbidden) {
        Assert-True "no '$f' in $n" (-not $txt.Contains($f)) "found $f"
    }
}
$allJsx = @(Get-ChildItem -LiteralPath $JsxDir -Filter *.jsx)
Assert-True 'five jsx files' ($allJsx.Count -eq 5) "found $($allJsx.Count)"
foreach ($f in $allJsx) {
    $txt = [IO.File]::ReadAllText($f.FullName)
    $ascii = $true
    foreach ($ch in $txt.ToCharArray()) { if ([int]$ch -gt 126) { $ascii = $false } }
    Assert-True "ascii $($f.Name)" $ascii 'non-ascii character'
    # Brace and parenthesis balance: a cheap syntax guard that needs no Adobe app.
    $noStr = [regex]::Replace($txt, "'(?:[^'\\\r\n]|\\.)*'|""(?:[^""\\\r\n]|\\.)*""|//[^\r\n]*|/\*.*?\*/", '', 'Singleline')
    $noStr = [regex]::Replace($noStr, '/(?:[^/\\\r\n\[]|\\.|\[(?:[^\]\\\r\n]|\\.)*\])+/[gim]*', '')
    $open = ($noStr.ToCharArray() | Where-Object { $_ -eq '{' }).Count
    $close = ($noStr.ToCharArray() | Where-Object { $_ -eq '}' }).Count
    Assert-True "braces balance $($f.Name)" ($open -eq $close) "open $open close $close"
}
# The write recipes must refuse the source folder and a non-empty output folder.
foreach ($n in @('ai-export-artboards.jsx', 'ps-convert-folder.jsx')) {
    $txt = [IO.File]::ReadAllText((Join-Path $JsxDir $n))
    Assert-True "$n checks non-empty output" ($txt.Contains('not empty')) 'no empty-folder guard'
    Assert-True "$n checks source folder" ($txt.Contains('source folder or inside it')) 'no source-folder guard'
}
$ps = [IO.File]::ReadAllText((Join-Path $JsxDir 'ps-convert-folder.jsx'))
Assert-True 'convert closes without saving' ($ps.Contains('SaveOptions.DONOTSAVECHANGES') -and -not $ps.Contains('SaveOptions.SAVECHANGES')) 'save guard'
Assert-True 'convert saves a copy' ($ps.Contains('saveAs(target, jo, true')) 'asCopy flag'

# ---- 8. The helper itself is ASCII only
$sTxt = [IO.File]::ReadAllText($Script)
$sAscii = $true
foreach ($ch in $sTxt.ToCharArray()) { if ([int]$ch -gt 126) { $sAscii = $false } }
Assert-True 'adobe-run.ps1 is ascii' $sAscii 'non-ascii'
Assert-True 'adobe-run.ps1 never ends an Adobe process' (-not ($sTxt -match 'Stop-Process')) 'Stop-Process found'

Write-Host ("{0} checks, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Fail -gt 0) { exit 1 }
exit 0
