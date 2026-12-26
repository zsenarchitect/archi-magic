# Revit app card

## Connect

1. Call `get_context`. Stop if `document` is null: ask the user to open the model.
2. Call `get_skill("revit-scripting")` before you submit any script.
3. If the pyrevit tools are missing, use am-pyrevit7-setup first.

## Routes and operations

A write route that is not in this table is not allowed.
A read skill uses only the read rows. When a rule of the skill is stricter than this table, the rule of the skill applies.

| Route | Operation | Rehearsal | Approval | Undo | Save |
|---|---|---|---|---|---|
| pyRevit `run_query` | read | - | - | - | - |
| pyRevit `run_modify`, policy `ask` | elements, parameters, views, sheets | required | Keep/Discard in Revit | Revit Undo, "Agent: <title>" | the user saves or syncs |
| pyRevit `run_modify`, policy `auto` | the same | required | yes in chat after the dry run | Revit Undo, "Agent: <title>" | the user saves or syncs |
| pyRevit `run_modify` | definition-level change, for example a parameter group | forbidden | preview table and a yes in chat; under `ask` also Keep/Discard | Revit Undo, "Agent: <title>", is not verified for this change; read the definitions back, because the change list can miss it | the user saves or syncs |
| pyRevit `run_modify` | `LoadFamily` inside the project transaction | forbidden | not allowed; load the family before | can stay after a rollback | - |

## Traps

- A definition-level change can leak in part from a dry run. Do not dry-run it. Detail: am-safe-change, "Rules".
- Do not wrap `LoadFamily` in a `TransactionGroup`. Treat `rollback_incomplete` as a leak. Detail: am-safe-change, "Rules".
- A dry run cannot show what Revit would delete to resolve an Error. Detail: am-safe-change, "Rules".
- `doc.IsModified` alone proves neither a leak nor a clean rollback. Read the values back. Detail: am-safe-change, "Rules".
- `capture_view` takes a view name, not a sheet number. Detail: am-safe-change, "Rules".
- `run_query`, `run_modify` and `show_elements` act on the active document only. Detail: am-safe-change, "Rules".
- On `revit_busy`, read the open windows in the error. Do not close windows. Detail: am-safe-change, "Rules".
- No answer from Revit after a pipe error means that Revit closed. Unsaved work may be lost. Detail: am-safe-change, "Rules".
