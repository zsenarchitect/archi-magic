# archi-magic in Gemini CLI (replaced by Antigravity CLI)

Read `providers/README.md` and `providers/shared/ARCHI-MAGIC.md` first. This file holds only what is special for Gemini CLI.

**Succession.** Google replaced Gemini CLI with Antigravity CLI. From 2026-06-18 Gemini CLI no longer serves requests for Google AI Pro and Ultra users and for free individual Gemini Code Assist users (`https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/`). Agent Skills, hooks and subagents carry over; extensions become Antigravity plugins. Gemini CLI stays available with paid API keys and for Standard or Enterprise licenses (same page). Migration steps: `https://antigravity.google/docs/cli/gcli-migration`. **For new setups use `providers/antigravity/README.md`.** Everything below is Gemini CLI.

Facts come from geminicli.com docs (read directly) and `providers-research.md` (2026-12-12).

## Gemini desktop app (Mac and Windows): not usable with Revit or Rhino today

Checked 2026-12-13. This can change. Check it again before you rely on it.

- The Gemini app has native desktop apps: Mac (April 2026, `https://blog.google/innovation-and-ai/products/gemini-app/gemini-app-now-on-mac-os/`) and Windows 10 and 11 (September 2026, `https://workspaceupdates.googleblog.com/2026/09/the-gemini-desktop-app-is-now-available-for-Windows.html`).
- archi-magic reaches Revit through the pyRevit MCP server. It runs over stdio (`pyrevit mcp`). `pyrevit mcp install` supports only claude, codex, cursor, vscode and opencode (`pyrevit mcp --help`, pyRevit 7.0.0). Rhino uses McNeel's rhino-mcp, also a local server.
- The custom connectors of the Gemini app accept remote HTTPS MCP servers. Users report that the desktop app has no local (stdio) option. This is reported by users and not confirmed by Google (`https://github.com/realweng/gemini-use/issues/1`, `https://discuss.ai.google.dev/t/feature-request-native-local-mcp-support-in-gemini-web-desktop-app-revit-sketchup/211458`). Custom MCP for "Spark" on Mac is rolling out (Google release note). It was not checked for local servers.
- So the Gemini desktop app cannot use the Revit or Rhino tools today.
- Community projects show a local MCP server to the app through a public HTTPS tunnel with OAuth. Do not do this. It opens a path from the internet to the open model. Client models must stay on the office computer.
- To use Gemini models with Revit and Rhino, use Antigravity. It reads local MCP servers from `.agents/mcp_config.json` or `~/.gemini/config/mcp_config.json`. See `providers/antigravity/README.md`.

## What works and what does not

| Item | Status |
|---|---|
| Skills | Works. The model calls `activate_skill` and the user confirms. `.claude/skills` is not read. |
| Session rules | Gemini CLI has a `SessionStart` hook. How it returns context is unconfirmed, and its shell on Windows is unconfirmed. The agent reads `providers/shared/ARCHI-MAGIC.md` through `GEMINI.md` instead. |
| Questions | The `ask_user` tool exists (1 to 4 questions). |
| Subagents | Markdown files in `.gemini/agents/`. The skills run each step in sequence instead. |
| Keep/Discard in Revit | Unchanged. It stays the approval. |
| Windows | MCP `env` accepts `%VAR%`. Use a `.cmd`, `.ps1` or `node` command for hooks, not `.sh`. |

## Where instructions go

- `GEMINI.md` in the project folder. Global: `~/.gemini/GEMINI.md`. All found files are joined.
- `GEMINI.md` can import a file with `@path`. Copy `providers/gemini/GEMINI.md` as a template.
- To read `AGENTS.md` too, set `context.fileName` to `["AGENTS.md", "GEMINI.md"]` in `settings.json`.
- Check with `/memory show`.

## Where skills go

- Project: `.gemini/skills/` or `.agents/skills/` (`.agents` wins).
- User: `~/.gemini/skills/` or `~/.agents/skills/`.
- Commands: `/skills list`, `/skills reload`.

## MCP (pyRevit)

`pyrevit mcp install` has no gemini client. The installer prints this snippet and does not edit your JSON. Add it to `.gemini/settings.json` (project) or `~/.gemini/settings.json` (user). Use the real path of `pyrevit.exe`.

```json
{
  "mcpServers": {
    "pyrevit": {
      "command": "C:\\Users\\<you>\\AppData\\Roaming\\pyRevit-Master\\bin\\pyrevit.exe",
      "args": ["mcp"],
      "timeout": 600000,
      "trust": false
    }
  }
}
```

- Keep `"trust": false`. Gemini then asks before each tool call.
- Or use `gemini mcp add -s project pyrevit <pyrevit.exe> mcp`.
- Avoid underscores in server names.
- Rhino: type `MCPConnect` in Rhino 8 or 9. It gives the command. Add it to `~/.gemini/settings.json` as `mcpServers.rhino`, with `"args": ["--default-version", "9"]` (`8` for Rhino 8). Source: McNeel's guide for Gemini CLI (https://mcneel.github.io/RhinoAI/docs/getting-started/gemini/). Not tested here. See `direct_router` in `providers/shared/mcp-servers.json`.

## Quick start

1. Install pyRevit 7 (skill `am-pyrevit7-setup`).
2. Run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-provider.ps1 -Provider gemini -Workspace <your project folder> -WhatIf`. Read the plan.
3. Run it again without `-WhatIf`. Add the printed snippet to `settings.json`.
4. Start `gemini` in the project folder. Run `/skills list` and `/memory show`.
5. Ask: "Read providers/shared/ARCHI-MAGIC.md. Then check my Revit connection."

To undo, run the same command with `-Remove`. Remove the snippet by hand.
