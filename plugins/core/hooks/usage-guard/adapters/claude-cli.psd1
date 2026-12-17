# Usage guard adapter: Claude Code in a terminal. Data only. ASCII only.
# HasUsageSource is false: a reading comes only from a get_usage tool (if the session has one)
# or from the optional status line helper (adapters/claude-cli-statusline.ps1).
# Contract: hooks/tests/test-usage-guard-adapters.ps1 checks every file in this folder.
@{
    Name            = 'claude-cli'
    HasUsageSource  = $false
    ReadUsage       = 'If you have a get_usage tool, call it. Else run usage-guard.ps1 -Status.'
    ResumeInSession = 'Call CronCreate with recurring false and the cron from the result. The prompt: read usage, follow the RULES.md resume steps, read the handoff note.'
    ResumeScheduled = ''
    ResumeNotify    = 'Tell the user the reset time and the handoff note path. The user resumes the work.'
    Hooks           = @('UserPromptSubmit', 'PreToolUse')
}
