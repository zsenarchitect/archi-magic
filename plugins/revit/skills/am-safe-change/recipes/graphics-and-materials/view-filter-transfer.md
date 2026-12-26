# Recipe: copy view filters and overrides to other views and templates

Example request: "Copy the filters and their overrides from view A to these 12 views and the template."

This recipe is for issue #142. The read, the preview and the rollback probe are older ([plan](https://github.com/zsenarchitect/archi-magic/blob/main/docs/plans/2026-11-12-view-filter-transfer.md)). The apply script was run live in Revit 2026 (build 26.5.10.38) with pyRevit 7.0.0 and the IronPython engine, in a copy of the default template. See "Live check result" below.

Files:

| Step | File | Where it runs |
|---|---|---|
| Read | `scripts/read_view_filter_graphics.py` | Revit `run_query` |
| Plan and preview | `scripts/view_filter_transfer_preview.py` | Terminal |
| Dry run and real run | `scripts/apply_view_filter_transfer.py` | Revit `run_modify` |
| Verify after Keep | `scripts/apply_view_filter_transfer.py` with `mode: "verify"` | Revit `run_query` |
| Rollback probe (optional) | `scripts/probe_view_filter_transfer.py` | Revit `run_modify`, dry run |

## 1. Read and preview

1. Run `read_view_filter_graphics.py` with `request.source_id` and `request.target_ids` (decimal strings). Add `allow_placed: true` only when the user approved the sheet placements that the targets have.
2. Save the full record. Run `python scripts/view_filter_transfer_preview.py <record> > transfer.json`. The file has `plan` and `preview`.
3. Show `preview` to the user. The Action column says for each view and filter: `Add`, `Update`, `Move`, `Already matches` or `Retain`. A view that already has the filter shows `Already matches`, so the user sees the targets that need no change. A template that controls filters changes every view that uses it. The preview lists them.
4. Stop when `blocked` is true. Read the warnings. A view that cannot change (worksharing) or a sheet placement that nobody approved blocks the plan.

## 2. Ownership and confirm

Follow the ownership step with `plan.ownership_ids`. Another user who borrows a view blocks the run. Ask the user to approve the exact rows. A yes for this preview does not cover a new preview.

## 3. Dry run

Run `scripts/apply_view_filter_transfer.py` with `run_modify`, `dry_run: true` and `inputs: {"plan": <plan>, "preview": <preview>}`. Add `"allow_borrowing": true` only when the user approved borrowing a view that nobody owns.

The script reads the model again and rebuilds the plan. It stops with nothing changed when the plan, the preview, a view UniqueId or the live filters differ. It writes the filter stacks in one transaction, reads them again, and rolls back when any stack differs from the preview (order, visibility, enabled flag, overrides). Run `python scripts/dry_run_checks.py failures --run dryrun.json`. The modified ids in the run record must equal `plan.ownership_ids`, with no added and no deleted element.

## 4. Real run with Keep or Discard

Run the same inputs without `dry_run`. Ask the user to Keep or Discard in Revit.

## 5. Verify

After Keep, run the script with `run_query` and `inputs: {"mode": "verify", "plan": <plan>}`. It reads the views again. Each changed view must show the filter stack of the plan, and a fresh preview must have no steps left. `status: "verified"` means the overrides in the targets match the source. Open one target view and compare it to the source by eye. Report the check.

## Live check result

Checked in a copy of the Revit template (Revit 2026, pyRevit 7.0.0, IronPython). View A had 3 filters with different overrides, order and visibility (one hidden). The targets were one plan that already had one of the filters with other overrides, and one view template.

- Preview: `Update` for the shared filter, `Add` for the others, no warnings. The dry run changed nothing after the rollback.
- Real run and Keep: `verify` returned `verified` for both targets. The overrides, visibility and order matched view A.
- Re-read and preview: all 6 rows said `Already matches` and the plan had no steps. The apply script returned `no_changes`.
- Change check events: the 2 target views were modified, and 1 unnamed element (the same one in every run). No element was added or deleted.

