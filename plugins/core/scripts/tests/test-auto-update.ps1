<#
.SYNOPSIS
  Tests for scripts\auto-update.ps1 (and scripts\lib\am-autoupdate.ps1). Hermetic: every case runs
  in a child process with a throwaway CLAUDE_CONFIG_DIR. Never reads or writes the real
  ~/.claude files.

  Cases:
    1. Missing settings.json: get -> off; set creates it with the entry and its GitHub source.
    2. settings.json without the entry: set adds it and keeps every other key (nested too).
    3. Entry present without autoUpdate: set adds autoUpdate and keeps the entry's own keys.
    4. Output is UTF-8 without a byte-order mark, also when the old file had one; backup is
       byte-identical to the old file.
    5. Already on: set changes nothing and makes no backup.
    6. known_marketplaces.json autoUpdate true (the /plugin menu) -> get on; it is never written.
    7. settings.json explicit false wins over known_marketplaces.json true.
    8. Broken settings.json: set exits 1 and leaves the file as it was.
    9. Unknown action: exit 2.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\scripts\tests\test-auto-update.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Tool = (Resolve-Path (Join-Path $PSScriptRoot '..\auto-update.ps1')).Path
$Shell = (Get-Process -Id $PID).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-auto-update-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$NoBom = New-Object Text.UTF8Encoding $false
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function New-Cfg([string]$name) {
    $cfg = Join-Path $Root $name
    New-Item -ItemType Directory -Force (Join-Path $cfg 'plugins') | Out-Null
    return $cfg
}
# Runs the tool with CLAUDE_CONFIG_DIR = $cfg and no path parameters, so the defaults are tested.
function Invoke-Tool([string]$cfg, [string[]]$ToolArgs) {
    $env:CLAUDE_CONFIG_DIR = $cfg
    try {
        $all = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', $Tool) + $ToolArgs
        $ErrorActionPreference = 'Continue'
        $out = & $Shell @all 2>&1 | ForEach-Object { "$_" } | Out-String
        return @{ Code = $LASTEXITCODE; Out = $out.Trim() }
    } finally { Remove-Item Env:\CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue }
}
function Read-Json([string]$p) { [IO.File]::ReadAllText($p) | ConvertFrom-Json }
function Test-NoBom([string]$p) {
    $b = [IO.File]::ReadAllBytes($p)
    return -not ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF)
}
function Get-Backups([string]$cfg) { @(Get-ChildItem -LiteralPath $cfg -Filter 'settings.json.archi-magic-backup-*' -File -ErrorAction SilentlyContinue) }
function Get-FirstLine([string]$out) { (($out -split "`r?`n") | Select-Object -First 1).Trim() }

try {
    New-Item -ItemType Directory -Force $Root | Out-Null

    # 1. Missing settings.json.
    $cfg = New-Cfg 'c1'
    $s = Join-Path $cfg 'settings.json'
    $r = Invoke-Tool $cfg @('-Action', 'get')
    Assert-True '1: missing settings.json -> get off, with a reason, file not made' ($r.Code -eq 0 -and (Get-FirstLine $r.Out) -eq 'off' -and $r.Out -match 'reason: settings\.json not found' -and -not (Test-Path -LiteralPath $s)) $r.Out
    $r = Invoke-Tool $cfg @('-Action', 'set')
    $j = Read-Json $s
    Assert-True '1: set creates settings.json with autoUpdate true and the GitHub source' ($r.Code -eq 0 -and $j.extraKnownMarketplaces.'archi-magic'.autoUpdate -eq $true -and $j.extraKnownMarketplaces.'archi-magic'.source.source -eq 'github' -and $j.extraKnownMarketplaces.'archi-magic'.source.repo -eq 'zsenarchitect/archi-magic') $r.Out
    Assert-True '1: no backup for a new file; says when it applies' ((Get-Backups $cfg).Count -eq 0 -and $r.Out -match '/reload-plugins') $r.Out
    Assert-True '1: new file has no BOM' (Test-NoBom $s) ''
    $r = Invoke-Tool $cfg @('-Action', 'get')
    Assert-True '1: get after set -> on' ($r.Code -eq 0 -and (Get-FirstLine $r.Out) -eq 'on' -and $r.Out -match 'settings\.json has extraKnownMarketplaces\.archi-magic\.autoUpdate = true') $r.Out

    # 2. Entry missing, other keys present.
    $cfg = New-Cfg 'c2'
    $s = Join-Path $cfg 'settings.json'
    $orig = '{"theme":"dark","model":"opus","permissions":{"allow":["Bash(git status)"],"deny":[]},"enabledPlugins":{"archi-magic@archi-magic":true},"extraKnownMarketplaces":{"other":{"source":{"source":"github","repo":"someone/other"}}},"hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo hi"}]}]},"env":{"A":"1"},"note":"caf' + [char]0xE9 + '"}'
    [IO.File]::WriteAllText($s, $orig, $NoBom)
    $r = Invoke-Tool $cfg @('-Action', 'get')
    Assert-True '2: entry missing -> get off, names the missing entry' ((Get-FirstLine $r.Out) -eq 'off' -and $r.Out -match 'no extraKnownMarketplaces\.archi-magic entry') $r.Out
    $r = Invoke-Tool $cfg @('-Action', 'set')
    $j = Read-Json $s
    $ok = $r.Code -eq 0 -and $j.theme -eq 'dark' -and $j.model -eq 'opus' -and
        @($j.permissions.allow).Count -eq 1 -and @($j.permissions.allow)[0] -eq 'Bash(git status)' -and
        $null -ne $j.permissions.PSObject.Properties['deny'] -and @($j.permissions.deny).Count -eq 0 -and
        $j.enabledPlugins.'archi-magic@archi-magic' -eq $true -and
        $j.extraKnownMarketplaces.other.source.repo -eq 'someone/other' -and
        @($j.hooks.Stop)[0].hooks[0].command -eq 'echo hi' -and $j.env.A -eq '1' -and
        $j.note -eq ('caf' + [char]0xE9)
    Assert-True '2: set keeps every other key (nested objects, arrays, non-ASCII text)' $ok ([IO.File]::ReadAllText($s))
    Assert-True '2: set adds the entry with autoUpdate and source' ($j.extraKnownMarketplaces.'archi-magic'.autoUpdate -eq $true -and $j.extraKnownMarketplaces.'archi-magic'.source.repo -eq 'zsenarchitect/archi-magic') ([IO.File]::ReadAllText($s))
    $bk = Get-Backups $cfg
    Assert-True '2: one backup, equal to the old file' ($bk.Count -eq 1 -and [IO.File]::ReadAllText($bk[0].FullName) -eq $orig -and $r.Out -match 'Backup: ') $r.Out
    Assert-True '2: output has no BOM' (Test-NoBom $s) ''

    # 3. Entry present without autoUpdate.
    $cfg = New-Cfg 'c3'
    $s = Join-Path $cfg 'settings.json'
    [IO.File]::WriteAllText($s, '{"extraKnownMarketplaces":{"archi-magic":{"source":{"source":"git","url":"https://example.com/x.git"},"extra":1}}}', $NoBom)
    $r = Invoke-Tool $cfg @('-Action', 'get')
    Assert-True '3: entry without autoUpdate -> get off' ((Get-FirstLine $r.Out) -eq 'off' -and $r.Out -match 'entry archi-magic has no autoUpdate') $r.Out
    $r = Invoke-Tool $cfg @('-Action', 'set')
    $e = (Read-Json $s).extraKnownMarketplaces.'archi-magic'
    Assert-True '3: set adds autoUpdate, keeps the existing source and keys' ($r.Code -eq 0 -and $e.autoUpdate -eq $true -and $e.source.source -eq 'git' -and $e.source.url -eq 'https://example.com/x.git' -and $e.extra -eq 1) ([IO.File]::ReadAllText($s))

    # 4. Old file with a BOM: new file has none; the backup is byte-identical to the old file.
    $cfg = New-Cfg 'c4'
    $s = Join-Path $cfg 'settings.json'
    [IO.File]::WriteAllText($s, '{"theme":"light"}', (New-Object Text.UTF8Encoding $true))
    $before = [IO.File]::ReadAllBytes($s)
    $r = Invoke-Tool $cfg @('-Action', 'set')
    $bk = Get-Backups $cfg
    $same = $false
    if ($bk.Count -eq 1) { $after = [IO.File]::ReadAllBytes($bk[0].FullName); $same = ($after.Length -eq $before.Length) -and (-not (Compare-Object $before $after -SyncWindow 0)) }
    Assert-True '4: BOM input -> output without BOM, key kept' ($r.Code -eq 0 -and (Test-NoBom $s) -and (Read-Json $s).theme -eq 'light') $r.Out
    Assert-True '4: backup is byte-identical to the old file' $same $r.Out

    # 5. Already on: nothing written, no backup.
    $cfg = New-Cfg 'c5'
    $s = Join-Path $cfg 'settings.json'
    $text = '{"extraKnownMarketplaces":{"archi-magic":{"autoUpdate":true}},"theme":"x"}'
    [IO.File]::WriteAllText($s, $text, $NoBom)
    $r = Invoke-Tool $cfg @('-Action', 'set')
    Assert-True '5: already on -> no write, no backup' ($r.Code -eq 0 -and $r.Out -match 'already on' -and [IO.File]::ReadAllText($s) -eq $text -and (Get-Backups $cfg).Count -eq 0) $r.Out

    # 6. known_marketplaces.json from the /plugin menu: read, never written.
    $cfg = New-Cfg 'c6'
    $km = Join-Path $cfg 'plugins\known_marketplaces.json'
    $kmText = '{"archi-magic":{"source":{"source":"github","repo":"zsenarchitect/archi-magic"},"installLocation":"x","autoUpdate":true}}'
    [IO.File]::WriteAllText($km, $kmText, $NoBom)
    $r = Invoke-Tool $cfg @('-Action', 'get')
    Assert-True '6: known_marketplaces autoUpdate true -> on' ((Get-FirstLine $r.Out) -eq 'on' -and $r.Out -match 'known_marketplaces\.json') $r.Out
    $null = Invoke-Tool $cfg @('-Action', 'set')
    Assert-True '6: set never writes known_marketplaces.json' ([IO.File]::ReadAllText($km) -eq $kmText) ([IO.File]::ReadAllText($km))

    # 7. Explicit false in settings.json wins.
    $cfg = New-Cfg 'c7'
    [IO.File]::WriteAllText((Join-Path $cfg 'plugins\known_marketplaces.json'), '{"archi-magic":{"autoUpdate":true}}', $NoBom)
    [IO.File]::WriteAllText((Join-Path $cfg 'settings.json'), '{"extraKnownMarketplaces":{"archi-magic":{"autoUpdate":false}}}', $NoBom)
    $r = Invoke-Tool $cfg @('-Action', 'get')
    Assert-True '7: settings false wins over known true -> off' ((Get-FirstLine $r.Out) -eq 'off' -and $r.Out -match 'autoUpdate = false') $r.Out
    $r = Invoke-Tool $cfg @('-Action', 'set')
    Assert-True '7: set turns the explicit false to true' ($r.Code -eq 0 -and (Read-Json (Join-Path $cfg 'settings.json')).extraKnownMarketplaces.'archi-magic'.autoUpdate -eq $true) $r.Out

    # 8. Broken settings.json: exit 1, file unchanged, no backup.
    $cfg = New-Cfg 'c8'
    $s = Join-Path $cfg 'settings.json'
    [IO.File]::WriteAllText($s, '{broken', $NoBom)
    $r = Invoke-Tool $cfg @('-Action', 'set')
    Assert-True '8: broken JSON -> exit 1, unchanged, no backup' ($r.Code -eq 1 -and [IO.File]::ReadAllText($s) -eq '{broken' -and (Get-Backups $cfg).Count -eq 0) $r.Out
    $r = Invoke-Tool $cfg @('-Action', 'get')
    Assert-True '8: broken JSON -> get off, exit 0' ($r.Code -eq 0 -and (Get-FirstLine $r.Out) -eq 'off' -and $r.Out -match 'not valid JSON') $r.Out

    # 9. Unknown action.
    $r = Invoke-Tool (New-Cfg 'c9') @('-Action', 'bogus')
    Assert-True '9: unknown action -> exit 2' ($r.Code -eq 2) $r.Out
}
finally {
    Remove-Item Env:\CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $Root -ErrorAction SilentlyContinue
}
Write-Host ("{0} assertion(s), {1} failure(s)" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL: no assertions ran'; exit 1 }
if ($script:Fail -gt 0) { exit 1 }
exit 0
