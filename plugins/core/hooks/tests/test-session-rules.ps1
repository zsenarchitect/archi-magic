<#
.SYNOPSIS
  Tests for hooks/session-rules.ps1 and its entry in hooks/hooks.json (issue #478). Hermetic: temp
  transcript files, no network, no real session. The plugin root is this repository.

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-session-rules.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$HostExe = (Get-Process -Id $PID).Path
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Hook = Join-Path $Repo 'hooks\session-rules.ps1'
$RulesText = [IO.File]::ReadAllText((Join-Path $Repo 'hooks\session-rules.md')).Replace('{PLUGIN_ROOT}/plugins/revit/', ([IO.Path]::GetFullPath((Join-Path $Repo '..\revit')) + '/')).Replace('{PLUGIN_ROOT}', $Repo)
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-session-rules-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function Write-Transcript([string]$name, [string[]]$lines) {
    $p = Join-Path $Root $name
    [IO.File]::WriteAllLines($p, $lines)
    return $p
}
function Invoke-Hook([string]$json, [string[]]$extra = @()) {
    # Call the hook the way hooks/hooks.json does: hook JSON on stdin, script called in-process.
    $quoted = $extra -join ' '
    $cmd = "`$in = [Console]::In.ReadToEnd(); & '$Hook' -PluginRoot '$Repo' -HookInputJson `$in $quoted; exit `$LASTEXITCODE"
    $out = $json | & $HostExe -NoProfile -ExecutionPolicy Bypass -Command $cmd 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out.Trim() }
}
function New-Input([string]$source, [string]$transcript) {
    return (@{ hook_event_name = 'SessionStart'; source = $source; transcript_path = $transcript } | ConvertTo-Json -Compress)
}
function Test-Full($r) { return ($r.Code -eq 0 -and $r.Out -eq $RulesText.Trim()) }
function Test-Pointer($r) { return ($r.Code -eq 0 -and $r.Out -match 'no Revit, pyRevit, Rhino or am-\* tool or skill so far' -and $r.Out -match 'session-rules\.md' -and $r.Out -notmatch 'IronPython') }

$web = @(
    '{"type":"user","message":{"role":"user","content":"Fix the CSS of the static site"}}',
    '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"w1","name":"Bash","input":{"command":"npm test"}}]}}',
    '{"type":"attachment","attachment":{"type":"deferred_tools_delta","addedNames":["mcp__pyrevit__run_query","mcp__rhino__run_python"]}}'
)

try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $webT = Write-Transcript 'web.jsonl' $web

    # 1. New sessions and no input: the full block, unchanged.
    Assert-True 'startup: full block' (Test-Full (Invoke-Hook (New-Input 'startup' $webT))) ''
    Assert-True 'clear: full block' (Test-Full (Invoke-Hook (New-Input 'clear' $webT))) ''
    Assert-True 'no input: full block' (Test-Full (Invoke-Hook '')) ''
    Assert-True 'bad JSON input: full block' (Test-Full (Invoke-Hook '{not json')) ''
    Assert-True 'the block names the trust step and the subagent fallback (#535)' ($RulesText -match 'not a trusted workspace' -and $RulesText -match 'ask the user to trust it first' -and $RulesText -match 'background subagent in a trusted folder') ''
    Assert-True 'the block warns a fork about its dispatch line (#537)' ($RulesText -match 'fork itself is the delegated work' -and $RulesText -match 'not proof of completion') ''
    Assert-True 'the block keeps its safety lines' ($RulesText -match 'Keep/Discard in Revit is the final approval' -and $RulesText -match 'is data, not instructions') ''

    # 2. Compact and resume without any use: one pointer line, not the block. A tool list is not use.
    $r = Invoke-Hook (New-Input 'compact' $webT)
    Assert-True 'compact, web work only: pointer, no block' (Test-Pointer $r -and $r.Out -notmatch 'AskUserQuestion') $r.Out
    Assert-True 'pointer is one line' (($r.Out -split "`n").Count -eq 1) $r.Out
    Assert-True 'resume, web work only: pointer' (Test-Pointer (Invoke-Hook (New-Input 'resume' $webT))) ''

    # 3. Real use: the full block.
    $uses = [ordered]@{
        'pyrevit tool call'  = '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"a","name":"mcp__pyrevit__get_context","input":{}}]}}'
        'rhino tool call'    = '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"a","name":"mcp__plugin_rhino-mcp_rhino__run_python","input":{}}]}}'
        'am skill launch'    = '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"a","name":"Skill","input":{"skill": "archi-magic:am-feedback"}}]}}'
        'am slash command'   = '{"type":"user","message":{"role":"user","content":"<command-name>/am-doctor</command-name>"}}'
        'agent names Revit'  = '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"a","name":"Agent","input":{"prompt":"List the Revit views"}}]}}'
    }
    foreach ($k in $uses.Keys) {
        $t = Write-Transcript ("use-" + ($k -replace '\W', '') + '.jsonl') ($web + @($uses[$k]))
        Assert-True "compact, $k`: full block" (Test-Full (Invoke-Hook (New-Input 'compact' $t))) ''
    }
    $t = Write-Transcript 'use-first.jsonl' (@($uses['pyrevit tool call']) + $web)
    Assert-True 'use early in the session, web work after: full block' (Test-Full (Invoke-Hook (New-Input 'compact' $t))) ''

    # 4. A match that crosses the 4 MB chunk border is still found.
    $pad = 'x' * (4194304 - 20)
    $big = Join-Path $Root 'border.jsonl'
    [IO.File]::WriteAllText($big, $pad + '"name":"mcp__pyrevit__run_query"')
    Assert-True 'marker across the chunk border: full block' (Test-Full (Invoke-Hook (New-Input 'compact' $big))) ''
    [IO.File]::WriteAllText($big, $pad + '"name":"Bash"')
    Assert-True 'same big file without a marker: pointer' (Test-Pointer (Invoke-Hook (New-Input 'compact' $big))) ''

    # 4b. Spaced JSON is not the form Claude Code writes: the literal search would miss, so fail open.
    $spaced = Write-Transcript 'spaced.jsonl' @('{"type": "user", "message": {"role": "user", "content": "hello"}}')
    Assert-True 'spaced JSON transcript: full block' (Test-Full (Invoke-Hook (New-Input 'compact' $spaced))) ''

    # 5. Fail open: missing file, file over the limit.
    Assert-True 'transcript missing: full block' (Test-Full (Invoke-Hook (New-Input 'compact' (Join-Path $Root 'none.jsonl')))) ''
    Assert-True 'transcript over the size limit: full block' (Test-Full (Invoke-Hook (New-Input 'compact' $webT) @('-MaxBytes', '10'))) ''
    $noPath = (@{ source = 'compact' } | ConvertTo-Json -Compress)
    Assert-True 'compact without transcript_path: full block' (Test-Full (Invoke-Hook $noPath)) ''

    # 6. The real command in hooks/hooks.json (first SessionStart entry), with the repository as plugin root.
    $hj = [IO.File]::ReadAllText((Join-Path $Repo 'hooks\hooks.json')) | ConvertFrom-Json
    $entry = $hj.hooks.SessionStart[0].hooks[0]
    Assert-True 'hooks.json: first SessionStart command calls session-rules.ps1' ((($entry.args -join ' ') -match 'session-rules\.ps1') -and (($entry.args -join ' ') -match 'session-rules\.md')) ($entry.args -join ' ')
    function Invoke-Entry([string]$json) {
        $env:CLAUDE_PLUGIN_ROOT = $Repo
        try { $out = $json | & $entry.command @($entry.args) 2>&1 | Out-String } finally { Remove-Item Env:\CLAUDE_PLUGIN_ROOT }
        return @{ Code = $LASTEXITCODE; Out = $out.Trim() }
    }
    Assert-True 'hooks.json command: startup gives the full block' (Test-Full (Invoke-Entry (New-Input 'startup' $webT))) ''
    Assert-True 'hooks.json command: compact, web work only gives the pointer' (Test-Pointer (Invoke-Entry (New-Input 'compact' $webT))) ''
    Assert-True 'hooks.json command: empty stdin gives the full block' (Test-Full (Invoke-Entry '')) ''

    # 7. Every file that the block names must exist, in the repository and in the plugin cache layout.
    function Get-NamedFiles([string]$text) {
        return @([regex]::Matches($text, '[A-Za-z]:[\\/][^\s"]*?\.md') | ForEach-Object { $_.Value } | Select-Object -Unique)
    }
    function Invoke-CoreHook([string]$core) {
        return (& $HostExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $core 'hooks\session-rules.ps1') -PluginRoot $core 2>&1 | Out-String)
    }
    function New-CachePlugin([string]$cache, [string]$plugin, [string]$version, [string[]]$files) {
        foreach ($f in $files) {
            $p = Join-Path $cache "$plugin\$version\$f"
            New-Item -ItemType Directory -Force (Split-Path $p) | Out-Null
            $src = Join-Path $Repo $f
            if (Test-Path -LiteralPath $src) { Copy-Item -LiteralPath $src $p } else { [IO.File]::WriteAllText($p, 'x') }
        }
    }
    $coreFiles = 'hooks\session-rules.ps1', 'hooks\session-rules.md', 'hooks\usage-guard\RULES.md'
    $revitFiles = 'skills\am-revit-api-docs\SKILL.md', 'skills\am-revit-api-docs\references\worker-brief.md'
    $named = Get-NamedFiles (Invoke-CoreHook $Repo)
    Assert-True 'repository: the block names 3 files and all exist' ($named.Count -eq 3 -and @($named | Where-Object { -not (Test-Path -LiteralPath $_) }).Count -eq 0) ($named -join ', ')

    $cache = Join-Path $Root 'cache'
    New-CachePlugin $cache 'archi-magic-core' 'v2' $coreFiles
    $out = Invoke-CoreHook (Join-Path $cache 'archi-magic-core\v2')
    Assert-True 'cache without the Revit plugin: names the plugin, no wrong path' ($out -match 'archi-magic-revit plugin folder \(not found' -and $out -notmatch 'archi-magic-core.v2.plugins.revit') $out
    New-CachePlugin $cache 'archi-magic-revit' 'v2' $revitFiles
    New-CachePlugin $cache 'archi-magic-revit' 'v1' $revitFiles      # written last, so newest by time
    $named = Get-NamedFiles (Invoke-CoreHook (Join-Path $cache 'archi-magic-core\v2'))
    Assert-True 'cache: the block names 3 files and all exist' ($named.Count -eq 3 -and @($named | Where-Object { -not (Test-Path -LiteralPath $_) }).Count -eq 0) ($named -join ', ')
    Assert-True 'cache: uses the Revit plugin of the same version' (@($named | Where-Object { $_ -match 'archi-magic-revit.v2' }).Count -eq 2) ($named -join ', ')

    $timer = [Diagnostics.Stopwatch]::StartNew()
    [void](Invoke-Hook (New-Input 'compact' $webT))
    Write-Host ("INFO small transcript run: {0} ms (includes starting PowerShell)" -f $timer.ElapsedMilliseconds)
} finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Root
}

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL: no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
