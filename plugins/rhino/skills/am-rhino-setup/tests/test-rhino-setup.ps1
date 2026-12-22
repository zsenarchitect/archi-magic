<#
.SYNOPSIS
  Tests for rhino-setup.ps1 (issues #290 and #305). Hermetic: temp settings file, temp USERPROFILE,
  APPDATA, CLAUDE_CONFIG_DIR and ProgramFiles, a PATH with only Windows folders (plus a node stub
  for the default-run case). Never reads or writes the real ~/.claude, never runs Yak, Rhino or
  RhinoCode (the fake Rhino files are empty and never started).

  Cases:
    1. -AskRules on a new settings file: 2 x $WriteTools ask rules, console names only the first 3.
    2. -AskRules again: nothing to change, no backup.
    3. -NoAsk: removes this script's ask rules except the always-ask core, adds the two server allow rules, keeps
       every other key and rule, writes a backup.
    4. Default run (no switch) in do-not-ask mode: does not add the other ask rules back.
    5. Explicit -AskRules: asks again, removes the two server allow rules, keeps the user's own.
    6. -Verify on a machine that is not set up: exit 6, short output, each problem named once,
       RhinoCode fallback hint.
    7. -NoAsk with -AskRules: exit 5. Invalid JSON: exit 5 and the file is unchanged.
    8. Tool inventory (rhino-mcp-tool-inventory.json): every class-ask tool is in $WriteTools, every
       $WriteTools entry is in the inventory, every tool has a valid class, always_ask equals $CoreTools.
    9. -Verify in do-not-ask mode: no warning for the core rules, a warning when one is missing.
   10. Rhino 9 (connector built in): selected when it is the only Rhino, never runs Yak, router and
       old-package checks, default-version check. Rhino 8 stays the default when both are installed.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\rhino\skills\am-rhino-setup\tests\test-rhino-setup.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Setup = (Resolve-Path (Join-Path $PSScriptRoot '..\scripts\rhino-setup.ps1')).Path
$Root = Join-Path ([IO.Path]::GetTempPath()) ("am-rhino-setup-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$script:Fail = 0; $script:Asserts = 0
$PluginAsk = 'mcp__plugin_rhino-mcp_rhino__run_python'
$ManualAsk = 'mcp__rhino__g2_start'
$FourthName = 'mcp__plugin_rhino-mcp_rhino__open_doc'

# Read $WriteTools from the script text (a literal array of strings). Does not run the script.
$parse = [System.Management.Automation.Language.Parser]::ParseFile($Setup, [ref]$null, [ref]$null)
$assign = $parse.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    $n.Left.Extent.Text -eq '$WriteTools' }, $true) | Select-Object -First 1
$WriteTools = @(& ([scriptblock]::Create($assign.Right.Extent.Text)))
$assign2 = $parse.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and
    $n.Left.Extent.Text -eq '$CoreTools' }, $true) | Select-Object -First 1
$CoreTools = @(& ([scriptblock]::Create($assign2.Right.Extent.Text)))
$CoreRules = @($CoreTools | ForEach-Object { "mcp__plugin_rhino-mcp_rhino__$_"; "mcp__rhino__$_" })
$NRules = 2 * $WriteTools.Count        # plugin name form + manual name form
$NMore = $NRules - 3                   # console names only the first 3

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name :`n$detail" }
}
function Read-Settings([string]$p) { return ([IO.File]::ReadAllText($p) | ConvertFrom-Json) }

$envNames = @('USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'CLAUDE_CODE_EXECPATH', 'CLAUDE_CONFIG_DIR', 'ProgramFiles', 'ARCHI_MAGIC_PROGRAM_FILES', 'PATH', 'RHINO_MCP_DEFAULT_VERSION')
function Invoke-Setup([string]$HomeDir, [string[]]$ArgList, [switch]$WithNode) {
    $saved = @{}
    foreach ($n in $envNames) { $saved[$n] = [Environment]::GetEnvironmentVariable($n, 'Process') }
    try {
        $win = $env:SystemRoot
        $path = "$win\System32;$win;$win\System32\WindowsPowerShell\v1.0"
        if ($WithNode) { $path = (Join-Path $HomeDir 'bin') + ';' + $path }
        [Environment]::SetEnvironmentVariable('USERPROFILE', (Join-Path $HomeDir 'user'), 'Process')
        [Environment]::SetEnvironmentVariable('APPDATA', (Join-Path $HomeDir 'appdata'), 'Process')
        # Find-ClaudeCli must not find the real CLI of this computer (issue #658).
        [Environment]::SetEnvironmentVariable('LOCALAPPDATA', (Join-Path $HomeDir 'localappdata'), 'Process')
        [Environment]::SetEnvironmentVariable('CLAUDE_CODE_EXECPATH', $null, 'Process')
        [Environment]::SetEnvironmentVariable('CLAUDE_CONFIG_DIR', (Join-Path $HomeDir 'claude'), 'Process')
        [Environment]::SetEnvironmentVariable('ProgramFiles', (Join-Path $HomeDir 'pf'), 'Process')
        # Windows does not pass a changed ProgramFiles to child processes; the script reads this instead.
        [Environment]::SetEnvironmentVariable('ARCHI_MAGIC_PROGRAM_FILES', (Join-Path $HomeDir 'pf'), 'Process')
        [Environment]::SetEnvironmentVariable('PATH', $path, 'Process')
        [Environment]::SetEnvironmentVariable('RHINO_MCP_DEFAULT_VERSION', $null, 'Process')
        $exe = Join-Path $PSHOME 'powershell.exe'
        # Native stderr with EAP=Stop is a terminating error in PS 5.1; collect it as text instead.
        $ErrorActionPreference = 'Continue'
        $out = (& $exe -NoProfile -ExecutionPolicy Bypass -File $Setup @ArgList 2>&1 | ForEach-Object { "$_" }) -join "`n"
        return @{ Code = $LASTEXITCODE; Out = $out }
    } finally {
        $ErrorActionPreference = 'Stop'
        foreach ($n in $envNames) { [Environment]::SetEnvironmentVariable($n, $saved[$n], 'Process') }
    }
}
function New-Home([string]$name, [switch]$FakeRhino, [switch]$FakePackage, [switch]$NodeStub, [switch]$FakeRhino9, [switch]$StagedRouter, [string[]]$Packages = @()) {
    $h = Join-Path $Root $name
    foreach ($d in 'user', 'appdata', 'claude', 'pf', 'bin') { New-Item -ItemType Directory -Force (Join-Path $h $d) | Out-Null }
    if ($FakeRhino) {
        $sys = Join-Path $h 'pf\Rhino 8\System'
        New-Item -ItemType Directory -Force $sys | Out-Null
        foreach ($f in 'Rhino.exe', 'RhinoCode.exe', 'Yak.exe') { [IO.File]::WriteAllBytes((Join-Path $sys $f), [byte[]]@()) }
    }
    if ($FakePackage) {
        New-Item -ItemType Directory -Force (Join-Path $h 'appdata\McNeel\Rhinoceros\packages\8.0\Rhino-MCP-Platform\0.3.0') | Out-Null
    }
    if ($FakeRhino9) {
        $sys = Join-Path $h 'pf\Rhino 9\System'
        New-Item -ItemType Directory -Force $sys | Out-Null
        # No Yak.exe: a run that needs Yak fails with exit 3.
        foreach ($f in 'Rhino.exe', 'RhinoCode.exe') { [IO.File]::WriteAllBytes((Join-Path $sys $f), [byte[]]@()) }
    }
    $data = Join-Path $h 'appdata\McNeel\Rhinoceros'
    if ($StagedRouter) {
        New-Item -ItemType Directory -Force (Join-Path $data 'ai\bin') | Out-Null
        [IO.File]::WriteAllBytes((Join-Path $data 'ai\bin\rhino-mcp-router.exe'), [byte[]]@())
    }
    foreach ($p in $Packages) {       # for example '8.0\0.4.1'
        $v, $n = $p -split '\\'
        foreach ($rid in 'win-x64', 'win-arm64') {
            $d = Join-Path $data "packages\$v\Rhino-MCP-Platform\$n\router\$rid"
            New-Item -ItemType Directory -Force $d | Out-Null
            [IO.File]::WriteAllBytes((Join-Path $d 'rhino-mcp-router.exe'), [byte[]]@())
        }
    }
    if ($NodeStub) {
        [IO.File]::WriteAllText((Join-Path $h 'bin\node.cmd'), "@echo v20.0.0`r`n")
    }
    return $h
}

try {
    New-Item -ItemType Directory -Force $Root | Out-Null

    # 1. -AskRules on a new file.
    $h = New-Home 'one'
    $s = Join-Path $h 'claude\settings.json'
    $r = Invoke-Setup $h @('-AskRules', '-SettingsPath', $s)
    $ask = @((Read-Settings $s).permissions.ask)
    Assert-True 'askrules: exit 0' ($r.Code -eq 0) $r.Out
    Assert-True "askrules: $NRules rules written, both name forms" ($ask.Count -eq $NRules -and ($ask -contains $PluginAsk) -and ($ask -contains $ManualAsk)) ($ask -join ', ')
    Assert-True 'askrules: console shows count and first names only' ($r.Out -match "Added $NRules ask rule\(s\): .+ and $NMore more" -and $r.Out -notmatch [regex]::Escape($FourthName)) $r.Out

    # 2. Run again: nothing to change.
    $r = Invoke-Setup $h @('-AskRules', '-SettingsPath', $s)
    Assert-True 'askrules again: no change, no backup' ($r.Code -eq 0 -and $r.Out -match 'already present' -and @(Get-ChildItem (Split-Path $s) -Filter '*.am-rhino-backup-*').Count -eq 0) $r.Out

    # 3. -NoAsk on a file with other keys and the user's own rules.
    $h = New-Home 'three' -FakeRhino -FakePackage -NodeStub
    $s = Join-Path $h 'claude\settings.json'
    $seed = [ordered]@{
        model = 'example-model'
        permissions = [ordered]@{ allow = @('Bash(git status)'); ask = @('Bash(git push:*)', $PluginAsk, $ManualAsk); deny = @('Bash(rm -rf:*)') }
        env = [ordered]@{ EXAMPLE = '1' }
    }
    [IO.File]::WriteAllText($s, ($seed | ConvertTo-Json -Depth 10), (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Setup $h @('-NoAsk', '-SettingsPath', $s)
    $j = Read-Settings $s
    $allow = @($j.permissions.allow); $ask = @($j.permissions.ask)
    Assert-True 'noask: exit 0' ($r.Code -eq 0) $r.Out
    $others = @($ask | Where-Object { $_ -like 'Bash(*' })
    $rhinoAsk = @($ask | Where-Object { $_ -like 'mcp__*' })
    Assert-True 'noask: keeps the always-ask core (both name forms), removes the other Rhino ask rules' (($others -join '|') -eq 'Bash(git push:*)' -and $rhinoAsk.Count -eq $CoreRules.Count -and @($CoreRules | Where-Object { $rhinoAsk -notcontains $_ }).Count -eq 0 -and $rhinoAsk -notcontains $PluginAsk -and $rhinoAsk -notcontains $ManualAsk) ($ask -join ', ')
    Assert-True 'noask: console names the always-ask core' ($r.Out -match 'still asks before 4 tools: install_rhino_mcp_platform, _router_quit_app') $r.Out
    Assert-True 'noask: adds both server allow rules, keeps user allow' (($allow -contains 'Bash(git status)') -and ($allow -contains 'mcp__plugin_rhino-mcp_rhino') -and ($allow -contains 'mcp__rhino')) ($allow -join ', ')
    Assert-True 'noask: other keys unchanged' ($j.model -eq 'example-model' -and $j.env.EXAMPLE -eq '1' -and (@($j.permissions.deny) -join '|') -eq 'Bash(rm -rf:*)') ($j | ConvertTo-Json -Depth 10)
    Assert-True 'noask: backup written' (@(Get-ChildItem (Split-Path $s) -Filter '*.am-rhino-backup-*').Count -eq 1) $r.Out

    # 4. Default run in do-not-ask mode: the ask rules stay out.
    $r = Invoke-Setup $h @('-SettingsPath', $s) -WithNode
    $ask = @((Read-Settings $s).permissions.ask)
    Assert-True 'default run: respects do-not-ask mode, core stays' ((@($ask | Where-Object { $_ -like 'mcp__*' }).Count -eq $CoreRules.Count) -and $ask -notcontains $PluginAsk -and $r.Out -match 'Ask rules skipped' -and $r.Out -match 'Do-not-ask mode: on') $r.Out

    # 4b. -Verify in do-not-ask mode: core present = no ask-rule warning; core rule missing = a warning.
    $r = Invoke-Setup $h @('-Verify', '-SettingsPath', $s)
    Assert-True 'verify in do-not-ask mode: core present, no warning about ask rules' ($r.Out -match 'Do-not-ask mode: on' -and $r.Out -match 'Always-ask core: 8 ask rules present' -and $r.Out -notmatch 'ask rule\(s\)') $r.Out
    $j = Read-Settings $s
    $j.permissions.ask = @($j.permissions.ask | Where-Object { $_ -ne 'mcp__rhino___router_quit_app' })
    [IO.File]::WriteAllText($s, ($j | ConvertTo-Json -Depth 10), (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Setup $h @('-Verify', '-SettingsPath', $s)
    Assert-True 'verify in do-not-ask mode: warns when a core rule is missing' ($r.Out -match 'WARNING: Do-not-ask mode is on, but 1 always-ask rule\(s\) are missing \(mcp__rhino___router_quit_app\)') $r.Out
    $j = Read-Settings $s
    $j.permissions.ask = @($j.permissions.ask) + 'mcp__rhino__run_python' + 'mcp__rhino___router_quit_app'
    [IO.File]::WriteAllText($s, ($j | ConvertTo-Json -Depth 10), (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Setup $h @('-Verify', '-SettingsPath', $s)
    Assert-True 'verify in do-not-ask mode: warns about a non-core ask rule that remains' ($r.Out -match 'WARNING: Do-not-ask mode is on, but 1 Rhino ask rule\(s\) remain') $r.Out

    # 5. Explicit -AskRules turns asking back on.
    $r = Invoke-Setup $h @('-AskRules', '-SettingsPath', $s)
    $j = Read-Settings $s
    $allow = @($j.permissions.allow); $ask = @($j.permissions.ask)
    Assert-True 'explicit askrules: asks again' ($r.Code -eq 0 -and $ask.Count -eq ($NRules + 1) -and $ask[0] -eq 'Bash(git push:*)') $r.Out
    Assert-True 'explicit askrules: removes server allow rules, keeps user allow' ((($allow -join '|') -eq 'Bash(git status)')) ($allow -join ', ')

    # 6. -Verify on a machine that is not set up (no node, no plugin, no package, no ask rules).
    $h = New-Home 'six' -FakeRhino
    $s = Join-Path $h 'claude\settings.json'
    [IO.File]::WriteAllText($s, '{"permissions":{"allow":[]}}', (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Setup $h @('-Verify', '-SettingsPath', $s)
    $lines = @(($r.Out -split "`r?`n") | Where-Object { $_.Trim() })
    $warnings = @($lines | Where-Object { $_ -match 'WARNING:' })
    Assert-True 'verify: exit 6' ($r.Code -eq 6) $r.Out
    Assert-True 'verify: missing rules as count and first names' ($r.Out -match "$NRules of $NRules ask rules missing \(.+ and $NMore more\)" -and $r.Out -notmatch [regex]::Escape($FourthName)) $r.Out
    Assert-True 'verify: each problem named once (warning lines = problem count)' ($r.Out -match "Finished with $($warnings.Count) problem\(s\), one per WARNING line above" -and @($lines | Where-Object { $_ -match 'ask rules missing' }).Count -eq 1) $r.Out
    Assert-True 'verify: under 25 lines' ($lines.Count -lt 25) "$($lines.Count) lines`n$($r.Out)"
    Assert-True 'verify: RhinoCode fallback hint' ($r.Out -match 'RhinoCode fallback \(info\)') $r.Out
    $full = [regex]::Match($r.Out, 'Full list: (\S+ask-rules-missing\.txt)').Groups[1].Value
    Assert-True 'verify: full list in the log folder' ($full -and (Test-Path $full) -and @([IO.File]::ReadAllLines($full) | Where-Object { $_ }).Count -eq $NRules) "file: $full"
    Assert-True 'verify: settings not changed' ([IO.File]::ReadAllText($s) -eq '{"permissions":{"allow":[]}}') ([IO.File]::ReadAllText($s))

    # 7. Conflicting switches and invalid JSON.
    $r = Invoke-Setup $h @('-NoAsk', '-AskRules', '-SettingsPath', $s)
    Assert-True 'noask + askrules: exit 5' ($r.Code -eq 5) $r.Out
    [IO.File]::WriteAllText($s, '{ not json', (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Setup $h @('-NoAsk', '-SettingsPath', $s)
    Assert-True 'noask on invalid JSON: exit 5, file unchanged' ($r.Code -eq 5 -and [IO.File]::ReadAllText($s) -eq '{ not json') $r.Out

    # 8. Tool inventory against $WriteTools. Add a tool to the inventory when you bump the plugin pin.
    $invPath = Join-Path $PSScriptRoot 'rhino-mcp-tool-inventory.json'
    $inv = [IO.File]::ReadAllText($invPath) | ConvertFrom-Json
    $tools = @($inv.tools)
    $classes = @('ask', 'read-only', 'view-change')
    $noClass = @($tools | Where-Object { $classes -notcontains $_.class } | ForEach-Object { $_.name })
    $askNames = @($tools | Where-Object { $_.class -eq 'ask' } | ForEach-Object { $_.name })
    $invNames = @($tools | ForEach-Object { $_.name })
    $missingAsk = @($askNames | Where-Object { $WriteTools -notcontains $_ })
    $notInInv = @($WriteTools | Where-Object { $invNames -notcontains $_ })
    $notAsk = @($WriteTools | Where-Object { $askNames -notcontains $_ })
    Assert-True 'inventory: every tool has a class (ask, read-only, view-change)' ($noClass.Count -eq 0 -and $tools.Count -gt 0) ('no valid class: ' + ($noClass -join ', '))
    Assert-True 'inventory: every class-ask tool is in $WriteTools' ($missingAsk.Count -eq 0) ('ask tool without rule: ' + ($missingAsk -join ', '))
    Assert-True 'inventory: every $WriteTools entry is in the inventory' ($notInInv.Count -eq 0) ('not in inventory: ' + ($notInInv -join ', '))
    Assert-True 'inventory: every $WriteTools entry has class ask' ($notAsk.Count -eq 0) ('not class ask: ' + ($notAsk -join ', '))
    Assert-True 'inventory: names unique, pinned_sha and checklist present' (($invNames | Select-Object -Unique).Count -eq $invNames.Count -and $inv.pinned_sha -match '^[0-9a-f]{40}$' -and @($inv.pin_bump_checklist).Count -gt 0) $invPath
    $coreInv = @($tools | Where-Object { $_.always_ask -eq $true } | ForEach-Object { $_.name })
    $coreBad = @($coreInv | Where-Object { $CoreTools -notcontains $_ }) + @($CoreTools | Where-Object { $coreInv -notcontains $_ })
    Assert-True 'inventory: always_ask tools equal $CoreTools and are class ask' ($coreBad.Count -eq 0 -and @($tools | Where-Object { $_.always_ask -eq $true -and $_.class -ne 'ask' }).Count -eq 0) ('differs: ' + ($coreBad -join ', '))
    $mp = Join-Path $PSScriptRoot '..\..\..\.claude-plugin\marketplace.json'
    if (Test-Path $mp) { Assert-True 'inventory: pinned_sha equals the marketplace pin' ([IO.File]::ReadAllText($mp) -match [regex]::Escape($inv.pinned_sha)) $mp }

    # 10. Rhino 9: the connector is built in.
    $verWarn = 'WARNING: RHINO_MCP_DEFAULT_VERSION is not 9'
    $routerWarn = 'WARNING: The router file is missing'
    $oldPkgWarn = 'WARNING: An old Rhino-MCP-Platform package is installed for Rhino 9'

    $h = New-Home 'r9only' -FakeRhino9 -NodeStub
    $s = Join-Path $h 'claude\settings.json'
    $r = Invoke-Setup $h @('-Install', '-SettingsPath', $s) -WithNode
    Assert-True 'rhino 9 only: selected without a switch, no Yak, exit 0' ($r.Code -eq 0 -and $r.Out -match 'Using Rhino 9' -and $r.Out -match 'connector built in' -and $r.Out -notmatch 'yak') $r.Out
    Assert-True 'rhino 9 only: says to start Rhino 9 once' ($r.Out -match 'NEXT: Start Rhino 9 once') $r.Out
    $r = Invoke-Setup $h @('-Install', '-Force', '-SettingsPath', $s) -WithNode
    Assert-True 'rhino 9: -Force does not run Yak either' ($r.Code -eq 0 -and $r.Out -notmatch 'yak') $r.Out
    $r = Invoke-Setup $h @('-Install', '-RhinoVersion', '8', '-SettingsPath', $s) -WithNode
    Assert-True 'rhino 9 only: explicit 8 still exits 2' ($r.Code -eq 2) $r.Out
    $r = Invoke-Setup $h @('-Install', '-SettingsPath', $s)
    Assert-True 'rhino 9 without Node.js: exit 7, names MCPConnect' ($r.Code -eq 7 -and $r.Out -match 'MCPConnect') $r.Out
    $r = Invoke-Setup $h @('-Verify', '-SettingsPath', $s) -WithNode
    Assert-True 'rhino 9 verify: no router = warning, no package warning' ($r.Out -match $routerWarn -and $r.Out -notmatch 'is not installed for Rhino' -and $r.Out -notmatch $oldPkgWarn) $r.Out
    Assert-True 'rhino 9 verify: default version not set = warning' ($r.Out -match $verWarn) $r.Out

    $h = New-Home 'r9ready' -FakeRhino9 -NodeStub -StagedRouter
    $s = Join-Path $h 'claude\settings.json'
    [IO.File]::WriteAllText($s, '{"env":{"RHINO_MCP_DEFAULT_VERSION":"9"}}', (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Setup $h @('-AskRules', '-SettingsPath', $s) -WithNode
    New-Item -ItemType Directory -Force (Join-Path $h 'claude\plugins') | Out-Null
    [IO.File]::WriteAllText((Join-Path $h 'claude\plugins\installed_plugins.json'), '{"plugins":{"rhino-mcp@archi-magic":[]}}', (New-Object Text.UTF8Encoding $false))
    $r = Invoke-Setup $h @('-Verify', '-SettingsPath', $s) -WithNode
    Assert-True 'rhino 9 ready: verify exit 0, no warning' ($r.Code -eq 0 -and $r.Out -notmatch 'WARNING') $r.Out

    $h = New-Home 'r9old' -FakeRhino9 -NodeStub -StagedRouter -Packages '9.0\0.1.5'
    $r = Invoke-Setup $h @('-Verify', '-SettingsPath', (Join-Path $h 'claude\settings.json')) -WithNode
    Assert-True 'rhino 9 with an old 9.0 package: warning with the uninstall command' ($r.Out -match $oldPkgWarn -and $r.Out -match 'uninstall Rhino-MCP-Platform') $r.Out

    $h = New-Home 'both' -FakeRhino -FakeRhino9 -NodeStub -Packages '8.0\0.4.1'
    $s = Join-Path $h 'claude\settings.json'
    $r = Invoke-Setup $h @('-Verify', '-SettingsPath', $s) -WithNode
    Assert-True 'rhino 8 and 9: Rhino 8 stays the default' ($r.Out -match 'Rhino-MCP-Platform: 0\.4\.1 \(Rhino 8\)' -and $r.Out -match 'Also found Rhino 9' -and $r.Out -notmatch $verWarn) $r.Out
    $r = Invoke-Setup $h @('-Verify', '-RhinoVersion', '9', '-SettingsPath', $s) -WithNode
    Assert-True 'rhino 8 and 9, 9 selected: notes the Rhino 8 router, no router warning' ($r.Out -match 'Grasshopper 2 tools' -and $r.Out -notmatch $routerWarn) $r.Out
} finally {
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Root
}

Write-Host ''
Write-Host "$($script:Asserts - $script:Fail) of $($script:Asserts) checks passed."
if ($script:Fail -gt 0) { exit 1 }
exit 0
