# Providers: archi-magic in other AI tools

archi-magic was written for Claude Code. This folder lets other AI tools use the same skills.

## Two layers

1. **Shared layer** (`providers/shared/`). One set of files that holds for every tool. No tool name appears in it.
2. **Provider folders** (`providers/<tool>/`). One folder for each tool. A provider folder holds only what is special for that tool: where it reads instructions, how it registers MCP servers, and which shared files it loads first.

Never copy shared text into a provider folder. Point to the shared file.

## Provider folders

| Tool | Folder |
|---|---|
| OpenAI Codex (CLI and IDE) | `codex/` |
| ChatGPT and Codex desktop apps (plugin v0) | `chatgpt/` |
| Cursor | `cursor/` |
| GitHub Copilot (CLI and VS Code) | `vscode-copilot/` |
| OpenCode | `opencode/` |
| Google Antigravity (IDE, CLI and App) | `antigravity/` |
| Gemini CLI (replaced by Antigravity CLI) | `gemini/` |
| Gemini desktop app (no Revit or Rhino; use Antigravity) | `gemini/` |
| Doubao Work and Doubao CLI | `doubao/` |
| Any other AI agent | `agents/` |

GitHub Copilot installs archi-magic as a plugin (see `vscode-copilot/README.md`). To connect another tool on Windows, run `scripts/install-provider.ps1 -Provider <tool> -Workspace <your project folder> -WhatIf`. On macOS or Linux, run `scripts/install-provider.sh --provider <tool> --workspace <your project folder> --what-if`. Read the plan. Run it again without the preview flag. Add `-Remove` (or `--remove`) to undo. Each provider README lists what is unconfirmed.

## Manifests

| File | Who reads it |
|---|---|
| `.claude-plugin/` (root and `plugins/*/`) | Claude Code. Copilot also reads the marketplace file |
| `plugin.json` (root) | GitHub Copilot, for the plugin `archi-magic`. It lists all skill folders, because Copilot does not install plugin dependencies |
| `plugins/*/plugin.json` | GitHub Copilot and other tools that read Agent Plugins, for one part |

`scripts/check-skills.ps1` fails when a manifest misses a skill folder. It also fails when a skill description breaks the Agent Skills limits: 1024 characters at most, and no colon-space or space-hash pair.

## Shared files

| File | What it holds |
|---|---|
| `shared/ARCHI-MAGIC.md` | The instructions an agent of any tool reads first: what archi-magic is, the safety rules, how to find a skill, how to run scripts, how to use Revit. |
| `shared/skills-index.md` | A list of every skill with a short description and its path. Generated. |
| `shared/portability.md` | A table of the Claude Code constructs in the skills and what any agent does instead. |
| `shared/mcp-servers.json` | The MCP servers (pyRevit, rhino-mcp) in a neutral format. |

## Who reads what

- An agent in a non-Claude tool reads `shared/ARCHI-MAGIC.md` first. It then reads `shared/skills-index.md` and opens one skill. It reads `shared/portability.md` when a skill names a Claude Code feature.
- A person who sets up a tool reads the provider folder of that tool, and `shared/mcp-servers.json`.
- A contributor who changes this repository with a non-Claude agent reads `AGENTS.md` in the repository root.

## Claude Code does not change

Claude Code keeps using the plugin as before: skills, hooks, agents and commands. It does not need this folder.

## Keep the files current

- The safety rules in `shared/ARCHI-MAGIC.md` are copied from `HOUSE-RULES.md` and `plugins/core/hooks/session-rules.md`. After you change either source, run `scripts/sync-house-rules.ps1`.
- After you add, rename or change the description of a skill, run `py -3 scripts/build-skill-index.py`.
- `scripts/check-skills.ps1` fails when a copied block or the index is out of date.
