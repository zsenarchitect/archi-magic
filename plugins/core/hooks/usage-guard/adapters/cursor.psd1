# Usage guard adapter: Cursor. Data only. ASCII only.
# HasUsageSource is false: no tool, no file and no hook give the usage numbers (unconfirmed:
# the official pages could not be read). The CLI /usage panel is interactive. The dashboard is a
# web page. So the model asks the user for the numbers and records them with
# usage-guard.ps1 -Record ... -Adapter cursor.
# Hooks is empty: every way to add text by hook is reported broken, or it costs a model turn.
# The shared rule reaches the model through archi-magic.mdc or the AGENTS.md block.
# Resume is a notice only. Cursor has no local timer.
# Contract: hooks/tests/test-usage-guard-adapters.ps1 checks every file in this folder.
@{
    Name            = 'cursor'
    HasUsageSource  = $false
    ReadUsage       = 'Ask the user for the numbers of the Cursor usage page. The page is in the settings or on the web dashboard. Record only a percent that is clearly percent USED. A monthly budget is not a percent: record nothing. No tool reads these numbers (unconfirmed).'
    ResumeInSession = ''
    ResumeScheduled = ''
    ResumeNotify    = 'Tell the user the reset time and the handoff note path. After the reset, the user resumes the work with `agent resume` (unconfirmed).'
    Hooks           = @()
}
