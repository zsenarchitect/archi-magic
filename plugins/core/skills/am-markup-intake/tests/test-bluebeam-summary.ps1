<#
.SYNOPSIS
  Tests for scripts/bluebeam-summary.ps1. Hermetic: a small PowerShell stub stands in for
  ScriptEngine.exe (-ScriptEngine plus -EngineArgs). The real ScriptEngine and Revu never run.
  The PDF is a tiny synthetic file made here.

  Cases:
    1. Command builder: Open, one MarkupGetExList for each page, Close(false), exit.
       Slashes, quotes and pipes in the path. 0-based and -OneBased page numbers.
    2. Engine search: an explicit path wins, a missing path gives $null.
    3. Child process: the script goes in on standard input and the output comes back.
    4. Watchdog: a stub that never ends is stopped after the timeout. The stopped process
       is the child. An unrelated process that the test started stays alive.
    5. Whole script: ok (exit 0, dump file, work copy removed, input PDF unchanged),
       licence message (exit 4), no engine (exit 3), no PDF (exit 1), timeout (exit 6),
       engine with no markup data (exit 5).
    6. The script is ASCII only.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-markup-intake\tests\test-bluebeam-summary.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Script = (Resolve-Path (Join-Path $PSScriptRoot '..\scripts\bluebeam-summary.ps1')).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-bluebeam-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $Root -Force | Out-Null
$script:Fail = 0
$script:Asserts = 0
function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
$PsExe = (Get-Command powershell.exe).Source
$sleeper = $null
$oldDir = (Get-Location).Path

try {
    # Stubs live in $Root. The tests run with $Root as the current folder, so the stub
    # path in -EngineArgs is relative and needs no quotes.
    Set-Content -LiteralPath (Join-Path $Root 'stub-ok.ps1') -Encoding ASCII -Value @'
$in = [Console]::In.ReadToEnd()
if ($in -match 'PageCount') { '2' }
else {
    '{"id":"m1","subject":"Cloud","comment":"Sample note","author":"A. Tester","page":"0"}'
    '{"id":"m2","subject":"Callout","comment":"Second note","author":"B. Tester","page":"1"}'
}
'Ready'
'@
    Set-Content -LiteralPath (Join-Path $Root 'stub-echo.ps1') -Encoding ASCII -Value '[Console]::In.ReadToEnd()'
    Set-Content -LiteralPath (Join-Path $Root 'stub-licence.ps1') -Encoding ASCII -Value @'
[Console]::In.ReadToEnd() | Out-Null
'This feature requires a maximum subscription level. Please upgrade to access advanced scripting capabilities'
exit -4
'@
    Set-Content -LiteralPath (Join-Path $Root 'stub-hang.ps1') -Encoding ASCII -Value 'Start-Sleep -Seconds 120'
    Set-Content -LiteralPath (Join-Path $Root 'stub-empty.ps1') -Encoding ASCII -Value @'
$in = [Console]::In.ReadToEnd()
if ($in -match 'PageCount') { '1' } else { 'Ready' }
'@
    $samplePdf = Join-Path $Root 'sample.pdf'
    [IO.File]::WriteAllBytes($samplePdf, [Text.Encoding]::ASCII.GetBytes("%PDF-1.4`n%synthetic test file`n%%EOF`n"))
    $hash0 = (Get-FileHash -LiteralPath $samplePdf -Algorithm SHA256).Hash
    Set-Location $Root
    [Environment]::CurrentDirectory = $Root

    # load the functions only
    . $Script -LibraryOnly

    # 1. command builder
    $s = New-BluebeamScript 'C:\Work Dir\a"b|c.pdf' 3 $false
    $lines = @($s -split "`r?`n" | Where-Object { $_ -ne '' })
    Assert-True 'builder: 6 lines' ($lines.Count -eq 6) ($lines -join ' / ')
    Assert-True 'builder: Open line escapes' ($lines[0] -ceq 'Open("C:/Work Dir/a|"b||c.pdf")') $lines[0]
    Assert-True 'builder: pages 0..2' (($lines[1] -ceq 'MarkupGetExList(0)') -and ($lines[3] -ceq 'MarkupGetExList(2)')) ($lines -join ' / ')
    Assert-True 'builder: Close(false) then exit' (($lines[4] -ceq 'Close(false)') -and ($lines[5] -ceq 'exit')) ($lines -join ' / ')
    $s1 = New-BluebeamScript 'C:\x.pdf' 2 $true
    Assert-True 'builder: -OneBased pages 1..2' (($s1 -match 'MarkupGetExList\(1\)') -and ($s1 -match 'MarkupGetExList\(2\)') -and ($s1 -notmatch 'MarkupGetExList\(0\)')) $s1
    $pc = New-PageCountScript 'C:\x.pdf'
    Assert-True 'builder: page count script never saves' (($pc -match 'PageCount\(\)') -and ($pc -match 'Close\(false\)')) $pc
    Assert-True 'builder: no Save command' (($s -notmatch '(?m)^Save') -and ($s -notmatch 'Close\(true')) $s

    # 2. engine search
    Assert-True 'find: explicit path wins' ((Find-ScriptEngine $PsExe) -eq $PsExe) ''
    Assert-True 'find: missing explicit path gives null' ($null -eq (Find-ScriptEngine (Join-Path $Root 'nope.exe'))) ''

    # 3. child process with script on stdin
    $r = Invoke-Engine $PsExe '-NoProfile -File stub-echo.ps1' $s 30
    Assert-True 'child: not timed out' (-not $r.TimedOut) ''
    Assert-True 'child: stdin reached the child' ($r.Stdout -match 'MarkupGetExList\(1\)') $r.Stdout

    # 4. watchdog
    $sleeper = Start-Process -FilePath $PsExe -ArgumentList '-NoProfile', '-Command', 'Start-Sleep -Seconds 120' -PassThru -WindowStyle Hidden
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $r = Invoke-Engine $PsExe '-NoProfile -File stub-hang.ps1' 'x' 3
    $sw.Stop()
    Assert-True 'watchdog: timed out' $r.TimedOut ''
    Assert-True 'watchdog: ended in time' ($sw.Elapsed.TotalSeconds -lt 30) ([string]$sw.Elapsed.TotalSeconds)
    Assert-True 'watchdog: child is gone' ($null -eq (Get-Process -Id $r.Pid -ErrorAction SilentlyContinue)) ''
    Assert-True 'watchdog: other process stays alive' (-not $sleeper.HasExited) ''

    # 5. whole script
    # In-process call with a splat: no command-line re-parse of the -EngineArgs value.
    # "exit" in the script ends the script only and sets $LASTEXITCODE.
    function Run-Main([hashtable]$p) {
        $global:LASTEXITCODE = 0
        $out = & $Script @p *>&1 | Out-String
        return @{ Code = $LASTEXITCODE; Out = $out }
    }
    $o1 = Join-Path $Root 'out-ok'
    $m = Run-Main @{ Pdf = $samplePdf; OutDir = $o1; ScriptEngine = $PsExe; EngineArgs = '-NoProfile -File stub-ok.ps1' }
    Assert-True 'main ok: exit 0' ($m.Code -eq 0) ("$($m.Code)`n$($m.Out)")
    $dump = Join-Path $o1 'sample-markups.txt'
    Assert-True 'main ok: dump saved with both markups' ((Test-Path $dump) -and ((Get-Content -Raw $dump) -match 'Second note')) $m.Out
    Assert-True 'main ok: work copy removed' (-not (Test-Path (Join-Path $o1 'sample.bbwork.pdf'))) ''
    Assert-True 'main ok: input PDF unchanged' ((Get-FileHash -LiteralPath $samplePdf -Algorithm SHA256).Hash -eq $hash0) ''
    Assert-True 'main ok: says unchanged' ($m.Out -match 'Input PDF unchanged') $m.Out

    $m = Run-Main @{ Pdf = $samplePdf; OutDir = (Join-Path $Root 'out-lic'); ScriptEngine = $PsExe; EngineArgs = '-NoProfile -File stub-licence.ps1' }
    Assert-True 'main licence: exit 4' ($m.Code -eq 4) ("$($m.Code)`n$($m.Out)")
    Assert-True 'main licence: tells the manual route' (($m.Out -match 'Markups list') -and ($m.Out -match 'Summary')) $m.Out

    $m = Run-Main @{ Pdf = $samplePdf; OutDir = (Join-Path $Root 'out-none'); ScriptEngine = (Join-Path $Root 'nope.exe') }
    Assert-True 'main no engine: exit 3' ($m.Code -eq 3) ("$($m.Code)`n$($m.Out)")
    Assert-True 'main no engine: tells the manual route' ($m.Out -match 'by hand') $m.Out

    $m = Run-Main @{ Pdf = (Join-Path $Root 'missing.pdf'); OutDir = (Join-Path $Root 'out-x') }
    Assert-True 'main no pdf: exit 1' ($m.Code -eq 1) ("$($m.Code)`n$($m.Out)")

    $m = Run-Main @{ Pdf = $samplePdf; OutDir = (Join-Path $Root 'out-hang'); ScriptEngine = $PsExe; EngineArgs = '-NoProfile -File stub-hang.ps1'; TimeoutSec = 5 }
    Assert-True 'main timeout: exit 6' ($m.Code -eq 6) ("$($m.Code)`n$($m.Out)")
    Assert-True 'main timeout: says what it ended' ($m.Out -match 'Ended only the ScriptEngine process') $m.Out
    Assert-True 'main timeout: work copy removed' (-not (Test-Path (Join-Path $Root 'out-hang\sample.bbwork.pdf'))) ''
    Assert-True 'main timeout: other process stays alive' (-not $sleeper.HasExited) ''

    $m = Run-Main @{ Pdf = $samplePdf; OutDir = (Join-Path $Root 'out-empty'); ScriptEngine = $PsExe; EngineArgs = '-NoProfile -File stub-empty.ps1' }
    Assert-True 'main no data: exit 5' ($m.Code -eq 5) ("$($m.Code)`n$($m.Out)")

    # 6. ASCII only
    $bytes = [IO.File]::ReadAllBytes($Script)
    $bad = @($bytes | Where-Object { $_ -gt 127 }).Count
    Assert-True 'script is ASCII only' ($bad -eq 0) "$bad non-ASCII byte(s)"
} finally {
    [Environment]::CurrentDirectory = $oldDir
    Set-Location $oldDir
    if ($sleeper -and -not $sleeper.HasExited) { try { $sleeper.Kill() } catch { } }
    Remove-Item -LiteralPath $Root -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "$($script:Asserts) checks, $($script:Fail) failed"
if ($script:Fail -gt 0) { exit 1 }
exit 0
