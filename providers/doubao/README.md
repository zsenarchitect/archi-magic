# archi-magic in Doubao Work (豆包工作) and Doubao CLI

Read `providers/README.md` and `providers/shared/ARCHI-MAGIC.md` first. This file holds only what is special for Doubao.

Facts come from two pages of the 豆包工作 help centre, read 2026-12-14: `https://www.doubao.com/work/docs/zh-cn/articles/870164132353-cli-terminal` ("在终端中使用豆包 CLI", updated 2026-11-18) and `https://www.doubao.com/work/docs/zh-cn/articles/705018132598-plugins` ("使用插件", updated 2026-11-18). A mark "(unconfirmed)" means no source was found. Check it before you rely on it.

**Two surfaces.** The Doubao desktop app (豆包电脑版, 工作 / 办公 mode) and the Doubao CLI (command `doubao`). Both read the same local skills. The help centre documents the CLI, the skill scanner and the MCP connectors. The desktop app is the surface most users have.

## What works and what does not

| Item | Status |
|---|---|
| Skills | Works. Doubao scans local skill folders, including `.agents/skills` and `~/Doubao/skills`. The skill id is the folder name. |
| Session rules | No hook. The CLI reads `AGENTS.md` in the working folder. The desktop app reads the same rule file for its local-computer work (unconfirmed). The agent reads `providers/shared/ARCHI-MAGIC.md` through `AGENTS.md`. |
| Questions | The client shows clickable options in some flows (unconfirmed for every build). If no choice list appears, ask in chat with numbered options. |
| Subagents | The CLI starts subagents (子 Agent), for example `OrganizerAgent`. The desktop app is unconfirmed. Run each step in sequence when a step needs Revit. |
| Keep/Discard in Revit | Unchanged. It stays the approval. A chat answer never replaces it. |
| Windows | Works. The app and the CLI run on Windows 10 and 11. |
| Local vs cloud computer | The app runs a task on 本地电脑 (your computer) or 云电脑 (a cloud computer). Revit is only on your computer. The help centre says a custom connector works only on 本地电脑. Use 本地电脑 for every Revit task. |
| MCP transport | Custom connectors accept HTTP and STDIO. STDIO is a program on the local computer, so it fits the pyRevit server. |

## Where instructions go

- `AGENTS.md` in the working folder of the session. The CLI reads it (`870164132353-cli-terminal`). The desktop app reads the folder you pick for a local-computer task (unconfirmed).
- No global `AGENTS.md` for Doubao is documented. Put the rules in the project folder, or paste this line in the chat at the start of a session: "Read providers/shared/ARCHI-MAGIC.md first."
- The installer writes `AGENTS.md` in `-Scope project`. Run it in the folder you open with Doubao.

## Where skills go

- User: `~/.agents/skills`. Doubao scans this folder (`870164132353-cli-terminal`). Codex and Antigravity read the same folder, so one junction set serves all three. Doubao also scans `~/Doubao/skills`, `~/.codex/skills`, `~/.claude/skills`, `~/.trae/skills`, `~/.gemini/skills` and `~/.workbuddy/skills`.
- Workspace: `<workspace>/.agents/skills`. Doubao scans the same list of folder names under the workspace (`870164132353-cli-terminal`).
- The app also keeps its own copies under its data folder: `%LOCALAPPDATA%\Doubao\User Data\<profile>\.doubao\agent_mode\workspace\.skills` and `.user_skills` on Windows, `~/Library/Application Support/Doubao/<profile>/.doubao/agent_mode/workspace/` on macOS. Do not edit these folders by hand. Use the junction, or upload the skill in 插件 · 技能 · 伙伴 > 技能 > + 添加技能 > 上传技能.
- Start a new task after you add skills. The app loads the skill list at the start of a task.

## MCP (pyRevit)

- `pyrevit mcp install` has no `doubao` client. Register the server by hand in the app. Its settings live in the app, not in a JSON file.
- Steps (`705018132598-plugins`): open the Doubao client, click **插件 · 技能 · 伙伴** on the left, then **插件**, then **+ 添加**, then **新建自定义连接器**. Fill these fields and click 保存:

  | Field | Value |
  |---|---|
  | 服务器名称 (server name) | `pyrevit` |
  | 传输类型 (transport) | `STDIO` |
  | 命令 (command) | `C:\Users\<you>\AppData\Roaming\pyRevit-Master\bin\pyrevit.exe` |
  | 参数 (arguments) | `mcp` |
  | 环境变量 (environment) | none |

- Use the real path of `pyrevit.exe`. It is not on PATH by default.
- The connector works only in 本地电脑 mode. In a 云电脑 task the pyRevit server cannot start.
- No tool time limit is documented for a custom connector (unconfirmed). A long Revit query can hit a limit. Split the work into smaller queries.
- Rhino: register a second connector the same way. Type `MCPConnect` in Rhino 8 or 9 and use the command that it gives. See `direct_router` in `providers/shared/mcp-servers.json`. Unconfirmed for Doubao.
- If the connector does not start, use the command line instead: run `pyrevit agent run` from a terminal. Read `pyrevit agent --help` first. The shared file `ARCHI-MAGIC.md` gives the same fallback.
- Keep the pyRevit agent policy at `ask`. Keep/Discard in Revit stays the only approval of a model change.

## Quick start

1. Install pyRevit 7 (skill `am-pyrevit7-setup`).
2. Run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-provider.ps1 -Provider doubao -Scope user -WhatIf`. Read the plan. Run it again without `-WhatIf`. This links the skills into `~/.agents/skills` for every task.
3. Optional, for the rule block: run the same command with `-Workspace <your project folder>` and `-Scope project`. That writes `AGENTS.md` in that folder.
4. Add the `pyrevit` custom connector as above.
5. Start a new task on 本地电脑. Ask: "Read providers/shared/ARCHI-MAGIC.md. Then check my Revit connection."

To undo, run the same command with `-Remove`. Remove the connector in 插件 · 技能 · 伙伴 > 插件 > 管理 by hand. Codex and Antigravity use the same `.agents\skills` folder: `-Remove` for one tool removes the junctions for all three, and the next install makes them again.
