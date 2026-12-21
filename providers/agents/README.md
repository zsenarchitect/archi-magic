# archi-magic in any other AI agent

Use this folder when your tool has no folder of its own under `providers/`. Read `providers/README.md` first.

It uses three open formats. Your tool needs at least one of them:

| Format | What archi-magic gives | Where |
|---|---|---|
| Agent Skills (`SKILL.md` folders) | All am-* skills | `.agents/skills` in your project, or `~/.agents/skills` for your user |
| `AGENTS.md` | A short block that points at the shared rules and the skill list | Your project folder |
| MCP (stdio) | The pyRevit and Rhino servers | The MCP settings of your tool |

Many tools read `.agents/skills`, for example Amp, Cline, Codex, Gemini CLI, GitHub Copilot, Goose, OpenCode and Zed. This list comes from the agent table of the open `skills` installer. It was not tested in each tool.

## Quick start

1. Clone this repository to a folder that you keep. The skills are links to this copy, so `git pull` updates them.
2. Read the plan first. Windows:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-provider.ps1 -Provider agents -Workspace <your project folder> -WhatIf
   ```

   macOS or Linux:

   ```bash
   bash scripts/install-provider.sh --provider agents --workspace <your project folder> --what-if
   ```

3. Run it again without the preview flag.
4. For Revit, add the pyRevit MCP server in your tool. The script prints the fields. `providers/shared/mcp-servers.json` lists all servers. For Rhino, type `MCPConnect` in Rhino 8 or 9. It gives the command for your tool.
5. Start a new session. Ask: "Read AGENTS.md. Then tell me what archi-magic can do."

For all projects, use `-Scope user` without a workspace. It links the skills into `~/.agents/skills`. It writes no instruction file, because each tool has its own place for user rules.

To undo, run the same command with `-Remove` (or `--remove`). Codex and Doubao use the same `.agents/skills` folder, so this removes the links for them too.

## The tool reads no skill folder

Give the agent this line at the start of a session: "Read `<archi-magic folder>/providers/shared/ARCHI-MAGIC.md` first." The agent then finds each skill in `providers/shared/skills-index.md`. It needs to read files on your computer. A chat page without file access cannot use archi-magic.

## Agent Plugins

Each part (`plugins/core`, `plugins/revit`, `plugins/rhino`) has a `plugin.json` in the open Agent Plugins format. A tool that installs Agent Plugins can install these folders. Install `archi-magic-core` first. Only GitHub Copilot was tested.

## Safety

The approval in Revit does not change. The user clicks Keep or Discard. A chat answer never replaces it. Where a skill names a Claude Code feature, use `providers/shared/portability.md`.
