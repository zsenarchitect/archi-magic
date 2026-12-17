<#
.SYNOPSIS
  Copy HOUSE-RULES.md (the single source) into every plugins/*/skills/*/SKILL.md, replacing the
  existing "## House rules (all am-* skills)" section or appending it if missing.
  The section must be the last section of each SKILL.md.

.EXAMPLE
  powershell -File scripts/sync-house-rules.ps1
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$utf8 = New-Object Text.UTF8Encoding $false
$block = ([IO.File]::ReadAllText((Join-Path $root 'HOUSE-RULES.md'), $utf8) -replace "`r`n", "`n").Trim()
$marker = '## House rules (all am-* skills)'
if (-not $block.StartsWith($marker)) { Write-Host "FAIL: HOUSE-RULES.md must start with '$marker'"; exit 1 }

# Split layout (plugins/*/skills/). Zero matches is a failure, not a pass:
# a wrong glob after a move must not report success while updating nothing.
$mds = @(Get-ChildItem (Join-Path $root 'skills\*\SKILL.md') -ErrorAction SilentlyContinue) +
       @(Get-ChildItem (Join-Path $root 'plugins\*\skills\*\SKILL.md') -ErrorAction SilentlyContinue)
if ($mds.Count -eq 0) { Write-Host 'FAIL: no SKILL.md found under plugins/*/skills/'; exit 1 }
foreach ($md in $mds) {
    $text = [IO.File]::ReadAllText($md.FullName, $utf8) -replace "`r`n", "`n"
    $at = $text.IndexOf($marker)
    $head = if ($at -ge 0) { $text.Substring(0, $at).TrimEnd() } else { $text.TrimEnd() }
    $new = $head + "`n`n" + $block + "`n"
    if ($new -ne $text) {
        [IO.File]::WriteAllText($md.FullName, $new, $utf8)
        Write-Host "updated  $($md.Directory.Name)"
    } else {
        Write-Host "unchanged $($md.Directory.Name)"
    }
}

# Provider-neutral instructions (providers/shared/ARCHI-MAGIC.md): the same two sources are copied
# between marker lines, so an agent of any tool reads the safety rules in one file.
#   <!-- am-house-rules:start --> ... <!-- am-house-rules:end -->     HOUSE-RULES.md
#   <!-- am-session-rules:start --> ... <!-- am-session-rules:end -->  hooks/session-rules.md
$providerMd = Join-Path $root 'providers\shared\ARCHI-MAGIC.md'
# The rules file lives in hooks/ today and in plugins/*/hooks/ after the plugin split.
$rulesFile = @((Join-Path $root 'hooks\session-rules.md')) + @(Get-ChildItem (Join-Path $root 'plugins\*\hooks\session-rules.md') -ErrorAction SilentlyContinue | ForEach-Object FullName) |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $rulesFile) { Write-Host 'FAIL: session-rules.md not found in hooks/ or plugins/*/hooks/'; exit 1 }
$sessionRules = ([IO.File]::ReadAllText($rulesFile, $utf8) -replace "`r`n", "`n").Trim()
$pairs = @(@('am-house-rules', $block), @('am-session-rules', $sessionRules))
$ptext = [IO.File]::ReadAllText($providerMd, $utf8) -replace "`r`n", "`n"
$pnew = $ptext
foreach ($p in $pairs) {
    $rx = New-Object Text.RegularExpressions.Regex ('(?s)<!-- ' + $p[0] + ':start -->\n.*?<!-- ' + $p[0] + ':end -->')
    if (-not $rx.IsMatch($pnew)) { Write-Host "FAIL: providers/shared/ARCHI-MAGIC.md has no $($p[0]) markers"; exit 1 }
    $rep = '<!-- ' + $p[0] + ":start -->`n" + $p[1] + "`n<!-- " + $p[0] + ':end -->'
    $pnew = $rx.Replace($pnew, { param($m) $rep }, 1)
}
if ($pnew -ne $ptext) {
    [IO.File]::WriteAllText($providerMd, $pnew, $utf8)
    Write-Host 'updated  providers/shared/ARCHI-MAGIC.md'
} else {
    Write-Host 'unchanged providers/shared/ARCHI-MAGIC.md'
}
