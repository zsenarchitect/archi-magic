# `capture_view` (issues #85, #195, #255)

Moved from am-revit-api-docs SKILL.md to keep it under the 300-line cap.

### Arguments

- **`capture_view` argument name**: pass `view` (view name or id), never `view_id` or `viewId`. The MCP tool ignores unknown arguments and silently captures the active view. Always verify that the returned `view_name` matches the requested view (`python "<skill dir>/scripts/mcp_guards.py"`).
- **Always pass `view`.** The default is `active`. When the Project Browser has focus, the call fails with `view_not_supported: View '<name>' (ProjectBrowser) can't be exported as an image.`
- **Sheets**: pass the sheet name, not the sheet number. A sheet number gives `view_not_found: No view named '<sheet number>'`.
- **Colors**: a capture follows the Revit UI theme. See "A capture follows the Revit UI theme" in "MCP output traps" (references/mcp-output-traps.md).

### Fallback order

Do not give up the image check after one error. In one field session, the agent stopped the image checks after export errors and compared marks by grid coordinates only. Do these steps in this order, without a user turn:

1. Call `capture_view` with `mode="export"` (the default) and the view name or id.
2. If export fails with `internal_error: Internal error`, do not try export again on that view. The cause is not known. In one session, export failed 4 times: on a floor plan (by id and by name) and on a sheet.
3. Open the view: call `uidoc.RequestViewChange(view)` in a `run_query`. Revit changes the view after the script ends.
4. Call `show_elements` with the `ids` to check and `zoom: true`.
5. Call `capture_view` with the same `view` and `mode="screen"`. This worked every time in that session. It fails with `view_obscured` when another application covers the view.

6. If the screen capture fails too, stop. Do not call `capture_view` again for this view. Read the view back with `run_query`: element counts by category, note texts, dimension values, and the crop region.
7. Say it in the final report, for each view: "Not visually checked: `capture_view` gave `<error text>`. Read back: `<what you read>`." Ask the user to open the view and look at it. Never leave this out.

This happened again on detail views that were captured after an edit (issue #690): six `internal_error` results in two sessions, and four reports with no picture. For a detail view, go to step 3 after the first `internal_error`.

Steps 3 and 4 change the active view and the selection. Tell the user in one line before you do them.

`mode="viewport"` failed once with `capture_failed: ... could not be cropped to its on-screen region`. Its message tells you to use `export` or `screen`.

### Blue in a capture

What is known:

- `mode="screen"` shows the view as the user sees it, with the selection. `show_elements` selects the elements that it shows (its default action is `select`). So the elements you showed have the selection color (blue by default).
- The pyRevit `views` skill says that only `mode="screen"` shows the selection. The `capture_view` tool description says the same for `mode="viewport"`.
- New tags can look blue right after a change (from `am-corner-guard`).
- A dark Revit theme changes the colors (see "A capture follows the Revit UI theme" in references/mcp-output-traps.md).

What is not known:

- What a blue item is when it is not selected: the crop region, a new tag, or a theme shift. In 3 field sessions, the agent could not tell.
- If `mode="export"` never shows the selection. No field session checked it.

The rule: do not name a blue item from the image alone. Before the capture, write down the selected ids (the ids you gave `show_elements`). Call the blue items at those ids "selected". Check every other blue item in the model: the crop region with `view.CropBoxVisible`, new elements with the ids that the run created. If you cannot check an item, write "blue: not identified" one time. Do not repeat it in every summary.

