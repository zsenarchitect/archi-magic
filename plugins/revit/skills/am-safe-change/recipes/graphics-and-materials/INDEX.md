# Pack: graphics and materials

Recipes that change colors, filters, overrides, visibility and texture paths. Read the recipe, then follow the 8 steps in [SKILL.md](../../SKILL.md). Scripts stay in `scripts/`.

Protocol pages in [recipes/](../): [check-and-verify](../check-and-verify.md), [plan-graphics](../plan-graphics.md), [rule-from-examples](../rule-from-examples.md).

| Recipe | What it does | Main scripts | Live status |
|---|---|---|---|
| [material-colors](material-colors.md) | Tune material Shading and Surface Pattern colors by eye, then write them. | `read_materials.py`, `apply_material_colors.py` | No live status in the recipe. |
| [repath-texture-images](repath-texture-images.md) | Find missing texture images and repath what a folder covers. | `texture_repath_preview.py`, `apply_texture_repath.py` | Not verified on a live model (code review only). |
| [color-by-parameter](color-by-parameter.md) | Color a view by one parameter with filters and a legend. | `read_color_parameter_values.py`, `apply_color_filters.py` | Verified live (Revit 2026), 4 walls in a template copy. |
| [view-filter-transfer](view-filter-transfer.md) | Copy view filters and overrides to other views and templates. | `read_view_filter_graphics.py`, `apply_view_filter_transfer.py` | Verified live (Revit 2026). |
| [hidden-elements](hidden-elements.md) | Find the source of a visibility hide and review an unhide. | `hidden_elements.py`, `hidden_elements_preview.py` | No live status in the recipe. |
