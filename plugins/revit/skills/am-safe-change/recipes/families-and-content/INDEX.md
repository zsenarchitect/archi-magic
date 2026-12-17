# Pack: families and content

Recipes that make or standardize loadable families and their content. Read the recipe, then follow the 8 steps in [SKILL.md](../../SKILL.md). Scripts stay in `scripts/`.

Protocol pages in [recipes/](../): [check-and-verify](../check-and-verify.md), [plan-graphics](../plan-graphics.md), [rule-from-examples](../rule-from-examples.md).

| Recipe | What it does | Main scripts | Live status |
|---|---|---|---|
| [plan-symbol-family](plan-symbol-family.md) | Make a small plan symbol family (circle, arrow, letters): category first, Generic Annotation by default. | No own script; the recipe has the steps. | Paper size in a live plan not verified (one field session). |
| [symbol-to-family](symbol-to-family.md) | Turn a drawn 2D symbol into one detail item family and replace the copies. | `delete_approval.py` (no own script; the recipe has the code) | Not verified for other templates or Revit years (one field session). |
| [family-thumbnails](family-thumbnails.md) | Review and apply one preview style to staged family copies. | `family_preview_plan.py`, `stage_family_previews.py` (am-model-health) | Not verified. Qualify in a disposable Revit session. |
