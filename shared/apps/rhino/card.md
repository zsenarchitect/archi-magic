# Rhino app card

## Connect

1. If the Rhino tools are missing, use am-rhino-setup first.
2. Confirm the document (see "Which document and slot" in `references/rhino-gotchas.md` in am-rhino-setup; `get_context` gives no document name). Run `list_slots` first, and use the slot id that it shows (slot names can change: find a slot by its pid, not by its name; see "Slots" in `references/rhino-gotchas.md` in am-rhino-setup). Pass `slot` on every call, from the first call. If the list is empty, stop and ask the user. If more than one Rhino is open, ask which one. If a call times out, do not run it again at once: read that page's timeout checklist.
3. Claude Code asks before every `run_python` call, unless do-not-ask mode is on. Empty stdout with no `AM_RESULT` line means that the script did not run (see "Commands that wait" in that page).

## Routes and operations

A write route that is not in this table is not allowed.
A read skill uses no write row. When a rule of the skill is stricter than this table, the rule of the skill applies.

| Route | Operation | Rehearsal | Approval | Undo | Save |
|---|---|---|---|---|---|
| rhino-mcp `run_python` | read | - | - | - | - |
| rhino-mcp `run_python` | objects, layers, block content | plan only | "Apply" in chat | one undo record for each change | the user saves before; then a new version file |
| rhino-mcp `run_python` | content of a linked block, every place | forbidden | not allowed; change the source file | an update of the link replaces it | - |
| rhino-mcp `run_command` | a command that changes the model | none | the command text in chat, then yes | Undo, when the command makes a record | the user saves before |
| rhino-mcp Grasshopper tools | change the canvas, bake | none | the change in chat, then yes | Undo for a bake; save a copy of the definition before | see `references/grasshopper.md` in am-rhino-setup |
| rhino-mcp `save_doc` | save a copy | none | yes, with the full path | none; it overwrites with no warning | a new file name only |
| rhino-mcp `open_doc` | open a file | none | yes | - | check units and tolerance after |
| rhino-mcp `close_doc` | close a document | forbidden with unsaved changes | the user saves or says that the changes can go | none | - |
| RhinoCode command line | script or command | none | the full text in chat, then yes; in do-not-ask mode, the rules of am-rhino-setup | Undo, when the command makes a record | the user saves before |
| closed `.3dm`, `OpenHeadless` | write results | plan only | yes in chat | backup copy with the same SHA-256 | stop when the `.rhl` lock file exists |
| rhino-mcp `run_csharp` | read | - | - | - | - |
| rhino-mcp `run_csharp` | objects, layers, block content, as for `run_python` | plan only | "Apply" in chat | one undo record for each change | the user saves before; then a new version file |
| rhino-mcp `set_layer_material` | the material of a layer | none | the layer and the material in chat, then yes | Undo in Rhino | the user saves before |
| rhino-mcp `manage_plugin_commands` | any call | forbidden | not allowed; no skill uses it | - | - |
| rhino-mcp `spawn_slot` | start a Rhino window | none | yes | - | - |
| rhino-mcp `close_slot` | close a Rhino window that this session started with `spawn_slot` | forbidden with unsaved changes | the user saves or says that the changes can go | none | - |
| rhino-mcp `install_rhino_mcp_platform` | install the Rhino 8 package; never on Rhino 9 | none | yes | - | - |
| rhino-mcp `_router_quit_app` | quit Rhino | forbidden | not allowed; no skill uses it | - | - |
| rhino-mcp `_router_close_listener` | close a document without saving | forbidden | not allowed; no skill uses it | - | - |
| rhino-mcp `_router_spawn_listener` | create a document | forbidden | not allowed; no skill uses it | - | - |

The permission prompt of the AI tool stays on, unless the user turned on the do-not-ask mode of am-rhino-setup in their own words. Do not remove or weaken the ask rules on your own.
Never start, close or stop the user's Rhino. Ask the user to do it. With the user's yes, you can start a slot with `spawn_slot`, and close only that slot with `close_slot`.

## Traps

All sections that these traps name are in `references/rhino-gotchas.md` of the am-rhino-setup skill.

- `rhino_not_installed` or `slot_not_found` after a good call usually means a stale slot name. Detail: am-rhino-setup, "Slots".
- A call without `slot` can reach the user's Rhino (from the RhinoAI source; not tested live). Pass `slot` on every call, from the first call. Detail: am-rhino-setup, "Default slot rule".
- A timeout does not stop Rhino. Do not send a second `run_python` to the same slot at once. Never run a change again before a read-only check shows that it did not run. Detail: am-rhino-setup, "After a timeout or a dropped call".
- While a command waits at a dialog, `run_python` does not run but returns a false success. Detail: am-rhino-setup, "Commands that wait".
- Never assume the units of a document after `open_doc`. Check them first. Detail: am-rhino-setup, "open_doc: units, tolerance and leftovers".
- A view saved in Raytraced can hang every later open. Set every viewport to Shaded before a save. Detail: am-rhino-setup, "Raytraced hangs Rhino".
- `close_doc` without a path drops the unsaved changes (from the RhinoAI source; not tested live). Detail: am-rhino-setup, "File tools and router errors".
- `for o in doc.Objects` skips objects on hidden layers. Detail: am-rhino-setup, "RhinoCommon gotchas".
