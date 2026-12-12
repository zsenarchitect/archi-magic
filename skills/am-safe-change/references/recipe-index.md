# Recipe index

Read this file to choose the recipe for a request. This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail.

Recipes (the task-specific parts):

- Sheet renumbering: [recipes/sheet-renumber.md](../recipes/sheet-renumber.md). Use it for "shift sheet numbers", "insert a sheet at A301", "renumber the A3xx sheets".
- Element transforms: [recipes/element-transforms.md](../recipes/element-transforms.md). Use it to move or rotate elements, including changes copied from the 3D viewer (JSON with `"kind": "element-transforms"`), or "move this column 2 ft east and turn it 15 degrees".
- Material colors: [recipes/material-colors.md](../recipes/material-colors.md). Use it to let the user tune Shading and Surface Pattern colors by eye in a panel, then write them to Revit ("pick the colors for the floor materials by eye").
- Texture image repathing: [recipes/repath-texture-images.md](../recipes/repath-texture-images.md). Use it to find materials with missing texture images and repath what the project folder covers ("repath the missing textures from the ACC folder").
- Detail views: [recipes/detail-views.md](../recipes/detail-views.md). Use it to add section detail views to a sheet and match the existing viewports: copy the reference viewport's label settings and type, center each box with `SetBoxCenter`, propose detail numbers in the sheet's pattern, and verify with a fresh read ("add two section details to A401 and match the existing viewports"). Its other paths: "Same condition check" (a placed detail already shows the condition, so point the marker to it first), "Point a marker to another detail" (retarget a plan marker or add a reference section), "Remove a detail view" (retarget the markers first, also after a viewport was deleted by hand), the marker audit in step 8 (markers whose target view is on no sheet), and "Delete a detail view and keep its marker use" (point the markers to an equal detail that is on a sheet, then delete the view in one change).

- [Create named levels and grids](../recipes/create-datums.md). Review project elevations, grid spacings and existing names before creating new datums.

- Focus a view: [recipes/focus-view.md](../recipes/focus-view.md). Use it to add a padded section box or crop a plan around the selection.

- Check and verify (every change): [recipes/check-and-verify.md](../recipes/check-and-verify.md). Content checks in the dry run, the change-list review, Errors in `failures`, and the verify line after the commit.

- Flag instances in a QA parameter: [recipes/instance-flag.md](../recipes/instance-flag.md). Use it to write a short, dated flag such as `OVER +0.75 @2026-11-18 14:30` to the instances that fail a check ("flag the walls taller than their type limit").

- Plan graphics checklist: [recipes/plan-graphics.md](../recipes/plan-graphics.md). Use it after a change that draws on a plan or a sheet.

- Clear visibility hides: [recipes/hidden-elements.md](../recipes/hidden-elements.md). Use it to diagnose hide sources and review an unhide.

- Toposolid alignment and floor conversion: [review terrain changes](../../../docs/plans/2026-11-12-toposolid-workflows.md#review-artifacts-for-the-fixture-probes). Preview the selected vertices or region and qualify the changes with rollback probes in a disposable Revit project.

- [Preview MEP sizes from a reviewed rule table](../../../docs/rfcs/003-mep-support.md#review-only-sizing-table). [Preview a route between reviewed connector ends](../../../docs/rfcs/003-mep-support.md#review-only-route-preview).

- Batch duplicate views: [reviewed names and templates](../../../docs/plans/2026-11-11-batch-view-duplication.md). Preview plain, detailing, or dependent copies and check exact names, template effects, and the native qualification steps.

- Transfer view filters: [review filter graphics and target scope](../../../docs/plans/2026-11-12-view-filter-transfer.md#rollback-only-fixture-entry-point). Preview filter order, overrides, and visibility. Use the rollback probe to qualify the transfer in a disposable Revit project.

- Color views by parameter: [review matching filters and a legend](../../../docs/plans/2026-11-12-color-by-parameter.md#native-rule-qualification-query). Check exact rule reuse and preview distinct colors and legend entries before running the rollback probe in a disposable Revit project.

- [Copy, combine or set instance parameter values](../recipes/parameter-copy.md). Copy compatible typed values, join selected parameter values into text, or set one numeric value such as `0' 1/4"` or `6 mm` on chosen elements (`mode: "set"`).

- Symbol to family: [recipes/symbol-to-family.md](../recipes/symbol-to-family.md). Use it to turn a symbol drawn with filled regions and detail lines in many views into one detail item family with size types, and to replace the drawn copies in one run ("make this drawn symbol a detail component family"). It covers the blocked `.rfa` save, the family name clash, masking solid fills and the `Close` error.

- Rename many sheets or views from a table: [recipes/names-bulk.md](../recipes/names-bulk.md). Use it to translate sheet names or to rename views to a pattern such as `<fixed text> @ <place>`. The preview blocks empty names, forbidden characters and duplicate view names, and swaps two names through a temporary name. Sheet numbers stay with the sheet-renumber recipe.

- Door sill values: [recipes/door-sill.md](../recipes/door-sill.md). Use it to write the transition detail reference to empty door sills after the am-modeling-helpers door threshold plan ("fill the door sill from the transition details").

- Warning repair qualification: [recipes/warning-repair.md](../recipes/warning-repair.md). Use a disposable Revit project to verify reviewed repair pairs.

- Family thumbnails: [recipes/family-thumbnails.md](../recipes/family-thumbnails.md). Review and apply one preview style to staged family copies.

- Match rotation, offset, or level: [recipes/level-alignment.md](../recipes/level-alignment.md). Review the selected instances and any elevation changes before qualifying a native write.

- Plan dimensions: [recipes/plan-dimensions.md](../recipes/plan-dimensions.md). Review grid, overall wall, and opening dimensions and report unresolved references.

- Sheet revisions: [recipes/sheet-revisions.md](../recipes/sheet-revisions.md). Report revision clouds and comments. Add or remove one manual revision on selected sheets.

- [Create sheets from a list](../recipes/create-sheets.md). Review numbers, title block types, and instance values before creating sheets.

- [Place existing views on sheets](../recipes/place-sheet-views.md). Place reviewed views and repeat a legend or schedule at the same coordinates.

- Purge unused types: [recipes/purge-unused-types.md](../recipes/purge-unused-types.md). Delete named floor, wall, roof or ceiling types and the materials they use, types first. It blocks a type with placed instances and a material that another type still uses (issue #140).

- Plan views per level: [recipes/duplicate-views.md](../recipes/duplicate-views.md). Make one plan view for each level from a source view and a view template, with a name rule, then link to the sheet recipes (issues #143, #144, #145).

- Annotate a detail view: [recipes/detail-annotation.md](../recipes/detail-annotation.md). Use it to add filled regions, detail lines and text notes with leaders in the style of the finished details, with a drawing preview over a capture of the view ("finish this empty detail like the others").

- Rule from the user's example edits: [recipes/rule-from-examples.md](../recipes/rule-from-examples.md). Use it when the user changed a few elements by hand and asks you to do the rest the same way. Find the examples by a diff with the last verified read, write one rule, show where the examples disagree, confirm the rule, then apply it to the whole group ("I changed two of them, make the others the same").

For a change with no recipe yet, follow the same 8 steps. Write the read query, the pure compute function and the apply script in the recipe style: one transaction, a stale-state guard, and a result that lists the values after the change. Return a `content` object built with `dry_run_content.collect()` ([recipes/check-and-verify.md](../recipes/check-and-verify.md), section 1). For a 2D detail item in an elevation, also read [recipes/check-and-verify.md](../recipes/check-and-verify.md), section 7.

## Inline recipes in this skill

These recipes have no recipe file. Read the file for the one you need:

- Model version compare (issue #183) and team recipe library with the proven fast path (issue #179): [other-recipes.md](other-recipes.md).
- Join geometry by category rules (issue #130), renumber any category (issue #131), transfer standards between open models (issue #137), restore deleted areas and area tags (issue #197): [other-recipes.md](other-recipes.md).
- Check room boundaries before planning finishes, and qualify finish placement in Revit 2026: [room-finishes.md](room-finishes.md).
- Preview wall, column and floor splits, and the disposable split trial: [element-splits.md](element-splits.md).
- Edit a row in a text-note table: [table-text-note-edit.md](table-text-note-edit.md).
