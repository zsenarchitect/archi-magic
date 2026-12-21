# archi-magic in GitHub Copilot (CLI and VS Code)

Read `providers/README.md` and `providers/shared/ARCHI-MAGIC.md` first. This file holds only what is special for Copilot.

## Install as a plugin (recommended)

Copilot CLI:

```
copilot plugin marketplace add zsenarchitect/archi-magic
copilot plugin install archi-magic@archi-magic
```

VS Code: open the Command Palette, run **Chat: Install Plugin from Source**, and enter `zsenarchitect/archi-magic`.

- `archi-magic` holds all am-* skills. To install only some parts, use `archi-magic-core@archi-magic` with `archi-magic-revit@archi-magic` or `archi-magic-rhino@archi-magic`. Do not install `archi-magic` and the parts together, or each skill appears twice.
- `superpowers` and `frontend-design` do not come with it. Copilot does not install plugin dependencies. Install them from the same marketplace if you want them.
- Start a new session after the install. Ask: "What is archi-magic?"
- To update: `copilot plugin update archi-magic@archi-magic`.
- For live Revit work, also do "MCP (pyRevit)" below.

What was tested (2026-12-21): the Copilot runtime in VS Code 1.151 on Windows added the marketplace, installed the plugin, loaded all am-* skills and registered the session hook. The hook command was run by hand. A full chat session with a signed-in account, and macOS and Linux, were not tested.

Facts come from the VS Code docs dated 2026-12-09 (read directly) and `providers-research.md`. The docs describe two harnesses: "Local" (deprecated, removed Feb 2027) and the native "Copilot" harness. File names differ between them.

## What works and what does not

| Item | Status |
|---|---|
| Skills | Works, through the plugin. Copilot also reads `.github/skills`, `.agents/skills` and `.claude/skills` in the project, and `~/.copilot/skills` and `~/.agents/skills` for the user. |
| Session rules | The plugin has a `sessionStart` hook. It adds the archi-magic rules to the session (`additionalContext`). With the script install, the agent reads `providers/shared/ARCHI-MAGIC.md` through `AGENTS.md` instead. |
| Questions | No ask tool is documented (unconfirmed). Ask in chat with numbered options. |
| Subagents | Custom agents exist (`.github/agents/*.agent.md`). The skills run each step in sequence instead. |
| Keep/Discard in Revit | Unchanged. It stays the approval. |
| Windows | Hooks have a `powershell` field. No other Windows note was found. |

## Where instructions go

- `AGENTS.md` in the project root (cross-agent). The installer writes a managed block there. Nested `AGENTS.md` and the setting `chat.useAgentsMdFile` are unconfirmed.
- Other files that VS Code reads: `.github/copilot-instructions.md`, `CLAUDE.md`, `.github/instructions/*.instructions.md`.

## Where skills go

The plugin needs none of these folders. The script install uses them.

- Project: `.github/skills/<skill>/SKILL.md`.
- User: `~/.copilot/skills/`.
- Frontmatter `name` should match the folder name.

## MCP (pyRevit)

- `pyrevit mcp install vscode --project` writes `.vscode/mcp.json` (key `servers`, `"type": "stdio"`).
- `pyrevit mcp install vscode` writes `%APPDATA%\Code\User\mcp.json`.
- That is the format of the deprecated Local harness. The native Copilot harness reads `~/.copilot/mcp-config.json` or workspace `.mcp.json` (key `mcpServers`, experimental setting). If the tools do not appear, copy the entry by hand.
- Rhino: type `MCPConnect` in Rhino 8 or 9. It gives the command. Add it to `.vscode/mcp.json` as `servers.rhino`, with `"args": ["--default-version", "9"]` (`8` for Rhino 8). Source: McNeel's guide for GitHub Copilot (https://mcneel.github.io/RhinoAI/docs/getting-started/copilot/). For the native Copilot harness, put the same command and arguments in `~/.copilot/mcp-config.json` or `.mcp.json` as `mcpServers.rhino`. Neither was tested here. See `direct_router` in `providers/shared/mcp-servers.json`.

## Install with the script

Use this when your office blocks Copilot plugins. Do not use it together with the plugin.

1. Install pyRevit 7 (skill `am-pyrevit7-setup`).
2. Run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-provider.ps1 -Provider vscode-copilot -Workspace <your project folder> -WhatIf`. Read the plan.
3. Run it again without `-WhatIf`.
4. Reload VS Code. Open Copilot Chat in agent mode. Trust the workspace.
5. Ask: "Read providers/shared/ARCHI-MAGIC.md. Then check my Revit connection."

To undo, run the same command with `-Remove`.
