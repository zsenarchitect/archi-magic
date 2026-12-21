<#
.SYNOPSIS
  GitHub Copilot sessionStart hook: adds plugins/core/hooks/session-rules.md to the session.

.DESCRIPTION
  Copilot reads only the JSON field "additionalContext", so this script wraps the same rules file
  that Claude Code gets as plain text. It reads one file, uses no network and never blocks a
  session: on any error it writes {} plus one line on stderr, and exits 0.
  Two layouts: the whole repository (install archi-magic) or only this plugin folder
  (install archi-magic-core). ASCII only. Windows PowerShell 5.1 and PowerShell 7.
#>
$ErrorActionPreference = 'Stop'
try {
    $core = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
    $rules = [IO.File]::ReadAllText((Join-Path $core 'hooks/session-rules.md'))
    if ([string]::IsNullOrWhiteSpace($rules)) { throw 'session-rules.md is empty' }
    $root = Split-Path -Parent (Split-Path -Parent $core)
    # The usage guard file is in the core folder; the other paths start at the repository root.
    $rules = $rules.Replace('{PLUGIN_ROOT}/hooks/', "$core/hooks/")
    if (Test-Path -LiteralPath (Join-Path $root 'providers/shared/portability.md') -PathType Leaf) {
        $rules = $rules.Replace('{PLUGIN_ROOT}', $root)
        $intro = "Where a rule or an am-* skill names a Claude Code feature, use the substitute in $root/providers/shared/portability.md."
    } else {
        $rules = $rules.Replace('{PLUGIN_ROOT}/plugins/revit/', 'the archi-magic-revit plugin folder, ')
        $intro = 'Where a rule or an am-* skill names a Claude Code feature, use the same feature of this tool, or ask in chat with numbered options.'
    }
    $json = @{ additionalContext = ($intro + "`n" + $rules) } | ConvertTo-Json -Compress
    # Escape non-ASCII: a user name in the path must survive the console code page.
    $json = [regex]::Replace($json, "[^\x00-\x7F]", { param($m) "\u{0:x4}" -f [int][char]$m.Value })
    [Console]::Out.Write($json)
} catch {
    [Console]::Error.WriteLine("archi-magic: session rules not loaded: $($_.Exception.Message)")
    [Console]::Out.Write('{}')
}
exit 0
