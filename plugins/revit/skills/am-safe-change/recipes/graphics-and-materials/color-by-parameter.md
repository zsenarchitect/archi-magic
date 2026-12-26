# Recipe: color a view by a parameter with filters and a legend

Example request: "Color the rooms in this plan by Department, with a legend."

This recipe is for issue #141. It makes one view filter for each value of one parameter, gives each filter a color in the view, and makes a legend with one swatch and label for each value. A filter that already has the same rule is reused. The read, the preview and the rollback trial are older ([plan](https://github.com/zsenarchitect/archi-magic/blob/main/docs/plans/2026-11-12-color-by-parameter.md)). The apply script was run live in Revit 2026 (build 26.5.10.38) with pyRevit 7.0.0 and the IronPython engine, in a copy of the default template. See "Live check result" below.

Files:

| Step | File | Where it runs |
|---|---|---|
| Read values, rules, reuse and legend resources | `scripts/read_color_parameter_values.py` | Revit `run_query` |
| Proposal and preview | `scripts/view_color_preview.py` | Terminal |
| Dry run and real run | `scripts/apply_color_filters.py` | Revit `run_modify` |
| Rollback trial (optional) | `scripts/probe_color_legend.py` | Revit `run_modify`, dry run |

## 1. Read and preview

1. Run `read_color_parameter_values.py` with `view_id`, `parameter_id`, `category_ids`, `check_rules: true`, `check_reuse: true` and a `legend_types` object. Read the plan document for the exact fields.
2. Save the full record. Run `python scripts/view_color_preview.py <record> > review.json`. The file has `proposal` and `preview`.
3. Show `preview` to the user: a row for each value with the action (`Reuse filter`, `Create filter` or `Unresolved match`), the name and the color. Stop when `blocked` is true. Common causes: a filter with a different rule and the same name, two filters that match one value, a parameter that is not filterable in every category.
4. The view must be independent, unplaced and without a template. It must have no other applied filters and no per-element overrides. Say this to the user. For a view with a template, change the template with the filter-transfer recipe first.

## 2. Ownership and confirm

Another user must not borrow the view. Ask the user to approve the exact rows and the legend name.

## 3. Dry run

Run `scripts/apply_color_filters.py` with `run_modify`, `dry_run: true` and `inputs: {"request": <request>, "proposal": <proposal>, "preview": <preview>}`. Add `"allow_borrowing": true` only when the user approved it.

The script reads the model again and rebuilds the proposal. It stops with nothing changed when they differ. It creates the missing filters, adds them to the view with the reviewed color, and creates the legend view in one transaction group. It then reads the filters, the legend, the source values and the rules again. It rolls the whole group back when any value differs, or when a fresh proposal still finds work to do. When filters and legend are already in place, it returns `no_changes` and opens no transaction.

Run `python scripts/dry_run_checks.py failures --run dryrun.json`. The added ids in the run record must be the new filters, the legend view and its swatches and labels. The only modified element is the view.

## 4. Real run with Keep or Discard

Run the same inputs without `dry_run`. Ask the user to Keep or Discard in Revit.

## 5. Verify

Run steps 1 and 2 again. The new proposal must show `no_change_candidate: true`: every filter is `Reuse filter` and the legend is reused. This is the check that a re-run reuses and does not duplicate. Then open the view and the legend and compare the colors by eye. Check that the filters cover every value that the view shows. Linked elements and views that inherit from a template need their own check.

## Live check result

Checked in a copy of the Revit template (Revit 2026, pyRevit 7.0.0, IronPython). Four walls had a text parameter (Comments) with 3 values in an independent, unplaced plan without a template.

- Dry run, real run and Keep: 3 filters, 1 legend view with 3 swatches and 3 labels were added. The view showed 3 colors and the legend labels matched.
- Re-read and preview: `no_change_candidate` was true and every row said "Filter and legend match". The project had 3 color filters, not 6. The apply script returned `no_changes`.
- A 4th value (new wall): the preview reused the 3 old filters and proposed 1 new filter, but it is blocked with `existing_requires_verification`. The legend name does not change with the value set, so the old 3-row legend blocks the proposal. The script stops with "The proposal is blocked" and changes nothing. Updating or replacing a legend is still open.
- Change check events of the real run: 40 elements added (3 filters, the legend view, 3 filled regions, 3 text notes, and the elements that Revit makes by itself: for each region a sketch plane, a sketch, 4 detail lines and 2 automatic dimensions; for the new view 2 base elements and 1 sketch plane) and 2 modified (the model view and 1 unnamed element). The legend reader names this set (`derived`). Other content in the legend still blocks reuse.
- A dry run and the rolled-back runs left nothing behind.

