<#
.SYNOPSIS
  Tests scripts\install-provider.ps1 against a temp workspace and a fake pyrevit (a .cmd that logs its args).
  Never touches a real workspace or user config: every case uses scope project in a temp folder.

  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test-install-provider.ps1
  Exit 0 = all checks pass.
#>
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).ProviderPath
$Script = Join-Path $Repo 'scripts\install-provider.ps1'
$Base = Join-Path ([IO.Path]::GetTempPath()) ('am-prov-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $Base | Out-Null
$utf8 = New-Object System.Text.UTF8Encoding $false
$script:Fail = 0; $script:Checks = 0

function Check([bool]$ok, [string]$name) {
    $script:Checks++
    if ($ok) { Write-Host "  ok   $name" } else { Write-Host "  FAIL $name"; $script:Fail++ }
}
function Run-Install([string[]]$extra) {
    $ErrorActionPreference = 'Continue'
    $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Script @extra 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Out = $out }
}

# Fake pyrevit: logs the folder and the arguments.
$fake = Join-Path $Base 'fake-pyrevit.cmd'
$log = Join-Path $Base 'pyrevit-log.txt'
[IO.File]::WriteAllText($fake, "@echo off`r`necho %CD%^|%*>>`"$log`"`r`nexit /b 0`r`n", $utf8)

$expectedSkills = @()
foreach ($r in @((Join-Path $Repo 'skills')) + @(Get-ChildItem (Join-Path $Repo 'plugins') -Directory | ForEach-Object { Join-Path $_.FullName 'skills' })) {
    if (Test-Path $r) { foreach ($d in Get-ChildItem $r -Directory) { if (Test-Path (Join-Path $d.FullName 'SKILL.md')) { $expectedSkills += $d.Name } } }
}
Check ($expectedSkills.Count -gt 10) "repo has skill folders ($($expectedSkills.Count))"

try {
    # ---- cursor, project scope ----
    Write-Host 'Case: cursor project install'
    $ws = Join-Path $Base 'ws-cursor'
    New-Item -ItemType Directory -Path $ws | Out-Null
    $agents = Join-Path $ws 'AGENTS.md'
    $userText = "# My own rules`r`n`r`nKeep this line.`r`n"
    [IO.File]::WriteAllText($agents, $userText, $utf8)
    # A pre-existing folder with a skill name must be skipped, not changed.
    $skillsDir = Join-Path $ws '.cursor\skills'
    New-Item -ItemType Directory -Path (Join-Path $skillsDir $expectedSkills[0]) -Force | Out-Null
    [IO.File]::WriteAllText((Join-Path $skillsDir "$($expectedSkills[0])\mine.txt"), 'mine', $utf8)

    $w = Run-Install @('-Provider', 'cursor', '-Workspace', $ws, '-PyRevit', $fake, '-WhatIf')
    Check ($w.Code -eq 0) 'WhatIf exits 0'
    Check ($w.Out -match 'what-if') 'WhatIf prints actions'
    Check (-not (Test-Path (Join-Path $skillsDir $expectedSkills[1]))) 'WhatIf creates no junction'
    Check (([IO.File]::ReadAllText($agents)) -ceq $userText) 'WhatIf leaves AGENTS.md alone'
    Check (-not (Test-Path $log)) 'WhatIf does not run pyrevit'

    $r1 = Run-Install @('-Provider', 'cursor', '-Workspace', $ws, '-PyRevit', $fake)
    Check ($r1.Code -eq 0) 'install exits 0'
    $linked = 0
    foreach ($n in $expectedSkills | Select-Object -Skip 1) {
        $p = Join-Path $skillsDir $n
        if ((Test-Path $p) -and ((Get-Item $p -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path (Join-Path $p 'SKILL.md'))) { $linked++ }
    }
    Check ($linked -eq ($expectedSkills.Count - 1)) "junctions made for all other skills ($linked)"
    Check (Test-Path (Join-Path $skillsDir "$($expectedSkills[0])\mine.txt")) 'existing folder kept'
    Check (-not ((Get-Item (Join-Path $skillsDir $expectedSkills[0]) -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) 'existing folder is not replaced by a junction'
    Check ($r1.Out -match 'skip') 'skip is reported'

    $t1 = [IO.File]::ReadAllText($agents)
    Check ($t1.StartsWith($userText)) 'user text kept at the top'
    Check (([regex]::Matches($t1, [regex]::Escape('<!-- archi-magic:begin -->'))).Count -eq 1) 'one begin marker'
    Check ($t1.Contains((Join-Path $Repo 'providers\shared\ARCHI-MAGIC.md'))) 'block names the absolute shared file'
    $logText = [IO.File]::ReadAllText($log)
    Check ($logText -match [regex]::Escape('|mcp install cursor --project')) 'pyrevit called: mcp install cursor --project'
    Check ($logText.ToLower().Contains($ws.ToLower())) 'pyrevit ran in the workspace folder'

    $r2 = Run-Install @('-Provider', 'cursor', '-Workspace', $ws, '-PyRevit', $fake)
    Check ($r2.Code -eq 0) 'second install exits 0'
    Check (([IO.File]::ReadAllText($agents)) -ceq $t1) 'second install: AGENTS.md unchanged (idempotent)'

    # User edits between the markers are replaced; text outside stays.
    $t1b = $t1 + "Text after the block.`r`n"
    [IO.File]::WriteAllText($agents, $t1b, $utf8)
    Run-Install @('-Provider', 'cursor', '-Workspace', $ws, '-PyRevit', $fake) | Out-Null
    Check (([IO.File]::ReadAllText($agents)) -ceq $t1b) 'text after the block kept'

    # ---- remove ----
    Write-Host 'Case: cursor remove'
    [IO.File]::WriteAllText($agents, $t1, $utf8)
    Remove-Item $log -ErrorAction SilentlyContinue
    $rm = Run-Install @('-Provider', 'cursor', '-Workspace', $ws, '-PyRevit', $fake, '-Remove')
    Check ($rm.Code -eq 0) 'remove exits 0'
    $left = 0
    foreach ($n in $expectedSkills | Select-Object -Skip 1) { if (Test-Path (Join-Path $skillsDir $n)) { $left++ } }
    Check ($left -eq 0) 'junctions removed'
    Check (Test-Path (Join-Path $skillsDir "$($expectedSkills[0])\mine.txt")) 'user folder still there after remove'
    foreach ($n in $expectedSkills) {
        $found = @(Get-ChildItem (Join-Path $Repo 'skills'), (Join-Path $Repo 'plugins') -Directory -Recurse -Filter $n -ErrorAction SilentlyContinue)
        if ($found.Count -eq 0) { Check $false "repo skill $n still exists"; break }
    }
    $t2 = [IO.File]::ReadAllText($agents)
    Check (-not $t2.Contains('archi-magic:begin')) 'managed block removed'
    Check ($t2.Trim() -ceq $userText.Trim()) 'user text kept after remove'
    $logText2 = [IO.File]::ReadAllText($log)
    Check ($logText2 -match [regex]::Escape('|mcp uninstall cursor --project')) 'pyrevit called: mcp uninstall cursor --project'

    # ---- block only: file made by the installer is deleted again ----
    Write-Host 'Case: opencode in an empty workspace'
    $ws2 = Join-Path $Base 'ws-opencode'
    New-Item -ItemType Directory -Path $ws2 | Out-Null
    Remove-Item $log -ErrorAction SilentlyContinue
    Run-Install @('-Provider', 'opencode', '-Workspace', $ws2, '-PyRevit', $fake) | Out-Null
    Check (Test-Path (Join-Path $ws2 'AGENTS.md')) 'AGENTS.md created'
    Check (Test-Path (Join-Path $ws2 '.opencode\skills')) 'opencode skills folder created'
    Check (([IO.File]::ReadAllText($log)) -match [regex]::Escape('|mcp install opencode --project')) 'pyrevit: mcp install opencode --project'
    Run-Install @('-Provider', 'opencode', '-Workspace', $ws2, '-PyRevit', $fake, '-Remove') | Out-Null
    Check (-not (Test-Path (Join-Path $ws2 'AGENTS.md'))) 'AGENTS.md deleted again (held only the block)'

    # ---- codex project: no --project, no pyrevit call ----
    Write-Host 'Case: codex project scope'
    $ws3 = Join-Path $Base 'ws-codex'
    New-Item -ItemType Directory -Path $ws3 | Out-Null
    Remove-Item $log -ErrorAction SilentlyContinue
    $cx = Run-Install @('-Provider', 'codex', '-Workspace', $ws3, '-PyRevit', $fake)
    Check ($cx.Out -match 'no --project') 'codex: says there is no --project'
    Check (-not (Test-Path $log)) 'codex project: pyrevit not called'
    Check (Test-Path (Join-Path $ws3 '.agents\skills')) 'codex skills in .agents\skills'

    # ---- gemini: GEMINI.md, snippet only ----
    Write-Host 'Case: gemini'
    $ws4 = Join-Path $Base 'ws-gemini'
    New-Item -ItemType Directory -Path $ws4 | Out-Null
    Remove-Item $log -ErrorAction SilentlyContinue
    $gm = Run-Install @('-Provider', 'gemini', '-Workspace', $ws4, '-PyRevit', $fake)
    Check (Test-Path (Join-Path $ws4 'GEMINI.md')) 'GEMINI.md created'
    Check ($gm.Out -match 'mcpServers') 'gemini: snippet printed'
    Check (-not (Test-Path $log)) 'gemini: pyrevit not called'
    Check (-not (Test-Path (Join-Path $ws4 '.gemini\settings.json'))) 'gemini: settings.json not written'

    # ---- antigravity: AGENTS.md, .agents\skills, mcp_config.json, hooks.json ----
    Write-Host 'Case: antigravity (existing config merge, what-if, idempotency, remove)'
    $ws6 = Join-Path $Base 'ws-antigravity'
    $ws6Agents = Join-Path $ws6 '.agents'
    New-Item -ItemType Directory -Path $ws6Agents -Force | Out-Null
    $agyText = "# Own rules`r`n"
    [IO.File]::WriteAllText((Join-Path $ws6 'AGENTS.md'), $agyText, $utf8)
    $mcpFile6 = Join-Path $ws6Agents 'mcp_config.json'
    $origMcp = "{`r`n  `"customFlag`": true,`r`n  `"mcpServers`": {`r`n    `"rhino-mcp`": {`r`n      `"command`": `"node`",`r`n      `"args`": [`"router-launcher.mjs`"]`r`n    }`r`n  }`r`n}`r`n"
    [IO.File]::WriteAllText($mcpFile6, $origMcp, $utf8)
    $hooksFile6 = Join-Path $ws6Agents 'hooks.json'
    $origHooks = "{`r`n  `"user-custom-hook`": {`r`n    `"SessionStart`": [`r`n      { `"type`": `"command`", `"command`": `"echo keep`", `"timeout`": 5 }`r`n    ]`r`n  }`r`n}`r`n"
    [IO.File]::WriteAllText($hooksFile6, $origHooks, $utf8)
    Remove-Item $log -ErrorAction SilentlyContinue

    $agW = Run-Install @('-Provider', 'antigravity', '-Workspace', $ws6, '-PyRevit', $fake, '-WhatIf')
    Check ($agW.Code -eq 0) 'antigravity: WhatIf exits 0'
    Check ($agW.Out -match 'what-if') 'antigravity: WhatIf prints plan'
    Check (-not (Test-Path (Join-Path $ws6Agents 'skills'))) 'antigravity: WhatIf creates no skills folder'
    Check (([IO.File]::ReadAllText((Join-Path $ws6 'AGENTS.md'))) -ceq $agyText) 'antigravity: WhatIf leaves AGENTS.md unchanged'
    Check (([IO.File]::ReadAllText($mcpFile6)) -ceq $origMcp) 'antigravity: WhatIf leaves mcp_config.json unchanged'
    Check (([IO.File]::ReadAllText($hooksFile6)) -ceq $origHooks) 'antigravity: WhatIf leaves hooks.json unchanged'

    $ag = Run-Install @('-Provider', 'antigravity', '-Workspace', $ws6, '-PyRevit', $fake)
    Check ($ag.Code -eq 0) 'antigravity: install exits 0'
    $agSkills = Join-Path $ws6Agents 'skills'
    $agLinked = @(Get-ChildItem $agSkills -Directory -Force | Where-Object { ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path (Join-Path $_.FullName 'SKILL.md')) }).Count
    Check ($agLinked -eq $expectedSkills.Count) "antigravity: junctions in .agents\skills ($agLinked)"
    $agT = [IO.File]::ReadAllText((Join-Path $ws6 'AGENTS.md'))
    Check ($agT.StartsWith($agyText) -and $agT.Contains('archi-magic:begin')) 'antigravity: block added to AGENTS.md, user text kept'
    Check (-not (Test-Path (Join-Path $ws6 'GEMINI.md'))) 'antigravity: GEMINI.md not created'
    Check (-not (Test-Path $log)) 'antigravity: pyrevit not called'

    $mcpText1 = [IO.File]::ReadAllText($mcpFile6)
    $mcpObj1 = $mcpText1 | ConvertFrom-Json
    Check ($mcpObj1.customFlag -eq $true) 'antigravity: mcp_config.json preserves top-level keys'
    Check ($mcpObj1.mcpServers.'rhino-mcp'.command -ceq 'node') 'antigravity: mcp_config.json preserves existing servers'
    Check ($mcpObj1.mcpServers.pyrevit.command -ceq $fake) 'antigravity: mcp_config.json sets pyrevit command'
    Check ((@($mcpObj1.mcpServers.pyrevit.args).Count -eq 1) -and ($mcpObj1.mcpServers.pyrevit.args[0] -ceq 'mcp')) 'antigravity: mcp_config.json sets pyrevit args'
    Check ($mcpObj1.mcpServers.pyrevit.timeoutSeconds -eq 3600) 'antigravity: mcp_config.json sets timeoutSeconds 3600'

    $hooksText1 = [IO.File]::ReadAllText($hooksFile6)
    $hooksObj1 = $hooksText1 | ConvertFrom-Json
    Check ($null -ne $hooksObj1.'user-custom-hook') 'antigravity: hooks.json preserves existing hooks'
    $amHookArr = @($hooksObj1.'archi-magic-session-rules'.SessionStart)
    Check ($amHookArr.Count -eq 1) 'antigravity: hooks.json adds archi-magic-session-rules SessionStart'
    Check ($amHookArr[0].type -ceq 'command' -and $amHookArr[0].timeout -eq 10) 'antigravity: hook entry has type command and timeout 10'
    $expectedHookScript = Join-Path $Repo 'providers\antigravity\session-rules-hook.ps1'
    Check ($amHookArr[0].command.Contains($expectedHookScript) -and $amHookArr[0].command.Contains($Repo)) 'antigravity: hook command invokes session-rules-hook.ps1 with RepoRoot'

    $agIdem = Run-Install @('-Provider', 'antigravity', '-Workspace', $ws6, '-PyRevit', $fake)
    Check ($agIdem.Code -eq 0) 'antigravity: second install exits 0'
    Check (([IO.File]::ReadAllText((Join-Path $ws6 'AGENTS.md'))) -ceq $agT) 'antigravity: second install AGENTS.md unchanged'
    Check (([IO.File]::ReadAllText($mcpFile6)) -ceq $mcpText1) 'antigravity: second install mcp_config.json unchanged'
    Check (([IO.File]::ReadAllText($hooksFile6)) -ceq $hooksText1) 'antigravity: second install hooks.json unchanged'

    $ag2 = Run-Install @('-Provider', 'antigravity', '-Workspace', $ws6, '-PyRevit', $fake, '-Remove')
    Check ($ag2.Code -eq 0) 'antigravity: remove exits 0'
    Check (@(Get-ChildItem $agSkills -Directory -Force).Count -eq 0) 'antigravity: junctions removed'
    Check (([IO.File]::ReadAllText((Join-Path $ws6 'AGENTS.md'))).Trim() -ceq $agyText.Trim()) 'antigravity: user text kept after remove'
    Check (-not (Test-Path $log)) 'antigravity: remove did not call pyrevit'
    $mcpObj2 = ([IO.File]::ReadAllText($mcpFile6)) | ConvertFrom-Json
    Check ($mcpObj2.customFlag -eq $true -and $mcpObj2.mcpServers.'rhino-mcp'.command -ceq 'node') 'antigravity: remove preserves other servers and top-level keys'
    Check (-not ($mcpObj2.mcpServers.PSObject.Properties.Name -ccontains 'pyrevit')) 'antigravity: remove deletes pyrevit from mcp_config.json'
    $hooksObj2 = ([IO.File]::ReadAllText($hooksFile6)) | ConvertFrom-Json
    Check ($null -ne $hooksObj2.'user-custom-hook') 'antigravity: remove preserves existing hooks'
    Check (-not ($hooksObj2.PSObject.Properties.Name -ccontains 'archi-magic-session-rules')) 'antigravity: remove deletes archi-magic-session-rules from hooks.json'

    # ---- antigravity empty workspace: generated files deleted on remove ----
    Write-Host 'Case: antigravity empty workspace'
    $ws6b = Join-Path $Base 'ws-antigravity-empty'
    New-Item -ItemType Directory -Path $ws6b | Out-Null
    $agE1 = Run-Install @('-Provider', 'antigravity', '-Workspace', $ws6b, '-PyRevit', $fake)
    Check ($agE1.Code -eq 0) 'antigravity empty: install exits 0'
    Check (Test-Path (Join-Path $ws6b 'AGENTS.md')) 'antigravity empty: AGENTS.md created'
    Check (Test-Path (Join-Path $ws6b '.agents\mcp_config.json')) 'antigravity empty: mcp_config.json created'
    Check (Test-Path (Join-Path $ws6b '.agents\hooks.json')) 'antigravity empty: hooks.json created'
    $agE2 = Run-Install @('-Provider', 'antigravity', '-Workspace', $ws6b, '-PyRevit', $fake, '-Remove')
    Check ($agE2.Code -eq 0) 'antigravity empty: remove exits 0'
    Check (-not (Test-Path (Join-Path $ws6b 'AGENTS.md'))) 'antigravity empty: AGENTS.md deleted'
    Check (-not (Test-Path (Join-Path $ws6b '.agents\mcp_config.json'))) 'antigravity empty: mcp_config.json deleted'
    Check (-not (Test-Path (Join-Path $ws6b '.agents\hooks.json'))) 'antigravity empty: hooks.json deleted'
    $agE3 = Run-Install @('-Provider', 'antigravity', '-Workspace', $ws6b, '-PyRevit', $fake, '-Remove')
    Check ($agE3.Code -eq 0) 'antigravity empty: second remove exits 0'

    # ---- antigravity invalid JSON protection ----
    Write-Host 'Case: antigravity invalid JSON protection'
    $wsBadMcp = Join-Path $Base 'ws-ag-bad-mcp'
    New-Item -ItemType Directory -Path (Join-Path $wsBadMcp '.agents') -Force | Out-Null
    $badMcpText = '{ invalid json'
    [IO.File]::WriteAllText((Join-Path $wsBadMcp '.agents\mcp_config.json'), $badMcpText, $utf8)
    $agBadMcp = Run-Install @('-Provider', 'antigravity', '-Workspace', $wsBadMcp, '-PyRevit', $fake)
    Check ($agBadMcp.Code -ne 0) 'antigravity: invalid mcp_config.json fails'
    Check (([IO.File]::ReadAllText((Join-Path $wsBadMcp '.agents\mcp_config.json'))) -ceq $badMcpText) 'antigravity: invalid mcp_config.json not overwritten'

    $wsBadHooks = Join-Path $Base 'ws-ag-bad-hooks'
    New-Item -ItemType Directory -Path (Join-Path $wsBadHooks '.agents') -Force | Out-Null
    $badHooksText = '{ invalid json'
    [IO.File]::WriteAllText((Join-Path $wsBadHooks '.agents\hooks.json'), $badHooksText, $utf8)
    $agBadHooks = Run-Install @('-Provider', 'antigravity', '-Workspace', $wsBadHooks, '-PyRevit', $fake)
    Check ($agBadHooks.Code -ne 0) 'antigravity: invalid hooks.json fails'
    Check (([IO.File]::ReadAllText((Join-Path $wsBadHooks '.agents\hooks.json'))) -ceq $badHooksText) 'antigravity: invalid hooks.json not overwritten'

    # ---- antigravity SessionStart hook script ----
    Write-Host 'Case: antigravity session-rules-hook.ps1'
    $hookPs1 = Join-Path $Repo 'providers\antigravity\session-rules-hook.ps1'
    $ErrorActionPreference = 'Continue'
    $hookRaw = & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $hookPs1 -RepoRoot $Repo 2>&1 | Out-String
    $hookCode = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    Check ($hookCode -eq 0) 'session-rules-hook.ps1 exits 0'
    $hookParsed = $hookRaw | ConvertFrom-Json
    $hookSteps = @($hookParsed.injectSteps)
    Check ($hookSteps.Count -eq 1) 'session-rules-hook.ps1 outputs 1 injectStep'
    $hookMsg = [string]$hookSteps[0].systemMessage.systemMessage
    Check ($hookMsg.Contains('archi-magic rules')) 'session-rules-hook.ps1 message contains session rules'
    Check ($hookMsg.Contains($Repo)) 'session-rules-hook.ps1 replaces {PLUGIN_ROOT} with RepoRoot'
    Check (-not $hookMsg.Contains('{PLUGIN_ROOT}')) 'session-rules-hook.ps1 leaves no unresolved {PLUGIN_ROOT}'

    $ErrorActionPreference = 'Continue'
    $hookFailRaw = & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $hookPs1 -RepoRoot (Join-Path $Base 'no-such-repo') 2>&1 | Out-String
    $hookFailCode = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    Check ($hookFailCode -eq 0 -and $hookFailRaw.Trim() -ceq '{}') 'session-rules-hook.ps1 fails open with {} on error'

    # ---- vscode-copilot ----
    Write-Host 'Case: vscode-copilot'
    $ws5 = Join-Path $Base 'ws-vscode'
    New-Item -ItemType Directory -Path $ws5 | Out-Null
    Run-Install @('-Provider', 'vscode-copilot', '-Workspace', $ws5, '-PyRevit', $fake) | Out-Null
    Check (([IO.File]::ReadAllText($log)) -match [regex]::Escape('|mcp install vscode --project')) 'pyrevit: mcp install vscode --project'
    Check (Test-Path (Join-Path $ws5 '.github\skills')) 'copilot skills in .github\skills'

    # ---- doubao: AGENTS.md, .agents\skills, connector fields only ----
    Write-Host 'Case: doubao'
    $ws7 = Join-Path $Base 'ws-doubao'
    New-Item -ItemType Directory -Path $ws7 | Out-Null
    $dbText = "# Own rules`r`n"
    [IO.File]::WriteAllText((Join-Path $ws7 'AGENTS.md'), $dbText, $utf8)
    Remove-Item $log -ErrorAction SilentlyContinue
    $db = Run-Install @('-Provider', 'doubao', '-Workspace', $ws7, '-PyRevit', $fake)
    Check ($db.Code -eq 0) 'doubao: install exits 0'
    $dbSkills = Join-Path $ws7 '.agents\skills'
    $dbLinked = @(Get-ChildItem $dbSkills -Directory -Force | Where-Object { ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path (Join-Path $_.FullName 'SKILL.md')) }).Count
    Check ($dbLinked -eq $expectedSkills.Count) "doubao: junctions in .agents\skills ($dbLinked)"
    $dbT = [IO.File]::ReadAllText((Join-Path $ws7 'AGENTS.md'))
    Check ($dbT.StartsWith($dbText) -and $dbT.Contains('archi-magic:begin')) 'doubao: block added to AGENTS.md, user text kept'
    Check ($db.Out -match 'STDIO' -and $db.Out -match 'pyrevit') 'doubao: connector fields printed'
    Check (-not (Test-Path $log)) 'doubao: pyrevit not called'
    Run-Install @('-Provider', 'doubao', '-Workspace', $ws7, '-PyRevit', $fake, '-Remove') | Out-Null
    Check (@(Get-ChildItem $dbSkills -Directory -Force).Count -eq 0) 'doubao: junctions removed'
    Check (([IO.File]::ReadAllText((Join-Path $ws7 'AGENTS.md'))).Trim() -ceq $dbText.Trim()) 'doubao: user text kept after remove'

    # ---- agents: AGENTS.md, .agents\skills, server fields only ----
    Write-Host 'Case: agents'
    $ws8 = Join-Path $Base 'ws-agents'
    New-Item -ItemType Directory -Path $ws8 | Out-Null
    $agText = "# Own rules`r`n"
    [IO.File]::WriteAllText((Join-Path $ws8 'AGENTS.md'), $agText, $utf8)
    Remove-Item $log -ErrorAction SilentlyContinue
    $ag = Run-Install @('-Provider', 'agents', '-Workspace', $ws8, '-PyRevit', $fake)
    Check ($ag.Code -eq 0) 'agents: install exits 0'
    $agSkills = Join-Path $ws8 '.agents\skills'
    $agLinked = @(Get-ChildItem $agSkills -Directory -Force | Where-Object { ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path (Join-Path $_.FullName 'SKILL.md')) }).Count
    Check ($agLinked -eq $expectedSkills.Count) "agents: junctions in .agents\skills ($agLinked)"
    $agT = [IO.File]::ReadAllText((Join-Path $ws8 'AGENTS.md'))
    Check ($agT.StartsWith($agText) -and $agT.Contains('archi-magic:begin')) 'agents: block added to AGENTS.md, user text kept'
    Check ($ag.Out -match 'STDIO' -and $ag.Out -match 'pyrevit') 'agents: server fields printed'
    Check (-not (Test-Path $log)) 'agents: pyrevit not called'
    Run-Install @('-Provider', 'agents', '-Workspace', $ws8, '-PyRevit', $fake, '-Remove') | Out-Null
    Check (@(Get-ChildItem $agSkills -Directory -Force).Count -eq 0) 'agents: junctions removed'
    Check (([IO.File]::ReadAllText((Join-Path $ws8 'AGENTS.md'))).Trim() -ceq $agText.Trim()) 'agents: user text kept after remove'

    # ---- errors ----
    Write-Host 'Case: errors'
    $bad = Run-Install @('-Provider', 'cursor', '-PyRevit', $fake)
    Check ($bad.Code -ne 0) 'project scope without -Workspace fails'
}
finally {
    # Never let a recursive delete reach a junction: in Windows PowerShell 5.1 Remove-Item -Recurse
    # follows a junction and deletes the files of its target (here: the skill folders of this repo).
    # This walk lists reparse points and never enters them.
    function Find-ReparsePoints([string]$root) {
        $found = New-Object System.Collections.Generic.List[string]
        $stack = New-Object System.Collections.Generic.Stack[string]
        $stack.Push($root)
        while ($stack.Count -gt 0) {
            $d = $stack.Pop()
            foreach ($sub in [IO.Directory]::GetDirectories($d)) {
                $attr = [IO.File]::GetAttributes($sub)
                if ($attr -band [IO.FileAttributes]::ReparsePoint) { $found.Add($sub) } else { $stack.Push($sub) }
            }
        }
        return $found
    }
    if (Test-Path -LiteralPath $Base) {
        foreach ($j in (Find-ReparsePoints $Base)) { try { [IO.Directory]::Delete($j) } catch {} }
        $left = @(Find-ReparsePoints $Base)
        if ($left.Count -gt 0) {
            Write-Host 'FAIL: junctions are left; the temp folder was NOT deleted.'
            foreach ($j in $left) { Write-Host "  $j" }
            Write-Host "Remove these junctions by hand (rmdir <path>), then delete $Base"
            $script:Fail++
        } else {
            Remove-Item -LiteralPath $Base -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}
Write-Host "$($script:Checks) checks, $($script:Fail) failed"
if ($script:Fail -gt 0) { exit 1 }
exit 0
