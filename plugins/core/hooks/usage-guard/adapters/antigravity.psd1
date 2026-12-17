# Usage guard adapter: Google Antigravity (agy CLI). Data only. ASCII only.
# HasUsageSource is false: no tool that the model can call gives usage. The only usage source is the
# status line helper (adapters/antigravity-statusline.ps1). It records readings with no model step.
# Without a reading, the guard says so once per session and the shared rules apply.
# Hooks: SessionStart and PreInvocation. They work in the CLI. Forum reports say they do not run
# in the IDE (unconfirmed).
# Resume: the schedule tool sets a timer in the SAME conversation. The core uses it for waits of
# at most 60 minutes. The timer works only while the conversation stays open.
# Contract: hooks/tests/test-usage-guard-adapters.ps1 checks every file in this folder.
@{
    Name            = 'antigravity'
    HasUsageSource  = $false
    ReadUsage       = 'Only the status line helper gives usage, and it records by itself. If it has no reading, tell the user once. Do not guess a reading.'
    ResumeInSession = 'Call the schedule tool with CronExpression set to the cron from the result and MaxIterations 1. Prompt: read usage, follow the RULES.md resume steps, read the handoff note. The timer works only while this conversation stays open.'
    ResumeScheduled = ''
    ResumeNotify    = 'Tell the user the reset time and the handoff note path. After the reset, the user resumes the work with `agy -c`.'
    Hooks           = @('SessionStart', 'PreInvocation')
}
