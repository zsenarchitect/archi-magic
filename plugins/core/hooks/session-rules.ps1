<#
.SYNOPSIS
  archi-magic SessionStart hook: add the rules block (hooks/session-rules.md) to a session, and after a
  compaction or resume only when the session used Revit, pyRevit, Rhino or an am-* skill (issue #478).

.DESCRIPTION
  The hook input JSON on stdin has "source" (startup, resume, clear, compact) and "transcript_path".
  - source startup, clear, or any other or missing value: the full block. The session is new and cannot
    be judged yet.
  - source compact or resume: the transcript file is read once, in chunks, and checked for real use:
      * a tool call whose name has pyrevit or rhino in an MCP tool name,
      * a Skill call or slash command of an am-* skill,
      * an Agent or Task call whose input names Revit or Rhino (the work then runs in a sub-session
        whose tool calls are not in this transcript).
    A transcript with spaced JSON (not the form Claude Code writes) gives the full block.
    Use found: the full block. No use found: one pointer line that says to read the rules file before the
    first Revit, pyRevit, Rhino or am-* work. The tool list of a session is not use (a bare mention of
    mcp__pyrevit__ does not count).
  Fail open: with no transcript, an unreadable transcript, a transcript over -MaxBytes (16 MB, so the scan stays near 100 ms), a failed
  scan or any error, the full block is printed. The block text is never shortened or changed.
  No network, no folder scan, one file read. Always exit 0.
  Test parameters: -HookInputJson, -PluginRoot, -MaxBytes.
#>
param(
    [string]$HookInputJson = '',
    [string]$PluginRoot = $env:CLAUDE_PLUGIN_ROOT,
    [int]$MaxBytes = 16777216
)
$ErrorActionPreference = 'Stop'

function Test-SessionUsedRevit([string]$Path, [int]$Limit) {
    # $true: use found. $false: file fully read, no use. Throws when the file cannot be judged.
    $fi = New-Object IO.FileInfo($Path)
    if (-not $fi.Exists) { throw 'transcript missing' }
    if ($fi.Length -gt $Limit) { throw 'transcript too large' }
    # Cheap literal search first (String.IndexOf, ordinal), then a regex on a short window around each hit.
    # Claude Code writes compact JSON. If a file has spaced JSON, the literals would miss: fail open.
    $ci = [Text.RegularExpressions.RegexOptions]::IgnoreCase
    $probes = @(
        @{ Lit = '"name":"mcp__'; Rx = (New-Object Text.RegularExpressions.Regex('^"name":"mcp__[A-Za-z0-9_-]{0,80}(pyrevit|rhino)', $ci)) },
        @{ Lit = '"skill":'; Rx = (New-Object Text.RegularExpressions.Regex('^"skill":\s*"([A-Za-z0-9_-]{1,40}:)?am-')) },
        @{ Lit = '<command-name>'; Rx = (New-Object Text.RegularExpressions.Regex('^<command-name>/?([A-Za-z0-9_-]{1,40}:)?am-')) },
        @{ Lit = '"name":"Agent"'; Rx = (New-Object Text.RegularExpressions.Regex('^"name":"Agent","input":\{[^\n]{0,6000}?(revit|rhino)', $ci)) },
        @{ Lit = '"name":"Task"'; Rx = (New-Object Text.RegularExpressions.Regex('^"name":"Task","input":\{[^\n]{0,6000}?(revit|rhino)', $ci)) }
    )
    $latin1 = [Text.Encoding]::GetEncoding(28591)
    $fs = New-Object IO.FileStream($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
    try {
        $buf = New-Object byte[] 4194304
        $carry = ''
        while ($true) {
            $n = $fs.Read($buf, 0, $buf.Length)
            if ($n -le 0) { break }
            $text = $carry + $latin1.GetString($buf, 0, $n)
            if ($text.IndexOf('"type": "', [StringComparison]::Ordinal) -ge 0) { return $true }
            foreach ($p in $probes) {
                $at = $text.IndexOf($p.Lit, [StringComparison]::Ordinal)
                while ($at -ge 0) {
                    $win = $text.Substring($at, [Math]::Min(6200, $text.Length - $at))
                    if ($p.Rx.IsMatch($win)) { return $true }
                    $at = $text.IndexOf($p.Lit, $at + 1, [StringComparison]::Ordinal)
                }
            }
            # Keep the end of the chunk: a match can cross the chunk border.
            $keep = [Math]::Min(6400, $text.Length)
            $carry = $text.Substring($text.Length - $keep)
        }
    } finally { $fs.Dispose() }
    return $false
}

$rulesPath = [IO.Path]::Combine($PluginRoot, 'hooks', 'session-rules.md')
$rules = [IO.File]::ReadAllText($rulesPath).Replace('{PLUGIN_ROOT}', $PluginRoot)
$full = $true
try {
    if ($HookInputJson) {
        $in = $HookInputJson | ConvertFrom-Json
        $source = [string]$in.source
        $tp = [string]$in.transcript_path
        if (($source -eq 'compact' -or $source -eq 'resume') -and $tp) {
            if (-not (Test-SessionUsedRevit $tp $MaxBytes)) { $full = $false }
        }
    }
} catch { $full = $true }

if ($full) {
    [Console]::Out.Write($rules)
} else {
    $ptr = 'archi-magic rules: this session has used no Revit, pyRevit, Rhino or am-* tool or skill so far, so the rules block is not loaded now. ' +
           'Before the first Revit, pyRevit, Rhino or am-* work, open ' + ([IO.Path]::Combine($PluginRoot, 'hooks', 'session-rules.md')) +
           ' with the Read tool and follow it. Keep/Discard in Revit stays the final approval for every model change.' + "`n"
    [Console]::Out.Write($ptr)
}
exit 0
