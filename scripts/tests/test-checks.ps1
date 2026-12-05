<#
.SYNOPSIS
  Mutation table for the repo checks (rule: a guard never seen failing is not a guard). Each case
  copies the repo to a temp folder, applies one change, and runs the check there with -Root:
    - every "break" case must turn the check red (exit non-zero, expected message),
    - every "legitimate" case must stay green, including a full simulated split
      (docs/plans/2026-10-24-plugin-split.md), so the checks do not block the real split.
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
function Expect([string]$name, $r, [bool]$wantRed, [string]$pattern) {
    $script:Cases++
    $red = $r.Code -ne 0
    $ok = ($red -eq $wantRed) -and ($r.Out -match $pattern)
    if ($ok) { Write-Host ("PASS {0} ({1})" -f $name, $(if ($red) { 'red' } else { 'green' })) }
    else { $script:Fail++; Write-Host ("FAIL {0} : exit {1}, want {2} and /{3}/`n{4}" -f $name, $r.Code, $(if ($wantRed) { 'red' } else { 'green' }), $pattern, $r.Out) }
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
    Add-Content -LiteralPath (Join-Path $t 'skills\am-model-viewer\viewer\viewer-core.mjs') -Value '// drift'
    Expect 'break: shared copy drifted -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'viewer-core\.mjs : differs'

    # 2. Break: a shared-file copy is missing.
    $t = New-Tree 'm2'
    Remove-Item -LiteralPath (Join-Path $t 'skills\am-model-viewer\viewer\demo.json')
    Expect 'break: shared copy missing -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'demo\.json : shared-file copy is missing'

    # 3. Break: a skill names another with the old namespace.
    $t = New-Tree 'm3'
    $md = Join-Path $t 'skills\am-grill-me\SKILL.md'
    Set-Text $md (([IO.File]::ReadAllText($md)) -replace 'Call the Skill tool with "am-grilling"', 'Call the Skill tool with "archi-magic:am-grilling"')
    Expect 'break: archi-magic:am- reference -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "names a skill as 'archi-magic:am-"

    # 4. Break: the rules hook in two hooks.json files.
    $t = New-Tree 'm4'
    Copy-Item (Join-Path $t 'hooks') (Join-Path $t 'plugins\core\hooks') -Recurse
    Expect 'break: rules hook twice -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'it must be in exactly one'

    # 5. Break: split manifest name differs from its marketplace entry.
    $t = New-Tree 'm5'
    Set-Text (Join-Path $t 'plugins\core\.claude-plugin\plugin.json') '{ "name": "archi-magic-kore" }'
    Add-MarketEntry $t 'archi-magic-core' './plugins/core'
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
    Set-Text (Join-Path $t 'mods\am-rhino-city\hooks\hooks.json') '{ "hooks": {} }'
    Expect 'break: game mod hooks/ folder -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'mods/am-rhino-city : game mod has a hooks/ folder'

    # 5e. Break: a game mod manifest declares hooks.
    $t = New-Tree 'm5e'
    $pj = Join-Path $t 'mods\am-rhino-fps\.claude-plugin\plugin.json'
    $man = [IO.File]::ReadAllText($pj) | ConvertFrom-Json
    $man | Add-Member -NotePropertyName hooks -NotePropertyValue './hooks/hooks.json'
    Set-Text $pj ($man | ConvertTo-Json -Depth 10)
    Expect 'break: game mod manifest declares hooks -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "mods/am-rhino-fps : game mod plugin\.json declares 'hooks'"

    # 6. Break: split skills exist while the root skills/ folder remains.
    $t = New-Tree 'm6'
    Copy-Item (Join-Path $t 'skills\am-grilling') (Join-Path $t 'plugins\core\skills\am-grilling') -Recurse
    Expect 'break: root skills/ left after split -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'the root skills/ folder must be gone'

    # 7. Break: a split plugin pins a version.
    $t = New-Tree 'm7'
    Set-Text (Join-Path $t 'plugins\core\.claude-plugin\plugin.json') '{ "name": "archi-magic-core", "version": "1.0.0" }'
    Expect 'break: split manifest pins version -> red' (Invoke-Check 'check-version-bump.ps1' $t) $true 'pins "version"'

    # 8. Break: sync-house-rules finds no SKILL.md (a wrong layout must not pass silently).
    $t = New-Tree 'm8'
    Remove-Item -Recurse -Force (Join-Path $t 'skills')
    Expect 'break: sync-house-rules zero matches -> red' (Invoke-Check 'sync-house-rules.ps1' $t) $true 'no SKILL.md found'

    # 8b. Break: a Rhino script prints bare JSON (Rhino noise lines make it unparseable).
    $t = New-Tree 'm8b'
    $py = Join-Path $t 'skills\am-rhino-model-health\scripts\rhino_health.py'
    Set-Text $py (([IO.File]::ReadAllText($py)) -replace 'print\(RESULT_PREFIX \+ json\.dumps\(main', 'print(json.dumps(main')
    Expect 'break: Rhino print without prefix -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'prints without RESULT_PREFIX'

    # 8c. Break: a Rhino script loses its RESULT_PREFIX constant.
    $t = New-Tree 'm8c'
    $py = Join-Path $t 'skills\am-rhino-area-report\scripts\rhino_area_report.py'
    Set-Text $py (([IO.File]::ReadAllText($py)) -replace 'RESULT_PREFIX = "AM_RESULT "', 'RESULT_PREFIX = "RESULT "')
    Expect 'break: wrong RESULT_PREFIX -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true 'must define RESULT_PREFIX'

    # 8d. Break: a skill script opens a file outside "with" (locks the file in Revit).
    $t = New-Tree 'm8d'
    $py = Join-Path $t 'skills\am-safe-change\scripts\read_elements.py'
    Set-Text $py (([IO.File]::ReadAllText($py)) -replace 'with io\.open\(path, "r", encoding="utf-8-sig"\) as f:', 'f = io.open(path, "r", encoding="utf-8-sig")
    if True:')
    Expect 'break: open() without with -> red' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $true "open\(\) without 'with'"

    # 8e. Legitimate: a comment that mentions print( and open( stays green.
    $t = New-Tree 'm8e'
    $py = Join-Path $t 'skills\am-rhino-model-health\scripts\rhino_health.py'
    Add-Content -LiteralPath $py -Value '# Never print(json.dumps(x)) or f = open(p) here.'
    Expect 'legitimate: comment mentions print/open -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'Checked skill Python scripts: [1-9]'

    # 8f-8k. Local private-terms deny list (issue #261). One tree; the cases run in order.
    $t = New-Tree 'm8f'
    $terms = Join-Path $Base 'private-terms.txt'
    Set-Text $terms "# test deny list`r`n`r`nzz\s+private\s+family\s+q7`r`n"
    Expect 'legitimate: no deny list -> green, no change' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false 'Checked private terms: no local deny list'
    Expect 'legitimate: deny list, no match -> green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t, '-PrivateTerms', $terms)) $false 'Checked private terms: 1 pattern\(s\) from the local deny list in [1-9]'
    # A script default value (the case from #261), in a file type the old sensitivity scan skips.
    Set-Text (Join-Path $t 'skills\am-grilling\scripts\defaults.txt') "first line`r`nFAMILY = `"ZZ Private Family Q7`"`r`n"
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

    # 9. Legitimate: a full simulated split stays green for every check.
    $t = New-Tree 'split'
    $groups = @{
        core  = @('am-welcome', 'am-grilling', 'am-grill-me')
        rhino = @('am-rhino-setup')
    }
    $all = @(Get-ChildItem (Join-Path $t 'skills') -Directory | ForEach-Object Name)
    $groups.revit = @($all | Where-Object { $groups.core -notcontains $_ -and $groups.rhino -notcontains $_ })
    foreach ($g in $groups.Keys) {
        New-Item -ItemType Directory -Force (Join-Path $t "plugins\$g\skills") | Out-Null
        foreach ($s in $groups[$g]) { Move-Item (Join-Path $t "skills\$s") (Join-Path $t "plugins\$g\skills\$s") }
    }
    New-Item -ItemType Directory -Force (Join-Path $t 'plugins\core') | Out-Null
    Remove-Item -Recurse -Force (Join-Path $t 'skills')
    Move-Item (Join-Path $t 'hooks') (Join-Path $t 'plugins\core\hooks')
    foreach ($g in 'core', 'revit', 'rhino') {
        Set-Text (Join-Path $t "plugins\$g\.claude-plugin\plugin.json") ('{ "name": "archi-magic-' + $g + '" }')
        Add-MarketEntry $t "archi-magic-$g" "./plugins/$g"
    }
    # Shared copies follow the skill into its plugin.
    $sf = Join-Path $t 'scripts\lib\shared-files.ps1'
    Set-Text $sf (([IO.File]::ReadAllText($sf)) -replace "Copy = 'skills/am-model-viewer/", "Copy = 'plugins/revit/skills/am-model-viewer/")
    $dt = Join-Path $t 'scripts\lib\design-templates.ps1'
    Set-Text $dt (([IO.File]::ReadAllText($dt)) -replace "'skills/am-schedule-view/", "'plugins/revit/skills/am-schedule-view/" -replace "'skills/am-model-health/", "'plugins/revit/skills/am-model-health/" -replace "'skills/am-safe-change/", "'plugins/revit/skills/am-safe-change/")
    Expect 'legitimate: simulated split -> check-skills green' (Invoke-Check 'check-skills.ps1' $t @('-Root', $t)) $false ('Checked split plugin manifests: 3; rules hook in 1 hooks.json\s+Checked mod manifests: {0} ' -f $n.Mods)
    Expect 'legitimate: simulated split -> check-version-bump green' (Invoke-Check 'check-version-bump.ps1' $t) $false ('PASS: no pinned versions \({0} plugin manifest' -f ($n.Mods + 1 + 3))
    Expect 'legitimate: simulated split -> sync-house-rules green' (Invoke-Check 'sync-house-rules.ps1' $t) $false 'unchanged'
} finally {
    $env:ARCHI_MAGIC_PRIVATE_TERMS = $savedTermsEnv
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Base
}

Write-Host ("{0} case(s), {1} failed" -f $script:Cases, $script:Fail)
if ($script:Cases -eq 0) { Write-Host 'FAIL: no cases ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
