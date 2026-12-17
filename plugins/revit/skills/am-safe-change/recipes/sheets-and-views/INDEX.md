# Pack: sheets and views

Recipes that make, number, name, place or frame sheets and views. Read the recipe, then follow the 8 steps in [SKILL.md](../../SKILL.md). Scripts stay in `scripts/`.

Protocol pages in [recipes/](../): [check-and-verify](../check-and-verify.md), [plan-graphics](../plan-graphics.md), [rule-from-examples](../rule-from-examples.md).

| Recipe | What it does | Main scripts | Live status |
|---|---|---|---|
| [sheet-renumber](sheet-renumber.md) | Shift or insert sheet numbers. | `read_sheets.py`, `sheet_preview.py`, `apply_sheet_shift.py` | No live status in the recipe. |
| [create-sheets](create-sheets.md) | Create sheets from a reviewed list with title block types. | `create_sheets.py`, `sheet_workbook.py` | Verified live (Revit 2026). |
| [place-sheet-views](place-sheet-views.md) | Place existing views, legends and schedules on sheets. | `place_sheet_views.py`, `sheet_placement_preview.py` | Verified live (Revit 2026). |
| [sheet-revisions](sheet-revisions.md) | Report revision clouds. Add or remove one revision on selected sheets. | `sheet_revision_input.py`, `apply_sheet_revisions.py` | Verified live (Revit 2026). |
| [names-bulk](names-bulk.md) | Rename many sheets or views from a table. | `read_names.py`, `apply_names.py` | No live status in the recipe. |
| [duplicate-views](duplicate-views.md) | Make one plan view for each level from a source view and a template. | `read_plan_view_setup.py`, `apply_level_views.py` | Not run in Revit. |
| [detail-views](detail-views.md) | Add section detail views to a sheet and match the existing viewports. | `detail_read_references.py`, `apply_detail_views.py` | Field report only. Rotated and cropped plans are not verified. |
| [room-views](room-views.md) | Make interior elevations and sections for rooms. | `read_room_finish_boundaries.py`, `apply_room_views.py` | Verified live (Revit 2026), 2 rooms. Live check to run on a template copy. |
| [focus-view](focus-view.md) | Add a padded section box or crop a plan around the selection. | `focus_view.py`, `focus_view_preview.py` | No live status in the recipe. |
