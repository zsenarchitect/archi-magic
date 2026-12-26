<#
.SYNOPSIS
  Drift guard for the archi-magic plugins (docs/plans/2026-10-24-plugin-split.md). Skill
  folders are read from plugins/*/skills/. The meta plugin archi-magic (repo root) holds no
  skills and no agents; its only hook is the guard hook. Fails (exit 1) when:
    - no skill folder is found at all
    - a root skills/ or agents/ folder exists (the meta holds neither)
    - the root hooks/hooks.json runs anything but the guard hook
    - a skill folder does not start with "am-"
    - a skill folder has no SKILL.md
    - the SKILL.md frontmatter "name" is not the folder name
    - the SKILL.md frontmatter has no "description"
    - two skills' descriptions share a quoted trigger phrase ("...", case-insensitive)
    - the root README.md does not mention the skill as `am-<name>`
    - the house rules at the end of a SKILL.md differ from HOUSE-RULES.md
    - hooks/hooks.json has no SessionStart command hook that reads hooks/session-rules.md
    - hooks/session-rules.md is missing, empty, not ASCII, or longer than 14 lines
    - more than one hooks.json (root or plugins/*) runs the rules hook (it must appear once per session)
    - a skill file names a skill with the old namespace "archi-magic:am-" (it breaks when a skill moves plugin)
    - a plugins/*/.claude-plugin/plugin.json "name" differs from its marketplace.json entry name
    - a skill folder exists in two plugins (a skill must live in one place only)
    - a SKILL.md is longer than 300 lines without the house rules
    - any SKILL.md is over 70000 bytes (target 40000; the largest files are still over it, see the limit comment)
    - a shared-file copy (scripts/lib/shared-files.ps1) differs from its source, or a _shared/ file is on no list
    - a Rhino skill script does not print its result as one RESULT_PREFIX ("AM_RESULT ") line
    - a skill script calls open() outside a "with" statement
    - a file in a skill folder matches a pattern from the optional local deny list (-PrivateTerms)
    - a description breaks the Agent Skills limits (over 1024 characters, or plain YAML text with
      ": " or " #"); other AI tools then drop the skill or cut the text
    - the root plugin.json (GitHub Copilot) does not list every plugins/*/skills folder, or a
      plugins/*/plugin.json (Agent Plugins) name differs from the .claude-plugin name
    - an external marketplace.json entry lacks a 40-char hex sha or has a malformed "Pinned to vX" label
  Runs on Windows PowerShell 5.1 and PowerShell 7 (GitHub Actions ubuntu: pwsh).

.PARAMETER PrivateTerms
  Optional local deny list of private terms (client, project, office, family, type, tag and room
  names). One regular expression per line, case-insensitive. Blank lines and lines that start with
  "#" are skipped. Default: $env:ARCHI_MAGIC_PRIVATE_TERMS, else
  %LOCALAPPDATA%\archi-magic\private-terms.txt. Keep the list outside the repo; never commit it.
  When the file does not exist, nothing changes (CI has no list).

.EXAMPLE
  pwsh -File scripts/check-skills.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check-skills.ps1 -PrivateTerms C:\temp\terms.txt
#>
param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [string]$PrivateTerms = $(if ($env:ARCHI_MAGIC_PRIVATE_TERMS) { $env:ARCHI_MAGIC_PRIVATE_TERMS }
                              elseif ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'archi-magic\private-terms.txt' }
                              else { '' })
)
$ErrorActionPreference = 'Stop'
# A full path: .NET reads a relative one from the folder of the process, not from the location.
$Root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Root)

$problems = New-Object System.Collections.Generic.List[string]

# Optional local deny list (issue #261). The list holds private terms, so a match is named by the
# list's line number, never by the term or the matched text. No file = no check.
$denyTerms = New-Object System.Collections.Generic.List[object]
$denyFound = $false
if ($PrivateTerms -and (Test-Path -LiteralPath $PrivateTerms -PathType Leaf)) {
    $denyFound = $true
    $lineNo = 0
    foreach ($line in [IO.File]::ReadAllLines((Resolve-Path -LiteralPath $PrivateTerms).ProviderPath)) {
        $lineNo++
        $term = $line.Trim()
        if (-not $term -or $term.StartsWith('#')) { continue }
        try {
            $rx = New-Object Text.RegularExpressions.Regex -ArgumentList $term, ([Text.RegularExpressions.RegexOptions]'IgnoreCase, CultureInvariant')
        } catch {
            $problems.Add("private terms deny list line $lineNo is not a valid regular expression"); continue
        }
        if ($rx.IsMatch('')) { $problems.Add("private terms deny list line $lineNo matches empty text; make the pattern stricter"); continue }
        $denyTerms.Add(@{ Line = $lineNo; Rx = $rx })
    }
}
$denyScanned = 0
$readme = [IO.File]::ReadAllText((Join-Path $Root 'README.md'))
# HOUSE-RULES.md is the single source; every SKILL.md must end with an identical copy.
$houseRules = ([IO.File]::ReadAllText((Join-Path $Root 'HOUSE-RULES.md')) -replace "`r`n", "`n").Trim()
# Split layout (PR 2): every skill lives in exactly one of plugins/core, plugins/revit
# or plugins/rhino. The meta plugin at the repo root holds no skills and no agents.
foreach ($rootFolder in 'skills', 'agents') {
    if (Test-Path -LiteralPath (Join-Path $Root $rootFolder)) {
        $problems.Add("root $rootFolder/ exists; the meta plugin holds no $rootFolder (skills live in plugins/*/skills/, agents in plugins/core/agents/)")
    }
}
$splitSkillRoots = @(Get-ChildItem (Join-Path $Root 'plugins\*\skills') -Directory -ErrorAction SilentlyContinue)
$dirs = @($splitSkillRoots | ForEach-Object { Get-ChildItem $_.FullName -Directory } | Sort-Object Name)
if ($dirs.Count -eq 0) { Write-Host 'FAIL: no skill folders found under plugins/*/skills/'; exit 1 }
$seenSkills = @{}
foreach ($d in $dirs) {
    if ($seenSkills.ContainsKey($d.Name)) {
        $problems.Add("$($d.Name) : skill exists in two places (two plugins); keep it in one place only")
    } else {
        $seenSkills[$d.Name] = $true
    }
}
$triggerOwners = @{}
$maxSkillBytes = 70000

foreach ($d in $dirs) {
    $n = $d.Name
    if (-not $n.StartsWith('am-')) { $problems.Add("$n : folder name must start with 'am-'") }
    $md = Join-Path $d.FullName 'SKILL.md'
    if (-not (Test-Path $md)) { $problems.Add("$n : SKILL.md is missing"); continue }

    # Size limit (issue #471): a SKILL.md reloads in full after every context compaction, so a huge
    # one costs tokens and can be cut in the middle. $maxSkillBytes is just above the largest file
    # today; lower it as the big skills are split.
    $skillBytes = (Get-Item -LiteralPath $md).Length
    if ($skillBytes -gt $maxSkillBytes) {
        $problems.Add("$n : $md is $skillBytes bytes, over the $maxSkillBytes-byte SKILL.md limit; move detail to references/")
    }

    $text = [IO.File]::ReadAllText($md)
    $fm = [regex]::Match($text, '\A---\r?\n(.*?)\r?\n---', 'Singleline')
    if (-not $fm.Success) { $problems.Add("$n : SKILL.md has no frontmatter block"); continue }
    $name = [regex]::Match($fm.Groups[1].Value, '(?m)^name:\s*(.+?)\s*$').Groups[1].Value
    $desc = [regex]::Match($fm.Groups[1].Value, '(?m)^description:\s*(.+?)\s*$').Groups[1].Value
    if ($name -ne $n) { $problems.Add("$n : frontmatter name is '$name', expected '$n'") }
    if (-not $desc) { $problems.Add("$n : frontmatter has no description") }
    # Agent Skills limits. Claude Code accepts more, but strict readers (GitHub Copilot) drop the skill.
    $descText = $desc
    $quoted = [regex]::Match($desc, '^(["''])(.*)\1$')
    if ($quoted.Success) { $descText = $quoted.Groups[2].Value }
    if ($descText.Length -gt 1024) { $problems.Add("$n : description has $($descText.Length) characters; max is 1024 (other AI tools drop the skill)") }
    if ($desc -match '^[>|]') { $problems.Add("$n : write the description on one line (no YAML block mark at the start)") }
    if (-not $quoted.Success) {
        if ($desc -match ':(\s|$)') { $problems.Add("$n : description has a colon and a space; strict YAML readers reject it. Use a period or a comma") }
        if ($desc -match '\s#') { $problems.Add("$n : description has a space and a # sign; YAML cuts the text there") }
    }
    # Trigger phrases: every "..." string in the description. Two skills must not share one,
    # or Claude cannot tell which skill the user means. No exemptions: am-grill-me is
    # user-only (disable-model-invocation) and its description has no quoted phrases.
    foreach ($m in [regex]::Matches($desc, '"([^"]+)"')) {
        $p = ($m.Groups[1].Value.Trim().ToLowerInvariant() -replace '\s+', ' ')
        if (-not $triggerOwners.ContainsKey($p)) { $triggerOwners[$p] = New-Object System.Collections.Generic.List[string] }
        if (-not $triggerOwners[$p].Contains($n)) { $triggerOwners[$p].Add($n) }
    }
    if (-not $readme.Contains("``$n``")) { $problems.Add("$n : README.md skills table does not mention ``$n``") }
    # sync-house-rules.ps1 writes head.TrimEnd() + "`n`n" + block: exactly one
    # blank line before the house rules. The check asks for the same shape, so
    # a SKILL.md that sync would rewrite cannot pass the check (issue #261).
    if (-not ($text -replace "`r`n", "`n").TrimEnd().EndsWith("`n`n" + $houseRules)) {
        $problems.Add("$n : house rules differ from HOUSE-RULES.md (run scripts/sync-house-rules.ps1)")
    }
    # Size cap: a SKILL.md must fit in 300 lines without the house rules. The count
    # excludes the house-rules tail, which no skill can split; its length is read from
    # HOUSE-RULES.md, so a longer tail does not eat the cap.
    if ($true) {
        $houseRuleLines = @($houseRules -split "`n").Count
        $bodyLines = @(($text -replace "`r`n", "`n").TrimEnd() -split "`n").Count - $houseRuleLines
        if ($bodyLines -gt 300) {
            $problems.Add("$n : SKILL.md has $bodyLines lines without house rules; max is 300 (move detail to references/)")
        }
    }
    # The old namespaced form breaks when a skill moves to another plugin; use the bare skill name.
    # Sensitivity check: archi-magic is public; never commit client or office identifiers.
    foreach ($f in @(Get-ChildItem $d.FullName -Recurse -File -Include *.md, *.ps1, *.py, *.mjs, *.js, *.json -ErrorAction SilentlyContinue |
                     Where-Object { $_.FullName -notmatch '[\\/]node_modules[\\/]' })) {
        $c = [IO.File]::ReadAllText($f.FullName)
        if ($c.Contains('archi-magic:am-')) {
            $problems.Add("$n : $($f.Name) names a skill as 'archi-magic:am-...'; use the bare name (am-...)")
        }
        if ($c -match '(?i)(NYU|Ennead)|(EA_|EC_)') {
            $problems.Add("$n : $($f.Name) contains sensitive client or office identifier '$($matches[0])'")
        }
    }
    # Local deny list: every text file in the skill folder (any extension; binary files skipped).
    if ($denyTerms.Count -gt 0) {
        foreach ($f in @(Get-ChildItem -LiteralPath $d.FullName -Recurse -File -Force -ErrorAction SilentlyContinue |
                         Where-Object { $_.FullName -notmatch '[\\/](node_modules|__pycache__|\.pytest_cache)[\\/]' })) {
            $c = [IO.File]::ReadAllText($f.FullName)
            if ($c.IndexOf([char]0) -ge 0) { continue }
            $denyScanned++
            $rel = $f.FullName.Substring($d.FullName.Length).TrimStart('\', '/') -replace '\\', '/'
            foreach ($e in $denyTerms) {
                $m = $e.Rx.Match($c)
                if ($m.Success) {
                    $at = $c.Substring(0, $m.Index).Split([char]10).Count
                    $problems.Add("$n : $rel line $at matches private term on deny list line $($e.Line); use an input or a neutral example")
                }
            }
        }
    }
}
$dupTriggers = 0
foreach ($p in ($triggerOwners.Keys | Sort-Object)) {
    if ($triggerOwners[$p].Count -gt 1) {
        $problems.Add(("duplicate trigger phrase ""{0}"" in: {1}" -f $p, ($triggerOwners[$p] -join ', ')))
        $dupTriggers++
    }
}

# SessionStart rules hook: hooks/hooks.json must run it, and hooks/session-rules.md must stay a
# short ASCII block (it is added to every session, and PS 5.1 writes stdout in the OEM code page).
# The hooks live in hooks/ today and in plugins/core/hooks/ after the split. Exactly one hooks.json
# may run the rules hook, or the rules block is added twice to every session.
$hookFiles = @(@(Join-Path $Root 'hooks/hooks.json') + @(Get-ChildItem (Join-Path $Root 'plugins\*\hooks\hooks.json') -ErrorAction SilentlyContinue | ForEach-Object FullName) |
               Where-Object { Test-Path -LiteralPath $_ })
$rulesOwners = @()
foreach ($hf in $hookFiles) {
    try {
        $hj = [IO.File]::ReadAllText($hf) | ConvertFrom-Json
        $ss = @($hj.hooks.SessionStart | ForEach-Object { $_.hooks } | Where-Object { $_.type -eq 'command' })
        if (@($ss | Where-Object { ((@($_.command) + @($_.args)) -join ' ') -match 'session-rules\.md' }).Count -gt 0) { $rulesOwners += $hf }
    } catch {
        $problems.Add("$hf is not valid JSON: $($_.Exception.Message)")
    }
}
if ($rulesOwners.Count -eq 0) { $problems.Add('no hooks.json (hooks/ or plugins/*/hooks/) has a SessionStart command hook that reads session-rules.md') }
if ($rulesOwners.Count -gt 1) { $problems.Add("the rules hook is in $($rulesOwners.Count) hooks.json files ($($rulesOwners -join ', ')); it must be in exactly one") }
# The meta plugin (repo root) holds only the guard hook. Any other root hook would run
# for every install, including core-only installs that never asked for it.
$metaHooks = Join-Path $Root 'hooks/hooks.json'
if (Test-Path -LiteralPath $metaHooks) {
    try {
        $mh = [IO.File]::ReadAllText($metaHooks) | ConvertFrom-Json
        foreach ($ev in $mh.hooks.PSObject.Properties) {
            foreach ($entry in @($ev.Value)) {
                foreach ($h in @($entry.hooks)) {
                    $cmd = (@($h.command) + @($h.args)) -join ' '
                    if ($cmd -notmatch 'guard\.ps1') {
                        $problems.Add("root hooks/hooks.json runs a non-guard hook ($($ev.Name)); the meta holds only the guard hook, session hooks live in plugins/core/hooks/")
                    }
                }
            }
        }
    } catch {
        $problems.Add("$metaHooks is not valid JSON: $($_.Exception.Message)")
    }
}
$rulesMd = if ($rulesOwners.Count -ge 1) { Join-Path (Split-Path -Parent $rulesOwners[0]) 'session-rules.md' } else { Join-Path $Root 'hooks/session-rules.md' }
$maxRuleLines = 14
if (-not (Test-Path -LiteralPath $rulesMd)) {
    $problems.Add('hooks/session-rules.md is missing')
} else {
    $ruleBytes = [IO.File]::ReadAllBytes($rulesMd)
    if (@($ruleBytes | Where-Object { $_ -gt 127 }).Count -gt 0) { $problems.Add('hooks/session-rules.md must be ASCII only') }
    $ruleLines = @(([Text.Encoding]::ASCII.GetString($ruleBytes) -replace "`r`n", "`n").Trim() -split "`n")
    if ($ruleLines.Count -gt $maxRuleLines) { $problems.Add("hooks/session-rules.md has $($ruleLines.Count) lines; max is $maxRuleLines") }
    if (($ruleLines -join '').Trim().Length -eq 0) { $problems.Add('hooks/session-rules.md is empty') }
}

# Design tokens: every page template carries an identical copy of design/tokens.css.
$tokensPath = Join-Path $Root 'design/tokens.css'
$designOk = 0
if (Test-Path -LiteralPath $tokensPath) {
    $tokens = ([IO.File]::ReadAllText($tokensPath) -replace "`r`n", "`n").Trim()
    . (Join-Path $Root 'scripts/lib/design-templates.ps1')
    $tokRx = [regex]'(?s)/\* am-tokens:start.*?/\* am-tokens:end \*/'
    $themeRx = [regex]'(?s)// am-theme:start.*?// am-theme:end'
    $theme = ([IO.File]::ReadAllText((Join-Path $Root 'design/theme.js')) -replace "`r`n", "`n").Trim()
    foreach ($rel in $AmDesignTemplates) {
        $p = Join-Path $Root $rel
        if (-not (Test-Path -LiteralPath $p)) { $problems.Add("$rel : page template is missing (listed in scripts/lib/design-templates.ps1)"); continue }
        $pageText = [IO.File]::ReadAllText($p) -replace "`r`n", "`n"
        $tm = $themeRx.Match($pageText)
        if (-not $tm.Success) { $problems.Add("$rel : no time-of-day theme block (am-theme markers); run scripts/sync-design-tokens.ps1 after adding it") }
        elseif ($tm.Value.Trim() -ne $theme) { $problems.Add("$rel : theme block differs from design/theme.js (run scripts/sync-design-tokens.ps1)") }
        $m = $tokRx.Match($pageText)
        if (-not $m.Success) { $problems.Add("$rel : no design tokens block (am-tokens markers); run scripts/sync-design-tokens.ps1 after adding it") }
        elseif ($m.Value.Trim() -ne $tokens) { $problems.Add("$rel : design tokens differ from design/tokens.css (run scripts/sync-design-tokens.ps1)") }
        else { $designOk++ }
    }
} else {
    $problems.Add('design/tokens.css is missing')
}

# Shared files (S1): each copy must equal its source (line endings normalized), or an installed
# plugin runs stale code. Edit the source, then run scripts/sync-shared-files.ps1.
# Shared parts (shared/README.md) follow the same rule, and each file in _shared/ must be on the list.
$sharedOk = 0
# Escaped: dot-source reads [ ] as a wildcard and can load the file of another folder.
. ([Management.Automation.WildcardPattern]::Escape((Join-Path $Root 'scripts/lib/shared-files.ps1')))
if (@($AmSharedFiles).Count -eq 0) { $problems.Add('scripts/lib/shared-files.ps1 lists no files') }
$sharedParts = @(); $sharedOrphans = @(); $sharedAll = @()
try {
    $sharedParts = @(Get-AmSharedPartFiles $Root); $sharedOrphans = @(Get-AmSharedOrphans $Root)
    $sharedAll = @($AmSharedFiles) + $sharedParts
} catch { $problems.Add($_.Exception.Message) }   # a bad list entry: no copy is compared
$bytesAsText = [Text.Encoding]::GetEncoding(28591)   # one character for each byte
foreach ($f in $sharedAll) {
    $src = Join-Path $Root $f.Source; $dst = Join-Path $Root $f.Copy
    if ((Test-AmSharedLinkPath $Root $f.Source) -or (Test-AmSharedLinkPath $Root $f.Copy)) { $problems.Add("$($f.Copy) : a link or junction is in the path of the copy or of $($f.Source)"); continue }
    if ($f.Missing -or -not (Test-Path -LiteralPath $src -PathType Leaf)) { $problems.Add("$($f.Source) : shared-file source is missing"); continue }
    if (-not (Test-Path -LiteralPath $dst)) { $problems.Add("$($f.Copy) : shared-file copy is missing (run scripts/sync-shared-files.ps1)"); continue }
    # Byte for byte after CR LF becomes LF, so a BOM or a change of case also differs.
    $a = $bytesAsText.GetString([IO.File]::ReadAllBytes($src)) -replace "`r`n", "`n"
    $b = $bytesAsText.GetString([IO.File]::ReadAllBytes($dst)) -replace "`r`n", "`n"
    if (-not [string]::Equals($a, $b, [StringComparison]::Ordinal)) { $problems.Add("$($f.Copy) : differs from $($f.Source) (edit $($f.Source), then run scripts/sync-shared-files.ps1)") } else { $sharedOk++ }
}
foreach ($o in $sharedOrphans) { $problems.Add("$o : not on the shared parts list (add it to `$AmSharedParts in scripts/lib/shared-files.ps1, or run scripts/sync-shared-files.ps1 to remove it)") }

# Split plugins (A6) and mods: each plugins/<x>/ and mods/<x>/.claude-plugin/plugin.json "name" must
# equal the name of the marketplace.json entry whose source is ./plugins/<x> or ./mods/<x>. Skills
# and mod state are namespaced under the manifest name, and enabledPlugins and /plugin install use
# the entry name; a mismatch breaks both. A rename (am-bim-viewer -> am-model-viewer) must change both.
$market = [IO.File]::ReadAllText((Join-Path $Root '.claude-plugin/marketplace.json')) | ConvertFrom-Json
$splitManifests = @(); $modManifests = @(); $gameMods = 0
foreach ($kind in 'plugins', 'mods') {
    $base = Join-Path $Root $kind
    if (-not (Test-Path -LiteralPath $base)) { continue }
    foreach ($dir in @(Get-ChildItem -LiteralPath $base -Directory)) {
        $pj = Join-Path (Join-Path $dir.FullName '.claude-plugin') 'plugin.json'
        if (-not (Test-Path -LiteralPath $pj)) {
            if ($kind -eq 'mods') { $problems.Add("mods/$($dir.Name) : no .claude-plugin/plugin.json") }
            continue
        }
        if ($kind -eq 'plugins') { $splitManifests += $pj } else { $modManifests += $pj }
        $man = [IO.File]::ReadAllText($pj) | ConvertFrom-Json
        $entry = @($market.plugins | Where-Object { $_.source -is [string] -and ($_.source.TrimEnd('/') -eq "./$kind/$($dir.Name)") }) | Select-Object -First 1
        if (-not $entry) { $problems.Add("$kind/$($dir.Name) : no marketplace.json entry with source ./$kind/$($dir.Name)") }
        elseif ($entry.name -ne $man.name) { $problems.Add("$kind/$($dir.Name) : plugin.json name '$($man.name)' differs from marketplace entry name '$($entry.name)'") }
        # A game mod (a mods/<x>/game/ folder) runs only when the user starts it, to keep Rhino and
        # Revit fast: nothing that can run on its own (hooks, MCP servers, agents, skills that trigger).
        if ($kind -eq 'mods' -and (Test-Path -LiteralPath (Join-Path $dir.FullName 'game'))) {
            $gameMods++
            foreach ($sub in 'hooks', 'skills', 'agents') {
                if (Test-Path -LiteralPath (Join-Path $dir.FullName $sub)) { $problems.Add("mods/$($dir.Name) : game mod has a $sub/ folder (a game must run only when the user starts it)") }
            }
            foreach ($key in 'hooks', 'mcpServers', 'agents', 'skills') {
                if ($man.PSObject.Properties.Name -contains $key) { $problems.Add("mods/$($dir.Name) : game mod plugin.json declares '$key' (a game must run only when the user starts it)") }
            }
        }
    }
}
# The other side: a marketplace entry that points at a plugins/ or mods/ folder without a manifest
# (for example the old folder name after a rename).
foreach ($e in @($market.plugins)) {
    if (-not ($e.source -is [string])) { continue }
    $s = $e.source.TrimEnd('/')
    if ($s -match '^\./(plugins|mods)/[^/]+$') {
        $pj = Join-Path (Join-Path (Join-Path $Root $s.Substring(2)) '.claude-plugin') 'plugin.json'
        if (-not (Test-Path -LiteralPath $pj)) { $problems.Add("marketplace.json entry '$($e.name)' : $s/.claude-plugin/plugin.json is missing") }
    }
}
# Manifests for other AI tools. GitHub Copilot reads the root plugin.json before .claude-plugin/, and
# it does not install the "dependencies" of the meta plugin, so the root manifest must list every
# skill folder. The Claude hooks must stay out of it: Copilot denies a tool call when a hook fails.
$openManifests = 0
$rootPj = Join-Path $Root 'plugin.json'
if (-not (Test-Path -LiteralPath $rootPj)) { $problems.Add('plugin.json (root, for GitHub Copilot) is missing') }
else {
    $openManifests++
    $rm = [IO.File]::ReadAllText($rootPj) | ConvertFrom-Json
    if ($rm.name -ne 'archi-magic') { $problems.Add("root plugin.json name is '$($rm.name)', expected 'archi-magic'") }
    $listed = (@($rm.skills | ForEach-Object { "$_".Trim('/') } | Sort-Object) -join ', ')
    $wanted = (@($splitSkillRoots | ForEach-Object { 'plugins/' + $_.Parent.Name + '/skills' } | Sort-Object) -join ', ')
    if ($listed -ne $wanted) { $problems.Add("root plugin.json lists the skill folders '$listed', expected '$wanted'") }
    if ($rm.hooks -ne 'providers/vscode-copilot/hooks.json') { $problems.Add("root plugin.json hooks must be 'providers/vscode-copilot/hooks.json'; without it Copilot loads the Claude hooks") }
}
foreach ($sr in $splitSkillRoots) {
    $part = $sr.Parent
    $op = Join-Path $part.FullName 'plugin.json'
    if (-not (Test-Path -LiteralPath $op)) { $problems.Add("plugins/$($part.Name)/plugin.json (Agent Plugins manifest) is missing"); continue }
    $openManifests++
    $on = ([IO.File]::ReadAllText($op) | ConvertFrom-Json).name
    $cp = Join-Path $part.FullName '.claude-plugin/plugin.json'
    if (Test-Path -LiteralPath $cp) {
        $cn = ([IO.File]::ReadAllText($cp) | ConvertFrom-Json).name
        if ($on -ne $cn) { $problems.Add("plugins/$($part.Name)/plugin.json name '$on' differs from .claude-plugin name '$cn'") }
    }
}
Write-Host "Checked manifests for other AI tools: $openManifests"
# External dependency pins in marketplace.json (offline structural check; live upstream version/tag
# verification against GitHub runs in scripts/check-upstream.ps1).
. (Join-Path $PSScriptRoot 'lib/pinned-version.ps1')
$externalPins = 0
foreach ($e in @($market.plugins)) {
    $desc = if ($e.PSObject.Properties.Name -contains 'description') { [string]$e.description } else { '' }
    $lbl = Get-PinnedVersionLabel -Description $desc
    if ($e.source -is [string]) {
        if ($lbl.Found) {
            $problems.Add("marketplace.json entry '$($e.name)' : local plugin must not say 'Pinned to ...' in description")
        }
        continue
    }
    $externalPins++
    $sha = if ($e.source.PSObject.Properties.Name -contains 'sha') { [string]$e.source.sha } else { '' }
    if ($sha -notmatch '^[0-9a-f]{40}$') {
        $problems.Add("marketplace.json entry '$($e.name)' : external plugin source.sha must be a 40-char lowercase hex commit SHA")
    }
    if ($lbl.Found -and -not $lbl.Valid) {
        $problems.Add("marketplace.json entry '$($e.name)' : invalid pinned-version label '$($lbl.Raw)' (expected 'Pinned to v<semver>')")
    }
}

# Skill Python scripts (2026-10-26 session lessons):
#  - A Rhino script (it reads __rhino_doc__) must print every result as one RESULT_PREFIX line.
#    Rhino writes its own lines ("Creating meshes...") to run_python stdout, so a bare JSON print
#    does not parse.
#  - A file open must use "with". Revit-hosted IronPython keeps an unclosed handle until GC, and
#    the locked file blocked "git pull" on the user's checkout.
$pyChecked = 0
foreach ($d in $dirs) {
    foreach ($py in @(Get-ChildItem (Join-Path $d.FullName 'scripts') -Filter *.py -File -Recurse -ErrorAction SilentlyContinue |
                      Where-Object { $_.FullName.Substring($d.FullName.Length) -notmatch '[\\/](tests|node_modules)[\\/]' })) {
        $pyChecked++
        $rel = $d.Name + ($py.FullName.Substring($d.FullName.Length) -replace '\\', '/')
        $lines = @([IO.File]::ReadAllLines($py.FullName) | Where-Object { $_ -notmatch '^\s*#' })
        if (@($lines | Where-Object { $_ -match '__rhino_doc__' }).Count -gt 0) {
            if (@($lines | Where-Object { $_ -match '^RESULT_PREFIX = "AM_RESULT "\s*$' }).Count -ne 1) {
                $problems.Add("$rel : Rhino script must define RESULT_PREFIX = `"AM_RESULT `" once")
            }
            foreach ($l in @($lines | Where-Object { $_ -match '(^|[^\w.])print\(' -and $_ -notmatch 'print\(RESULT_PREFIX \+' })) {
                $problems.Add("$rel : Rhino script prints without RESULT_PREFIX: $($l.Trim())")
            }
        }
        foreach ($l in @($lines | Where-Object { $_ -match '(^|[^\w.])((io|codecs)\.)?open\(' -and $_ -notmatch '^\s*with\s' })) {
            $problems.Add("$rel : open() without 'with' (an unclosed handle locks the file in Revit): $($l.Trim())")
        }
    }
}

# Paths that leave a skill folder. An installed skill cannot read a file above its own folder, so such
# a link or path is broken for the user. Read: every *.md and scripts/**/*.py of each skill. Not read:
# tests, node_modules and .ps1 files (doctor.ps1 looks for an installed plugin on purpose).
# Each pattern runs on the full text of a file, so a path that a script splits over lines is found.
$linkRx = [regex]'\]\(([^)\s]+)\)'
# Folders of a skill, as code names them after the name of another skill.
$skillParts = '(scripts|recipes|references|assets|lib|data)'
$pathRules = @(
    @{ Rx = [regex]'plugins[\\/]+(core|revit|rhino)[\\/]+skills[\\/]+am-[a-z0-9-]+'; CodeOnly = $false; Message = 'names a repository path' }
    @{ Rx = [regex]'\.\.[\\/]+am-[a-z0-9-]+'; CodeOnly = $false; Message = 'reads the folder of another skill' }
    # "am-x" / part, or os.path.join(root, "am-x", "part"). A folder of this name in the temporary folder is good.
    @{ Rx = [regex]"[`"']am-[a-z0-9-]+[`"']\s*(/|,\s*[`"']$skillParts[`"'])"; CodeOnly = $true; Message = 'reads the folder of another skill' }
    # One quoted string that holds am-x/part. A docstring and a comment have no quote before it on the line.
    @{ Rx = [regex]"(?<![`"'])[`"'][^`"'\r\n]*?am-[a-z0-9-]+(/|\\{1,2})$skillParts\b"; CodeOnly = $true; Message = 'reads the folder of another skill' }
    @{ Rx = [regex]'["'']\.\.["'']\s*,\s*["'']am-[a-z0-9-]+["'']'; CodeOnly = $true; Message = 'reads the folder of another skill' }
)
# A fenced block, then a code span. A link in them is code, for example handlers[key](doc).
$fenceRx = [regex]'(?m)^[ \t]*(?<f>`{3,}|~{3,})[^`\r\n]*\r?$(?s:.*?)(?:^[ \t]*\k<f>[`~]*[ \t]*\r?$|\z)'
$inlineRx = [regex]'(?<!`)(?<q>`+)(?!`)[^\r\n]+?(?<!`)\k<q>(?!`)'
# Spaces of the same length, so that each index and line number stays.
$blank = [Text.RegularExpressions.MatchEvaluator] { param($m) $m.Value -replace '[^\r\n]', ' ' }
# A path into _shared/ that a page names between backquotes.
$codeSpanRx = [regex]'`[^`\r\n]+`'
$sharedPathRx = [regex]'(?<![A-Za-z0-9_-])_shared[\\/][^\s`"'']*'
function Add-PathProblem([string]$where, [string]$text, [int]$index, [string]$message) {
    $problems.Add("$where line $($text.Substring(0, $index).Split([char]10).Count) : $message")
}
$pathFiles = 0
foreach ($d in $dirs) {
    $skillFull = [IO.Path]::GetFullPath($d.FullName)
    $inside = $skillFull + [IO.Path]::DirectorySeparatorChar
    $files = @(Get-ChildItem -LiteralPath $d.FullName -Filter *.md -File -Recurse) +
             @(Get-ChildItem -LiteralPath (Join-Path $d.FullName 'scripts') -Filter *.py -File -Recurse -ErrorAction SilentlyContinue)
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($d.FullName.Length).TrimStart('\', '/') -replace '\\', '/'
        if ($rel -match '(^|/)(tests|node_modules)/') { continue }
        $pathFiles++
        $where = "$($d.Name) : $rel"
        $c = [IO.File]::ReadAllText($f.FullName)
        $isPage = $f.Extension -eq '.md'
        $prose = if ($isPage) { $inlineRx.Replace($fenceRx.Replace($c, $blank), $blank) }
        $targets = @(if ($isPage) { $linkRx.Matches($prose) | ForEach-Object { $_.Groups[1] } })
        foreach ($g in $targets) {
            $target = $g.Value
            # A URL, a part of the same page, or a placeholder is not a file.
            if ($target -match '^[A-Za-z][A-Za-z0-9+.-]+:' -or $target.StartsWith('#') -or $target.Contains('<')) { continue }
            $path = [Uri]::UnescapeDataString($target.Split('#')[0])
            $full = $null
            # PowerShell 7 accepts these characters in a path, so the test is here and not only in .NET.
            if ($path -notmatch '[|<>"*?]') { try { $full = [IO.Path]::GetFullPath([IO.Path]::Combine($f.DirectoryName, $path)) } catch { } }
            if (-not $full) {
                Add-PathProblem $where $c $g.Index "link target is not a path: $target"
            } elseif (-not ($full -eq $skillFull -or $full.StartsWith($inside, [StringComparison]::OrdinalIgnoreCase))) {
                Add-PathProblem $where $c $g.Index "link leaves the skill folder: $target"
            } elseif (-not (Test-Path -LiteralPath $full)) {
                Add-PathProblem $where $c $g.Index "link target is missing: $target"
            }
        }
        $spans = @(if ($isPage) { $codeSpanRx.Matches($c) })
        foreach ($span in $spans) {
            foreach ($m in $sharedPathRx.Matches($span.Value)) {
                $named = $m.Value.Split('#')[0].TrimEnd('.', ',', ';', ':')
                $path = $named -replace '\\', '/'
                if ($path -match '[<>*?|]') { continue }   # a placeholder or a pattern
                if (-not (Test-Path -LiteralPath (Join-Path $skillFull $path))) {
                    Add-PathProblem $where $c ($span.Index + $m.Index) "names a file that is not in the skill: $named"
                }
            }
        }
        foreach ($rule in $pathRules) {
            if ($rule.CodeOnly -and $isPage) { continue }
            foreach ($m in $rule.Rx.Matches($c)) {
                # The link rule above reads link targets.
                if (@($targets | Where-Object { $m.Index -ge $_.Index -and $m.Index -lt ($_.Index + $_.Length) }).Count) { continue }
                if ($rule.CodeOnly) {
                    # The last name in the match is the folder. The own name and a name that is not a skill are good.
                    $other = [regex]::Matches($m.Value, 'am-[a-z0-9-]+') | Select-Object -Last 1 -ExpandProperty Value
                    if ($other -eq $d.Name -or -not $seenSkills.ContainsKey($other)) { continue }
                }
                Add-PathProblem $where $c $m.Index "$($rule.Message): $($m.Value)"
            }
        }
    }
}

# Provider-neutral layer (providers/shared/): ARCHI-MAGIC.md carries copies of HOUSE-RULES.md and
# hooks/session-rules.md between marker lines (scripts/sync-house-rules.ps1 writes them), and
# skills-index.md is built from the SKILL.md frontmatter (scripts/build-skill-index.py).
$providerMd = Join-Path $Root 'providers/shared/ARCHI-MAGIC.md'
$providerChecked = 0
if (-not (Test-Path -LiteralPath $providerMd)) {
    $problems.Add('providers/shared/ARCHI-MAGIC.md is missing')
} else {
    $ptext = [IO.File]::ReadAllText($providerMd) -replace "`r`n", "`n"
    $rulesSrc = $rulesMd
    $pairs = @(, @('am-house-rules', $houseRules))
    if (Test-Path -LiteralPath $rulesSrc) { $pairs += , @('am-session-rules', ([IO.File]::ReadAllText($rulesSrc) -replace "`r`n", "`n").Trim()) }
    foreach ($p in $pairs) {
        $m = [regex]::Match($ptext, '(?s)<!-- ' + $p[0] + ':start -->\n(.*?)\n<!-- ' + $p[0] + ':end -->')
        if (-not $m.Success) { $problems.Add("providers/shared/ARCHI-MAGIC.md : no $($p[0]) block between markers") }
        elseif ($m.Groups[1].Value.Trim() -ne $p[1]) { $problems.Add("providers/shared/ARCHI-MAGIC.md : $($p[0]) block differs from its source (run scripts/sync-house-rules.ps1)") }
        else { $providerChecked++ }
    }
}
$indexScript = Join-Path $Root 'scripts/build-skill-index.py'
$indexNote = 'skipped (no Python 3 found)'
if (-not (Test-Path -LiteralPath $indexScript)) {
    $problems.Add('scripts/build-skill-index.py is missing')
} else {
    $pyCmd = $null
    foreach ($cand in @(@('py', '-3'), @('python3'), @('python'))) {
        if (-not (Get-Command $cand[0] -ErrorAction SilentlyContinue)) { continue }
        $pa = @($cand | Select-Object -Skip 1)
        try {
            $v = & $cand[0] @pa -c 'import sys; print(sys.version_info[0])' 2>$null
            if ($LASTEXITCODE -eq 0 -and (@($v) -join '').Trim() -eq '3') { $pyCmd = $cand; break }
        } catch { }
    }
    if ($pyCmd) {
        $pa = @($pyCmd | Select-Object -Skip 1)
        $idxOut = & $pyCmd[0] @pa $indexScript --check --root $Root 2>&1
        if ($LASTEXITCODE -ne 0) { $problems.Add("providers/shared/skills-index.md is stale: $((@($idxOut) -join ' ').Trim())") }
        $indexNote = 'current'
    }
}

Write-Host ("Checked {0} skill folder(s): {1}" -f $dirs.Count, (($dirs | ForEach-Object Name) -join ', '))
Write-Host ("Checked trigger phrases: {0} unique, {1} shared by two or more skills" -f $triggerOwners.Count, $dupTriggers)
Write-Host ("Checked design tokens: {0} page template(s) in sync" -f $designOk)
Write-Host ("Checked skill Python scripts: {0}" -f $pyChecked)
Write-Host ("Checked paths that leave a skill folder: {0} file(s)" -f $pathFiles)
Write-Host ("Checked private terms: {0}" -f $(if (-not $denyFound) { 'no local deny list' } else { "$($denyTerms.Count) pattern(s) from the local deny list in $denyScanned skill file(s)" }))
Write-Host ("Checked provider layer: {0} ARCHI-MAGIC.md block(s) in sync; skills index {1}" -f $providerChecked, $indexNote)
Write-Host ("Checked shared files: {0} of {1} copies in sync" -f $sharedOk, $sharedAll.Count)
Write-Host ("Checked split plugin manifests: {0}; rules hook in {1} hooks.json" -f $splitManifests.Count, $rulesOwners.Count)
Write-Host ("Checked mod manifests: {0} (name equals the marketplace entry name); game mods with nothing that runs on its own: {1}" -f $modManifests.Count, $gameMods)
Write-Host ("Checked SessionStart rules hook: {0}" -f $(if (Test-Path -LiteralPath $rulesMd) { "$(@(([IO.File]::ReadAllText($rulesMd) -replace "`r`n", "`n").Trim() -split "`n").Count) line(s)" } else { 'missing' }))
Write-Host ("Checked external dependency pins: {0}" -f $externalPins)
if ($problems.Count -gt 0) {
    Write-Host "FAIL: $($problems.Count) problem(s)"
    $problems | ForEach-Object { Write-Host "  - $_" }
    exit 1
}
Write-Host 'PASS'
exit 0
