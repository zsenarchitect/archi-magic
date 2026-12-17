# Pack: datums and geometry

Recipes that create levels and grids, or move, rotate and align elements. Read the recipe, then follow the 8 steps in [SKILL.md](../../SKILL.md). Scripts stay in `scripts/`.

Protocol pages in [recipes/](../): [check-and-verify](../check-and-verify.md), [plan-graphics](../plan-graphics.md), [rule-from-examples](../rule-from-examples.md).

| Recipe | What it does | Main scripts | Live status |
|---|---|---|---|
| [create-datums](create-datums.md) | Create named levels and grids from reviewed rows. | `create_datums.py`, `datum_preview.py` | No live status in the recipe. |
| [level-alignment](level-alignment.md) | Match rotation, offset or reference level of selected instances. | `read_level_alignment.py`, `apply_level_alignment.py` | Verified live (Revit 2026) for point-based one-level instances. |
| [toposolid](toposolid.md) | Align Toposolid vertices and make a floor from a Toposolid. | `read_toposolid_vertices.py`, `apply_toposolid.py` | Verified live (Revit 2026). Live check to run on a template copy. |
| [element-transforms](element-transforms.md) | Move or rotate elements, also from 3D viewer JSON. | `read_elements.py`, `apply_transforms.py` | No live status in the recipe. |
