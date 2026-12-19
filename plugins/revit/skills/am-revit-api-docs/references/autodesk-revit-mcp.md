# Autodesk Revit Public MCP Server (Revit 2027, Technical Preview)

Autodesk ships its own MCP server for Revit 2027. archi-magic uses the pyRevit MCP server. This note tells an agent what the Autodesk server is, how it differs, and when to use it. Sources and the read date are at the end.

## What it is

- A separate add-on. Autodesk calls it the "Revit Public MCP Server". It is a Technical Preview.
- It runs on Autodesk Revit 2027.2 and later. Not on Revit 2024, 2025 or 2026.
- Connection type: a local MCP server over STDIO. The AI client starts `Autodesk.RevitMcpServer.Stdio.exe`.
- Autodesk names Claude Desktop and Cursor as clients. It says the same configuration pattern "generally applies" to other clients with local MCP servers.
- Autodesk can update the server at any time with no notice. Tool names and behavior can change before General Availability.
- It is not a Revit API feature. `RevitAPI.xml` of Revit 2027 has no member that contains `Mcp` (`search-revit-api.ps1 -Query "Mcp" -AllYears`, 2026-12-18). The surface is the MCP tool list below.

## Three configurations

Install one configuration only. Each one includes the tools of the one before it.

| Configuration (install folder name) | Tools | Changes the model |
|---|---|---|
| `Revit 2027 MCP Server Read-Tools Technical Preview` | Read | No |
| `Revit 2027 MCP Server Write-Tools Technical Preview` | Read and Write | Yes |
| `Revit 2027 MCP Server Experimental-Tools Technical Preview` | Read, Write and Experimental | Yes |

The executable is `C:\Program Files\Autodesk\<install folder name>\Autodesk.RevitMcpServer.Stdio.exe`.

## Tool list

From the Autodesk "Tools and Language Support" page. R = Read, W = Write, X = Experimental.

| Tool name | In | What it does |
|---|---|---|
| `get_running_revit_instances` | R W X | Lists running Revit instances: process id and open document. |
| `get_active_context` | R W X | Active document, active view and selected element ids. |
| `query_model` | R W X | Finds elements by category, parameter values, view or name. Returns ids and counts. |
| `get_element_data` | R W X | Parameters, level, family, bounding box and more for given ids. |
| `select_elements` | R W X | Selects given ids in the active model. |
| `show_elements` | R W X | Zooms the active view to given ids. They must be visible in that view. |
| `open_view` | R W X | Opens a view by id and makes it active. |
| `export_views` | R W X | Exports views to image or PDF, and schedules to CSV, into a folder. |
| `modify_element_parameters` | W X | Sets parameters on elements. Can change the element type. |
| `move_elements` | W X | Moves elements by a 3D translation. |
| `rotate_elements` | W X | Rotates elements about an axis. |
| `delete_elements` | X | Deletes elements. Asks for confirmation first. |
| `get_views`, `get_sheets`, `get_views_on_sheets` | X | Lists views, sheets, and the views and schedules on sheets. |
| `get_sheet_collections`, `get_sheets_in_sheet_collection` | X | Lists sheet collections and their sheets. |
| `create_sheet`, `rename_sheet`, `set_sheet_number` | X | Creates a sheet from a title block, renames it, renumbers it. |
| `create_plan_views`, `create_section_view` | X | Creates floor plans for levels, or a section from a bounding box. |
| `get_all_view_templates` | X | Lists view templates and their settings. |
| `get_all_schedules`, `get_schedulable_fields`, `get_schedule_definition` | X | Reads schedules, fields, filters, sorting and grouping. |
| `create_schedule` | X | Creates a schedule for a category with chosen fields. |
| `modify_schedule_filters`, `modify_schedule_grouping`, `modify_schedule_sorting` | X | Adds or removes filters, grouping or sorting. Asks before a removal. |
| `get_rooms`, `get_room_boundaries` | X | Rooms, and room boundaries as point loops (arcs become straight lines). |
| `get_fill_and_line_patterns` | X | Fill and line patterns with ids and names. |
| `override_elements_graphics` | X | Overrides element or category graphics in views. |
| `get_annotation_include_categories`, `set_annotation_include_categories` | X | Reads or sets the categories for Isolate Annotations. |
| `tag_elements` | X | Tags elements in views. Skips elements that already have a tag. |
| `export_ifc`, `export_gbxml` | X | Exports the document to IFC, or the energy model to gbXML. |

Only these four Experimental tools ask for confirmation: `delete_elements` and the three `modify_schedule_*` tools (for a removal only). The page lists no confirmation for the other Write and Experimental tools.

## Known limits (Technical Preview)

From the Autodesk troubleshooting page:

- Worksets are not supported.
- Elements in linked Revit models are not supported.
- The server does not respond while Revit is in an editor mode or a dialog is open. The Revit Modify tool (the default select mode) does not block it.
- Revit must run with a model open. With no model, prompts get no answer.
- After a change to the client configuration, restart the client. A Windows path in the JSON needs double backslashes (`\\`).

## How an agent uses it with archi-magic

1. **Prefer the pyRevit MCP server.** archi-magic skills, scripts and checks use pyRevit tools (`run_query`, `run_modify`, `get_context`). They also work on Revit 2024 to 2026.
2. **Never change the MCP registration without a yes in chat.** This is a house rule. If the user asks to add the Autodesk server, recommend the Read-Tools configuration.
3. **Model changes go through `am-safe-change`.** Do not use `modify_element_parameters`, `move_elements`, `rotate_elements`, `delete_elements` or any other Write or Experimental tool to change a model. They skip the preview, the dry run and the Keep/Discard step. Not verified: whether the Autodesk server shows a Revit Keep/Discard prompt or makes one undo entry per call.
4. **Read tools are safe to use** when the Autodesk server is the only Revit server in the session. Use `get_running_revit_instances` first when more than one Revit runs. The house rule "one Revit per session" still applies.
5. **Two Revit servers in one session.** Both servers have a tool named `show_elements`. Name the server in each step so that the user can follow. A `revit_busy` result from pyRevit and no answer from the Autodesk server can have the same cause: an open dialog.
6. **Worksets and linked models.** Use the pyRevit tools. The Autodesk server does not support them in the Technical Preview.
7. **Exports write files.** `export_views`, `export_ifc` and `export_gbxml` write to disk. Ask for the destination folder. Do not write into a shared project folder without a yes.

## Set up (only when the user asks)

UI path, from the Autodesk setup page:

1. Install Revit 2027.2 or later, then the add-on for one configuration.
2. Start Revit and open a model.
3. Claude Desktop: Settings > Developer > Edit Config. Add the server to `claude_desktop_config.json`, then restart Claude Desktop. If the server does not show, end Claude Desktop in Task Manager and start it again.
4. Cursor: add the server to `%USERPROFILE%\.cursor\mcp.json`, then restart Cursor. Cursor may not accept a path with spaces. Get the short path:
   `(New-Object -ComObject Scripting.FileSystemObject).GetFolder("C:\Program Files\Autodesk\Revit 2027 MCP Server Write-Tools Technical Preview").ShortPath`
5. Check: ask the client "List the available Revit MCP tools."

The Read-Tools entry for Claude Desktop, as Autodesk prints it:

```json
{
  "mcpServers": {
    "Revit MCP Read-Tools Technical Preview": {
      "command": "C:\\Program Files\\Autodesk\\Revit 2027 MCP Server Read-Tools Technical Preview\\Autodesk.RevitMcpServer.Stdio.exe",
      "args": [
        "--ManageConfigurationWithAutodeskRevitPluginInstaller=true"
      ]
    }
  }
}
```

The Write-Tools configuration has two entries with the same executable. One has `--tool-permission=StableReadOnly`, the other `--tool-min-permission=Stable`. Autodesk does not explain these two arguments. Both entries also have `--ManageConfigurationWithAutodeskRevitPluginInstaller=true`.

Claude Code is not on the Autodesk client list. Not verified: the Autodesk server in Claude Code. A stdio registration has the shape `claude mcp add --transport stdio <name> -- "<path to Autodesk.RevitMcpServer.Stdio.exe>" --ManageConfigurationWithAutodeskRevitPluginInstaller=true`. Run it only after the user says yes.

## Not found in the sources

- Where to download the add-on (Autodesk App Store, Autodesk Access or other). The help pages say "install the add-on" only.
- Which languages the server supports. The tools page title says "Language Support", but the page has no language list.
- What data goes to the AI client, and sign-in needs.

## Sources (read 2026-12-18)

- Revit 2027 help, "Revit Public MCP Server (Tech Preview)": https://help.autodesk.com/view/RVT/2027/ENU/?guid=GUID-80B05F4F-1642-46BD-ACED-699D3125AEB9
- What's New in Revit 2027 entry: https://help.autodesk.com/cloudhelp/2027/ENU/Revit-WhatsNew/files/GUID-97697CBF-0E11-484E-96E5-4277E3E8D61F.htm
- Revit Public MCP Server: https://help.autodesk.com/view/ADSKMCP/ENU/?guid=ADSKMCP_RevitMcp_revit_mcp_server_html
- Setting Up Revit Public MCP Server: https://help.autodesk.com/view/ADSKMCP/ENU/?guid=ADSKMCP_RevitMcp_setting_up_revit_mcp_server_html
- Tools and Language Support: https://help.autodesk.com/cloudhelp/ENU/ADSKMCP-RevitMcp/files/revitmcp_tools.html
- Troubleshooting Revit Public MCP Server: https://help.autodesk.com/cloudhelp/ENU/ADSKMCP-RevitMcp/files/ADSKMCP_RevitMcp_troubleshooting_revit_mcp_server_html.html

The `?guid=` links for the tools page and the troubleshooting page showed "Page Not Found" on 2026-12-18. The `cloudhelp` file links above gave the content.
