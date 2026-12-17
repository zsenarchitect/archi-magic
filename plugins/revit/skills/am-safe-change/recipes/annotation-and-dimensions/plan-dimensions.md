# Review plan dimensions

Use Revit 2026 with a saved host project and an independent floor plan. Assign and review a horizontal work plane. The reader uses this plane to capture geometry and does not change the model.

1. Call `get_context` and `get_skill("revit-scripting")`. Confirm the active plan and choose a linear dimension type.
2. Run `scripts/read_plan_dimensions.py` through `run_query`. Set the skill's scripts directory as the workspace. Pass a `request` with the exact decimal strings `view_id` and `dimension_type_id`, plus up to 20 `requests`. Each row has a unique `key`, a `mode`, two internal-foot endpoints in `line`, and `source_ids` as decimal strings.
3. Use `grid` for a straight grid string. For `overall`, use two wall IDs and a matching `faces` array with `side` set to `interior` or `exterior` for each wall. Include the exact `stable_ref` if the side exposes more than one face.
4. For opening discovery, pass the view ID and `opening_wall_ids` as a separate request. It lists supported candidates and unresolved inserts. Use `opening` with the wall ID followed by the opening ID. If native references have no resolvable plane, save the returned `opening` candidate. Supply it under `opening_evidence.opening` with two independently measured view-plane `traces` in left and right reference order. Each trace is a pair of XYZ points in internal feet.
5. Save the decoded `snapshot_json` and run `python scripts/plan_dimension_preview.py snapshot.json > preview.json` from the skill directory. Render the preview with am-schedule-view. Check measured spans and unresolved references before requesting a native qualification trial.

Check the preview for a blocked row. A row that is blocked names its source ids and the reason, for example a reference that no plane resolves. This is the list of references that could not be found. One blocked row blocks the whole batch. Fix the row or remove it from the request, then read again.

The reference forms and visibility checks still need qualification in a disposable Revit project. [Autodesk view sketch plane](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/2531634f-f0d4-3cb3-7f8a-fe809d33a61f.htm) · [Autodesk hosted insert discovery](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/58990230-38cb-3af7-fd25-96ed3215a43d.htm)

## Qualify dimension creation with rollback

1. Use a saved, writable, non-workshared disposable model. Keep the bridge in ask policy. Check the destination view's ownership and obtain approval for the exact preview.
2. Run `python scripts/plan_dimension_preview.py snapshot.json --probe-plan > probe-plan.json`. Keep both outputs from the same snapshot. The qualification payload contains only resolved proposals.
3. Recheck context and policy. Run `scripts/probe_plan_dimensions.py` with `run_modify`, `dry_run: true`, and the skill scripts directory as workspace. Supply `disposable_fixture: true` and the decoded payload under `plan`.
4. Save the full trial record. If it reports `trial_rolled_back`, repeat the original query and supply its exact `temporary_dimension_ids` as `check_absent_ids` alongside `request`. Save the complete original, trial, and fresh records as separate JSON files. Run `python scripts/verify_plan_dimension_probe.py probe-plan.json original.json trial.json fresh.json`. Stop unless it reports `plan_dimension_rollback_verified`.

The probe verifies the geometry and exact added dimensions while a transaction group can still roll back. Persistent Keep/Discard remains pending live Revit qualification. [Autodesk NewDimension](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/475aab91-19d3-5884-d3eb-18dfc0d4004f.htm) · [Autodesk transaction group rollback](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/2efcf628-bb40-bf36-a2e4-eaeca4cca461.htm)

## Add the dimensions

The apply script was run live for `grid` and `overall` rows in Revit 2026 (build 26.5.10.38) with pyRevit 7.0.0 and the IronPython engine, in a copy of the default template. See "Live check result" below. `opening` rows are not verified.

1. Run `python scripts/plan_dimension_preview.py snapshot.json --apply-plan > apply-plan.json`. Use the snapshot that the user approved. The plan has only the new strings. A string that already exists is not in it.
2. Check the ownership of the view and ask the user to approve the exact preview rows. A yes for this preview does not cover a new preview.
3. Make the plan view the active view. Run `scripts/apply_plan_dimensions.py` with `run_modify`, `dry_run: true` and `inputs: {"plan": <apply-plan.json>}`. Add `"allow_borrowing": true` only when the user approved borrowing a view that nobody owns.
4. The script reads the view again and rebuilds the plan. It stops with nothing changed when the references, the view or the existing dimensions differ, or when the preview is blocked (it lists the unresolved rows). It parses each stored reference again, checks the source UniqueId, and creates each string with the reviewed dimension type. It then reads every new dimension (view, type, line, references, segment values) and rolls the whole group back when one value differs from the plan. Run `python scripts/dry_run_checks.py failures --run dryrun.json`. The added ids in the run record must be the new dimensions only.
5. Run the same inputs without `dry_run`. Ask the user to Keep or Discard in Revit.
6. After Keep, run the script with `run_query` and `inputs: {"mode": "verify", "plan": <apply-plan.json>}`. It must return `verified`. Run the read and the preview again. Every row must show `Already exists`. Open the view and compare two or three values to a measurement by eye. The script returns `no_changes` when all strings exist.

### Live check result

Checked in a copy of the Revit template (Revit 2026, pyRevit 7.0.0, IronPython), in an independent plan that was the active view. Content: 3 grids with bays of 12 and 19 ft, 2 parallel walls, 1 wall with a door and a window, and 1 extra grid that was hidden in the view.

- Preview: the hidden grid row was listed as blocked with "Source is unavailable in the reviewed plan". The other rows were proposed. After the row was removed the preview was not blocked.
- Reference forms. `grid`: the grid line with a dimension line that crosses the grid extent (a line outside the extent gives "The line misses the reviewed witness extent"). `overall`: one wall face of each wall, and the two faces must face away from each other, for example the exterior face of one wall and the interior face of the other when both walls run the same way ("The reviewed wall faces do not oppose each other" otherwise). `opening`: not resolved. For the template door and window Revit gave a left and a right reference, but no reference plane resolved ("Supply independent trace evidence"), so the trace evidence path was not tried.
- Dry run: the measurements were 12 ft and 19 ft for the grid string and 20 ft 8 in (20.6667 ft) between the outer wall faces, as in the model. Real run and Keep: 2 dimensions were added (change check: added `Dimensions` only, nothing modified or deleted).
- `verify` returned `verified`. The preview showed only `Already exists`. The apply script returned `no_changes`.
- Revit gives a grid reference back as `<uid>:0:SURFACE`. The scripts compare it with the plain form.
- The script needs the plan as the active view. A script can set it with `uidoc.ActiveView = view`.
