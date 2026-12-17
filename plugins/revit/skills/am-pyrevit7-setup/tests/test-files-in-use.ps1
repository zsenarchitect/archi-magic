<#
.SYNOPSIS
  Tests that -Install stops with exit 9 when a pyrevit.exe from the per-user install still runs
  (the 'pyrevit mcp' server of an open Claude Code session keeps the files open, so the installer
  fails with exit code 5), and that -StopMcp stops only those processes.
  Hermetic: temp folders, stub pyrevit/claude programs (stub.ps1), a fixture release (-ReleaseJson).
  The "running pyrevit.exe" is a copy of the Windows ping.exe named pyrevit.exe, so the test never
  touches a real pyRevit or a real Claude session. No installer runs: the fixture download URL
  does not exist, so a run that gets past the check stops at the download (exit 3).

  Cases:
    pyrevit.exe runs from <Py7Root>\bin         -> exit 9, message names 'pyrevit mcp' and the PID,
                                                   the process still runs (never stopped unasked).
    same, with -StopMcp                         -> the process is stopped, the run goes on (exit 3).
    pyrevit.exe runs from a folder outside Py7Root -> not matched (exit 3), and not stopped.
  When Revit runs on the test machine, every case stops at the Revit check (exit 2) first:
  the test then reports SKIP and exit 0 with no assertions on this behavior.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\revit\skills\am-pyrevit7-setup\tests\test-files-in-use.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Setup = (Resolve-Path (Join-Path $PSScriptRoot '..\scripts\pyrevit7-setup.ps1')).Path
$Stub = (Resolve-Path (Join-Path $PSScriptRoot 'stub.ps1')).Path
$Base = Join-Path ([IO.Path]::GetTempPath()) ("am-setup-inuse-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
$procs = @()

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function Invoke-Setup([string[]]$switches) {
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Setup @switches -UserAddinsRoot (Join-Path $Base 'user') -MachineAddinsRoot (Join-Path $Base 'machine') -RevitInstallRoot (Join-Path $Base 'install') -Py7Root (Join-Path $Base 'pyRevit-Master') -Py7Exe (Join-Path $Base 'stub\pyrevit.cmd') -ClaudeCli (Join-Path $Base 'stub\claude.cmd') -BackupRoot (Join-Path $Base 'backups') -ReleaseJson (Join-Path $Base 'release.json') 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}
function Start-FakePy7([string]$dir) {
    New-Item -ItemType Directory -Force $dir | Out-Null
    $exe = Join-Path $dir 'pyrevit.exe'
    Copy-Item -LiteralPath (Join-Path $env:SystemRoot 'System32\PING.EXE') -Destination $exe -Force
    $p = Start-Process -FilePath $exe -ArgumentList '-n', '120', '127.0.0.1' -WindowStyle Hidden -PassThru
    $script:procs += $p
    Start-Sleep -Milliseconds 500
    return $p
}
function Test-Alive($p) { return [bool](Get-Process -Id $p.Id -ErrorAction SilentlyContinue) }

try {
    if (Get-Process Revit -ErrorAction SilentlyContinue) {
        Write-Host 'SKIP Revit runs on this machine: -Install stops at the Revit check (exit 2) before the files-in-use check.'
        exit 0
    }
    foreach ($d in 'machine', 'user', 'pyRevit-Master', 'install', 'backups', 'stub') { New-Item -ItemType Directory -Force (Join-Path $Base $d) | Out-Null }
    $stubDir = Join-Path $Base 'stub'
    $py7 = Join-Path $stubDir 'pyrevit.cmd'; $claude = Join-Path $stubDir 'claude.cmd'
    "@set `"AM_STUB_ARGS=%*`"`r`n@powershell -NoProfile -ExecutionPolicy Bypass -File `"$Stub`" py7" | Set-Content -LiteralPath $py7 -Encoding Ascii
    "@set `"AM_STUB_ARGS=%*`"`r`n@powershell -NoProfile -ExecutionPolicy Bypass -File `"$Stub`" claude" | Set-Content -LiteralPath $claude -Encoding Ascii
    [IO.File]::WriteAllText((Join-Path $stubDir 'state.json'), '{"enabled":true,"policy":"ask","mcp":null}', (New-Object Text.UTF8Encoding $false))
    $env:AM_STUB_DIR = $stubDir; $env:AM_STUB_PY7 = $py7; $env:AM_STUB_PY7_VERSION = '7.0.0.26278'
    $missing = 'file:///' + ((Join-Path $Base 'no-such-folder\pyRevit_x_signed.exe') -replace '\\', '/')
    $rel = [ordered]@{ tag_name = 'v7.1.0.26319+1907'; assets = @([ordered]@{ name = 'pyRevit_7.1.0.26319_signed.exe'; size = 1048576; digest = ('sha256:' + ('0' * 64)); browser_download_url = $missing }) }
    [IO.File]::WriteAllText((Join-Path $Base 'release.json'), ($rel | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding $false))

    # 1. A pyrevit.exe from the per-user install runs: exit 9, never stopped unasked.
    $fake = Start-FakePy7 (Join-Path $Base 'pyRevit-Master\bin')
    $r = Invoke-Setup @('-Install')
    Assert-True 'in use: exit 9' ($r.Code -eq 9) "exit $($r.Code)`n$($r.Out)"
    Assert-True 'in use: message names the MCP server and the PID' ($r.Out -match "pyrevit mcp" -and $r.Out -match "PID $($fake.Id)") $r.Out
    Assert-True 'in use: message offers -StopMcp' ($r.Out -match '-StopMcp') $r.Out
    Assert-True 'in use: no download, no installer' ($r.Out -notmatch 'Could not download|Running installer') $r.Out
    Assert-True 'in use: the process still runs' (Test-Alive $fake) 'the script stopped a process without -StopMcp'

    # 2. -StopMcp stops it, and the run goes on to the download.
    $r = Invoke-Setup @('-Install', '-StopMcp')
    Assert-True '-StopMcp: the process is stopped' (-not (Test-Alive $fake)) $r.Out
    Assert-True '-StopMcp: run goes on (exit 3 at the download)' ($r.Code -eq 3 -and $r.Out -match 'Could not download the pyRevit installer') "exit $($r.Code)`n$($r.Out)"

    # 3. Negative control: a pyrevit.exe from another folder is not matched and not stopped.
    $other = Start-FakePy7 (Join-Path $Base 'other\bin')
    $r = Invoke-Setup @('-Install', '-StopMcp')
    Assert-True 'other folder: not matched (exit 3 at the download)' ($r.Code -eq 3 -and $r.Out -notmatch 'pyrevit mcp') "exit $($r.Code)`n$($r.Out)"
    Assert-True 'other folder: not stopped' (Test-Alive $other) 'the script stopped a pyrevit.exe outside Py7Root'
} finally {
    foreach ($p in $procs) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    Remove-Item Env:AM_STUB_PY7_VERSION, Env:AM_STUB_DIR, Env:AM_STUB_PY7 -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
    Remove-Item -LiteralPath $Base -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "$($script:Asserts) assertions, $($script:Fail) failed."
if ($script:Asserts -eq 0) { Write-Host 'FAIL no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
