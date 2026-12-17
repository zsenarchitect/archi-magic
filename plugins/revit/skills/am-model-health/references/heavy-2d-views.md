# Heavy 2D views

Read this file from [SKILL.md](../SKILL.md) when you report `heavy_2d_views` (severity, signals, grouping). The core rules in SKILL.md still apply to everything here.

### Heavy 2D views

`result.heavy_2d_views[]` lists the ranked views, worst first. `result.heavy_2d_summary` has the totals (`critical`, `high`, `medium`, `views_with_2d`, `on_sheet`, `archive`, `near_duplicate`, `line_heavy`, `by_creator`, `seconds`).

- The script counts view-specific elements per view (`OwnerViewId`) with one collector per category: lines (`OST_Lines`), detail items (`OST_DetailComponents`, filled regions included and also counted separately), text notes and dimensions. It skips `<Sketch>` lines, sketch dimensions and elements with no category.
- Severity: **Critical** 1,000 or more 2D elements in one view, **High** 500 to 999, **Medium** 250 to 499.
- Signals in each row: `line_share` (`line_heavy` at 85% lines or more), `filled_regions`, `sheet` (sheet number when the view is on a sheet), `archive` (name starts with `ARCHIVE_`), `same_counts_as` (other views with exactly the same counts, likely copies), `creator`, `top_line_styles` (3) and `cad_layer_styles`.
- Report them grouped: by pattern (ARCHIVE views, copies with the same counts) and by `creator`.
- A view on a sheet is part of a printed drawing. Tell the user before they delete or clean it. Fixes go through `am-safe-change`.
