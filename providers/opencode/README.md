# archi-magic in OpenCode

Read `providers/README.md` and `providers/shared/ARCHI-MAGIC.md` first. This file holds only what is special for OpenCode.
Facts come from opencode.ai docs (read directly, they look like the V2 docs) and `providers-research.md` (2026-12-12).

## What works and what does not

| Item | Status |
|---|---|
| Skills | Works. OpenCode has a `skill` tool. The skill id comes from the folder path, not from frontmatter `name`. |
| Session rules | OpenCode has plugins, not hooks. Plugin events and session-start injection are unconfirmed. The agent reads `providers/shared/ARCHI-MAGIC.md` through `AGENTS.md` instead. |
| Questions | The `question` tool exists. It needs a client with the interactive form. Otherwise ask in chat with numbered options. |
| Subagents | Markdown files in `.opencode/agents/`. The skills run each step in sequence instead. |
| Keep/Discard in Revit | Unchanged. It stays the approval. |
| Windows | Only the ProgramData managed-config note was found. Other Windows notes are unconfirmed. |

## Where instructions go

- `AGENTS.md` in the project root (the installer writes a managed block there). Global: `~/.config/opencode/AGENTS.md`.
- If there is no `AGENTS.md`, OpenCode reads `CLAUDE.md`.
- Config key `instructions` takes paths and globs. No `@file` import is documented.

## Where skills go

- Project: `.opencode/skills/`, `.claude/skills/`, `.agents/skills/`.
- User: `~/.config/opencode/skills/`, `~/.claude/skills/`, `~/.agents/skills/`.
- Extra folders: config key `skills`.
- Permission action `skill` can allow, ask or deny a skill.

## MCP (pyRevit)

- `pyrevit mcp install opencode --project` writes `opencode.json` (or `.jsonc`) in the project root. Without `--project` it writes `~/.config/opencode/opencode.json`.
- pyRevit writes the key `mcp.pyrevit` (`"type": "local"`, `command` as an array). The V2 docs say `mcp.servers.<name>`. Which OpenCode version accepts which form is unconfirmed. If the server does not start, move the entry under `mcp.servers` by hand.
- A config file with comments is never rewritten. The command prints the entry. Add it by hand.
- Rhino: type `MCPConnect` in Rhino 8 or 9. Add the command that it gives by hand, for example with `opencode mcp add` (unconfirmed for this server). See `direct_router` in `providers/shared/mcp-servers.json`.

## Quick start

1. Install pyRevit 7 (skill `am-pyrevit7-setup`).
2. Run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-provider.ps1 -Provider opencode -Workspace <your project folder> -WhatIf`. Read the plan.
3. Run it again without `-WhatIf`.
4. Start `opencode` in the project folder.
5. Ask: "Read providers/shared/ARCHI-MAGIC.md. Then check my Revit connection."

To undo, run the same command with `-Remove`.
