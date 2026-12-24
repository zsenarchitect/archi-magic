<#
  Tests for scripts/acad-batch.ps1. No AutoCAD needed. Windows PowerShell 5.1.
  Run: powershell.exe -NoProfile -ExecutionPolicy Bypass -File plugins\core\skills\am-autocad-scripting\tests\test-acad-batch.ps1
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot '..\scripts\acad-batch.ps1'
. $script -LoadOnly
$pass = 0; $fail = 0
function Assert-That($name, $cond) {
    if ($cond) { $script:pass++; Write-Host "  pass  $name" } else { $script:fail++; Write-Host "  FAIL  $name" }
}
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('am-acad-test-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    Write-Host 'script file'
    $text = [IO.File]::ReadAllText($script)
    Assert-That 'acad-batch.ps1 is ASCII only' (-not ($text -match '[^\x00-\x7F]'))
    $tokens = $null; $errs = $null
    [void][Management.Automation.Language.Parser]::ParseFile($script, [ref]$tokens, [ref]$errs)
    Assert-That 'acad-batch.ps1 parses' (@($errs).Count -eq 0)

    Write-Host 'path quoting'
    Assert-That 'space path is quoted, slashes forward' ((ConvertTo-ScrArg 'C:\My Dir\a b.dwg') -eq '"C:/My Dir/a b.dwg"')
    $threw = $false; try { ConvertTo-ScrArg 'C:\a"b.dwg' | Out-Null } catch { $threw = $true }
    Assert-That 'path with a double quote is refused' $threw
    Assert-That 'lisp string uses forward slashes' ((ConvertTo-LispString 'C:\a\b.json') -eq '"C:/a/b.json"')

    Write-Host '.scr generation'
    $inv = New-ScrText -Mode Inventory -OutJson 'C:\o\a.json' -SrcDir 'C:\s dir' -SrcName 'a.dwg'
    Assert-That 'inventory scr uses CRLF' ($inv.Contains("`r`n") -and -not ($inv -match "[^\r]\n"))
    Assert-That 'inventory scr calls am:run with quoted paths' ($inv.Contains('(am:run "C:/o/a.json" "C:/s dir/" "a.dwg")'))
    Assert-That 'inventory scr ends with QUIT' ($inv.TrimEnd().EndsWith("_.QUIT`r`n_Y"))
    Assert-That 'inventory scr has no save, qsave, saveas, dxfout, wblock, purge, audit, plot' (-not ($inv -match '(?i)save|dxfout|wblock|purge|audit|-plot'))
    Assert-That 'inventory scr is ASCII' (-not ($inv -match '[^\x00-\x7F]'))
    $ap = New-ScrText -Mode AuditPurge
    Assert-That 'auditpurge scr has AUDIT, PURGE, QSAVE' ($ap.Contains('_.AUDIT') -and $ap.Contains('_.-PURGE') -and $ap.Contains('_.QSAVE'))
    $dx = New-ScrText -Mode ToDxf -OutFile 'C:\o dir\a.dxf' -DxfVersion '2018'
    Assert-That 'todxf scr quotes the output path' ($dx.Contains('"C:/o dir/a.dxf"') -and $dx.Contains('_.DXFOUT'))
    $pl = New-ScrText -Mode PlotPdf -OutFile 'C:\o\a.pdf' -PlotPaper 'ISO A3 (420.00 x 297.00 MM)'
    Assert-That 'plotpdf scr names the pc3 and the pdf' ($pl.Contains('DWG To PDF.pc3') -and $pl.Contains('"C:/o/a.pdf"'))
    $f = Join-Path $tmp 't.scr'
    Write-ScrFile -Path $f -Text $inv
    $b = [IO.File]::ReadAllBytes($f)
    Assert-That 'scr file has no BOM' (-not ($b[0] -eq 0xEF -or $b[0] -eq 0xFF -or $b[0] -eq 0xFE))

    Write-Host 'find accoreconsole'
    $base = Join-Path $tmp 'Autodesk'
    foreach ($y in 2024, 2027, 2025) { $d = Join-Path $base "AutoCAD $y"; New-Item -ItemType Directory -Path $d | Out-Null; Set-Content (Join-Path $d 'accoreconsole.exe') 'x' }
    New-Item -ItemType Directory -Path (Join-Path $base 'AutoCAD 2030') | Out-Null
    Assert-That 'newest year with an exe wins' ((Find-AccoreConsole -Base $base) -like '*AutoCAD 2027*')
    Assert-That 'missing base returns null' ($null -eq (Find-AccoreConsole -Base (Join-Path $tmp 'none')))

    Write-Host 'copy and output folder rules'
    $srcDir = Join-Path $tmp 'src'; $other = Join-Path $tmp 'src2'; $out = Join-Path $tmp 'out'
    New-Item -ItemType Directory -Path $srcDir, $other, $out | Out-Null
    $a = Join-Path $srcDir 'a.dwg'; $a2 = Join-Path $other 'a.dwg'
    Set-Content $a 'one'; Set-Content $a2 'two'
    $stamp = Get-SourceStamp $a
    $c1 = Copy-InputToOutput -Source $a -OutDir $out
    $c2 = Copy-InputToOutput -Source $a2 -OutDir $out
    Assert-That 'same file name gets a unique copy name' ($c1 -ne $c2 -and (Test-Path $c1) -and (Test-Path $c2))
    Assert-That 'source is unchanged after copy' ((Get-SourceStamp $a) -eq $stamp)
    Assert-That 'output equal to a source folder is refused' ((Test-OutputFolder -OutDir $srcDir -SourceFiles @($a)) -ne '')
    Assert-That 'non-empty output folder is refused' ((Test-OutputFolder -OutDir $out -SourceFiles @($a)) -ne '')
    Assert-That 'new output folder is accepted' ((Test-OutputFolder -OutDir (Join-Path $tmp 'brand-new') -SourceFiles @($a)) -eq '')

    Write-Host 'watchdog'
    $ps = (Get-Command powershell.exe).Source
    $log = Join-Path $tmp 'sleep.log'
    $r = Invoke-AcadChild -ExePath $ps -Arguments @('-NoProfile', '-Command', 'Start-Sleep -Seconds 60') -LogPath $log -TimeoutSec 2
    Assert-That 'sleeping child is reported as timed out' ($r.TimedOut -eq $true)
    Assert-That 'timeout returns in under 20 s' ($r.Seconds -lt 20)
    Assert-That 'the timed-out child is gone' ($null -eq (Get-Process -Id $r.Pid -ErrorAction SilentlyContinue))
    $log2 = Join-Path $tmp 'ok.log'
    $r2 = Invoke-AcadChild -ExePath $ps -Arguments @('-NoProfile', '-Command', 'Write-Output hello-child') -LogPath $log2 -TimeoutSec 60
    Assert-That 'normal child exits 0, no timeout' ($r2.TimedOut -eq $false -and $r2.ExitCode -eq 0)
    Assert-That 'log holds the child output' ((Get-Content $log2 -Raw) -match 'hello-child')
    $log3 = Join-Path $tmp 'where.log'
    $null = Invoke-AcadChild -ExePath $ps -Arguments @('-NoProfile', '-Command', '(Get-Location).Path') -LogPath $log3 -TimeoutSec 60
    Assert-That 'child starts in the log folder, not in the folder of the caller' ((Get-Content $log3 -Raw) -match [regex]::Escape((Split-Path -Leaf $tmp)))
    $u = Join-Path $tmp 'u16.log'
    [IO.File]::WriteAllText($u, "ok`r`nFATAL ERROR:  ASC initialization failed`r`n", [Text.Encoding]::Unicode)
    Assert-That 'UTF-16 log: fatal error line is found' (@(Read-LogProblems $u).Count -eq 1)

    Write-Host 'JSON summary'
    $sp = Join-Path $tmp 'sum.json'
    Write-Summary -Path $sp -Summary ([ordered]@{ tool = 'x'; total = 2; items = @([ordered]@{ source = 'C:\a b\c.dwg'; status = 'ok'; outputs = @('x.json') }) })
    $j = [IO.File]::ReadAllText($sp) | ConvertFrom-Json
    Assert-That 'summary round trip' ($j.total -eq 2 -and $j.items[0].source -eq 'C:\a b\c.dwg' -and @($j.items[0].outputs).Count -eq 1)
    $ij = Join-Path $tmp 'inv.json'
    [IO.File]::WriteAllText($ij, '{"source":"a.dwg","layers":[{"name":"0","color":7}],"blocks":[],"xrefs":[{"name":"X","path":"x.dwg","found":false}]}')
    $iv = Read-InventoryJson $ij
    Assert-That 'inventory JSON parses' ($iv.layers[0].name -eq '0' -and $iv.xrefs[0].found -eq $false)
    Assert-That 'bad inventory JSON returns null' ($null -eq (Read-InventoryJson (Join-Path $tmp 'nope.json')))

    Write-Host 'plan mode runs nothing'
    $fake = Join-Path $tmp 'fake-accore.exe'; Set-Content $fake 'x'
    $planOut = Join-Path $tmp 'plan-out'
    $o = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $script -InputDwg $a -OutputFolder $planOut -AuditPurge -AccoreConsolePath $fake
    Assert-That 'write mode without -Approved prints PLAN' (($o -join "`n") -match 'PLAN')
    Assert-That 'write mode without -Approved creates no output folder' (-not (Test-Path $planOut))
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $script -InputDwg $a -OutputFolder $planOut | Out-Null
    Assert-That 'no mode exits 2' ($LASTEXITCODE -eq 2)
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "passed $pass, failed $fail"
if ($fail -gt 0) { exit 1 }
