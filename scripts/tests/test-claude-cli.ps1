<#
.SYNOPSIS
  Tests for Find-ClaudeCli (issue #658). Hermetic: temp USERPROFILE, APPDATA, LOCALAPPDATA and PATH.
  Never starts a real Claude Code CLI.

  Cases:
    - The four copies of Find-ClaudeCli are the same text.
    - Only the desktop app's bundled CLI under LOCALAPPDATA\Claude-Data: found; newest version wins.
    - claude.ps1 first on PATH: claude.cmd or claude.exe is returned, never the .ps1.
    - AnthropicClaude\claude.exe is never returned (PATH and CLAUDE_CODE_EXECPATH).
    - CLAUDE_CODE_EXECPATH is used before the bundled search.
    - pyrevit7-setup -EnableAgent with no CLI: exit 6, the message lists the folders and -ClaudeCli,
      and says "Open Claude Code once" only outside Claude Code.

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-claude-cli.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Copies = @(
    'plugins\revit\skills\am-pyrevit7-setup\scripts\pyrevit7-setup.ps1',
    'plugins\core\skills\am-doctor\scripts\doctor.ps1',
    'plugins\rhino\skills\am-rhino-setup\scripts\rhino-setup.ps1',
    'plugins\core\skills\am-welcome\scripts\check-mcp.ps1'
)
$Setup = Join-Path $Repo $Copies[0]
$Stub = Join-Path $Repo 'plugins\revit\skills\am-pyrevit7-setup\tests\stub.ps1'
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-claude-cli-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$OnWindows = ([IO.Path]::DirectorySeparatorChar -eq '\')
$HostExe = (Get-Process -Id $PID).Path
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function New-File([string]$path, [string]$text = '') {
    New-Item -ItemType Directory -Force (Split-Path -Parent $path) | Out-Null
    [IO.File]::WriteAllText($path, $text)
    if (-not $OnWindows) { & /bin/chmod +x $path }
    return $path
}

$envNames = 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'PATH', 'TEMP', 'CLAUDE_CODE_EXECPATH', 'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'ARCHI_MAGIC_LOG_DIR', 'AM_STUB_DIR'
$saved = @{}
foreach ($n in $envNames) { $saved[$n] = [Environment]::GetEnvironmentVariable($n, 'Process') }
function Set-FakeHome([string]$name) {
    $h = Join-Path $Root $name
    $env:USERPROFILE = Join-Path $h 'user'; $env:APPDATA = Join-Path $h 'roaming'; $env:LOCALAPPDATA = Join-Path $h 'local'
    $env:PATH = Join-Path $h 'bin'
    $env:CLAUDE_CODE_EXECPATH = $null; $env:CLAUDECODE = $null; $env:CLAUDE_CODE_ENTRYPOINT = $null
    foreach ($d in $env:USERPROFILE, $env:APPDATA, $env:LOCALAPPDATA, $env:PATH) { New-Item -ItemType Directory -Force $d | Out-Null }
    return $h
}

try {
    New-Item -ItemType Directory -Force $Root | Out-Null

    # The copies must not drift apart.
    $bodies = @(foreach ($f in $Copies) {
        $ast = [System.Management.Automation.Language.Parser]::ParseFile((Join-Path $Repo $f), [ref]$null, [ref]$null)
        $fn = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Find-ClaudeCli' }, $true) | Select-Object -First 1
        if ($fn) { $fn.Extent.Text -replace "`r`n", "`n" } else { "missing in $f" }
    })
    for ($i = 1; $i -lt $bodies.Count; $i++) {
        Assert-True "same Find-ClaudeCli: $($Copies[$i])" ($bodies[$i] -ceq $bodies[0]) "differs from $($Copies[0])"
    }
    . ([scriptblock]::Create($bodies[0]))
    $ClaudeCli = ''

    $null = Set-FakeHome 'none'
    Assert-True 'nothing installed: no CLI' ($null -eq (Find-ClaudeCli)) "$(Find-ClaudeCli)"

    $null = Set-FakeHome 'bundled'
    $null = New-File (Join-Path $env:LOCALAPPDATA 'Claude-Data\profile-a\claude-code\2.1.9\abc\claude.exe')
    $new = New-File (Join-Path $env:LOCALAPPDATA 'Claude-Data\profile-a\claude-code\2.1.10\def\claude.exe')
    (Get-Item -LiteralPath $new).LastWriteTime = (Get-Date).AddDays(-2)
    $got = Find-ClaudeCli
    Assert-True 'only the bundled CLI in Claude-Data: found, newest version' ($got -and (Get-Item -LiteralPath $got).FullName -eq (Get-Item -LiteralPath $new).FullName) "got '$got'"

    $own = New-File (Join-Path $Root 'bundled\own\claude.exe')
    $env:CLAUDE_CODE_EXECPATH = $own
    Assert-True 'CLAUDE_CODE_EXECPATH comes before the bundled search' ((Find-ClaudeCli) -eq $own) "$(Find-ClaudeCli)"

    $null = Set-FakeHome 'ps1'
    $null = New-File (Join-Path $env:PATH 'claude.ps1')
    $cmd = New-File (Join-Path $env:APPDATA 'npm\claude.cmd')
    Assert-True 'claude.ps1 on PATH: the npm claude.cmd is returned' ((Find-ClaudeCli) -eq $cmd) "$(Find-ClaudeCli)"
    # The real PATH lookup of a .cmd or .exe needs Windows (PATHEXT).
    if ($OnWindows) {
        $pathCmd = New-File (Join-Path $env:PATH 'claude.cmd')
        Assert-True 'claude.ps1 and claude.cmd on PATH: claude.cmd' ((Find-ClaudeCli) -eq $pathCmd) "$(Find-ClaudeCli)"
        $pathExe = New-File (Join-Path $env:PATH 'claude.exe')
        Assert-True 'claude.exe on PATH comes before claude.cmd' ((Find-ClaudeCli) -eq $pathExe) "$(Find-ClaudeCli)"
    }

    # A stub Get-Command: PATH lists claude.ps1 first, then claude, claude.cmd and claude.exe.
    $null = Set-FakeHome 'stubpath'
    $script:OnPathList = @('C:\x\claude.ps1', 'C:\x\claude', 'C:\x\claude.cmd', 'C:\y\claude.exe')
    function Get-Command { param([Parameter(ValueFromRemainingArguments = $true)]$rest) $script:OnPathList | ForEach-Object { [pscustomobject]@{ Source = $_ } } }
    Assert-True 'PATH order .ps1 first: claude.exe wins' ((Find-ClaudeCli) -eq 'C:\y\claude.exe') "$(Find-ClaudeCli)"
    $script:OnPathList = @('C:\x\claude.ps1', 'C:\x\claude', 'C:\x\claude.cmd')
    Assert-True 'PATH without an exe: claude.cmd, never .ps1' ((Find-ClaudeCli) -eq 'C:\x\claude.cmd') "$(Find-ClaudeCli)"
    $script:OnPathList = @('C:\x\claude.ps1')
    Assert-True 'PATH with only claude.ps1: nothing' ($null -eq (Find-ClaudeCli)) "$(Find-ClaudeCli)"
    $script:OnPathList = @('C:\x\AnthropicClaude\claude.exe')
    Assert-True 'desktop app exe on PATH is skipped' ($null -eq (Find-ClaudeCli)) "$(Find-ClaudeCli)"
    Remove-Item Function:\Get-Command

    $h = Set-FakeHome 'desktop'
    $desktop = Join-Path $h 'local\AnthropicClaude'
    $exe = New-File (Join-Path $desktop 'claude.exe')
    $env:PATH = $desktop
    $env:CLAUDE_CODE_EXECPATH = $exe
    Assert-True 'the desktop app claude.exe is never used' ($null -eq (Find-ClaudeCli)) "$(Find-ClaudeCli)"

    # Exit-6 message of the setup script, with a stub pyrevit and no CLI.
    foreach ($inside in $false, $true) {
        $h = Set-FakeHome "setup-$inside"
        $env:TEMP = Join-Path $h 'temp'
        $env:ARCHI_MAGIC_LOG_DIR = Join-Path $h 'logs'
        $env:AM_STUB_DIR = Join-Path $h 'stub'
        if ($inside) { $env:CLAUDECODE = '1' }
        foreach ($d in 'temp', 'stub', 'machine', 'useraddins', 'py7', 'backups') { New-Item -ItemType Directory -Force (Join-Path $h $d) | Out-Null }
        [IO.File]::WriteAllText((Join-Path $env:AM_STUB_DIR 'state.json'), '{"enabled":false,"policy":"ask","mcp":null}')
        if ($OnWindows) {
            $py7 = New-File (Join-Path $env:AM_STUB_DIR 'pyrevit.cmd') "@set `"AM_STUB_ARGS=%*`"`r`n@`"$HostExe`" -NoProfile -ExecutionPolicy Bypass -File `"$Stub`" py7"
            $env:PATH = $env:PATH + ';' + "$env:SystemRoot\System32"
        } else {
            $py7 = New-File (Join-Path $env:AM_STUB_DIR 'pyrevit.cmd') "#!/bin/sh`nAM_STUB_ARGS=`"`$*`" exec '$HostExe' -NoProfile -File '$($Stub -replace '\\', '/')' py7`n"
        }
        $ErrorActionPreference = 'Continue'
        $out = (& $HostExe -NoProfile -ExecutionPolicy Bypass -File $Setup -EnableAgent -UserAddinsRoot (Join-Path $h 'useraddins') -MachineAddinsRoot (Join-Path $h 'machine') -Py7Root (Join-Path $h 'py7') -Py7Exe $py7 -BackupRoot (Join-Path $h 'backups') 2>&1 | ForEach-Object { "$_" }) -join "`n"
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        $flat = $out -replace '\s*\n\s*', ' '
        $label = if ($inside) { 'inside Claude Code' } else { 'outside Claude Code' }
        Assert-True "${label}: exit 6, lists the folders and -ClaudeCli" ($code -eq 6 -and $flat -match 'Claude-Data' -and $flat -match 'Claude\\claude-code' -and $flat -match '-ClaudeCli <path to claude\.exe>') "exit $code`n$out"
        Assert-True "${label}: 'Open Claude Code once' $(if ($inside) { 'not shown' } else { 'shown' })" (($flat -match 'Open Claude Code once') -eq (-not $inside)) $out
    }
} finally {
    $ErrorActionPreference = 'Stop'
    foreach ($n in $envNames) { [Environment]::SetEnvironmentVariable($n, $saved[$n], 'Process') }
    Remove-Item -LiteralPath $Root -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0 -or $script:Fail -gt 0) { exit 1 }
exit 0
