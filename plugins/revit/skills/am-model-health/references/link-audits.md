# RVT and IFC link audit, reload plan, linked element inspector

Read this file from [SKILL.md](../SKILL.md) when the user asks about Revit or IFC links, Manage Links paths, a reload plan, or one element inside a link. The core rules in SKILL.md still apply to everything here.

### RVT and IFC link audit

Use this report for Revit links, IFC links, or a Manage Links path and visibility check. Run the same script with `{"revit_link_audit": true}`. It checks the active view. To check other views, add `"link_view_ids": ["12345", "23456"]` using IDs from the current project. Start with one view. Use no more than ten views per run. Keep the IDs as decimal strings.

- Read `revit_links.types` for source format, saved model path type, path classification, load status, and path flags. Show the type ID next to each flag. A drive-letter path can point to a mapped share. For IFC, report the source path class separately from the intermediate Revit model path class. When source evidence disagrees, show the candidate classes and any personal-path flag. Leave the source class unresolved.
- Read `revit_links.instances` for the instance ID, type ID, pin state, Shared Site, and origin in feet. Shared Site is a reported property. The label and origin alone cannot establish the placement mode.
- Read `revit_links.views` for per-view observations. Report explicit hiding, an unloaded link, potential visibility, or unknown. The host collector gives potential visibility only. An instance absent from the collector can need more inspection.
- Report the coverage totals and reasons before drawing conclusions from missing rows. This report has a soft ten-second budget, 200 rows per inventory, and 1,000 view observations. If the transport truncates the result, call `get_run`. Report incomplete coverage if the full result is unavailable.

Use the focused report in chat. Keep it out of the dashboard snapshot flow. It classifies link paths without returning the path strings.

### Review a reload plan

In Manage Links, match the flagged type to the reviewed project and check its status, saved path type and source. For IFC, use the source on the IFC tab. Revit maintains a separate intermediate model. [Autodesk IFC linking guide](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-Model/files/GUID-BAA2ED9C-5107-4F21-ABE1-1ACF609AEEE3.htm)

- For a missing link or a personal path, identify the project-approved source and confirm the model identity before proposing Reload From. Resolve conflicting source evidence before choosing a path.
- For an unloaded link, confirm that the unload was intentional and check the workset. For a nested link, identify the top-level parent before proposing any reload.
- Record the affected instances, pinned state, Shared Site, origin and reviewed views for comparison after any approved operation. For IFC, include affected dimensions, tags and hosted elements in the readback.

Present the plan for review. The focused audit is read-only. Revit's API reload requires completed transaction phases, clears Undo history and can discard unsaved shared-coordinate changes. A transaction dry run cannot qualify that API call. [Autodesk Revit reload API](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/86830eb9-5ddb-c342-fddd-6963e5c03564.htm)

### Inspect one linked element

Use Revit 2024 through 2026. Open the host view and load the RVT link. Call `get_context` and `get_skill("revit-scripting")`. Run `scripts/inspect_linked_element.py` with `run_query`.

| To do this | Pass these inputs |
|---|---|
| Inspect a picked element | Use Tab in the host view to select one linked element. Pass `{"mode":"inspect"}`. |
| Inspect a known ID | Pass `{"mode":"inspect","link_instance_id":"101","linked_element_id":"202"}`. Use the element ID from the linked file. |
| Inspect by exact name | Pass `{"mode":"inspect","link_instance_id":"101","category_id":"-2000014","name":"Door A"}`. Use the actual linked category ID and the exact name. |
| Select the inspected element | Pass `{"mode":"select","target":{...}}`. Use the exact `selection_target` returned by inspection. |
| Verify the selection | Pass `{"mode":"selection"}` in a new query after the select call returns. |

The IDs are decimal strings. Two placements of one link can contain the same linked element ID. Check the link instance ID before selecting. If that placement moves or rotates, inspect it again before selecting. If the name search returns several matches, ask the user which ID to inspect. Use the linked ID when a search is incomplete.

Decode the result's `payload` JSON. Recover a truncated tool result with `get_run`. Report the element ID, category, link and parameters. Add `parameter_names` to request up to 20 exact parameter names. The default reads visible instance parameters. Keep parameter data private. It can contain project text or file paths.

Confirm the target with the user before selecting it. Run the select query in the same host view. This changes the current selection. The script checks the reference after selecting. Run the separate verification query and confirm both IDs. If the host view or link changed, inspect again. Report an unverified restoration if Revit cannot confirm the prior selection.
