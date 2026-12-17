# Usage guard adapter: Claude Code desktop app. Data only. ASCII only.
# Contract: hooks/tests/test-usage-guard-adapters.ps1 checks every file in this folder.
@{
    Name            = 'claude-desktop'
    HasUsageSource  = $true
    ReadUsage       = 'Call mcp__ccd_session_mgmt__get_usage. Use the highest weekly window. Pass the extra usage percent as -Overage.'
    ResumeInSession = 'Call CronCreate with recurring false and the cron from the result. The prompt: read usage, follow the RULES.md resume steps, read the handoff note.'
    ResumeScheduled = 'Call create_scheduled_task with fireAt from the result. The prompt must stand alone: read the handoff note, try to send "continue" to session <id of this session> with the send-message tool, and if that fails, only show the note path. Never post, push, merge or send.'
    ResumeNotify    = 'Tell the user the reset time and the handoff note path. The user resumes the work.'
    Hooks           = @('UserPromptSubmit', 'PreToolUse')
}
