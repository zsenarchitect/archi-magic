# check-mcp.ps1 - is the pyrevit MCP server registered with Claude Code? Read-only.
# Windows PowerShell 5.1. ASCII only.
# Finds the Claude Code CLI with the same Find-ClaudeCli as am-pyrevit7-setup, am-doctor and
# am-rhino-setup. The Claude desktop app's own exe (AnthropicClaude\claude.exe) is NOT the CLI.
# Output: one line "registered", "not-registered" or "no-cli".
# Exit codes: 0 registered, 3 not registered, 4 Claude Code CLI not found.

$ErrorActionPreference = 'Continue'

function Find-ClaudeCli {
    # The same body is in four scripts: the setup kit runs alone, so it cannot load a shared file.
    # scripts\tests\test-claude-cli.ps1 fails when a copy differs. Change all four together.
    # The Claude desktop app's own exe (AnthropicClaude\claude.exe) is NOT the CLI. Never use it.
    if ($ClaudeCli) { if (Test-Path -LiteralPath $ClaudeCli) { return $ClaudeCli } else { return $null } }
    # PATH: programs only. Windows PowerShell 5.1 lists npm's claude.ps1 first, and Process.Start
    # cannot run a .ps1 (issue #658).
    $onPath = @(Get-Command claude -CommandType Application -All -ErrorAction SilentlyContinue |
        ForEach-Object { $_.Source } | Where-Object { $_ -notmatch 'AnthropicClaude' })
    foreach ($ext in 'exe', 'cmd', 'bat') {
        foreach ($p in $onPath) { if ($p -match "\.$ext$") { return $p } }
    }
    $fixed = @()
    if ($env:USERPROFILE) { $fixed += Join-Path $env:USERPROFILE '.local\bin\claude.exe' }
    if ($env:APPDATA) { $fixed += Join-Path $env:APPDATA 'npm\claude.cmd' }
    # Inside Claude Code, this variable can name the program of the running session.
    $own = [string]$env:CLAUDE_CODE_EXECPATH
    if ($own -match '[\\/]claude\.(exe|cmd)$' -and $own -notmatch 'AnthropicClaude') { $fixed += $own }
    foreach ($c in $fixed) { if (Test-Path -LiteralPath $c) { return $c } }
    # The CLI that comes with the desktop app: newest version folder, then newest file.
    $roots = @()
    if ($env:APPDATA) { $roots += Join-Path $env:APPDATA 'Claude\claude-code' }
    if ($env:LOCALAPPDATA) {
        foreach ($d in @(Get-ChildItem -LiteralPath (Join-Path $env:LOCALAPPDATA 'Claude-Data') -Directory -ErrorAction SilentlyContinue)) {
            $roots += Join-Path $d.FullName 'claude-code'
        }
    }
    $bundled = @(foreach ($r in $roots) { Get-ChildItem -LiteralPath $r -Recurse -File -Filter claude.exe -ErrorAction SilentlyContinue }) |
        Sort-Object @{ Expression = {
                $m = [regex]::Match($_.FullName, '[\\/]claude-code[\\/](\d+(\.\d+){1,3})[\\/]')
                if ($m.Success) { [version]$m.Groups[1].Value } else { [version]'0.0' } } }, LastWriteTime -Descending |
        Select-Object -First 1
    if ($bundled) { return $bundled.FullName }
    return $null
}

$claude = Find-ClaudeCli
if (-not $claude) { Write-Output 'no-cli'; exit 4 }
$out = (& $claude mcp get pyrevit 2>&1 | Out-String)
if ($LASTEXITCODE -eq 0 -and $out -match 'pyrevit') { Write-Output 'registered'; exit 0 }
Write-Output 'not-registered'
exit 3
