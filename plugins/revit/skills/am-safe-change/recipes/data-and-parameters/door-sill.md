# Recipe: write door sill values from the transition details

Example request: "Fill the empty SILL values in the door schedule from the transition details."

This recipe is the write half of the door threshold work (issue #299). The read and the plan are in `am-modeling-helpers` ([door-thresholds.md](../../../am-modeling-helpers/recipes/door-thresholds.md)). Do that recipe first. It gives `preview.json`, which has one `set_parameter` step for each door with one clear match.

This recipe comes from an idea and one field session that stopped before any write. Read "Assumptions" before you start. Tell the user that the apply script is not verified live yet.

Files:

| Step | File | Where it runs |
|---|---|---|
| Read and plan | am-modeling-helpers `scripts/read_door_thresholds.py`, `scripts/door_threshold_plan.py` | Revit `run_query`, then terminal |
| Ownership | `scripts/ownership.py` | Revit `run_query`, then terminal |
| Dry run and real run | `scripts/apply_door_sill.py` | Revit `run_modify` |
| Dry run checks | `scripts/dry_run_checks.py` | Terminal |
| Verify | `scripts/read_values_by_id.py`, `scripts/verify_commit.py` | Revit `run_query`, then terminal |

## Assumptions

- The sill parameter is a text instance parameter on the doors. The value is the detail reference, for example `5/A-501`.
- A door gets a value only when its From Room and To Room each have exactly one finish code, the codes differ, and exactly one transition detail shows that pair. Every other door stays as it is and is listed for the user.
- The user confirmed the code-to-word map. An unconfirmed map gives a BLOCKED preview, and the apply script refuses it.
- The plan never overwrites a value. A sill that has a value is left alone. The apply script stops if a sill got a value after the read.
- From Room and To Room come from one phase that the user picked.
- The detail view names show the two finishes in words, or the map has a manual pair for the detail.

## 1. Read and plan

Follow steps 1 to 5 of [door-thresholds.md](../../../am-modeling-helpers/recipes/door-thresholds.md). Stop when the preview exits with code 1 (BLOCKED).

## 2. Preview table

Show the preview table to the user: `ElementId`, `Mark` and the sill value before (empty) and after. Show the `not_changed` list with the reason for each door. Render it with `am-schedule-view` when the list is long.

## 3. Ownership

Follow the am-safe-change ownership step with `preview.json`. Its `ownership_ids` are the doors with a step. A door that another user borrows cannot change. Remove it from the plan by running the plan again with `door_ids`, or ask the user to wait.

## 4. Confirm

Ask the user to approve the exact rows. A yes for this preview does not cover a new preview.

## 5. Dry run

Run `scripts/apply_door_sill.py` with `run_modify`, `dry_run: true` and `inputs: {"preview_path": "<full path to preview.json>"}`. Save the full run record as `dryrun.json`. Use `get_run` when the result is truncated.

The script checks every door before it writes. It stops with "Model changed since the preview" and changes nothing when a door is gone, a sill has a value now, the sill is read-only or not text, two parameters have the sill name, or another user borrows the door. It checks that `Set` returns True and that the sill then reads the new value. Any failure rolls back all doors.

Then run:

```powershell
python scripts/dry_run_checks.py change-list --preview preview.json --dryrun dryrun.json
python scripts/dry_run_checks.py failures --run dryrun.json
```

Only Doors may change. Stop on any other category.

## 6. Real run with Keep or Discard

Run the same script with the same inputs and `dry_run: false`. Save the full run record as `run.json`. Revit shows Keep or Discard. Follow am-safe-change step 7. Under policy `auto`, get the second approval after the dry run.

## 7. Verify

After Keep, run `scripts/read_values_by_id.py` with `run_query` and `inputs: {"preview_path": "<full path to preview.json>"}`. Save it as `reread.json`. Then run:

```powershell
python scripts/verify_commit.py --preview preview.json --reread reread.json --run run.json
```

Put its one line in the summary. Then do the Sync to Central hand-off in SKILL.md.

## Not verified

- Not verified live: `apply_door_sill.py` is tested with a fake Revit only. Nobody ran it in Revit yet.
- Not verified live: `Element.GetParameters(String)`, `Parameter.Set(String)`, `Parameter.IsReadOnly`, `Parameter.StorageType`, `WorksharingUtils.GetCheckoutStatus` and `Transaction.HasEnded` are in the RevitAPI.xml of Revit 2024 to 2027 (checked with am-revit-api-docs). The XML gives no return text for the `Set(String)` overload. The script treats a result that is not True as a failure.
- A door in a group: Revit can refuse the write when the sill cannot vary by group instance. The script then rolls back and stops. Not seen in the field.
