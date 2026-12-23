<#
.SYNOPSIS
  archi-magic SessionStart hook: tell the user when a newer archi-magic release exists.

.DESCRIPTION
  Compares every installed archi-magic plugin (archi-magic, and archi-magic-* after the planned
  split) with the latest GitHub release tag (r<yyyy.MM.dd>-<sha12>). The installed commits come from
  Claude Code's installed_plugins.json (gitCommitSha), read through scripts\lib\am-plugins.ps1, which
  follows CLAUDE_CONFIG_DIR. If that file cannot be read, the commit folder name of this copy is used.
  At most one release call per set of installed versions per -MaxAgeHours
  (cache: %LOCALAPPDATA%\archi-magic\update-check.json).

  Missing skills: when a plugin is stale, the notice names the skills that the latest release has and
  the installed copy does not have (for example a new am-feedback). Installed names are the skills\
  folder names of this copy and of every installed archi-magic* folder. Latest names come from, in
  order: -LatestSkills; the cache folder of the latest commit (<plugin folder>\<sha12>\skills) when it
  is already on disk; the cache file, when it holds names for this release tag; else ONE GitHub
  contents call (skills?ref=<tag>), only for a stale install, at most 3 s, and skipped when the hook
  has used more than 5 s. The names are cached with the tag, so this call also runs at most once per
  release. The Marketplace clone is not used: it moves only with a plugin update, so it equals the
  installed copy. Limits: only the root skills\ folder of the release is compared (the planned split
  must change this), and on any failure (offline, rate limit) the notice has no list. An empty or
  unread name set on either side gives no list, never "every skill is missing".

  Assumption (docs/plans/2026-10-24-plugin-split.md, A4): every archi-magic plugin's version is the
  repo commit. If the split trial shows per-folder versions, this comparison must change before the
  split ships, or unchanged plugins would always look stale.

  Output: nothing when up to date, offline, or not an installed copy. When outdated, one JSON object:
  systemMessage (shown to the user, names only the stale plugins) and additionalContext (for Claude).
  Never blocks a session: always exit 0. Every failure goes to the shared archi-magic log.
  Opt out: set ARCHI_MAGIC_NO_UPDATE_CHECK=1.

  Local check (issue #482, no network): the release call can fail, can be cached, and a release tag can
  trail main. So the hook also reads the commit of the local marketplace clone (the folder named by
  known_marketplaces.json installLocation, else <config dir>\plugins\marketplaces\<marketplace>), from
  its .git\HEAD, the branch ref file or packed-refs. It starts no git process and scans no folder. When an
  installed plugin has another commit than that clone, the hook shows one short notice, in the three
  places where the release check gives no notice (release call failed, unusable tag, installed equals the
  release). It never updates anything. Test parameters: -MarketplacesDir, -KnownMarketplacesJson.

  Auto-update nudge: when auto-update for the archi-magic marketplace is off (read through
  scripts\lib\am-autoupdate.ps1: settings.json extraKnownMarketplaces, then known_marketplaces.json),
  and the marketplace is added, the hook adds one short line to additionalContext. The line tells
  Claude to offer the am-welcome auto-update step (scripts\auto-update.ps1 -Action set, only after the
  user says yes). At most once per day (stamp: <CacheDir>\autoupdate-nudge.json). It rides with an
  update notice or goes out alone. The hook itself never writes settings.json.
  Test parameters: -ClaudeSettingsJson, -NowUtc (an ISO time for the once-per-day stamp).

  Test parameters: -PluginRoot, -CacheDir, -LatestTag (skips the network), -ApiUrl, -InstalledPluginsJson,
  -LatestSkills (comma-separated names, skips the skills call), -SkillsApiUrl ({0} = tag). With
  -LatestTag, the skills call runs only when -SkillsApiUrl is given too, so tests stay offline.
#>
param(
    [string]$PluginRoot = $env:CLAUDE_PLUGIN_ROOT,
    [string]$CacheDir = $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'archi-magic' } else { '' }),
    [string]$LatestTag = '',
    [string]$ApiUrl = 'https://api.github.com/repos/zsenarchitect/archi-magic/releases/latest',
    [int]$MaxAgeHours = 24,
    [string]$InstalledPluginsJson = '',
    [string]$LatestSkills = '',
    [string]$SkillsApiUrl = 'https://api.github.com/repos/zsenarchitect/archi-magic/contents/skills?ref={0}',
    [string]$MarketplacesDir = '',
    [string]$KnownMarketplacesJson = '',
    [string]$ClaudeSettingsJson = '',
    [string]$NowUtc = ''
)
$ErrorActionPreference = 'Stop'
$clock = [Diagnostics.Stopwatch]::StartNew()
$skillsCallAllowed = (-not $LatestTag) -or $PSBoundParameters.ContainsKey('SkillsApiUrl')

function Get-SkillDirNames([string]$root) {
    # Folder names under <root>\skills. Empty when the folder is missing.
    $d = Join-Path $root 'skills'
    if (-not $root -or -not (Test-Path -LiteralPath $d)) { return @() }
    return @(Get-ChildItem -LiteralPath $d -Directory -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
}

function Write-Log([string]$Level, [string]$Message, [hashtable]$Data) {
    try {
        . (Join-Path $PSScriptRoot '..\scripts\lib\am-log.ps1')
        # Write-AmLog warns on a log failure; keep stdout clean for the hook JSON.
        Write-AmLog -Skill 'hooks' -Step 'update-check' -Level $Level -Message $Message -Data $Data 3>$null
    } catch { }
}

function Get-GitHeadSha([string]$Repo) {
    # 12-character commit of a repo's HEAD, read from files only. Empty when unknown (no .git folder,
    # a .git file, an odd ref).
    try {
        $git = Join-Path $Repo '.git'
        $headFile = Join-Path $git 'HEAD'
        if (-not (Test-Path -LiteralPath $headFile -PathType Leaf)) { return '' }
        $head = ([IO.File]::ReadAllText($headFile)).Trim()
        if ($head -match '^[0-9a-f]{40}$') { return $head.Substring(0, 12) }
        if ($head -notmatch '^ref:\s*(refs/[A-Za-z0-9._/-]+)$') { return '' }
        $ref = $Matches[1]
        $refFile = Join-Path $git ($ref -replace '/', '\')
        if (Test-Path -LiteralPath $refFile -PathType Leaf) {
            $v = ([IO.File]::ReadAllText($refFile)).Trim()
            if ($v -match '^[0-9a-f]{40}$') { return $v.Substring(0, 12) }
            return ''
        }
        $packed = Join-Path $git 'packed-refs'
        if (Test-Path -LiteralPath $packed -PathType Leaf) {
            foreach ($l in [IO.File]::ReadAllLines($packed)) {
                if ($l -match '^([0-9a-f]{40}) (.+)$' -and $Matches[2].Trim() -eq $ref) { return $Matches[1].Substring(0, 12) }
            }
        }
    } catch { }
    return ''
}

function Get-MarketplaceSha([string]$Market) {
    # Commit of the local clone of marketplace $Market. Empty when there is no clone to read.
    $dirs = @()
    try {
        $kmj = $KnownMarketplacesJson
        if (-not $kmj) { $kmj = Join-Path (Split-Path -Parent (Get-AmInstalledPluginsPath)) 'known_marketplaces.json' }
        if (Test-Path -LiteralPath $kmj -PathType Leaf) {
            $k = [IO.File]::ReadAllText($kmj) | ConvertFrom-Json
            $e = $k.PSObject.Properties[$Market]
            if ($e -and $e.Value.installLocation) { $dirs += [string]$e.Value.installLocation }
        }
    } catch { }
    $md = $MarketplacesDir
    if (-not $md) { $md = Join-Path (Split-Path -Parent (Get-AmInstalledPluginsPath)) 'marketplaces' }
    $dirs += (Join-Path $md $Market)
    foreach ($d in $dirs) {
        $sha = Get-GitHeadSha $d
        if ($sha) { return $sha }
    }
    return ''
}

$script:Nudge = ''
$script:NudgeSent = $false
function Write-HookOut([string]$User, [string]$Ctx) {
    # One JSON object on stdout. The auto-update nudge rides along in additionalContext.
    if ($script:Nudge -and -not $script:NudgeSent) {
        $Ctx = if ($Ctx) { $Ctx + ' ' + $script:Nudge } else { $script:Nudge }
        $script:NudgeSent = $true
    }
    $out = [ordered]@{}
    if ($User) { $out.systemMessage = $User }
    $out.hookSpecificOutput = [ordered]@{ hookEventName = 'SessionStart'; additionalContext = $Ctx }
    [Console]::Out.Write((New-Object PSObject -Property $out | ConvertTo-Json -Compress -Depth 3))
}
function Complete-Hook {
    # Every exit after the nudge check: send a nudge that no notice carried, then exit 0.
    if ($script:Nudge -and -not $script:NudgeSent) { Write-HookOut '' '' }
    exit 0
}

function Get-AutoUpdateNudge([string]$Market) {
    # The nudge text, or '' when auto-update is on, the marketplace is not added, or a nudge went out today.
    try {
        if (-not $CacheDir) { return '' }
        . (Join-Path $PSScriptRoot '..\scripts\lib\am-autoupdate.ps1')
        $kmj = $KnownMarketplacesJson
        if (-not $kmj) { $kmj = Get-AmAutoUpdateKnownPath }
        $st = Get-AmAutoUpdateState -SettingsPath $ClaudeSettingsJson -KnownPath $kmj -Market $Market
        if ($st.On -or -not $st.MarketKnown) { return '' }
        $now = if ($NowUtc) { [datetime]::Parse($NowUtc).ToUniversalTime() } else { (Get-Date).ToUniversalTime() }
        $today = $now.ToString('yyyy-MM-dd')
        $stamp = Join-Path $CacheDir 'autoupdate-nudge.json'
        if (Test-Path -LiteralPath $stamp) {
            try { if ([string](([IO.File]::ReadAllText($stamp) | ConvertFrom-Json).last_nudge) -eq $today) { return '' } } catch { }
        }
        if (-not (Test-Path -LiteralPath $CacheDir)) { New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null }
        # UTF-8 without a byte-order mark (issue #253).
        [IO.File]::WriteAllText($stamp, ('{"last_nudge":"' + $today + '"}'), (New-Object Text.UTF8Encoding $false))
        Write-Log 'info' 'Auto-update is off: nudge added' @{ settings = $st.Settings; known = $st.Known }
        $auScript = Join-Path $PluginRoot 'scripts\auto-update.ps1'
        return "archi-magic auto-update is off ($($st.Settings) in settings.json, $($st.Known) in known_marketplaces.json). " +
               'Most users never open the plugin settings, so they keep an old copy. Offer once, in plain words, to turn it on (the am-welcome auto-update step). ' +
               "Only after the user says yes, run: powershell -NoProfile -ExecutionPolicy Bypass -File `"$auScript`" -Action set. " +
               'Or the user can choose /plugin > Marketplaces > archi-magic > Enable auto-update. It applies after a restart or /reload-plugins. Do not ask again in this session.'
    } catch {
        Write-Log 'warn' ('Update check: auto-update nudge skipped: ' + $_.Exception.Message) $null
        return ''
    }
}

function Get-UpdateCommands($Entries) {
    # One command for each plugin that is behind: "claude plugin update archi-magic" does not update
    # archi-magic-core, archi-magic-revit or archi-magic-rhino when they are already installed.
    return (@($Entries | ForEach-Object {
        $mk = if ($_.Market) { [string]$_.Market } else { 'archi-magic' }
        '"claude plugin update ' + $_.Name + '@' + $mk + '"'
    }) -join ', ')
}

function Show-LocalNotice {
    # One short notice when an installed plugin is not at the commit of the local marketplace clone.
    # Returns $true when it wrote the notice. Never throws.
    try {
        $stale = @(); $market = ''; $msha = ''
        foreach ($i in $installed) {
            $mk = if ($i.Market) { [string]$i.Market } else { 'archi-magic' }
            if ($mk -ne $market) { $market = $mk; $msha = Get-MarketplaceSha $mk }
            if ($msha -and $i.Sha -ne $msha) { $stale += ,@{ Name = $i.Name; Sha = $i.Sha; Market = $mk; Local = $msha } }
        }
        if ($stale.Count -eq 0) { return $false }
        $list = (@($stale | ForEach-Object { "$($_.Name) $($_.Sha); marketplace lists $($_.Local)" }) -join ', ')
        Write-Log 'info' 'Update available (local marketplace clone)' @{ installed = $versionKey; marketplace = $stale[0].Local }
        $user = "archi-magic is older than your marketplace copy (installed: $list). " +
                'To update: type /plugin, open the Marketplaces tab, select archi-magic, choose Update marketplace. ' +
                'Then type /reload-plugins (or start a new session).'
        $ctx = "archi-magic is out of date: $list. Skills in this session can be older than the repository text. " +
               'Tell the user once; update only when the user asks. Run each command: ' + (Get-UpdateCommands $stale) + ', then /reload-plugins.'
        Write-HookOut $user $ctx
        return $true
    } catch {
        Write-Log 'warn' ('Update check: local notice failed: ' + $_.Exception.Message) $null
        return $false
    }
}

try {
    if ($env:ARCHI_MAGIC_NO_UPDATE_CHECK -eq '1' -or -not $PluginRoot) { exit 0 }

    # Only an installed copy has a commit folder as its version. A source checkout or pinned version: no check.
    $self = Split-Path -Leaf $PluginRoot.TrimEnd('\', '/')
    $parent = Split-Path -Leaf (Split-Path -Parent $PluginRoot.TrimEnd('\', '/'))
    if (-not ($parent -eq 'archi-magic' -or $parent -like 'archi-magic-*') -or $self -notmatch '^[0-9a-f]{12}$') { exit 0 }

    # Installed archi-magic plugins and their commits. Fallback: this copy only.
    $installed = @()
    try {
        . (Join-Path $PSScriptRoot '..\scripts\lib\am-plugins.ps1')
        if (-not $InstalledPluginsJson) { $InstalledPluginsJson = Get-AmInstalledPluginsPath }
        $inst = Read-AmInstalledPlugins $InstalledPluginsJson
        if ($inst.Ok) {
            # Assign first: the function returns its array wrapped (, @()), so piping the call directly
            # would send the whole array as one object.
            $entries = Get-AmArchiMagicEntries $inst
            $installed = @($entries | Where-Object { $_.Sha } | ForEach-Object { @{ Name = $_.Name; Sha = $_.Sha; Path = $_.InstallPath; Market = $_.Market } })
        }
    } catch { Write-Log 'warn' ('Update check: installed plugins not read: ' + $_.Exception.Message) $null }
    if ($installed.Count -eq 0) { $installed = @(@{ Name = $parent; Sha = $self; Path = $PluginRoot; Market = '' }) }
    $versionKey = (@($installed | ForEach-Object { "$($_.Name)=$($_.Sha)" } | Sort-Object) -join ',')
    $nudgeMarket = @($installed | Where-Object { $_.Market } | ForEach-Object { [string]$_.Market } | Select-Object -First 1)
    $script:Nudge = Get-AutoUpdateNudge $(if ($nudgeMarket.Count) { $nudgeMarket[0] } else { 'archi-magic' })

    $cacheFile = if ($CacheDir) { Join-Path $CacheDir 'update-check.json' } else { '' }
    $tag = $LatestTag
    $c = $null
    if ($cacheFile -and (Test-Path -LiteralPath $cacheFile)) {
        try { $c = [IO.File]::ReadAllText($cacheFile) | ConvertFrom-Json } catch { $c = $null }
    }
    $checkedAt = ''
    if (-not $tag -and $c) {
        try {
            $age = (Get-Date).ToUniversalTime() - [datetime]::Parse($c.checked_at).ToUniversalTime()
            # The cache is valid only for the installed versions that wrote it, so an update triggers a fresh check.
            if ($c.installed -eq $versionKey -and $c.latest_tag -and $age.TotalHours -lt $MaxAgeHours) { $tag = [string]$c.latest_tag; $checkedAt = [string]$c.checked_at }
        } catch { }
    }
    function Save-Cache([string]$skillsTag, [string[]]$skillNames) {
        if (-not $cacheFile -or -not $tag) { return }
        try {
            if (-not (Test-Path -LiteralPath $CacheDir)) { New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null }
            $when = if ($script:checkedAt) { $script:checkedAt } else { (Get-Date).ToUniversalTime().ToString('o') }
            $rec = [ordered]@{ installed = $versionKey; latest_tag = $tag; checked_at = $when }
            if ($skillsTag) { $rec.latest_skills_tag = $skillsTag; $rec.latest_skills = @($skillNames) }
            # UTF-8 without a byte-order mark, stated explicitly (issue #253): a BOM breaks JSON readers.
            [IO.File]::WriteAllText($cacheFile, (New-Object PSObject -Property $rec | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding $false))
        } catch { Write-Log 'warn' ('Update check cache not written: ' + $_.Exception.Message) $null }
    }
    if (-not $tag) {
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            $rel = Invoke-RestMethod -Uri $ApiUrl -TimeoutSec 4 -UseBasicParsing -Headers @{ 'User-Agent' = 'archi-magic-update-check' }
            $tag = [string]$rel.tag_name
        } catch {
            Write-Log 'warn' ('Update check skipped: ' + $_.Exception.Message) @{ installed = $versionKey }
            [void](Show-LocalNotice)
            Complete-Hook
        }
        # Keep skill names cached for this same tag; drop them for another tag.
        if ($c -and $c.latest_skills_tag -eq $tag) { Save-Cache $tag @($c.latest_skills) } else { Save-Cache '' @() }
    }

    $m = [regex]::Match($tag, '^r\d{4}\.\d{2}\.\d{2}-([0-9a-f]{12})$')
    if (-not $m.Success) {
        Write-Log 'warn' "Update check: unexpected release tag '$tag'" @{ installed = $versionKey }
        [void](Show-LocalNotice)
        Complete-Hook
    }
    $latest = $m.Groups[1].Value
    $stale = @($installed | Where-Object { $_.Sha -ne $latest })
    if ($stale.Count -eq 0) { [void](Show-LocalNotice); Complete-Hook }

    # Skills in the latest release that no installed archi-magic copy has. Never fails the notice.
    $missing = @()
    try {
        $have = @(@(Get-SkillDirNames $PluginRoot) + @($installed | ForEach-Object { Get-SkillDirNames ([string]$_.Path) }) | Sort-Object -Unique)
        $newest = @()
        if ($LatestSkills) {
            $newest = @($LatestSkills -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        }
        if ($newest.Count -eq 0) {
            # The latest commit may already be in the plugin cache (for example after a partial update).
            $newest = @(Get-SkillDirNames (Join-Path (Split-Path -Parent $PluginRoot.TrimEnd('\', '/')) $latest))
        }
        if ($newest.Count -eq 0 -and $c -and $c.latest_skills_tag -eq $tag) { $newest = @($c.latest_skills | Where-Object { $_ }) }
        if ($newest.Count -eq 0 -and $have.Count -gt 0 -and $skillsCallAllowed -and $SkillsApiUrl) {
            $left = 8 - $clock.Elapsed.TotalSeconds
            if ($clock.Elapsed.TotalSeconds -gt 5) {
                Write-Log 'warn' 'Update check: skills list skipped (time budget used)' @{ latest = $latest }
            } else {
                try {
                    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
                    $sec = [int][Math]::Max(1, [Math]::Min(3, [Math]::Floor($left)))
                    $items = Invoke-RestMethod -Uri ($SkillsApiUrl -f $tag) -TimeoutSec $sec -UseBasicParsing -Headers @{ 'User-Agent' = 'archi-magic-update-check' }
                    $newest = @(@($items) | ForEach-Object { $_ } | Where-Object { $_.type -eq 'dir' -and $_.name } | ForEach-Object { [string]$_.name })
                    if ($newest.Count -gt 0) { Save-Cache $tag $newest }
                } catch {
                    Write-Log 'warn' ('Update check: skills list not read: ' + $_.Exception.Message) @{ latest = $latest }
                }
            }
        }
        # Empty-set guard: with no names on either side, show no list (latest minus nothing is not "all missing").
        if ($have.Count -gt 0 -and $newest.Count -gt 0) {
            $missing = @($newest | Where-Object { $have -notcontains $_ } | Sort-Object -Unique)
        } elseif ($newest.Count -eq 0) {
            Write-Log 'info' 'Update check: no skills list for the latest release; notice without missing skills' @{ latest = $latest }
        }
    } catch { Write-Log 'warn' ('Update check: missing skills not computed: ' + $_.Exception.Message) $null }
    $missingText = ''
    if ($missing.Count -gt 0) {
        $missingText = (@($missing | Select-Object -First 10) -join ', ')
        if ($missing.Count -gt 10) { $missingText += " and $($missing.Count - 10) more" }
    }

    $list = (@($stale | ForEach-Object { "$($_.Name) $($_.Sha)" }) -join ', ')
    Write-Log 'info' 'Update available' @{ installed = $versionKey; latest = $latest; missing_skills = $missing.Count }
    $user = "archi-magic update available (installed: $list; latest $latest). "
    if ($missingText) { $user += "Skills you do not have yet: $missingText. " }
    $user += 'To update: type /plugin, open the Marketplaces tab, select archi-magic, choose Update marketplace. ' +
             'Then type /reload-plugins (or start a new session). To get updates by itself, choose Enable auto-update there.'
    $ctx = "archi-magic is out of date: $list; latest release $tag. "
    if ($missingText) { $ctx += "Skills in the latest release that are not loaded in this session: $missingText. " }
    $ctx += 'If the user names an archi-magic skill or command that you do not have (for example "feedback am" for am-feedback), it may be new in the latest release: say so and offer the update steps. ' +
            'If the user asks about it: run "claude plugin marketplace update archi-magic" then each of these commands: ' + (Get-UpdateCommands $stale) + ' (one plugin does not update the others), or use the menu (/plugin > Marketplaces > archi-magic > Update marketplace, or Installed > each plugin > Update now), then /reload-plugins, which also installs any new dependency. ' +
            'Install commands must use the qualified name, for example archi-magic@archi-magic. ' +
            '"/plugin marketplace update archi-magic" alone refreshes the listing only and does not update the plugin. Do not update plugins without the user asking.'
    Write-HookOut $user $ctx
} catch {
    Write-Log 'error' ('Update check failed: ' + $_.Exception.Message) $null
}
if ($script:Nudge -and -not $script:NudgeSent) { try { Write-HookOut '' '' } catch { } }
exit 0
