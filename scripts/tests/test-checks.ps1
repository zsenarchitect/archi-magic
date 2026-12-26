<#
.SYNOPSIS
  Mutation table for the repo checks (rule: a guard never seen failing is not a guard). Each case
  copies the repo to a temp folder, applies one change, and runs the check there with -Root:
    - every "break" case must turn the check red (exit non-zero, expected message),
    - every "legitimate" case must stay green on the split layout
      (docs/plans/2026-10-24-plugin-split.md: core, revit and rhino plugins, meta at the root).
  Never touches this checkout. Needs no network.

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-checks.ps1
  Exit 0 = every case behaves as expected.
#>
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Base = Join-Path ([IO.Path]::GetTempPath()) ("am-checks-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Cases = 0
$utf8 = New-Object Text.UTF8Encoding $false
# Isolate every case from a real local deny list (%LOCALAPPDATA%\archi-magic\private-terms.txt):
# the child checks inherit this path, which never exists. The deny list cases pass -PrivateTerms.
$savedTermsEnv = $env:ARCHI_MAGIC_PRIVATE_TERMS
$env:ARCHI_MAGIC_PRIVATE_TERMS = Join-Path $Base 'no-such-private-terms.txt'

function New-Tree([string]$name) {
    $t = Join-Path $Base $name
    # Copy the tracked layout only; skip git data, dependencies and agent worktrees.
    & robocopy $Repo $t /E /NFL /NDL /NJH /NJS /NP /XD .git node_modules .claude | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE) for $name" }
    return $t
}
function Invoke-Check([string]$script, [string]$root, [string[]]$extra = @()) {
    $ErrorActionPreference = 'Continue'   # a child that writes to stderr gives a failed case, not a stop
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root "scripts\$script") @extra 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}
# Counts of manifests in a copied tree. The expected numbers in the cases come from here, so a new
# valid mod or plugin in the repo keeps the table green (issue #360). Same rules as the checks:
# a mod or plugin counts when its folder has .claude-plugin/plugin.json; a game mod has a game/ folder.
function Get-TreeCounts([string]$root) {
    $mods = @(Get-ChildItem (Join-Path $root 'mods') -Directory -ErrorAction SilentlyContinue | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName '.claude-plugin\plugin.json') })
    $plugins = @(Get-ChildItem (Join-Path $root 'plugins') -Directory -ErrorAction SilentlyContinue | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName '.claude-plugin\plugin.json') })
    $game = @($mods | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'game') })
    # check-version-bump counts the root manifest, every mod and every plugin.
    return @{ Mods = $mods.Count; Plugins = $plugins.Count; Game = $game.Count; All = 1 + $mods.Count + $plugins.Count }
}
# The game mod that break cases 5d and 5e change: the first mod (by folder name) in the copied tree
# with a game/ folder and a manifest, the same rule as check-skills. No fixed folder name, so a
# renamed or replaced game mod keeps the cases working (issue #360).
function Get-GameMod([string]$root) {
    $g = @(Get-ChildItem (Join-Path $root 'mods') -Directory -ErrorAction SilentlyContinue |
        Where-Object { (Test-Path -LiteralPath (Join-Path $_.FullName 'game')) -and (Test-Path -LiteralPath (Join-Path $_.FullName '.claude-plugin\plugin.json')) } |
        Sort-Object Name)
    if ($g.Count -eq 0) { throw "No game mod in $root\mods (a mods/* folder with game/ and .claude-plugin/plugin.json). Break cases 5d and 5e need one." }
    return $g[0].Name
}
function Expect([string]$name, $r, [bool]$wantRed, [string]$pattern) {
    $script:Cases++
    $red = $r.Code -ne 0
    $ok = ($red -eq $wantRed) -and ($r.Out -match $pattern)
    if ($ok) { Write-Host ("PASS {0} ({1})" -f $name, $(if ($red) { 'red' } else { 'green' })) }
    else { $script:Fail++; Write-Host ("FAIL {0} : exit {1}, want {2} and /{3}/`n{4}" -f $name, $r.Code, $(if ($wantRed) { 'red' } else { 'green' }), $pattern, $r.Out) }
}
function Expect-Part([string]$name, [bool]$cond) {
    $script:Cases++
    if ($cond) { Write-Host ("PASS shared parts: {0}" -f $name) }
    else { $script:Fail++; Write-Host ("FAIL shared parts: {0}" -f $name) }
}
# A moved skill changes its path in providers/shared/skills-index.md, so the index of the copied tree
# must be rebuilt after a move (the maintainer runs scripts/build-skill-index.py after a move).
function Update-SkillIndex([string]$root) {
    foreach ($cand in @(@('py', '-3'), @('python3'), @('python'))) {
        if (-not (Get-Command $cand[0] -ErrorAction SilentlyContinue)) { continue }
        $pa = @($cand | Select-Object -Skip 1)
        $v = & $cand[0] @pa -c 'import sys; print(sys.version_info[0])' 2>$null
        if ($LASTEXITCODE -eq 0 -and (@($v) -join '').Trim() -eq '3') {
            & $cand[0] @pa (Join-Path $root 'scripts\build-skill-index.py') --root $root | Out-Null
            return
        }
    }
}
function Set-Text([string]$path, [string]$text) {
    $d = Split-Path -Parent $path; if (-not (Test-Path $d)) { New-Item -ItemType Directory -Force $d | Out-Null }
    [IO.File]::WriteAllText($path, $text, $utf8)
}
function Add-MarketEntry([string]$root, [string]$name, [string]$source) {
    $p = Join-Path $root '.claude-plugin\marketplace.json'
    $m = [IO.File]::ReadAllText($p) | ConvertFrom-Json
    $m.plugins = @($m.plugins) + @([pscustomobject]@{ name = $name; source = $source; description = 'test' })
    Set-Text $p ($m | ConvertTo-Json -Depth 10)
}
function Add-LinesBeforeHouseRules([string]$path, [int]$count) {
    $lines = [IO.File]::ReadAllLines($path)
    $idx = 0
    foreach ($l in $lines) { if ($l.StartsWith('## House rules')) { break }; $idx++ }
    if ($idx -ge $lines.Count) { throw "no house rules marker in $path" }
    $pad = @('Filler line for the size cap test.') * $count
    # Keep the one blank line before the house rules (issue #261): the filler
    # goes before that blank line, so the line count grows by $count only.
    $headEnd = $idx - 1
    if ($idx -gt 0 -and $lines[$idx - 1] -eq '') { $headEnd = $idx - 2 }
    $head = @()
    if ($headEnd -ge 0) { $head = @($lines[0..$headEnd]) }
    Set-Text $path (($head + $pad + @('') + @($lines[$idx..($lines.Count - 1)])) -join "`r`n")
}

try {
    New-Item -ItemType Directory -Force $Base | Out-Null

    # 0. Control: the unchanged tree is green for every check.
    $t = New-Tree 'control'
    $n = Get-TreeCounts $t
    Expect 'control: check-skills green' (Invoke-Check 'check-skills.ps1' $t) $false ('(?s)Checked mod manifests: {0} .*game mods with nothing that runs on its own: {1}\s.*PASS' -f $n.Mods, $n.Game)
    Expect 'control: check-version-bump green' (Invoke-Check 'check-version-bump.ps1' $t) $false ('PASS: no pinned versions \({0} plugin manifest' -f $n.All)

    # 0b. Legitimate: a new valid mod and a new valid game mod, each with a marketplace entry, keep the
    # checks green with no change to this table. The counts rise by exactly what is added here (#360).
    $t = New-Tree 'newmod'
    Set-Text (Join-Path $t 'mods\am-test-extra\.claude-plugin\plugin.json') '{ "name": "am-test-extra" }'
    Add-MarketEntry $t 'am-test-extra' './mods/am-test-extra'
    Set-Text (Join-Path $t 'mods\am-test-extra-game\.claude-plugin\plugin.json') '{ "name": "am-test-extra-game" }'
    Set-Text (Join-Path $t 'mods\am-test-extra-game\game\index.html') '<!doctype html>'
    Add-MarketEntry $t 'am-test-extra-game' './mods/am-test-extra-game'
    Expect 'legitimate: new mod + new game mod -> check-skills green, counts +2 / +1' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false ('(?s)Checked mod manifests: {0} .*game mods with nothing that runs on its own: {1}\s.*PASS' -f ($n.Mods + 2), ($n.Game + 1))
    Expect 'legitimate: new mod + new game mod -> check-version-bump green, count +2' (Invoke-Check 'check-version-bump.ps1' $t) $false ('PASS: no pinned versions \({0} plugin manifest' -f ($n.All + 2))
    Expect 'control: sync-house-rules green' (Invoke-Check 'sync-house-rules.ps1' $t) $false 'unchanged'

    # 1. Break: a shared-file copy drifts from its source.
    $t = New-Tree 'm1'
    Add-Content -LiteralPath (Join-Path $t 'plugins\core\skills\am-model-viewer\viewer\viewer-core.mjs') -Value '// drift'
    Expect 'break: shared copy drifted -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'viewer-core\.mjs : differs'

    # 2. Break: a shared-file copy is missing.
    $t = New-Tree 'm2'
    Remove-Item -LiteralPath (Join-Path $t 'plugins\core\skills\am-model-viewer\viewer\demo.json')
    Expect 'break: shared copy missing -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'demo\.json : shared-file copy is missing'

    # c1. Break: a loader copy drifts from its source.
    $t = New-Tree 'mc1'
    Add-Content -LiteralPath (Join-Path $t 'plugins\revit\skills\am-area-report\tests\test_script_loader.py') -Value '# drift'
    Expect 'break: loader copy drifted -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'test_script_loader\.py : differs'

    # c2. Break: the transfer_units copy is missing.
    $t = New-Tree 'mc2'
    Remove-Item -LiteralPath (Join-Path $t 'plugins\revit\skills\am-rhino2revit\scripts\transfer_units.py')
    Expect 'break: transfer_units copy missing -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'transfer_units\.py : shared-file copy is missing'

    # c3. Legitimate: sync-shared-files fixes a drifted copy, then the check is green.
    $t = New-Tree 'mc3'
    Add-Content -LiteralPath (Join-Path $t 'plugins\revit\skills\am-area-report\tests\test_script_loader.py') -Value '# drift'
    $r = Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)
    Expect 'legitimate: sync-shared-files runs green' $r $false 'updated'
    Expect 'legitimate: check-skills green after sync' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'PASS'

    # p. Shared parts: folders below shared/ that a skill holds in <skill>/_shared/. Each tree adds
    # its own part to the list in its copy of shared-files.ps1.
    $partSkill = 'plugins/core/skills/am-research'
    function New-PartTree([string]$name, [string]$part = 'apps/demo') {
        $t = New-Tree $name
        Set-Text (Join-Path $t 'shared\apps\demo\card.md') "# demo card`n"
        Add-Content -LiteralPath (Join-Path $t 'scripts\lib\shared-files.ps1') -Value "`$AmSharedParts['$partSkill'] = @('$part')"
        return $t
    }

    $t = New-PartTree 'p1'
    $sd = Join-Path $t 'plugins\core\skills\am-research'
    $copy = Join-Path $sd '_shared\apps\demo\card.md'
    Expect 'legitimate: sync writes a shared part' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false 'updated   .*_shared/apps/demo/card\.md'
    Expect 'legitimate: shared part synced -> check-skills green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'PASS'

    $src = Join-Path $t 'shared\apps\demo\card.md'
    [IO.File]::WriteAllBytes($copy, ([byte[]](0xEF, 0xBB, 0xBF) + [IO.File]::ReadAllBytes($src)))
    Expect 'break: part copy gets a BOM -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true '_shared/apps/demo/card\.md : differs'
    Set-Text $copy "# Demo card`n"
    Expect 'break: part copy changes only the case of a letter -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true '_shared/apps/demo/card\.md : differs'
    Set-Text $copy "# demo card`r`n"
    Expect 'legitimate: part copy with other line endings -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'PASS'

    Add-Content -LiteralPath $copy -Value 'drift'
    Expect 'break: part copy changed -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true '_shared/apps/demo/card\.md : differs from shared/apps/demo/card\.md \(edit shared/apps/demo/card\.md, then run scripts/sync-shared-files\.ps1\)'
    Remove-Item -LiteralPath $copy
    Expect 'break: part copy removed -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true '_shared/apps/demo/card\.md : shared-file copy is missing'

    $old = Join-Path $sd '_shared\old.md'
    Set-Text $old 'by hand'
    Set-Text (Join-Path $sd '_shared\gone\deep\x.md') 'by hand'
    Copy-Item -LiteralPath (Join-Path $t 'shared\apps\demo\card.md') -Destination $copy   # a cache beside a listed file stays
    Set-Text (Join-Path $sd '_shared\apps\demo\__pycache__\x.pyc') 'cache'
    $mdBefore = [IO.File]::ReadAllText((Join-Path $sd 'SKILL.md'))
    Expect 'break: file added to _shared by hand -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true '_shared/old\.md : not on the shared parts list \(add it to \$AmSharedParts in scripts/lib/shared-files\.ps1, or run scripts/sync-shared-files\.ps1 to remove it\)'
    Expect 'legitimate: sync removes the file added by hand' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false 'removed   .*_shared/old\.md'
    Expect-Part 'old file and empty folders are gone, the listed copy stays' ((-not (Test-Path -LiteralPath $old)) -and (-not (Test-Path -LiteralPath (Join-Path $sd '_shared\gone'))) -and (Test-Path -LiteralPath $copy))
    Expect-Part 'SKILL.md is unchanged' ([IO.File]::ReadAllText((Join-Path $sd 'SKILL.md')) -ceq $mdBefore)
    Expect-Part '__pycache__ in _shared survives a sync' (Test-Path -LiteralPath (Join-Path $sd '_shared\apps\demo\__pycache__\x.pyc'))
    Expect 'legitimate: __pycache__ in _shared stays green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'PASS'
    Remove-Item -Recurse -Force (Join-Path $sd '_shared\apps\demo\__pycache__')

    # The part leaves the list: the copy goes away, the source and the rest of the skill stay.
    Add-Content -LiteralPath (Join-Path $t 'scripts\lib\shared-files.ps1') -Value "`$AmSharedParts.Remove('$partSkill')"
    $count = @(Get-ChildItem $t -Recurse -File -Force).Count
    Expect 'legitimate: part removed from the list -> sync removes the copy' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false 'removed   .*_shared/apps/demo/card\.md'
    Expect-Part 'only that one file is gone' ((-not (Test-Path -LiteralPath $copy)) -and (@(Get-ChildItem $t -Recurse -File -Force).Count -eq ($count - 1)))

    # A missing part is an error, and sync keeps the copy that is there.
    $t = New-PartTree 'p2'
    $copy = Join-Path $t 'plugins\core\skills\am-research\_shared\apps\demo\card.md'
    Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t) | Out-Null
    Remove-Item -Recurse -Force (Join-Path $t 'shared\apps\demo')
    Expect 'break: listed part does not exist -> sync exits 1' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $true 'MISSING SOURCE shared/apps/demo'
    Expect 'break: listed part does not exist -> check red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'shared/apps/demo : shared-file source is missing'
    Expect-Part 'the copy of a missing part stays' (Test-Path -LiteralPath $copy)

    # A junction in or above _shared must never take a write or a delete out of the skill.
    $t = New-PartTree 'p3'
    $sd = Join-Path $t 'plugins\core\skills\am-research'
    $out = Join-Path $Base 'p3-outside'
    $keep = Join-Path $out 'keep.md'
    Set-Text $keep 'keep'
    New-Item -ItemType Directory -Force (Join-Path $sd '_shared') | Out-Null
    $junction = Join-Path $sd '_shared\apps'
    New-Item -ItemType Junction -Path $junction -Target $out | Out-Null
    Expect 'break: junction in _shared -> check red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true '_shared/apps : not on the shared parts list'
    Expect 'legitimate: sync removes a junction before it writes' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false '(?s)removed   [^\r\n]*_shared/apps\r?\n.*updated   [^\r\n]*_shared/apps/demo/card\.md'
    $real = Get-Item -LiteralPath $junction -Force -ErrorAction SilentlyContinue
    Expect-Part 'junction replaced by a real folder, its target is untouched' ($real -and -not $real.LinkType -and (Test-Path -LiteralPath $keep) -and (@(Get-ChildItem $out -Recurse -Force).Count -eq 1))

    Remove-Item -Recurse -Force (Join-Path $sd '_shared') -ErrorAction SilentlyContinue
    $junction = Join-Path $sd '_shared'
    New-Item -ItemType Junction -Path $junction -Target $out | Out-Null
    Expect 'break: _shared is a junction -> sync refuses' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $true 'LINK IN PATH .*_shared/apps/demo/card\.md'
    Expect-Part '_shared junction: nothing written or deleted outside' ((Test-Path -LiteralPath $keep) -and (@(Get-ChildItem $out -Recurse -Force).Count -eq 1))
    Expect 'break: _shared is a junction -> check red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'a link or junction is in the path'
    [IO.Directory]::Delete($junction)

    # A list entry has one spelling. A bad entry stops sync and check before any file changes. A good
    # part on another skill has work to do (a changed copy and an old file), so a late stop shows.
    $t = New-PartTree 'p4'
    $lib = Join-Path $t 'scripts\lib\shared-files.ps1'
    $sd = Join-Path $t 'plugins\core\skills\am-research'
    Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t) | Out-Null
    $libText = [IO.File]::ReadAllText($lib)
    function Get-TreeState([string]$root) {
        return (@(Get-ChildItem -LiteralPath $root -Recurse -Force | Where-Object { $_.FullName -notmatch '__pycache__' } |
            ForEach-Object { '{0}|{1}|{2}' -f $_.FullName, $_.Length, $(if ($_.PSIsContainer) { 0 } else { $_.LastWriteTimeUtc.Ticks }) }) -join "`n")
    }
    $other = 'plugins/core/skills/am-are'
    $badEntries = @(
        @($other, './apps/demo'), @($other, 'apps\demo'), @($other, '../scripts'), @($other, 'apps//demo'),
        @($other, 'apps/demo/'), @($other, '/apps/demo'), @($other, 'apps/./demo'), @($other, ''),
        @("$other/", 'apps/demo'), @('plugins\core\skills\am-are', 'apps/demo'), @('plugins/core/skills/..', 'apps/demo'),
        @('plugins/core/skills/no-such-skill', 'apps/demo'), @('plugins/core/skills/AM-ARE', 'apps/demo')
    )
    foreach ($e in $badEntries) {
        Set-Text $lib ($libText + "`r`n`$AmSharedParts['$($e[0])'] = @('$($e[1])')`r`n")
        Set-Text (Join-Path $sd '_shared\apps\demo\card.md') 'drift'
        Set-Text (Join-Path $sd '_shared\old.md') 'by hand'
        $before = Get-TreeState $t
        $want = 'shared-files\.ps1 : bad entry.*' + [regex]::Escape("'$($e[0])'")
        $label = "'$($e[0])' = '$($e[1])'"
        Expect "break: bad entry $label -> sync exits 1" (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $true $want
        Expect-Part "bad entry $label : sync changes no file" ((Get-TreeState $t) -ceq $before)
        Expect "break: bad entry $label -> check red" (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true $want
    }

    Set-Text $lib ($libText + "`r`n`$AmSharedFiles += @{ Source = 'README.md'; Copy = '$other/_shared/x.md' }`r`n")
    Expect 'break: list entry that writes into _shared -> check red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'shared-files\.ps1 : bad entry in \$AmSharedFiles'

    # A part spelled with another case is missing, as on the file system of CI.
    Set-Text $lib ($libText + "`r`n`$AmSharedParts['$other'] = @('apps/Demo')`r`n")
    Expect 'break: part with the wrong case -> sync exits 1' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $true 'MISSING SOURCE shared/apps/Demo'

    # A rename of only the case of a source file or folder gives a copy with the new case.
    $t = New-PartTree 'p5' 'apps'
    $sd = Join-Path $t 'plugins\core\skills\am-research'
    function Get-SharedNames { return @(Get-ChildItem -LiteralPath (Join-Path $sd '_shared') -Recurse -Force | ForEach-Object { $_.FullName.Substring($sd.Length + 1).Replace('\', '/') }) }
    Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t) | Out-Null
    [IO.File]::Move((Join-Path $t 'shared\apps\demo\card.md'), (Join-Path $t 'shared\apps\demo\Card.md'))
    Expect 'break: source file renamed by case only -> check red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true '_shared/apps/demo/card\.md : not on the shared parts list'
    Expect 'legitimate: sync after a case-only file rename' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false 'updated   [^\r\n]*_shared/apps/demo/Card\.md'
    Expect-Part 'the copy has the new file name on disk' ((Get-SharedNames) -ccontains '_shared/apps/demo/Card.md')
    [IO.Directory]::Move((Join-Path $t 'shared\apps\demo'), (Join-Path $t 'shared\apps\tmp'))
    [IO.Directory]::Move((Join-Path $t 'shared\apps\tmp'), (Join-Path $t 'shared\apps\Demo'))
    Expect 'legitimate: sync after a case-only folder rename' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false 'updated   [^\r\n]*_shared/apps/Demo/Card\.md'
    Expect-Part 'the copy has the new folder name on disk' ((Get-SharedNames) -ccontains '_shared/apps/Demo/Card.md')
    Expect 'legitimate: check-skills green after the renames' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'PASS'

    # Cloud-synced folders often set ReadOnly. Sync still removes and writes.
    $t = New-PartTree 'p6'
    $sd = Join-Path $t 'plugins\core\skills\am-research'
    $copy = Join-Path $sd '_shared\apps\demo\card.md'
    Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t) | Out-Null
    function Set-ReadOnly([string]$path) { $i = Get-Item -LiteralPath $path -Force; $i.Attributes = $i.Attributes -bor [IO.FileAttributes]::ReadOnly }
    $ro = Join-Path $sd '_shared\ro.md'
    Set-Text $ro 'by hand'
    Set-ReadOnly $ro
    Expect 'legitimate: sync removes a read-only file' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false 'removed   [^\r\n]*_shared/ro\.md'
    Expect-Part 'the read-only file is gone' (-not (Test-Path -LiteralPath $ro))
    if (Test-Path -LiteralPath $ro) { Remove-Item -LiteralPath $ro -Force }
    $roDir = Join-Path $sd '_shared\ro-empty'
    New-Item -ItemType Directory -Force $roDir | Out-Null
    Set-ReadOnly $roDir
    Expect 'legitimate: sync removes a read-only empty folder' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false 'unchanged [^\r\n]*_shared/apps/demo/card\.md'
    Expect-Part 'the read-only empty folder is gone' (-not (Test-Path -LiteralPath $roDir))
    if (Test-Path -LiteralPath $roDir) { [IO.File]::SetAttributes($roDir, [IO.FileAttributes]::Directory); [IO.Directory]::Delete($roDir) }
    Set-Text $copy 'drift'
    Set-ReadOnly $copy
    Expect 'legitimate: sync writes over a read-only copy' (Invoke-Check 'sync-shared-files.ps1' $t @('-Root', $t)) $false 'updated   [^\r\n]*_shared/apps/demo/card\.md'

    # Small checkouts for the sync script alone: one listed file and one part. They cost much less
    # than a copy of the repo.
    function New-SmallTree([string]$dir) {   # not a New-Tree copy
        foreach ($rel in 'scripts/sync-shared-files.ps1', 'scripts/lib/shared-files.ps1') {
            Set-Small (Join-Path $dir $rel) ([IO.File]::ReadAllText((Join-Path $Repo $rel)))
        }
        Set-Small (Join-Path $dir 'shared/apps/demo/card.md') 'card'
        Set-Small (Join-Path $dir 'plugins/core/skills/am-research/SKILL.md') 'skill'
        Add-Content -LiteralPath (Join-Path $dir 'scripts/lib/shared-files.ps1') -Value @(
            "`$AmSharedParts.Clear()"   # the skills on the list of the repo are not in this tree
            "`$AmSharedFiles = @(@{ Source = 'shared/apps/demo/card.md'; Copy = 'plugins/core/skills/am-research/references/one.md' })"
            "`$AmSharedParts['plugins/core/skills/am-research'] = @('apps/demo')")
        return $dir
    }
    # .NET calls: [ ] in a folder name must stay literal.
    function Set-Small([string]$path, [string]$text) {
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path)) | Out-Null
        [IO.File]::WriteAllText($path, $text, $utf8)
    }
    function Invoke-Sync([string]$tree) { return Invoke-Check 'sync-shared-files.ps1' $tree @('-Root', $tree) }
    function Get-FileText([string]$dir) {
        return (@([IO.Directory]::GetFiles($dir, '*', 'AllDirectories') | Sort-Object | ForEach-Object { '{0}|{1}' -f $_, [IO.File]::ReadAllText($_) }) -join "`n")
    }
    $skill = 'plugins/core/skills/am-research'

    # A relative -Root means the PowerShell location, also when the process started somewhere else.
    $a = New-SmallTree (Join-Path $Base 'r1-a')
    $b = New-SmallTree (Join-Path $Base 'r1-b')
    Set-Small (Join-Path $a "$skill/references/one.md") 'A old'
    Set-Small (Join-Path $b 'shared/apps/demo/card.md') 'card B'
    $before = Get-FileText $a
    Push-Location -LiteralPath $a
    $ErrorActionPreference = 'Continue'
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '$b'; & '.\scripts\sync-shared-files.ps1' -Root .; exit `$LASTEXITCODE" 2>&1 | Out-String
    $r = @{ Code = $LASTEXITCODE; Out = $out }
    $ErrorActionPreference = 'Stop'
    Pop-Location
    Expect 'legitimate: sync with a relative -Root' $r $false 'updated   '
    Expect-Part 'relative -Root: no file in the other checkout changed' ((Get-FileText $a) -ceq $before)
    Expect-Part 'relative -Root: the checkout at the location has its copies' ([IO.File]::Exists((Join-Path $b "$skill/_shared/apps/demo/card.md")) -and [IO.File]::Exists((Join-Path $b "$skill/references/one.md")))

    # [ ] in the folder name: the sibling that the wildcard matches stays as it is.
    $br = New-SmallTree (Join-Path $Base 'r2/repo[1]')
    $sib = New-SmallTree (Join-Path $Base 'r2/repo1')
    Add-Content -LiteralPath (Join-Path $sib 'scripts/lib/shared-files.ps1') -Value "`$AmSharedFiles += @{ Source = 'shared/apps/demo/card.md'; Copy = '$skill/references/two.md' }"
    $sibEmpty = Join-Path $sib "$skill/_shared/empty"
    [IO.Directory]::CreateDirectory($sibEmpty) | Out-Null
    Set-Small (Join-Path $br "$skill/_shared/gone/x.md") 'old'
    Set-Small (Join-Path $br 'shared/apps/demo/card.md') 'card br'
    Expect 'legitimate: sync in a folder with [ ]' (Invoke-Sync $br) $false 'removed   [^\r\n]*_shared/gone/x\.md'
    Expect-Part '[ ]: the own empty folder is gone and the own copy has the own text' ((-not [IO.Directory]::Exists((Join-Path $br "$skill/_shared/gone"))) -and [IO.File]::ReadAllText((Join-Path $br "$skill/references/one.md")) -ceq 'card br')
    Expect-Part '[ ]: the sibling folder is untouched' ([IO.Directory]::Exists($sibEmpty))
    Expect-Part '[ ]: the own list is used, not the list of the sibling' (-not [IO.File]::Exists((Join-Path $br "$skill/references/two.md")))

    # A Python cache must not keep an old folder: after a case-only rename, or when a folder became a file.
    $t = New-SmallTree (Join-Path $Base 'r3')
    Add-Content -LiteralPath (Join-Path $t 'scripts/lib/shared-files.ps1') -Value "`$AmSharedParts['$skill'] = @('apps')"
    Invoke-Sync $t | Out-Null
    $shared = Join-Path $t "$skill/_shared/apps"
    Set-Small (Join-Path $shared 'demo/__pycache__/x.pyc') 'cache'
    [IO.Directory]::Move((Join-Path $t 'shared/apps/demo'), (Join-Path $t 'shared/apps/tmp'))
    [IO.Directory]::Move((Join-Path $t 'shared/apps/tmp'), (Join-Path $t 'shared/apps/Demo'))
    Set-Small (Join-Path $t 'scripts/lib/shared-files.ps1') (([IO.File]::ReadAllText((Join-Path $t 'scripts/lib/shared-files.ps1'))) + "`$AmSharedFiles[0].Source = 'shared/apps/Demo/card.md'`r`n")
    Expect 'legitimate: sync after a folder rename with a cache left' (Invoke-Sync $t) $false 'updated   [^\r\n]*_shared/apps/Demo/card\.md'
    Expect-Part 'cache: the folder has the new name' (@([IO.Directory]::GetDirectories($shared) | ForEach-Object { [IO.Path]::GetFileName($_) }) -ccontains 'Demo')
    Set-Small (Join-Path $shared 'Demo/__pycache__/x.pyc') 'cache'
    [IO.Directory]::Delete((Join-Path $t 'shared/apps/Demo'), $true)
    Set-Small (Join-Path $t 'shared/apps/Demo') 'now a file'
    Set-Small (Join-Path $t 'scripts/lib/shared-files.ps1') (([IO.File]::ReadAllText((Join-Path $t 'scripts/lib/shared-files.ps1'))) + "`$AmSharedFiles[0].Source = 'shared/apps/Demo'`r`n")
    Expect 'legitimate: sync when a part folder became a file, with a cache left' (Invoke-Sync $t) $false 'updated   [^\r\n]*_shared/apps/Demo\b'
    Expect-Part 'cache: the folder is now the file' ([IO.File]::Exists((Join-Path $shared 'Demo')))

    # Hidden and ReadOnly on a listed copy and on an old file.
    $t = New-SmallTree (Join-Path $Base 'r4')
    Invoke-Sync $t | Out-Null
    $copy = Join-Path $t "$skill/_shared/apps/demo/card.md"
    $old = Join-Path $t "$skill/_shared/old.md"
    [IO.File]::WriteAllText($copy, 'drift')
    Set-Small $old 'old'
    foreach ($f in $copy, $old) { [IO.File]::SetAttributes($f, [IO.FileAttributes]'Hidden, ReadOnly') }
    Expect 'legitimate: sync writes over a hidden copy' (Invoke-Sync $t) $false 'updated   [^\r\n]*_shared/apps/demo/card\.md'
    Expect-Part 'hidden: the copy is written and the old file is gone' ([IO.File]::ReadAllText($copy) -ceq 'card' -and -not [IO.File]::Exists($old))

    # A part spelled with another case is missing, and its old copies stay.
    $t = New-SmallTree (Join-Path $Base 'r5')
    Invoke-Sync $t | Out-Null
    Add-Content -LiteralPath (Join-Path $t 'scripts/lib/shared-files.ps1') -Value "`$AmSharedParts['$skill'] = @('apps/Demo')"
    Expect 'break: part with a case error -> sync exits 1' (Invoke-Sync $t) $true 'MISSING SOURCE shared/apps/Demo'
    Expect-Part 'case error: the old copy stays' ([IO.File]::Exists((Join-Path $t "$skill/_shared/apps/demo/card.md")))

    # A removal and a write that fail: one line each, exit 1, and the other work is done.
    $t = New-SmallTree (Join-Path $Base 'r6')
    $outside = Join-Path $Base 'r6-outside'
    Set-Small (Join-Path $outside 'keep.md') 'keep'
    $locked = Join-Path $t "$skill/_shared/locked"
    [IO.Directory]::CreateDirectory((Join-Path $t "$skill/_shared")) | Out-Null
    New-Item -ItemType Junction -Path $locked -Target $outside | Out-Null
    [IO.File]::SetAttributes($locked, ([IO.File]::GetAttributes($locked) -bor [IO.FileAttributes]::ReadOnly))
    Set-Small (Join-Path $t "$skill/_shared/old.md") 'old'
    Set-Small (Join-Path $t "$skill/references/one.md/inside.txt") 'the copy path is a folder'
    $r = Invoke-Sync $t
    Expect 'break: a junction that cannot be removed -> one line, exit 1' $r $true '(?m)^FAILED [^\r\n]*_shared/locked : \S'
    Expect 'break: a copy path that is a folder -> one line, exit 1' $r $true '(?m)^FAILED [^\r\n]*references/one\.md : \S'
    Expect-Part 'failures: the other old file is gone and the other copy is written' ((-not [IO.File]::Exists((Join-Path $t "$skill/_shared/old.md"))) -and [IO.File]::Exists((Join-Path $t "$skill/_shared/apps/demo/card.md")))
    Expect-Part 'failures: the link keeps its attribute and its target' ([IO.Directory]::Exists($locked) -and ([IO.File]::GetAttributes($locked) -band [IO.FileAttributes]::ReadOnly) -and [IO.File]::Exists((Join-Path $outside 'keep.md')))
    if ([IO.Directory]::Exists($locked)) { [IO.File]::SetAttributes($locked, [IO.FileAttributes]::Directory); [IO.Directory]::Delete($locked) }

    # A bad file entry, or an entry that is not ASCII, stops the sync before any file changes.
    $t = New-SmallTree (Join-Path $Base 'r7')
    Invoke-Sync $t | Out-Null
    $lib = Join-Path $t 'scripts/lib/shared-files.ps1'
    $libText = [IO.File]::ReadAllText($lib)
    Set-Small (Join-Path $t "$skill/references/one.md") 'drift'
    Set-Small (Join-Path $t "$skill/_shared/old.md") 'old'
    $good = 'shared/apps/demo/card.md'; $to = "$skill/references/two.md"
    foreach ($e in @(
            @("./$good", $to), @('shared\apps\demo\card.md', $to), @('../card.md', $to), @('C:/card.md', $to), @('/card.md', $to),
            @($good, "$skill/references/../two.md"), @($good, "$skill/_shared/two.md"), @($good, '//server/share/two.md'),
            @($good, "$skill/_shared./apps/demo/card.md"), @($good, "$skill/_shared"))) {
        Set-Small $lib ($libText + "`r`n`$AmSharedFiles += @{ Source = '$($e[0])'; Copy = '$($e[1])' }`r`n")
        $before = Get-FileText $t
        Expect "break: bad file entry '$($e[0])' to '$($e[1])' -> sync exits 1" (Invoke-Sync $t) $true 'bad entry in \$AmSharedFiles'
        Expect-Part "bad file entry '$($e[0])' to '$($e[1])': no file changed" ((Get-FileText $t) -ceq $before)
    }
    # UTF-8 without a BOM, as an editor writes it: Windows PowerShell 5.1 reads it as other letters.
    $accent = [string][char]0xE9
    foreach ($add in @("`$AmSharedParts['$skill'] = @('apps/d${accent}mo')", "`$AmSharedFiles += @{ Source = '$good'; Copy = '$skill/references/${accent}.md' }")) {
        Set-Small $lib ($libText + "`r`n$add`r`n")
        $before = Get-FileText $t
        Expect 'break: list entry that is not ASCII -> sync exits 1' (Invoke-Sync $t) $true 'bad entry.*not ASCII'
        Expect-Part 'not ASCII: no file changed, the old copy stays' ((Get-FileText $t) -ceq $before)
    }

    # A folder in _shared that cannot be listed: one line, and the other work is done.
    $t = New-SmallTree (Join-Path $Base 'r8')
    Invoke-Sync $t | Out-Null
    $denied = Join-Path $t "$skill/_shared/denied"
    Set-Small (Join-Path $denied 'x.md') 'x'
    Set-Small (Join-Path $t "$skill/_shared/old.md") 'old'
    Set-Small (Join-Path $t "$skill/references/one.md") 'drift'
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    try {
        & icacls.exe $denied /deny "*${sid}:(RD)" | Out-Null
        $r = Invoke-Sync $t
    } finally { & icacls.exe $denied /remove:d "*$sid" | Out-Null }
    Expect 'break: folder that cannot be listed -> exit 1' $r $true '(?m)^FAILED [^\r\n]*_shared/denied : \S'
    Expect-Part 'denied folder: one FAILED line only' ([regex]::Matches($r.Out, '(?m)^FAILED ').Count -eq 1)
    Expect-Part 'denied folder: the old file is gone, the copy is written, the folder stays' ((-not [IO.File]::Exists((Join-Path $t "$skill/_shared/old.md"))) -and [IO.File]::ReadAllText((Join-Path $t "$skill/references/one.md")) -ceq 'card' -and [IO.File]::Exists((Join-Path $denied 'x.md')))

    # A skills folder that cannot be listed: one line, and the other work is done.
    $t = New-SmallTree (Join-Path $Base 'r9')
    Invoke-Sync $t | Out-Null
    $denied = Join-Path $t 'plugins/revit/skills'
    Set-Small (Join-Path $denied 'am-x/_shared/old.md') 'old'
    Set-Small (Join-Path $t "$skill/references/one.md") 'drift'
    try {
        & icacls.exe $denied /deny "*${sid}:(RD)" | Out-Null
        $r = Invoke-Sync $t
    } finally { & icacls.exe $denied /remove:d "*$sid" | Out-Null }
    Expect 'break: skills folder that cannot be listed -> exit 1' $r $true '(?m)^FAILED plugins/revit/skills : \S'
    Expect-Part 'denied skills folder: one FAILED line only' ([regex]::Matches($r.Out, '(?m)^FAILED ').Count -eq 1)
    Expect-Part 'denied skills folder: the other copy is written' ([IO.File]::ReadAllText((Join-Path $t "$skill/references/one.md")) -ceq 'card')

    # 3. Break: a skill names another with the old namespace.
    $t = New-Tree 'm3'
    $md = Join-Path $t 'plugins\core\skills\am-grill-me\SKILL.md'
    Set-Text $md (([IO.File]::ReadAllText($md)) -replace 'Call the Skill tool with "am-grilling"', 'Call the Skill tool with "archi-magic:am-grilling"')
    Expect 'break: archi-magic:am- reference -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "names a skill as 'archi-magic:am-"

    # 4. Break: the rules hook in two hooks.json files.
    $t = New-Tree 'm4'
    Copy-Item (Join-Path $t 'plugins\core\hooks') (Join-Path $t 'plugins\revit\hooks') -Recurse
    Expect 'break: rules hook twice -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'it must be in exactly one'

    # 5. Break: split manifest name differs from its marketplace entry.
    $t = New-Tree 'm5'
    Set-Text (Join-Path $t 'plugins\core\.claude-plugin\plugin.json') '{ "name": "archi-magic-kore" }'
    Expect 'break: manifest name != entry name -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "differs from marketplace entry name 'archi-magic-core'"

    # 5b. Break: a mod manifest keeps the old name after a rename (mods/* is checked too).
    $t = New-Tree 'm5b'
    $pj = Join-Path $t 'mods\am-model-viewer\.claude-plugin\plugin.json'
    Set-Text $pj (([IO.File]::ReadAllText($pj)) -replace '"name": "am-model-viewer"', '"name": "am-bim-viewer"')
    Expect 'break: mod manifest name != entry name -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "mods/am-model-viewer : plugin\.json name 'am-bim-viewer' differs from marketplace entry name 'am-model-viewer'"

    # 5c. Break: a marketplace entry still points at the old mod folder.
    $t = New-Tree 'm5c'
    $mp = Join-Path $t '.claude-plugin\marketplace.json'
    Set-Text $mp (([IO.File]::ReadAllText($mp)) -replace '"\./mods/am-model-viewer"', '"./mods/am-bim-viewer"')
    Expect 'break: entry source folder missing -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "entry 'am-model-viewer' : \./mods/am-bim-viewer/\.claude-plugin/plugin\.json is missing"

    # 5d. Break: a game mod gets a hooks/ folder (a game must run only when the user starts it).
    $t = New-Tree 'm5d'
    $gm = Get-GameMod $t
    Set-Text (Join-Path $t "mods\$gm\hooks\hooks.json") '{ "hooks": {} }'
    Expect "break: game mod hooks/ folder ($gm) -> red" (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true ('mods/{0} : game mod has a hooks/ folder' -f [regex]::Escape($gm))

    # 5e. Break: a game mod manifest declares hooks.
    $t = New-Tree 'm5e'
    $gm = Get-GameMod $t
    $pj = Join-Path $t "mods\$gm\.claude-plugin\plugin.json"
    $man = [IO.File]::ReadAllText($pj) | ConvertFrom-Json
    $man | Add-Member -NotePropertyName hooks -NotePropertyValue './hooks/hooks.json' -Force
    Set-Text $pj ($man | ConvertTo-Json -Depth 10)
    Expect "break: game mod manifest declares hooks ($gm) -> red" (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true ("mods/{0} : game mod plugin\.json declares 'hooks'" -f [regex]::Escape($gm))

    # 5f. Break: descriptions that other AI tools drop or cut (Agent Skills limits).
    foreach ($bad in @(
            @{ Name = 'over 1024 characters'; Text = ('word ' * 210).Trim(); Want = 'max is 1024' },
            @{ Name = 'colon and space'; Text = 'Interview the user: one question at a time.'; Want = 'colon and a space' },
            @{ Name = 'space and hash'; Text = 'Interview the user, see issue #1.'; Want = 'space and a # sign' })) {
        $t = New-Tree ('m5f' + $script:Cases)
        $md = Join-Path $t 'plugins\core\skills\am-grilling\SKILL.md'
        Set-Text $md ([regex]::Replace([IO.File]::ReadAllText($md), '(?m)^description:[^\r\n]*', ('description: ' + $bad.Text)))
        Expect "break: description $($bad.Name) -> red" (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true $bad.Want
    }

    # 5g. Legitimate: exactly 1024 characters, with a colon and a hash that YAML accepts.
    $t = New-Tree 'm5g'
    $md = Join-Path $t 'plugins\core\skills\am-grilling\SKILL.md'
    $okText = 'See https://example.com/a#b at 10:30. '
    $okText = $okText + ('x' * (1024 - $okText.Length))
    Set-Text $md ([regex]::Replace([IO.File]::ReadAllText($md), '(?m)^description:[^\r\n]*', ('description: ' + $okText)))
    Update-SkillIndex $t
    Expect 'legitimate: description of 1024 characters -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'PASS'

    # 5h. Break: the Copilot manifest misses a skill folder, or loses its hooks entry.
    $t = New-Tree 'm5h'
    $pj = Join-Path $t 'plugin.json'
    $orig = [IO.File]::ReadAllText($pj)
    Set-Text $pj ($orig -replace ',\s*"plugins/rhino/skills/"', '')
    Expect 'break: root plugin.json misses a skill folder -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'root plugin.json lists the skill folders'
    Set-Text $pj ($orig -replace 'providers/vscode-copilot/hooks.json', 'hooks/hooks.json')
    Expect 'break: root plugin.json uses the Claude hooks -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'Copilot loads the Claude hooks'

    # 5i. Break: an Agent Plugins manifest with another name, and one with a pinned version.
    $t = New-Tree 'm5i'
    $pj = Join-Path $t 'plugins\rhino\plugin.json'
    $orig = [IO.File]::ReadAllText($pj)
    Set-Text $pj ($orig -replace '"archi-magic-rhino"', '"archi-magic-rino"')
    Expect 'break: Agent Plugins name differs -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "differs from \.claude-plugin name 'archi-magic-rhino'"
    Set-Text $pj ($orig -replace '"name":', '"version": "1.0.0", "name":')
    Expect 'break: Agent Plugins manifest pins a version -> red' (Invoke-Check 'check-version-bump.ps1' $t) $true 'pins "version"'

    # 6. Break: a root skills/ folder comes back (the meta holds no skills).
    $t = New-Tree 'm6'
    New-Item -ItemType Directory -Force (Join-Path $t 'skills') | Out-Null
    Copy-Item (Join-Path $t 'plugins\core\skills\am-grilling') (Join-Path $t 'skills\am-grilling') -Recurse
    Expect 'break: root skills/ folder -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'root skills/ exists'

    # 6b. Break: one skill in two split plugins.
    $t = New-Tree 'm6b'
    Copy-Item (Join-Path $t 'plugins\core\skills\am-grilling') (Join-Path $t 'plugins\rhino\skills\am-grilling') -Recurse
    Expect 'break: skill in two plugins -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'skill exists in two places'

    # 6c. Legitimate: a skill moves from one plugin to another.
    $t = New-Tree 'm6c'
    Move-Item (Join-Path $t 'plugins\core\skills\am-grilling') (Join-Path $t 'plugins\rhino\skills\am-grilling')
    Update-SkillIndex $t
    Expect 'legitimate: one skill moved between plugins -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false ('(?s)Checked split plugin manifests: {0}; .*PASS' -f $n.Plugins)

    # b1. Break: a skill over 300 lines without house rules. am-grilling is 80 lines
    # (35 without the tail), so 266 filler lines before the house rules make 301.
    $t = New-Tree 'mb1'
    Add-LinesBeforeHouseRules (Join-Path $t 'plugins\core\skills\am-grilling\SKILL.md') 266
    Expect 'break: skill over 300 lines -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'lines without house rules; max is 300'

    # b2/b3. Legitimate then break: a moved skill at exactly 300 lines stays green; one more
    # line turns it red. am-rhino-layer-cleanup is 86 lines (41 without the tail).
    $t = New-Tree 'mb2'
    $md = Join-Path $t 'plugins\rhino\skills\am-rhino-layer-cleanup\SKILL.md'
    # Pad to exactly 300 body lines. The check counts all lines minus the house-rules tail,
    # whose length it reads from HOUSE-RULES.md in the test tree.
    $tailLines = @(([IO.File]::ReadAllText((Join-Path $t 'HOUSE-RULES.md')) -replace "`r`n", "`n").Trim() -split "`n").Count
    $padMb2 = 300 - (@(([IO.File]::ReadAllText($md) -replace "`r`n", "`n").TrimEnd() -split "`n").Count - $tailLines)
    if ($padMb2 -le 0) { throw "test setup: the copied am-rhino-layer-cleanup SKILL.md already has $((300 - $padMb2)) body lines (need fewer than 300 to pad up to 300)" }
    Add-LinesBeforeHouseRules $md $padMb2
    Update-SkillIndex $t
    Expect 'legitimate: skill at 300 lines -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'PASS'
    Add-LinesBeforeHouseRules $md 1
    Expect 'break: skill at 301 lines -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'lines without house rules; max is 300'

    # b3a. Break: a SKILL.md over the 70000-byte limit (issue #471). Filler lines are 36 bytes each,
    # so 2200 lines make about 79 KB. Then legitimate: a file just under the limit stays green.
    $t = New-Tree 'mb3a'
    Add-LinesBeforeHouseRules (Join-Path $t 'plugins\core\skills\am-grilling\SKILL.md') 2200
    Expect 'break: huge SKILL.md -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'byte SKILL.md limit; move detail to references/'

    # b4. Break: a root agents/ folder comes back (agents live in plugins/core/agents/).
    $t = New-Tree 'mb4'
    New-Item -ItemType Directory -Force (Join-Path $t 'agents') | Out-Null
    Expect 'break: root agents/ folder -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'root agents/ exists'

    # b5. Break: the root hooks.json runs a non-guard hook (the meta holds only the guard).
    $t = New-Tree 'mb5'
    $mh = Join-Path $t 'hooks\hooks.json'
    Set-Text $mh (([IO.File]::ReadAllText($mh)) -replace 'guard\.ps1', 'session-rules.ps1')
    Expect 'break: root non-guard hook -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'root hooks/hooks.json runs a non-guard hook'

    # 7. Break: a split plugin pins a version.
    $t = New-Tree 'm7'
    Set-Text (Join-Path $t 'plugins\core\.claude-plugin\plugin.json') '{ "name": "archi-magic-core", "version": "1.0.0" }'
    Expect 'break: split manifest pins version -> red' (Invoke-Check 'check-version-bump.ps1' $t) $true 'pins "version"'

    # 8. Break: sync-house-rules finds no SKILL.md (a wrong layout must not pass silently).
    $t = New-Tree 'm8'
    Remove-Item -Recurse -Force (Join-Path $t 'plugins') -ErrorAction SilentlyContinue
    Expect 'break: sync-house-rules zero matches -> red' (Invoke-Check 'sync-house-rules.ps1' $t) $true 'no SKILL.md found'

    # 8a. Legitimate: sync-house-rules updates the split skills.
    $t = New-Tree 'm8a'
    Expect 'legitimate: sync-house-rules updates plugins skill -> green' (Invoke-Check 'sync-house-rules.ps1' $t) $false 'unchanged am-revit-api-docs'

    # 8a2. Break: no blank line before the house rules (issue #261).
    # sync-house-rules writes exactly one blank line there, so the check must
    # turn red on a SKILL.md that sync would rewrite. The skill is the first
    # core skill with the marker, picked at run time.
    $t = New-Tree 'm8a2'
    $blankSkill = $null
    foreach ($d in @(Get-ChildItem (Join-Path $t 'plugins\core\skills') -Directory | Sort-Object Name)) {
        $md = Join-Path $d.FullName 'SKILL.md'
        if ((Test-Path -LiteralPath $md) -and ([IO.File]::ReadAllText($md) -match '## House rules')) { $blankSkill = $d.Name; break }
    }
    if (-not $blankSkill) { throw 'test setup: no core skill with a house rules marker' }
    $md = Join-Path $t "plugins\core\skills\$blankSkill\SKILL.md"
    $mdText = ([IO.File]::ReadAllText($md)) -replace "`r`n", "`n"
    if ($mdText -notmatch "`n`n## House rules") { throw "test setup: $blankSkill has no blank line before the house rules to remove" }
    Set-Text $md ($mdText -replace "`n`n## House rules", "`n## House rules")
    Expect "break: no blank line before the house rules ($blankSkill) -> red" (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true ("{0} : house rules differ" -f [regex]::Escape($blankSkill))

    # 8b. Break: a Rhino script prints bare JSON (Rhino noise lines make it unparseable).
    $t = New-Tree 'm8b'
    $py = Join-Path $t 'plugins\rhino\skills\am-rhino-model-health\scripts\rhino_health.py'
    Set-Text $py (([IO.File]::ReadAllText($py)) -replace 'print\(RESULT_PREFIX \+ json\.dumps\(main', 'print(json.dumps(main')
    Expect 'break: Rhino print without prefix -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'prints without RESULT_PREFIX'

    # 8c. Break: a Rhino script loses its RESULT_PREFIX constant.
    $t = New-Tree 'm8c'
    $py = Join-Path $t 'plugins\rhino\skills\am-rhino-area-report\scripts\rhino_area_report.py'
    Set-Text $py (([IO.File]::ReadAllText($py)) -replace 'RESULT_PREFIX = "AM_RESULT "', 'RESULT_PREFIX = "RESULT "')
    Expect 'break: wrong RESULT_PREFIX -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'must define RESULT_PREFIX'

    # 8d. Break: a skill script opens a file outside "with" (locks the file in Revit).
    $t = New-Tree 'm8d'
    $py = Join-Path $t 'plugins\revit\skills\am-safe-change\scripts\read_elements.py'
    Set-Text $py (([IO.File]::ReadAllText($py)) -replace 'with io\.open\(path, "r", encoding="utf-8-sig"\) as f:', 'f = io.open(path, "r", encoding="utf-8-sig")
    if True:')
    Expect 'break: open() without with -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "open\(\) without 'with'"

    # 8e. Legitimate: a comment that mentions print( and open( stays green.
    $t = New-Tree 'm8e'
    $py = Join-Path $t 'plugins\rhino\skills\am-rhino-model-health\scripts\rhino_health.py'
    Add-Content -LiteralPath $py -Value '# Never print(json.dumps(x)) or f = open(p) here.'
    Expect 'legitimate: comment mentions print/open -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'Checked skill Python scripts: [1-9]'

    # 8f-8k. Local private-terms deny list (issue #261). One tree; the cases run in order.
    $t = New-Tree 'm8f'
    $terms = Join-Path $Base 'private-terms.txt'
    Set-Text $terms "# test deny list`r`n`r`nzz\s+private\s+family\s+q7`r`n"
    Expect 'legitimate: no deny list -> green, no change' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'Checked private terms: no local deny list'
    Expect 'legitimate: deny list, no match -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t, '-PrivateTerms', $terms)) $false 'Checked private terms: 1 pattern\(s\) from the local deny list in [1-9]'
    # A script default value (the case from #261), in a file type the old sensitivity scan skips.
    Set-Text (Join-Path $t 'plugins\core\skills\am-grilling\scripts\defaults.txt') "first line`r`nFAMILY = `"ZZ Private Family Q7`"`r`n"
    $r = Invoke-Check 'check-skills.ps1' $t @('-Root', $t, '-PrivateTerms', $terms)
    Expect 'break: deny list term in a skill file -> red' $r $true 'am-grilling : scripts/defaults\.txt line 2 matches private term on deny list line 3'
    $script:Cases++
    if ($r.Out -match '(?i)private family') { $script:Fail++; Write-Host "FAIL break: deny list output must not show the term`n$($r.Out)" }
    else { Write-Host 'PASS break: deny list output does not show the term' }
    $env:ARCHI_MAGIC_PRIVATE_TERMS = $terms
    Expect 'break: deny list from ARCHI_MAGIC_PRIVATE_TERMS -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'matches private term on deny list line 3'
    $env:ARCHI_MAGIC_PRIVATE_TERMS = Join-Path $Base 'no-such-private-terms.txt'
    Set-Text $terms "zz(unclosed`r`n"
    Expect 'break: deny list line is not a regex -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t, '-PrivateTerms', $terms)) $true 'deny list line 1 is not a valid regular expression'
    Set-Text $terms "# comment`r`nq*`r`n"
    Expect 'break: deny list line matches empty text -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t, '-PrivateTerms', $terms)) $true 'deny list line 2 matches empty text'

    # 9. Legitimate: the split layout stays green for every check, with three split
    # plugin manifests (core, revit, rhino) and the rules hook in exactly one hooks.json.
    $t = New-Tree 'split'
    $splitCounts = Get-TreeCounts $t
    Expect 'legitimate: split layout -> check-skills green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false ('Checked split plugin manifests: {0}; rules hook in 1 hooks.json\s+Checked mod manifests: {1} ' -f $splitCounts.Plugins, $n.Mods)
    Expect 'legitimate: split layout -> check-version-bump green' (Invoke-Check 'check-version-bump.ps1' $t) $false ('PASS: no pinned versions \({0} plugin manifest' -f $splitCounts.All)
    Expect 'legitimate: split layout -> sync-house-rules green' (Invoke-Check 'sync-house-rules.ps1' $t) $false 'unchanged'

# Provider layer (providers/shared): a stale index and a drifted rules block must turn the check red.
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $t = New-Tree 'mp1'
        $ix = Join-Path $t 'providers\shared\skills-index.md'
        Set-Text $ix (([IO.File]::ReadAllText($ix)) + "| `am-fake` | Not a real skill. | `skills/am-fake/SKILL.md` |`n")
        Expect 'break: skills index stale -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'skills-index\.md is stale'
    }
    $t = New-Tree 'mp2'
    $am = Join-Path $t 'providers\shared\ARCHI-MAGIC.md'
    Set-Text $am (([IO.File]::ReadAllText($am) -replace "`r`n", "`n").Replace('Text that comes from the model', 'Text that came from the model'))
    Expect 'break: ARCHI-MAGIC.md rules block drifts -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'am-house-rules block differs'

    # External dependency pin structural guards (offline).
    $t = New-Tree 'mp3'
    $mp = Join-Path $t '.claude-plugin\marketplace.json'
    Set-Text $mp (([IO.File]::ReadAllText($mp)) -replace 'Pinned to v(\d+\.\d+\.\d+)', 'Pinned to $1')
    Expect 'break: malformed pinned-version label -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'invalid pinned-version label'

    $t = New-Tree 'mp4'
    $mp = Join-Path $t '.claude-plugin\marketplace.json'
    Set-Text $mp (([IO.File]::ReadAllText($mp)) -replace '"sha": "[0-9a-f]{40}"', '"sha": "abc"')
    Expect 'break: non-40-hex external sha -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true '40-char lowercase hex commit SHA'

    $t = New-Tree 'mp5'
    $mp = Join-Path $t '.claude-plugin\marketplace.json'
    Set-Text $mp (([IO.File]::ReadAllText($mp)) -replace 'Also installs superpowers and frontend-design\.', 'Also installs superpowers and frontend-design. Pinned to v1.0.0.')
    Expect 'break: local plugin has Pinned to label -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "local plugin must not say 'Pinned to"

    # x1. Break: a path that leaves the skill folder (an installed skill cannot read above it). One tree;
    # each case has its own file or line, so one run of the check proves every rule.
    $t = New-Tree 'mx1'
    $sd = Join-Path $t 'plugins\core\skills\am-research'
    Set-Text (Join-Path $t 'plugins\core\skills\am-grilling\x-link.md') "[x](../am-research/SKILL.md)`n"
    Set-Text (Join-Path $sd 'x-missing.md') "[x](references/none.md)`n"
    Set-Text (Join-Path $sd 'x-repo.md') "Run plugins/core/skills/am-doctor/scripts/time_log.py now.`n"
    Set-Text (Join-Path $sd 'x-sibling.md') "Run `"<skill dir>\..\am-doctor\scripts\x.ps1`".`n"
    Set-Text (Join-Path $sd 'scripts\lib\x.py') ("a = Path(__file__).parents[2] / `"am-doctor`" / `"scripts`"`n" + "b = os.path.join(root, `"am-doctor`", `"scripts`")`n")
    Set-Text (Join-Path $sd 'x-back.md') "Run plugins\core\skills\am-doctor\scripts\time_log.py now.`n"
    Set-Text (Join-Path $sd 'x-bad.md') "[x](a|b)`n"
    Set-Text (Join-Path $sd 'x-part.md') "text`nRead ``_shared/apps/none/card.md`` first.`n"
    Set-Text (Join-Path $sd 'scripts\lib\y.py') (@(
        'a = os.path.join(root, "am-doctor", "assets")', 'b = os.path.join(root, "am-doctor", "lib")',
        'c = os.path.join(root, "am-doctor", "data")', 'd = root + "am-doctor/scripts/x.py"',
        'e = "../x/am-doctor\\scripts\\x.py"', 'f = os.path.join(here, "..", "am-doctor")') -join "`n")
    Set-Text (Join-Path $sd 'x-after.md') "``````text`n[x](y)`n```````n``a[0](b)`` then [x](references/none.md)`n"
    Set-Text (Join-Path $sd 'scripts\lib\z.py') "a = `"am-research: run am-doctor/scripts/x.py`"`n"
    Set-Text (Join-Path $sd 'scripts\rhino\x_rhino.py') "doc = __rhino_doc__`nprint(1)`n"
    $r = Invoke-Check 'check-skills.ps1' $t @('-Root', $t)
    Expect 'break: link to another skill folder -> red' $r $true 'x-link\.md line 1 : link leaves the skill folder'
    Expect 'break: link target does not exist -> red' $r $true 'x-missing\.md line 1 : link target is missing'
    Expect 'break: repository path in a skill page -> red' $r $true 'x-repo\.md line 1 : names a repository path'
    Expect 'break: Path() into another skill -> red' $r $true 'scripts/lib/x\.py line 1 : reads the folder of another skill'
    Expect 'break: os.path.join into another skill -> red' $r $true 'scripts/lib/x\.py line 2 : reads the folder of another skill'
    Expect 'break: sibling folder in the text -> red' $r $true 'x-sibling\.md line 1 : reads the folder of another skill'
    Expect 'break: link after a fenced block and a code span -> red, same line number' $r $true 'x-after\.md line 4 : link target is missing: references/none\.md'
    Expect-Part 'code: the link text in a fence or a span is not a link' ($r.Out -notmatch 'x-after\.md line 2|x-after\.md line 4 : link target is missing: b\b')
    Expect 'break: own name first, then another skill in one string -> red' $r $true 'scripts/lib/z\.py line 1 : reads the folder of another skill'
    Expect 'break: repository path with backslashes -> red' $r $true 'x-back\.md line 1 : names a repository path'
    Expect 'break: _shared path in code text that is not in the skill -> red' $r $true 'x-part\.md line 2 : names a file that is not in the skill: _shared/apps/none/card\.md'
    Expect 'break: link target that is not a path -> one problem line' $r $true 'x-bad\.md line 1 : link target is not a path'
    $line = 0
    foreach ($form in 'assets folder', 'lib folder', 'data folder', 'string with /scripts', 'string with \scripts', '".." and a skill name') {
        $line++
        Expect "break: $form of another skill in code -> red" $r $true "scripts/lib/y\.py line $line : reads the folder of another skill"
    }
    Expect 'break: Rhino print in a scripts subfolder -> red' $r $true 'scripts/rhino/x_rhino\.py : Rhino script prints without RESULT_PREFIX'

    # x2. Legitimate: text that looks like a path but stays inside, and a test folder, which is not scanned.
    $t = New-Tree 'mx2'
    $sd = Join-Path $t 'plugins\core\skills\am-research'
    Set-Text (Join-Path $sd 'x-ok.md') "[x](https://example.com) [x](#part) Use am-doctor. The folders are plugins/*/skills/.`n"
    Set-Text (Join-Path $sd 'scripts\lib\x.py') "`"`"`"See am-doctor/scripts/time_log.py for the reason.`"`"`"`na = os.path.join(tempdir, `"am-doctor`")`n"
    Set-Text (Join-Path $sd 'x y.md') "text`n"
    Set-Text (Join-Path $sd 'x-space.md') "[x](x%20y.md)`n"
    # The own name and a name that is not a skill are not the folder of another skill.
    Set-Text (Join-Path $sd 'scripts\lib\own.py') (@('a = Path(tempfile.gettempdir()) / "am-research" / "out.html"',
        'b = Path(tempfile.gettempdir()) / "am-research-cache" / name', 'p = argparse.ArgumentParser(prog="am-research/scripts/x.py")') -join "`n")
    Set-Text (Join-Path $sd 'x-code.md') (@('Call ``handlers[key](doc)`` with ``[A-Z](-\d+)``.', '``````text', '[x](y)', '``````', '~~~', '[x](z)', '~~~') -join "`n")
    Set-Text (Join-Path $t 'plugins\revit\skills\am-safe-change\x-anchor.md') "See ``_shared/thinking/scope.md#one-place`` and ``_shared/apps/revit/card.md, then stop``.`n"
    Set-Text (Join-Path $t 'plugins\revit\skills\am-safe-change\x-part.md') "Read ``_shared/apps/revit/card.md``. Then ``<skill dir>\_shared\apps\revit\card.md``.`n"
    Set-Text (Join-Path $sd 'tests\x.md') "[x](../am-research/SKILL.md) plugins/core/skills/am-doctor`n"
    Expect 'legitimate: paths inside the skill folder -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'PASS'

    # A relative -Root means the PowerShell location, also when the process started somewhere else.
    Push-Location -LiteralPath $Base
    $ErrorActionPreference = 'Continue'
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '$t'; & '.\scripts\check-skills.ps1' -Root .; exit `$LASTEXITCODE" 2>&1 | Out-String
    $r = @{ Code = $LASTEXITCODE; Out = $out }
    $ErrorActionPreference = 'Stop'
    Pop-Location
    Expect 'legitimate: check-skills with a relative -Root -> green' $r $false 'PASS'
} finally {
    $env:ARCHI_MAGIC_PRIVATE_TERMS = $savedTermsEnv
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Base
}

# Weekly report decision (issue #252): pure function, no network, no temp tree.
. (Join-Path $Repo 'scripts\lib\weekly-report.ps1')
$tbl = "| Plugin | Pinned | Upstream now | Status |`n|---|---|---|---|`n| alpha | 1111111 | 1111111 | up to date |`n| beta | 2222222 | 2222222 | up to date |"
function New-WeeklyReport([string]$table, [string]$tag, [string]$date, [int]$att = 0) {
    $h = if ($att -gt 0) { "**$att item(s) need attention.**" } else { 'Nothing needs attention this week.' }
    return "# Weekly archi-magic check`n`n$h`n`n## Drift checks`n- PASS: in sync.`n`n## Pinned dependencies`n$table`n`n## pyRevit`n- Latest release: $tag ($date). Setup installs the latest release.`n"
}
function Expect-Action([string]$name, [string]$want, [int]$att, [string]$new, [string]$last) {
    $script:Cases++
    $got = Get-WeeklyReportAction -Attention $att -NewReport $new -LastReport $last
    if ($got -eq $want) { Write-Host ("PASS weekly decide: {0} ({1})" -f $name, $got) }
    else { $script:Fail++; Write-Host ("FAIL weekly decide: {0} : got {1}, want {2}" -f $name, $got, $want) }
}
$base = New-WeeklyReport $tbl 'v7.1.0' '11/15/2026 20:09:37'
Expect-Action 'clean, same table and release' 'summary' 0 $base $base
Expect-Action 'clean, only the date changed' 'summary' 0 (New-WeeklyReport $tbl 'v7.1.0' '12/01/2026 08:00:00') $base
Expect-Action 'clean, CRLF line ends only' 'summary' 0 ($base -replace "`n", "`r`n") $base
Expect-Action 'attention, same table and release' 'comment' 2 (New-WeeklyReport $tbl 'v7.1.0' '11/15/2026 20:09:37' 2) $base
Expect-Action 'attention, no last report' 'comment' 1 $base ''
Expect-Action 'clean, pinned table changed' 'comment' 0 (New-WeeklyReport ($tbl -replace '2222222 \| 2222222', '2222222 | 3333333') 'v7.1.0' '11/15/2026 20:09:37') $base
Expect-Action 'clean, new pyRevit release' 'comment' 0 (New-WeeklyReport $tbl 'v7.2.0' '12/20/2026 08:00:00') $base
Expect-Action 'clean, pyRevit read failed' 'comment' 0 ($base -replace '- Latest release:[^\r\n]*', '- UNVERIFIED: could not read the latest pyRevit release.') $base
Expect-Action 'clean, no last report (no baseline)' 'summary' 0 $base ''
Expect-Action 'clean, last report is null' 'summary' 0 $base $null
$script:Cases++
if ((Get-WeeklyReportKey $base) -notmatch '11/15') { Write-Host 'PASS weekly key: no date in the compare key' }
else { $script:Fail++; Write-Host 'FAIL weekly key: the date is part of the compare key' }

# Pinned-version label parser and comparator (pure functions, no network).
. (Join-Path $Repo 'scripts\lib\pinned-version.ps1')
function Expect-Pin([string]$name, [bool]$cond, [string]$detail = '') {
    $script:Cases++
    if ($cond) { Write-Host ("PASS pin check: {0}" -f $name) }
    else { $script:Fail++; Write-Host ("FAIL pin check: {0} {1}" -f $name, $detail) }
}
$shaA = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
$shaB = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'
$l1 = Get-PinnedVersionLabel 'General skills. Pinned to v7.0.2.'
Expect-Pin 'parse valid label' ($l1.Found -and $l1.Valid -and $l1.Version -eq '7.0.2')
$l2 = Get-PinnedVersionLabel 'No pin text here.'
Expect-Pin 'parse absent label' ((-not $l2.Found) -and $l2.Valid)
$l3 = Get-PinnedVersionLabel 'Bad format. Pinned to 7.0.2.'
Expect-Pin 'reject label without v' ($l3.Found -and (-not $l3.Valid))
$c1 = Compare-PinnedVersionLabel -LabelVersion '7.0.2' -PinnedSha $shaA -ManifestVersion '7.0.2' -TagSha $shaA
Expect-Pin 'match manifest and tag' ($c1.Status -eq 'match')
$c2 = Compare-PinnedVersionLabel -LabelVersion '7.0.2' -PinnedSha $shaA -ManifestVersion '7.0.3' -TagSha $shaA
Expect-Pin 'mismatch drifted manifest' ($c2.Status -eq 'mismatch')
$c3 = Compare-PinnedVersionLabel -LabelVersion '7.0.2' -PinnedSha $shaA -ManifestVersion '7.0.2' -TagSha $shaB
Expect-Pin 'mismatch drifted tag sha' ($c3.Status -eq 'mismatch')
$c4 = Compare-PinnedVersionLabel -LabelVersion '1.1.0' -PinnedSha $shaA -ManifestVersion '1.1.0'
Expect-Pin 'match subdir manifest only' ($c4.Status -eq 'match')
$c5 = Compare-PinnedVersionLabel -LabelVersion '7.0.2' -PinnedSha $shaA
Expect-Pin 'unverified when upstream unavailable' ($c5.Status -eq 'unverified')

Write-Host ("{0} case(s), {1} failed" -f $script:Cases, $script:Fail)
if ($script:Cases -eq 0) { Write-Host 'FAIL: no cases ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
