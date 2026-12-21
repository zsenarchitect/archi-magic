# Rhino MCP kit for Claude Code (no admin rights)

This kit prepares the current Windows user for McNeel's official **rhino-mcp** Claude Code plugin:
1. **Checks** that Rhino 8 or 9 and Node.js are installed. The plugin uses Node.js to start McNeel's MCP router.
2. **Rhino 8: installs the Rhino package** `Rhino-MCP-Platform` per-user with Yak, Rhino's package manager. No admin rights needed. Rhino 9 has the connector built in, so the script installs nothing in Rhino 9.
3. **Adds ask rules.** Claude Code must ask you before every Rhino tool that can change a file or the model.

You install the plugin itself in Claude Code: `/plugin install rhino-mcp@archi-magic`. The archi-magic marketplace lists it on demand, so it is not installed with archi-magic.

Source: https://github.com/mcneel/RhinoAI (MIT, folder `cc-plugin`). Docs: https://mcneel.github.io/RhinoAI/docs/

## Option A: let Claude Code do it

With the archi-magic plugin installed, ask Claude Code to "set up Rhino". The `am-rhino-setup` skill runs the script and walks you through each step.

## Option B: run the script yourself

1. Run `powershell -NoProfile -ExecutionPolicy Bypass -File rhino-setup.ps1`.
2. In Claude Code, type `/plugin install rhino-mcp@archi-magic`.
3. In Rhino 8, type `SetDotNetRuntime`. It must say **NETCore**. For Rhino 9, read "Rhino 9" below.
4. Restart the Claude desktop app. In a **new** Code session, ask: *"use the rhino tools to list the objects in my open Rhino document"*.

If Yak cannot install the package, install it in Rhino 8: type `PackageManager`, search for **Rhino-MCP-Platform**, click Install, and restart Rhino.

If Node.js is missing, download it from https://nodejs.org/en/download. If the installer asks for admin rights, ask your IT team.

## Tools that ask first

Claude Code asks before these tools run. The rules cover both names: `mcp__plugin_rhino-mcp_rhino__<tool>` (plugin) and `mcp__rhino__<tool>` (manual setup, for example with Rhino's `MCPConnect` command).

`run_python`, `run_csharp`, `run_command`, `open_doc`, `save_doc`, `close_doc`, `set_layer_material`, `manage_plugin_commands`, the router tools `spawn_slot` and `close_slot`, and the Grasshopper tools that change the canvas: `g1_apply_graph`, `g1_clear_canvas`, `g1_delete_component`, `g1_connect`, `g1_connect_many`, `g1_place_component`, `g1_place_slider`, `g1_solve_graph`, `g1_start`, and the same `g2_` tools (`g2_solve_canvas` in place of `g1_solve_graph`).

Four more tools ask first. `install_rhino_mcp_platform` runs `yak install`. Claude sees it only when the Rhino package is missing. `_router_quit_app` closes Rhino and drops unsaved work. `_router_close_listener` closes a document without saving. `_router_spawn_listener` creates a new document. The three `_router_` tools are for McNeel's router. A direct connection to the plugin can list them.

Ask rules prompt in every permission mode, also in auto mode. Tools that only read (for example `list_objects`, `get_context`, `get_selection`) run without a prompt. These tools also run without a prompt, but they change what you see: `get_viewport_image`, `set_camera`, `set_selection` and the `zoom_*` tools. They change the camera, the display mode or your selection. They do not change the model or a file. `get_viewport_image` does not put the view back.

## Good to know

- **Approvals:** Rhino has no Keep/Discard step. Read each request. Use Undo in Rhino to reverse a change. Save your file first.
- **Data:** anything Claude reads from the model, and every viewport image, goes to the AI provider. Use it only on projects where that is allowed.
- **Several Rhino windows:** Claude can edit a different document than the one you look at. Keep one Rhino open. If no Rhino is open, a tool call can start one.
- **Logs and backups:** each run writes a log under `%TEMP%\rhino-setup\<timestamp>\`. Before it changes `settings.json`, the script writes a backup next to it: `settings.json.am-rhino-backup-<timestamp>`. The script rewrites the file in a standard format. The content stays the same, plus the new rules.
- **Undo:** in Claude Code, type `/plugin uninstall rhino-mcp@archi-magic`. Remove the `mcp__plugin_rhino-mcp_rhino__*` and `mcp__rhino__*` lines from `permissions.ask` in `%USERPROFILE%\.claude\settings.json`. Run `"C:\Program Files\Rhino 8\System\Yak.exe" uninstall Rhino-MCP-Platform` (Rhino 8 only).

## Rhino 9

This section comes from McNeel's documentation and from the RhinoAI source at the pinned commit `15822fd`. Nobody tested it in a live Rhino 9 for this kit.

- **Built in.** Rhino 9 includes McNeel's connector (RhinoAI). McNeel no longer publishes the `Rhino-MCP-Platform` package for Rhino 9. The last one on the Yak server is the old 0.1.5. Do not install it.
- **Start Rhino 9 once.** At startup, Rhino 9 copies its router to `%APPDATA%\McNeel\Rhinoceros\ai\bin\rhino-mcp-router.exe`. The `rhino-mcp` plugin finds it there.
- **Default version.** The router starts Rhino 8 when no Rhino is open. To start Rhino 9, set `RHINO_MCP_DEFAULT_VERSION` to `9` in the `env` section of your Claude Code `settings.json`. Then restart Claude Code. McNeel's `-v 9` argument does not work for the plugin, because its `.mcp.json` takes no arguments.
- **An old package.** If `Rhino-MCP-Platform` is installed for Rhino 9, the plugin uses that old router first and copies it over the new one. `-Verify` warns and prints the command that removes it.
- **Rhino 8 and 9 on one PC.** With the Rhino 8 package installed, the plugin uses the Rhino 8 router for both versions. McNeel's Rhino 8 source branch has no Grasshopper 2 tools, and the 0.4.1 router from the Rhino 8 package listed none. So the `g2_*` tools can be missing. If you need them and do not need the tools in Rhino 8, remove the Rhino 8 package, start Rhino 9 and restart Claude Code.
- **Other AI tools.** Type `MCPConnect` in Rhino 9. Click Add next to your tool in the External agents list, or copy the entry from "Set up another app". This route needs no Node.js. In Claude Code, use the plugin or `MCPConnect`, not both.
- **AI panel.** The command `AI` opens a chat panel in Rhino 9. It has its own tool permissions (Rhino AI settings). The ask rules of this kit are for Claude Code. Do not rely on them in the panel.
- **.NET.** The connector does not load on .NET Framework. If the tools do not appear, type `SetDotNetRuntime` and check that .NET Framework is not selected.

## Script switches

`rhino-setup.ps1 [-Install] [-AskRules] [-Verify] [-NoAsk] [-Force] [-RhinoVersion 8|9] [-SettingsPath <file>]`. With no switch, it runs Install, AskRules and Verify. `-NoAsk` turns on do-not-ask mode: it removes the Rhino ask rules and adds allow rules for the two Rhino server names. Four tools keep their ask rules in this mode: `install_rhino_mcp_platform`, `_router_quit_app`, `_router_close_listener` and `_router_spawn_listener`. They install software, quit Rhino, or close or create a document, so Claude always asks first. `-Verify` expects these four rules and warns if one is missing. Use it only when you ask for it. A later default run keeps this choice. `-AskRules` turns the prompts back on. Long rule lists print as a count and the first 3 names; the full list is in a text file in the log folder. `-Force` runs `yak install` again (Rhino 8 only). Without `-RhinoVersion`, the script uses Rhino 8, or Rhino 9 when it is the only one installed. `-SettingsPath` changes the settings file (default `%USERPROFILE%\.claude\settings.json`). `-Verify` only reads.

Exit codes:

| Code | Meaning |
|---|---|
| 0 | OK |
| 2 | Rhino 8 or 9 (the selected version) is not installed |
| 3 | Rhino package install failed (Rhino 8 only) |
| 5 | settings.json not changed (invalid JSON, unexpected shape, or `-NoAsk` together with `-AskRules`) |
| 6 | Verify found problems. Normal on a machine that is not set up yet. Each problem is one WARNING line. |
| 7 | Node.js not found |
