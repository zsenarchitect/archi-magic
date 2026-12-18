<#
.SYNOPSIS
  Antigravity SessionStart hook: injects plugins/core/hooks/session-rules.md as a system message.

.DESCRIPTION
  Reads plugins/core/hooks/session-rules.md from the archi-magic repository, replaces {PLUGIN_ROOT}
  with the repository root path, and writes Antigravity SessionStart protojson to stdout:
    {"injectSteps":[{"systemMessage":{"systemMessage":"..."}}]}

  Fails open: on any error, writes {} and exits 0. Never blocks a session.
  Pure ASCII, compatible with Windows PowerShell 5.1 and PowerShell 7.

.PARAMETER RepoRoot
  Path to the archi-magic repository root. Defaults to two levels above this script.
#>
param(
    [string]$RepoRoot = ''
)
$ErrorActionPreference = 'Stop'

try {
    try {
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    } catch { }

    if (-not $RepoRoot) {
        $RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
    }
    $resolvedRoot = (Resolve-Path -LiteralPath $RepoRoot).ProviderPath
    $rulesPath = [IO.Path]::Combine($resolvedRoot, 'plugins', 'core', 'hooks', 'session-rules.md')
    if (-not (Test-Path -LiteralPath $rulesPath -PathType Leaf)) {
        throw "session-rules.md not found: $rulesPath"
    }
    $rules = [IO.File]::ReadAllText($rulesPath, [Text.Encoding]::UTF8)
    if ([string]::IsNullOrWhiteSpace($rules)) {
        throw "session-rules.md is empty: $rulesPath"
    }
    $rules = $rules.Replace('{PLUGIN_ROOT}', $resolvedRoot)

    $step = [pscustomobject]@{
        systemMessage = [pscustomobject]@{
            systemMessage = $rules
        }
    }
    $payload = [pscustomobject]@{
        injectSteps = @($step)
    }
    $json = ConvertTo-Json -InputObject $payload -Depth 5 -Compress
    [Console]::Out.WriteLine($json)
} catch {
    [Console]::Out.WriteLine('{}')
}
exit 0
