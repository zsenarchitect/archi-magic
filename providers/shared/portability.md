# Portability map: Claude Code constructs and what any agent does instead

The skills were written for Claude Code. This table lists each Claude Code construct in the repository.
It says what an agent of any other tool does instead.
The counts come from a search of the repository on 2026-12-12. They show how often each construct appears.
They can change. Use them to judge the size of the gap, not as a contract.

| Claude Code construct | Where it appears (count) | What any agent does instead |
|---|---|---|
| `CLAUDE_PLUGIN_ROOT` and `{PLUGIN_ROOT}` (the folder of the installed plugin) | 15 hits in 7 files: `hooks/hooks.json` (9), the 3 game-mod commands, `plugins/core/hooks/update-check.ps1`, `plugins/core/hooks/session-rules.md` | Use the folder where this repository (or the copied skills) lives. Resolve a skill path from the folder of its `SKILL.md`. |
| `AskUserQuestion` (a click-to-answer question) | 130 hits in 74 files; 96 hits in all 45 `SKILL.md` files | Ask in chat. Give 2 to 4 numbered options, with the recommended option first, marked "(Recommended)". Ask one decision per question. Wait for the answer. |
| Subagents (workers that run parts of a task) | 113 hits in 58 files; 62 hits in all 45 `SKILL.md` files; 1 definition in `agents/` | Run the step yourself, in sequence. Use one Revit tester at a time. Use a real subagent only when your tool has one and no step needs Revit or Rhino at the same time. |
| SessionStart hook (adds the rules to each session) | 61 hits in 19 files; `hooks/hooks.json` and `plugins/core/hooks/session-rules.md` | Read `providers/shared/ARCHI-MAGIC.md` at the start of each session. It holds the same rules. |
| Other hooks (session end, feedback nudge, update check, standards reminder) | 6 scripts `hooks/*.ps1` | Skip them. They only add reminders. Run `plugins/core/skills/am-doctor` when the user asks for a setup check. The usage guard (`plugins/core/hooks/usage-guard/RULES.md`) is the one exception that has a hook entry for Codex and Antigravity: see the README of that provider. |
| Slash commands (`/am-...`, mod commands) | 24 hits in 16 files; 3 command files in `mods/*/commands/` | Say the skill name in chat, for example "use am-safe-change". Open that `SKILL.md`. |
| `/plugin` commands and plugin install | 55 hits in 22 files (`/plugin` commands), mostly `README.md` and `am-rhino-setup` | Skip the plugin install. Copy or open this repository. Register the MCP servers from `providers/shared/mcp-servers.json`. |
| `claude` command line calls (`claude mcp`, `claude plugin`, `claude -p`) | 66 hits in 21 files | Use the command line of your tool. For the pyRevit server, use `pyrevit mcp install <client>`. |
| `.claude/` and `~/.claude` paths (settings, permission rules, transcripts) | 36 hits in 15 files | Use the settings of your tool. Keep the rule: ask before each tool that changes a model or a file. |
| Claude Code tool names (`ToolSearch`, `SendMessage`, `start_session`, `run_in_background`, `TodoWrite`) | 4 hits in 4 files | Ignore the name. Do the same thing with the closest feature of your tool. |
| `archi-magic:am-` skill names with the plugin namespace | 18 hits in 8 files | Use the bare name, for example `am-safe-change`. |
| `CLAUDE.md` (the project notes file) | 48 hits in 48 files, mostly "the user's `CLAUDE.md`" | Read `AGENTS.md` in the repository root. Also read the notes file of your own tool. |
| Keep/Discard approval in Revit | Many skills | No change. This is a Revit feature, not a Claude Code feature. It stays the approval of the user. |
| House conventions of one person (for example a closing line) | 0 in the repository | None. The repository has no such rule. |

## Rules for all substitutes

- A substitute never weakens a safety rule. If a rule names a Claude Code feature, keep the purpose of the rule.
- A chat question never replaces Keep/Discard in Revit.
- When you are not sure that a substitute is safe, ask the user in chat first.
