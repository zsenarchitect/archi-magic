<#
.SYNOPSIS
  Tests for hooks/update-check.ps1. Hermetic: temp plugin folders, temp cache and log folders.
  No real network: the release tag comes from -LatestTag, and "offline" uses a closed local port.
  The skills list comes from -LatestSkills, a temp skills folder or the cache file; every skills
  call goes to a closed local port (cases 15-20: missing skills in the notice).

  powershell -NoProfile -ExecutionPolicy Bypass -File hooks\tests\test-update-check.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Hook = (Resolve-Path (Join-Path $PSScriptRoot '..\update-check.ps1')).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-update-check-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$Offline = 'http://127.0.0.1:9/releases/latest'
$OfflineSkills = 'http://127.0.0.1:9/contents/skills?ref={0}'
$Old = 'aaaaaaaaaaaa'; $New = 'bbbbbbbbbbbb'
$script:Fail = 0; $script:Asserts = 0

function Invoke-Hook([string]$pluginRoot, [string[]]$extra = @(), [string]$json = '') {
    $cache = Join-Path $Root 'cache'
    # Never the real installed_plugins.json: default to a path that does not exist (folder-name fallback).
    if (-not $json) { $json = Join-Path $Root 'no-installed-plugins.json' }
    # Never the real GitHub skills call: default to a closed local port.
    if ($extra -notcontains '-SkillsApiUrl') { $extra = @($extra) + @('-SkillsApiUrl', $OfflineSkills) }
    # Never the real marketplace clone: default to folders that do not exist.
    if ($extra -notcontains '-MarketplacesDir') { $extra = @($extra) + @('-MarketplacesDir', (Join-Path $Root 'no-marketplaces')) }
    if ($extra -notcontains '-KnownMarketplacesJson') { $extra = @($extra) + @('-KnownMarketplacesJson', (Join-Path $Root 'no-known-marketplaces.json')) }
    # Never the real settings.json (auto-update nudge): default to a path that does not exist.
    if ($extra -notcontains '-ClaudeSettingsJson') { $extra = @($extra) + @('-ClaudeSettingsJson', (Join-Path $Root 'no-settings.json')) }
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Hook -PluginRoot $pluginRoot -CacheDir $cache -InstalledPluginsJson $json @extra 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out.Trim() }
}
function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function Write-Cache([string]$installed, [string]$tag, [datetime]$when) {
    $dir = Join-Path $Root 'cache'
    New-Item -ItemType Directory -Force $dir | Out-Null
    $rec = [ordered]@{ installed = $installed; latest_tag = $tag; checked_at = $when.ToUniversalTime().ToString('o') }
    [IO.File]::WriteAllText((Join-Path $dir 'update-check.json'), (New-Object PSObject -Property $rec | ConvertTo-Json -Compress))
}
function Clear-Cache { Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Root 'cache\update-check.json') }
function Get-LogText { (Get-ChildItem (Join-Path $Root 'logs') -Filter *.jsonl -ErrorAction SilentlyContinue | Get-Content -Raw) -join '' }

try {
    New-Item -ItemType Directory -Force $Root | Out-Null
    $env:ARCHI_MAGIC_LOG_DIR = Join-Path $Root 'logs'
    $installedRoot = Join-Path $Root "plugins\cache\archi-magic\archi-magic\$Old"
    New-Item -ItemType Directory -Force $installedRoot | Out-Null

    # 1. Outdated: one valid JSON object with both versions, exit 0.
    $r = Invoke-Hook $installedRoot @('-LatestTag', "r2026.10.22-$New")
    $j = $null; try { $j = $r.Out | ConvertFrom-Json } catch { }
    Assert-True 'outdated: exit 0' ($r.Code -eq 0) "exit $($r.Code)"
    Assert-True 'outdated: valid JSON' ($null -ne $j) $r.Out
    Assert-True 'outdated: systemMessage names both versions' ($j -and $j.systemMessage -match $Old -and $j.systemMessage -match $New) $r.Out
    Assert-True 'outdated: additionalContext for SessionStart' ($j -and $j.hookSpecificOutput.hookEventName -eq 'SessionStart' -and $j.hookSpecificOutput.additionalContext) $r.Out
    Assert-True 'outdated: additionalContext contains CLI update commands' ($j -and $j.hookSpecificOutput.additionalContext -match 'claude plugin update archi-magic@archi-magic') $r.Out

    # 2. Up to date: no output.
    $r = Invoke-Hook $installedRoot @('-LatestTag', "r2026.10.22-$Old")
    Assert-True 'current: no output' ($r.Code -eq 0 -and $r.Out -eq '') "exit $($r.Code) out '$($r.Out)'"

    # 3. Source checkout (parent folder is not archi-magic): no check, no output.
    $src = Join-Path $Root 'github\archi-magic-src'
    New-Item -ItemType Directory -Force $src | Out-Null
    $r = Invoke-Hook $src @('-LatestTag', "r2026.10.22-$New")
    Assert-True 'source checkout: no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out

    # 4. Opt-out.
    $env:ARCHI_MAGIC_NO_UPDATE_CHECK = '1'
    $r = Invoke-Hook $installedRoot @('-LatestTag', "r2026.10.22-$New")
    Remove-Item Env:\ARCHI_MAGIC_NO_UPDATE_CHECK
    Assert-True 'opt-out: no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out

    # 5. Offline, no cache: no output, exit 0, a warn line in the log.
    Clear-Cache
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline)
    Assert-True 'offline: no output, exit 0' ($r.Code -eq 0 -and $r.Out -eq '') "exit $($r.Code) out '$($r.Out)'"
    Assert-True 'offline: logged as warn' ((Get-LogText) -match '"step":"update-check","level":"warn"') (Get-LogText)

    # 6. Fresh cache for this version: used without the network.
    Write-Cache "archi-magic=$Old" "r2026.10.22-$New" (Get-Date)
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline)
    Assert-True 'fresh cache: message without network' ($r.Out -match $New) $r.Out

    # 7. Cache written by another installed version (user updated): ignored, so no stale message.
    Write-Cache 'archi-magic=cccccccccccc' "r2026.10.22-$New" (Get-Date)
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline)
    Assert-True 'other-version cache: ignored' ($r.Out -eq '') $r.Out

    # 8. Expired cache: ignored.
    Write-Cache "archi-magic=$Old" "r2026.10.22-$New" ((Get-Date).AddHours(-30))
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline)
    Assert-True 'expired cache: ignored' ($r.Out -eq '') $r.Out

    # 9. Unexpected tag: no output, logged.
    Clear-Cache
    $r = Invoke-Hook $installedRoot @('-LatestTag', 'v1.2.3')
    Assert-True 'bad tag: no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out
    Assert-True 'bad tag: logged' ((Get-LogText) -match 'unexpected release tag') (Get-LogText)

    # --- installed_plugins.json read (U1): every installed archi-magic* plugin is compared ---
    function Write-Installed([hashtable]$shas) {
        $o = @{ version = 2; plugins = @{} }
        foreach ($k in $shas.Keys) {
            $full = ($shas[$k] * 4).Substring(0, 40)
            $o.plugins[$k] = @(@{ scope = 'user'; installPath = (Join-Path $Root "plugins\cache\archi-magic\$($k.Split('@')[0])\$($shas[$k])"); version = $shas[$k]; gitCommitSha = $full })
        }
        $p = Join-Path $Root 'installed_plugins.json'
        [IO.File]::WriteAllText($p, ($o | ConvertTo-Json -Depth 6))
        return $p
    }
    Clear-Cache

    # 10. Meta only, read from installed_plugins.json: stale -> names archi-magic.
    $j = Write-Installed @{ 'archi-magic@archi-magic' = $Old; 'superpowers@archi-magic' = 'dddddddddddd' }
    $r = Invoke-Hook $installedRoot @('-LatestTag', "r2026.10.22-$New") $j
    $x = $null; try { $x = $r.Out | ConvertFrom-Json } catch { }
    Assert-True 'json meta stale: names archi-magic, not superpowers' ($x -and $x.systemMessage -match "archi-magic $Old" -and $x.systemMessage -notmatch 'superpowers') $r.Out
    Assert-True 'json meta stale: steps include /reload-plugins' ($x -and $x.systemMessage -match '/reload-plugins') $r.Out

    # 11. Split, core + rhino installed, only rhino behind: only rhino is named.
    $coreRoot = Join-Path $Root "plugins\cache\archi-magic\archi-magic-core\$New"; New-Item -ItemType Directory -Force $coreRoot | Out-Null
    $j = Write-Installed @{ 'archi-magic-core@archi-magic' = $New; 'archi-magic-rhino@archi-magic' = $Old }
    $r = Invoke-Hook $coreRoot @('-LatestTag', "r2026.10.22-$New") $j
    $x = $null; try { $x = $r.Out | ConvertFrom-Json } catch { }
    Assert-True 'core+rhino, rhino behind: names only rhino' ($x -and $x.systemMessage -match "archi-magic-rhino $Old" -and $x.systemMessage -notmatch 'archi-magic-core ') $r.Out

    # 12. Split, all installed plugins current: no output (also: hook runs from a core folder).
    $j = Write-Installed @{ 'archi-magic-core@archi-magic' = $New; 'archi-magic-rhino@archi-magic' = $New; 'archi-magic-revit@archi-magic' = $New }
    $r = Invoke-Hook $coreRoot @('-LatestTag', "r2026.10.22-$New") $j
    Assert-True 'split, all current: no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out

    # 12b. All four behind: one update command for each plugin.
    $j = Write-Installed @{ 'archi-magic@archi-magic' = $Old; 'archi-magic-core@archi-magic' = $Old; 'archi-magic-revit@archi-magic' = $Old; 'archi-magic-rhino@archi-magic' = $Old }
    Clear-Cache
    $r = Invoke-Hook $coreRoot @('-LatestTag', "r2026.10.22-$New") $j
    $cmds = @([regex]::Matches($r.Out, 'claude plugin update (archi-magic[a-z-]*)@archi-magic') | ForEach-Object { $_.Groups[1].Value } | Sort-Object)
    Assert-True 'all four behind: one update command for each' (($cmds -join ',') -eq 'archi-magic,archi-magic-core,archi-magic-revit,archi-magic-rhino') $r.Out
    Clear-Cache

    # 13. Partial update: core updated, revit not -> still notifies (does not go quiet), names revit.
    $j = Write-Installed @{ 'archi-magic-core@archi-magic' = $New; 'archi-magic-revit@archi-magic' = $Old }
    $r = Invoke-Hook $coreRoot @('-LatestTag', "r2026.10.22-$New") $j
    Assert-True 'partial update: names revit' ($r.Out -match "archi-magic-revit $Old") $r.Out
    Assert-True 'partial update: update command for revit, not for core' ($r.Out -match 'claude plugin update archi-magic-revit@archi-magic' -and $r.Out -notmatch 'claude plugin update archi-magic(-core)?@') $r.Out

    # 14. Cache keyed by the installed set: a cache written for another set is ignored offline.
    Write-Cache "archi-magic-core=$New,archi-magic-revit=$New" "r2026.10.22-$New" (Get-Date)
    $r = Invoke-Hook $coreRoot @('-ApiUrl', $Offline) $j
    Assert-True 'cache for another installed set: ignored' ($r.Out -eq '') $r.Out
    Write-Cache "archi-magic-core=$New,archi-magic-revit=$Old" "r2026.10.22-$New" (Get-Date)
    $r = Invoke-Hook $coreRoot @('-ApiUrl', $Offline) $j
    Assert-True 'cache for this installed set: used offline' ($r.Out -match "archi-magic-revit $Old") $r.Out

    # --- missing skills: the latest release has skills the installed copy does not have ---
    function New-Skills([string]$root, [string[]]$names) {
        foreach ($n in $names) { New-Item -ItemType Directory -Force (Join-Path $root "skills\$n") | Out-Null }
    }
    function Get-Msg($r) { $x = $null; try { $x = $r.Out | ConvertFrom-Json } catch { }; return $x }
    $skRoot = Join-Path $Root "sk\cache\archi-magic\archi-magic\$Old"
    New-Skills $skRoot @('am-doctor', 'am-safe-change')
    Clear-Cache

    # 15. A new skill in the latest release: named in both messages; installed skills are not named.
    $r = Invoke-Hook $skRoot @('-LatestTag', "r2026.10.22-$New", '-LatestSkills', 'am-doctor,am-safe-change,am-feedback')
    $x = Get-Msg $r
    Assert-True 'new skill: systemMessage names am-feedback' ($x -and $x.systemMessage -match 'Skills you do not have yet: am-feedback\.') $r.Out
    Assert-True 'new skill: additionalContext names am-feedback' ($x -and $x.hookSpecificOutput.additionalContext -match 'not loaded in this session: am-feedback\.') $r.Out
    Assert-True 'new skill: installed skills not named' ($x -and $x.systemMessage -notmatch 'am-doctor' -and $x.systemMessage -notmatch 'am-safe-change') $r.Out

    # 16. Latest is a subset of the installed skills: no list text, notice still shown.
    $r = Invoke-Hook $skRoot @('-LatestTag', "r2026.10.22-$New", '-LatestSkills', 'am-doctor')
    $x = Get-Msg $r
    Assert-True 'subset: notice without a skills list' ($x -and $x.systemMessage -match $New -and $x.systemMessage -notmatch 'Skills you do not have' -and $x.hookSpecificOutput.additionalContext -notmatch 'not loaded in this session') $r.Out
    Assert-True 'subset: context still says a named skill may be new' ($x -and $x.hookSpecificOutput.additionalContext -match 'may be new in the latest release') $r.Out

    # 17. Empty-set guard: no installed skills folder, so no list (never "every skill is missing").
    $r = Invoke-Hook $installedRoot @('-LatestTag', "r2026.10.22-$New", '-LatestSkills', 'am-doctor,am-feedback')
    $x = Get-Msg $r
    Assert-True 'no installed skills: no list' ($x -and $x.systemMessage -match $New -and $x.systemMessage -notmatch 'Skills you do not have') $r.Out

    # 18. Skills call fails (closed port): the normal notice, exit 0, a warn line in the log.
    Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Root 'logs\*.jsonl')   # earlier cases also logged this line
    $r = Invoke-Hook $skRoot @('-LatestTag', "r2026.10.22-$New", '-SkillsApiUrl', $OfflineSkills)
    $x = Get-Msg $r
    Assert-True 'skills call offline: notice without list, exit 0' ($r.Code -eq 0 -and $x -and $x.systemMessage -match $New -and $x.systemMessage -notmatch 'Skills you do not have') "exit $($r.Code) $($r.Out)"
    Assert-True 'skills call offline: logged as warn' ((Get-LogText) -match 'skills list not read') (Get-LogText)

    # 19. Cached names for this tag: used offline. Cached names for another tag: ignored.
    function Write-SkillsCache([string]$skillsTag, [string[]]$names) {
        $dir = Join-Path $Root 'cache'
        New-Item -ItemType Directory -Force $dir | Out-Null
        $rec = [ordered]@{ installed = "archi-magic=$Old"; latest_tag = "r2026.10.22-$New"; checked_at = (Get-Date).ToUniversalTime().ToString('o'); latest_skills_tag = $skillsTag; latest_skills = $names }
        [IO.File]::WriteAllText((Join-Path $dir 'update-check.json'), (New-Object PSObject -Property $rec | ConvertTo-Json -Compress))
    }
    Write-SkillsCache "r2026.10.22-$New" @('am-doctor', 'am-safe-change', 'am-feedback')
    $r = Invoke-Hook $skRoot @('-ApiUrl', $Offline)
    Assert-True 'cached skills for this tag: used offline' ($r.Out -match 'Skills you do not have yet: am-feedback') $r.Out
    Write-SkillsCache 'r2026.10.01-cccccccccccc' @('am-doctor', 'am-feedback')
    $r = Invoke-Hook $skRoot @('-ApiUrl', $Offline)
    Assert-True 'cached skills for another tag: ignored' ($r.Out -match $New -and $r.Out -notmatch 'Skills you do not have') $r.Out

    # 20. The latest commit is already in the plugin cache: its skills folder is used, no network.
    Clear-Cache
    New-Skills (Join-Path $Root "sk\cache\archi-magic\archi-magic\$New") @('am-doctor', 'am-safe-change', 'am-feedback', 'am-new-two')
    $r = Invoke-Hook $skRoot @('-LatestTag', "r2026.10.22-$New")
    Assert-True 'latest commit folder on disk: names both new skills' ($r.Out -match 'Skills you do not have yet: am-feedback, am-new-two\.') $r.Out

    # --- local marketplace clone (issue #482): installed older than the clone, no network ---
    function New-Clone([string]$dir, [string]$sha40, [string]$mode) {
        $git = Join-Path $dir '.git'
        New-Item -ItemType Directory -Force (Join-Path $git 'refs\heads') | Out-Null
        if ($mode -eq 'detached') { [IO.File]::WriteAllText((Join-Path $git 'HEAD'), "$sha40`n"); return }
        [IO.File]::WriteAllText((Join-Path $git 'HEAD'), "ref: refs/heads/main`n")
        if ($mode -eq 'loose') { [IO.File]::WriteAllText((Join-Path $git 'refs\heads\main'), "$sha40`n") }
        if ($mode -eq 'packed') { [IO.File]::WriteAllText((Join-Path $git 'packed-refs'), "# pack-refs with: peeled`n$sha40 refs/heads/main`n") }
    }
    $mkts = Join-Path $Root 'mkts'
    $newFull = ($New * 4).Substring(0, 40); $oldFull = ($Old * 4).Substring(0, 40)
    $one = Write-Installed @{ 'archi-magic@archi-magic' = $Old }
    Clear-Cache
    Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Root 'logs\*.jsonl')

    # 21. Release call fails (offline), clone is ahead (loose ref): one short notice, no network needed.
    New-Clone (Join-Path $mkts 'archi-magic') $newFull 'loose'
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline, '-MarketplacesDir', $mkts) $one
    $x = Get-Msg $r
    Assert-True 'clone ahead, offline: one notice names both commits' ($r.Code -eq 0 -and $x -and $x.systemMessage -match "archi-magic $Old" -and $x.systemMessage -match "marketplace lists $New") $r.Out
    Assert-True 'clone ahead: steps shown, nothing updated by itself' ($x -and $x.systemMessage -match '/reload-plugins' -and $x.hookSpecificOutput.additionalContext -match 'only when the user asks') $r.Out
    Assert-True 'clone ahead: valid SessionStart JSON' ($x -and $x.hookSpecificOutput.hookEventName -eq 'SessionStart') $r.Out

    # 22. Release equals installed, clone is ahead (release trails main): notice still shown.
    $r = Invoke-Hook $installedRoot @('-LatestTag', "r2026.10.22-$Old", '-MarketplacesDir', $mkts) $one
    $x = Get-Msg $r
    Assert-True 'release current, clone ahead: notice' ($x -and $x.systemMessage -match "marketplace lists $New") $r.Out

    # 23. Release says stale: the release notice only, no second notice.
    $r = Invoke-Hook $installedRoot @('-LatestTag', "r2026.10.22-$New", '-MarketplacesDir', $mkts) $one
    Assert-True 'release stale: exactly one JSON object' (([regex]::Matches($r.Out, 'systemMessage')).Count -eq 1 -and $r.Out -match 'latest') $r.Out

    # 24. Clone at the installed commit: no output. Packed ref and detached HEAD are read too.
    New-Clone (Join-Path $mkts 'archi-magic') $oldFull 'loose'
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline, '-MarketplacesDir', $mkts) $one
    Assert-True 'clone equals installed: no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out
    Remove-Item -Recurse -Force (Join-Path $mkts 'archi-magic')
    New-Clone (Join-Path $mkts 'archi-magic') $newFull 'packed'
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline, '-MarketplacesDir', $mkts) $one
    Assert-True 'packed-refs clone ahead: notice' ($r.Out -match "marketplace lists $New") $r.Out
    Remove-Item -Recurse -Force (Join-Path $mkts 'archi-magic')
    New-Clone (Join-Path $mkts 'archi-magic') $newFull 'detached'
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline, '-MarketplacesDir', $mkts) $one
    Assert-True 'detached HEAD clone ahead: notice' ($r.Out -match "marketplace lists $New") $r.Out

    # 25. known_marketplaces.json installLocation (a local repo) is used before the default folder.
    $localRepo = Join-Path $Root 'localrepo'
    New-Clone $localRepo $newFull 'loose'
    $kmj = Join-Path $Root 'known.json'
    [IO.File]::WriteAllText($kmj, (@{ 'archi-magic' = @{ installLocation = $localRepo } } | ConvertTo-Json -Depth 4))
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline, '-MarketplacesDir', (Join-Path $Root 'none'), '-KnownMarketplacesJson', $kmj) $one
    Assert-True 'installLocation repo ahead: notice' ($r.Out -match "marketplace lists $New") $r.Out

    # 26. No clone, a .git file, or an odd HEAD: no output (fail quiet), exit 0.
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline, '-MarketplacesDir', (Join-Path $Root 'none')) $one
    Assert-True 'no clone: no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out
    $odd = Join-Path $Root 'odd'; New-Item -ItemType Directory -Force (Join-Path $odd 'archi-magic\.git') | Out-Null
    [IO.File]::WriteAllText((Join-Path $odd 'archi-magic\.git\HEAD'), 'ref: refs/heads/../../x')
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline, '-MarketplacesDir', $odd) $one
    Assert-True 'odd HEAD: no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out

    # 27. Opt-out also silences the local notice. Speed: the local read stays far below the budget.
    $env:ARCHI_MAGIC_NO_UPDATE_CHECK = '1'
    $r = Invoke-Hook $installedRoot @('-ApiUrl', $Offline, '-MarketplacesDir', $mkts) $one
    Remove-Item Env:\ARCHI_MAGIC_NO_UPDATE_CHECK
    Assert-True 'opt-out: no local notice' ($r.Out -eq '') $r.Out

    # 28-32. Auto-update nudge (at most once per day, never writes settings.json).
    $nudgeKm = Join-Path $Root 'nudge-known.json'
    $nudgeSet = Join-Path $Root 'nudge-settings.json'
    $noBom = New-Object Text.UTF8Encoding $false
    [IO.File]::WriteAllText($nudgeKm, '{"archi-magic":{"source":{"source":"github","repo":"zsenarchitect/archi-magic"},"installLocation":"x"}}', $noBom)
    [IO.File]::WriteAllText($nudgeSet, '{"theme":"dark"}', $noBom)
    $setBefore = [IO.File]::ReadAllText($nudgeSet)
    $stampFile = Join-Path $Root 'cache\autoupdate-nudge.json'
    Remove-Item -Force -ErrorAction SilentlyContinue $stampFile
    $nArgs = @('-LatestTag', "r2026.10.22-$Old", '-KnownMarketplacesJson', $nudgeKm, '-ClaudeSettingsJson', $nudgeSet, '-NowUtc', '2026-12-19T10:00:00Z')

    # 28. Up to date, auto-update off: the nudge goes out alone (additionalContext only, no systemMessage).
    $r = Invoke-Hook $installedRoot $nArgs
    $j = $null; try { $j = $r.Out | ConvertFrom-Json } catch { }
    Assert-True 'nudge: valid JSON, exit 0' ($r.Code -eq 0 -and $null -ne $j) $r.Out
    Assert-True 'nudge: additionalContext offers auto-update.ps1 -Action set after a yes' ($j -and $j.hookSpecificOutput.additionalContext -match 'auto-update is off' -and $j.hookSpecificOutput.additionalContext -match 'auto-update\.ps1" -Action set' -and $j.hookSpecificOutput.additionalContext -match 'Only after the user says yes') $r.Out
    Assert-True 'nudge: no systemMessage' ($j -and -not $j.PSObject.Properties['systemMessage']) $r.Out
    Assert-True 'nudge: settings.json not changed' ([IO.File]::ReadAllText($nudgeSet) -eq $setBefore) ([IO.File]::ReadAllText($nudgeSet))

    # 29. Same day again: no nudge, no output.
    $r = Invoke-Hook $installedRoot $nArgs
    Assert-True 'nudge: once per day' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out

    # 30. Next day, outdated: one JSON object, the update notice plus the nudge.
    $nArgs2 = @('-LatestTag', "r2026.10.22-$New", '-KnownMarketplacesJson', $nudgeKm, '-ClaudeSettingsJson', $nudgeSet, '-NowUtc', '2026-12-20T10:00:00Z')
    $r = Invoke-Hook $installedRoot $nArgs2
    $j = $null; try { $j = $r.Out | ConvertFrom-Json } catch { }
    Assert-True 'nudge: rides with the update notice' ($j -and $j.systemMessage -match $New -and $j.hookSpecificOutput.additionalContext -match 'out of date' -and $j.hookSpecificOutput.additionalContext -match 'auto-update is off') $r.Out

    # 31. Auto-update on (settings.json, or known_marketplaces.json from the /plugin menu): no nudge.
    Remove-Item -Force -ErrorAction SilentlyContinue $stampFile
    [IO.File]::WriteAllText($nudgeSet, '{"extraKnownMarketplaces":{"archi-magic":{"autoUpdate":true}}}', $noBom)
    $r = Invoke-Hook $installedRoot $nArgs
    Assert-True 'nudge: settings autoUpdate true -> no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out
    [IO.File]::WriteAllText($nudgeSet, '{}', $noBom)
    [IO.File]::WriteAllText($nudgeKm, '{"archi-magic":{"installLocation":"x","autoUpdate":true}}', $noBom)
    $r = Invoke-Hook $installedRoot $nArgs
    Assert-True 'nudge: known_marketplaces autoUpdate true -> no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out

    # 32. Marketplace not added (no known_marketplaces entry): no nudge.
    [IO.File]::WriteAllText($nudgeKm, '{"other":{"installLocation":"x"}}', $noBom)
    $r = Invoke-Hook $installedRoot $nArgs
    Assert-True 'nudge: marketplace not added -> no output' ($r.Code -eq 0 -and $r.Out -eq '') $r.Out
} finally {
    Remove-Item Env:\ARCHI_MAGIC_LOG_DIR -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Root
}

Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL: no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
