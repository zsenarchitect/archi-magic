# Pack: annotation and dimensions

Recipes that add, change or delete dimensions, tags, notes and detail drawing. Read the recipe, then follow the 8 steps in [SKILL.md](../../SKILL.md). Scripts stay in `scripts/`.

Protocol pages in [recipes/](../): [check-and-verify](../check-and-verify.md), [plan-graphics](../plan-graphics.md), [rule-from-examples](../rule-from-examples.md).

For a mounting-height dimension in an elevation view, first read "References that worked" in `references/annotation-failures.md` of am-revit-api-docs.

| Recipe | What it does | Main scripts | Live status |
|---|---|---|---|
| [plan-dimensions](plan-dimensions.md) | Review and add grid, overall wall and opening dimensions on a plan. | `read_plan_dimensions.py`, `apply_plan_dimensions.py` | Verified live for grid and overall rows (Revit 2026). Other reference forms still need qualification. |
| [detail-annotation](detail-annotation.md) | Draw filled regions, detail lines and text notes with leaders in a detail view. | `read_detail_annotation.py`, `apply_detail_annotation.py` | Not verified in Revit. Tested with stand-ins and one field session. |
| [delete-annotations](delete-annotations.md) | Delete the tags that carry one text value in chosen views. | `read_annotations.py`, `apply_delete_annotations.py` | Not run in Revit. |
| [move-tags-clear-of-objects](move-tags-clear-of-objects.md) | Plan and verify room and door tag moves. | Read and apply through the guarded workflow. | Field observations only; native qualification remains open. |
