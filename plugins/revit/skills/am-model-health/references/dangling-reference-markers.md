# Dangling reference markers

Read this file from [SKILL.md](../SKILL.md) when the user asks why a detail marker is missing from a plan, when a marker shows `-/---`, or after a manual delete of a detail. The core rules in SKILL.md still apply to everything here. This check is read only.

## The half-delete trap

A detail can be deleted in two halves, and only one half is visible:

- The user deletes the viewport from the sheet, by hand, to save time. The section view stays in the model, now on no sheet.
- The plan marker (a reference section or a callout) still points to that view. It shows `-/---` as its detail and sheet number.
- A plan filter can hide markers whose view is on no sheet. Then the plan has no visible marker at all. Revit gives no warning.
- In a printed set, the marker is simply missing. Nothing points to the detail that the plan should show.

The `views_not_on_sheets` metric does not catch this. It counts views that are not on a sheet. It does not say which of those views a marker still points to. The check below joins the two facts: marker, target view, and sheet placement of the target.

## The check

List every reference section and callout whose target view is on no sheet. For each one, report:

- the marker, and the view it sits in (the host view);
- the target view it points to;
- that the target view is on no sheet, so the marker shows `-/---` and can be invisible on the plan.

Report each row. Do not fix anything in this skill. A model with no such marker passes this check. Say so in one line.

Run this check also when the user says they deleted or moved a detail by hand. Read the model again before you close the task. A manual delete of the viewport leaves the view and its markers in the model, and only a fresh read finds it.

## Hand-off for the fix

The fix is a model change. Hand it to `am-safe-change`, recipe `detail-views` ("Remove a detail view"). That recipe already has the marker audit and the delete flow:

1. Point each marker to another detail first, or ask the user about each marker. Never delete a plan marker without asking.
2. Then delete the orphan view. Deleting the view first also deletes every marker that still points to it, with no warning.
3. Verify with the marker audit in that recipe (step 8). No marker may point to a view on no sheet.

Not verified: how a given plan hides these markers (a view filter or a view setting), and whether a Revit warning or a "views not on sheets" tool would have shown the dangling marker. The field report read only the result.
