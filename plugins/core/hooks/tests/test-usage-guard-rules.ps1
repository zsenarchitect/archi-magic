<#
.SYNOPSIS
  Tests for the archi-magic work isolation rule and the usage guard pointer rule.
  They read the rule text in plugins/core/hooks/session-rules.md, its copy in
  providers/shared/ARCHI-MAGIC.md, and the "Where to run" paragraphs in three
  skills. Hermetic: only reads repository files.

  powershell -NoProfile -ExecutionPolicy Bypass -File plugins\core\hooks\tests\test-usage-guard-rules.ps1
  Exit 0 = all cases pass.
#>
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\..')).Path
$utf8 = New-Object Text.UTF8Encoding $false
$script:Fail = 0; $script:Asserts = 0

function Assert-True([string]$name, [bool]$ok, [string]$detail) {
    $script:Asserts++
    if ($ok) { Write-Host "PASS $name" } else { $script:Fail++; Write-Host "FAIL $name : $detail" }
}
function Read-Text([string]$rel) {
    return ([IO.File]::ReadAllText((Join-Path $Root $rel), $utf8) -replace "`r`n", "`n")
}

$rulesPath = Join-Path $Root 'plugins\core\hooks\session-rules.md'
$rulesBytes = [IO.File]::ReadAllBytes($rulesPath)
$rules = Read-Text 'plugins\core\hooks\session-rules.md'
$ruleLines = @($rules.Trim() -split "`n")

# 1. The session rules stay ASCII and inside the line cap.
Assert-True 'session rules: ASCII only' (@($rulesBytes | Where-Object { $_ -gt 127 }).Count -eq 0) 'non-ASCII byte found'
Assert-True 'session rules: at most 14 lines' ($ruleLines.Count -le 14) "lines: $($ruleLines.Count)"
$checkText = Read-Text 'scripts\check-skills.ps1'
Assert-True 'check-skills: rule line cap is 14' ($checkText -match '\$maxRuleLines = 14') 'cap not 14'

# 2. The isolation rule is there, once, with its key parts.
$iso = @($ruleLines | Where-Object { $_ -like "- archi-magic's own work does not mix into the architect's primary task*" })
Assert-True 'isolation rule: one bullet' ($iso.Count -eq 1) "bullets: $($iso.Count)"
$isoText = ($iso -join ' ')
Assert-True 'isolation rule: names sub-session and background subagent' ($isoText -match 'sub-session' -and $isoText -match 'background subagent') $isoText
Assert-True 'isolation rule: names the work kinds' ($isoText -match 'feedback' -and $isoText -match 'backlog' -and $isoText -match 'update the plugin') $isoText
Assert-True 'isolation rule: one-line report' ($isoText -match 'in one line') $isoText

# 3. The usage guard pointer bullet is there and points at the single rule file.
$ptr = @($ruleLines | Where-Object { $_ -like '- Usage guard:*' })
Assert-True 'usage guard pointer: one bullet' ($ptr.Count -eq 1) "bullets: $($ptr.Count)"
$ptrText = ($ptr -join ' ')
Assert-True 'usage guard pointer: 85 and 90 percent' ($ptrText -match '85%' -and $ptrText -match '90%') $ptrText
Assert-True 'usage guard pointer: no paid extra usage without a yes' ($ptrText -match 'paid extra usage' -and $ptrText -match 'yes in chat') $ptrText
Assert-True 'usage guard pointer: names RULES.md' ($ptrText -match [regex]::Escape('{PLUGIN_ROOT}/hooks/usage-guard/RULES.md')) $ptrText

# 4. The provider copy carries both bullets (scripts/sync-house-rules.ps1 writes it).
$prov = Read-Text 'providers\shared\ARCHI-MAGIC.md'
foreach ($b in @($iso + $ptr)) {
    Assert-True ('provider copy has: ' + $b.Substring(0, [Math]::Min(32, $b.Length))) ($prov.Contains($b)) 'bullet missing in providers/shared/ARCHI-MAGIC.md'
}

# 5. Each skill that does archi-magic own work has a "Where to run" paragraph before the house rules.
foreach ($skill in @('am-feedback', 'am-backlog', 'am-doctor')) {
    $t = Read-Text ("plugins\core\skills\$skill\SKILL.md")
    $at = $t.IndexOf('## Where to run')
    $hr = $t.IndexOf('## House rules (all am-* skills)')
    Assert-True "$skill`: Where to run, before the house rules" ($at -ge 0 -and $hr -gt $at) "at=$at houseRules=$hr"
    if ($at -ge 0) {
        $end = $t.IndexOf("`n## ", $at + 5)
        if ($end -lt 0) { $end = $t.Length }
        $sec = $t.Substring($at, $end - $at)
        Assert-True "$skill`: names sub-session and background subagent" ($sec -match 'sub-session' -and $sec -match 'background subagent') $sec
        Assert-True "$skill`: keeps approval in the session that acts" ($sec -match 'session that runs it') $sec
    }
}

# 6. Kept behavior: the scout still runs in the background.
$fb = Read-Text 'plugins\core\skills\am-feedback\SKILL.md'
Assert-True 'am-feedback: scout still dispatched in the background' ($fb -match 'am-feedback-scout`, which the agent dispatches in the background') 'scout line changed'

Write-Host ("{0} asserts, {1} failed" -f $script:Asserts, $script:Fail)
if ($script:Asserts -eq 0) { Write-Host 'FAIL no asserts ran'; exit 1 }
exit [int]($script:Fail -gt 0)
