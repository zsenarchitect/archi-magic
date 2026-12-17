# Usage guard adapter: OpenAI Codex. Data only. ASCII only.
# HasUsageSource is false: no tool that the model can call gives usage. The hook entry
# (adapters/codex-hook.ps1) is the reader. It reads the rate-limit numbers of the newest
# session log and records them (source codex-rollout). The model asks the user for the
# numbers of the /status screen only when the hook finds none.
# The /status screen shows percent LEFT. The log has percent USED. The text below says so.
# Codex has no timer and no scheduler, so both resume texts are empty. The resume is a notice.
# Contract: hooks/tests/test-usage-guard-adapters.ps1 checks every file in this folder.
@{
    Name            = 'codex'
    HasUsageSource  = $false
    ReadUsage       = 'Ask the user for the /status numbers; record percent USED, not left. The screen shows percent LEFT, so used is 100 minus left. Use -Source codex-status.'
    ResumeInSession = ''
    ResumeScheduled = ''
    ResumeNotify    = 'Tell the user the reset time and the handoff note path. After the reset, the user resumes with codex resume --last.'
    Hooks           = @('SessionStart', 'UserPromptSubmit')
}
