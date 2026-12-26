# Review rotation, offset, and reference level

Use a saved Revit 2026 project and a CPython bridge. Start with point-based one-level family instances. This workflow produces a read-only preview.

1. Call `get_context` and `get_skill("revit-scripting")`. Verify the active host project and the selected element IDs.
2. Run `scripts/read_level_alignment.py` with `run_query` and set the workspace to the skill's scripts directory. Pass a `request` object with `operation` set to `rotation`, `offset`, or `nearest_level`. Supply 1 to 30 decimal strings in `target_ids`. Supply one distinct `reference_id` for rotation or offset matching.
3. For offset or nearest-level review, first read without `verified_frame`. Record the returned `project` and `frame`. In a disposable native fixture, measure two distinct levels in Revit internal coordinates using a reference independent of this query. Use a shifted project base and shared-origin display setting when qualifying the conversion. Repeat the read with `verified_frame` containing the recorded `project`, `frame`, and `anchors`. Each anchor has the exact level `id`, `uid`, and independently measured `internal_z_ft`. Stop if the new response reports `frame_verified: false`.
4. Save the decoded `snapshot_json` as `snapshot.json`. Run `python scripts/level_alignment_preview.py snapshot.json > preview.json` from this skill folder. Render the preview with am-schedule-view. Exit 0 means a reviewable preview. Exit 1 means the preview contains blocked rows. Exit 2 means the snapshot could not be used.

The reader compares a candidate conversion using `Level.ProjectElevation` and the base point's internal Z. A live fixture must validate that conversion before it can support a model write. See the [reviewed qualification plan](https://github.com/zsenarchitect/archi-magic/blob/main/docs/plans/2026-11-12-level-offset-rotation-reviewed.md). [Autodesk ProjectElevation](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/895ef506-bfea-cc4e-31f8-aad2af6672e4.htm) · [Autodesk coordinate frames](https://help.autodesk.com/cloudhelp/2024/ENU/Revit-API/files/Revit_API_Developers_Guide/Advanced_Topics/Place_and_Locations/Revit_API_Revit_API_Developers_Guide_Advanced_Topics_Place_and_Locations_Place_html.html)

## Qualify the rollback probe

1. Use a saved, writable, non-workshared disposable copy. Keep the bridge in ask policy. Review the exact preview and confirm ownership before obtaining approval for the trial.
2. Run `python scripts/level_alignment_preview.py snapshot.json --probe-plan > probe-plan.json`. Keep the preview and plan from the same saved snapshot.
3. Recheck context and policy. Run `scripts/probe_level_alignment.py` with `run_modify`, `dry_run: true`, and the skill scripts directory as workspace. Pass `disposable_fixture: true` and the decoded plan under `plan`.
4. Save the full original query, trial, and independent fresh query as three separate Revit run records. A successful trial reports `trial_rolled_back`, the exact modified IDs, and the measured temporary result. Run `python scripts/verify_level_alignment_probe.py probe-plan.json original.json trial.json fresh.json`. Stop if the probe reports an unresolved transaction or the verifier does not report `level_alignment_rollback_verified`.

The probe rolls back its transaction group after checking exact change events. A successful probe is evidence for the tested fixture and operation. Live qualification and a verified Keep/Discard path are still required for persistent changes. [Autodesk transaction group rollback](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/2efcf628-bb40-bf36-a2e4-eaeca4cca461.htm)

## Apply the change (issue #168)

Status: **verified live** for `rotation`, `offset` and `nearest_level` on point-based one-level instances. Live check on a copy of the default template: Revit 2026 (build 26.5.10.38), pyRevit 7.0.0, CPython engine. The old level-elevation conversion added the base point height and was wrong after a base point move. The reader now uses `Level.ProjectElevation`, which equals the Z that `Location.Point` shows. A second run of the same plan stops with "stale". Not verified: other categories, and a base point that is moved with the Move tool.

Do the review first: the snapshot, the preview and, for `offset` and `nearest_level`, the frame check with two measured levels. Then:

1. Run `python scripts/level_alignment_preview.py snapshot.json --probe-plan > plan.json`. The plan needs a verified frame for `offset` and `nearest_level`. The plan has no change for a blocked preview, and the script refuses it.
2. Run `scripts/apply_level_alignment.py` with `run_modify`, `dry_run:true`, the CPython engine and the scripts directory as workspace. Inputs: `plan` and `approved_basis_sha256` (the `basis_sha256` of the preview that the user approved).
3. Run the same inputs for the real run. Follow am-safe-change step 7: Keep or Discard in Revit.

The script reads the model again and builds the plan again. It stops with no change when the plan differs (an element, its UniqueId, level, offset or the elevation frame changed). It then changes only the planned instances in ONE transaction inside a transaction group:

- `rotation`: rotates about the instance point.
- `offset`: sets the offset parameter.
- `nearest_level`: sets the level parameter, then sets the offset that keeps the elevation.

After the commit it reads the model again. Every target must reach the planned point, rotation, level and offset. For `nearest_level` the script also compares the real insertion Z before and after. This check does not use the level-elevation conversion. If the conversion is wrong, Z changes and the script rolls back. Revit must report exactly the planned ids as modified and nothing added or deleted. If anything differs, the script rolls back the whole group and stops.

Scope stays the same as the review: point-based family instances on one level, not hosted, not grouped, not pinned. Walls, floors, columns and other level-based categories need their own parameter contract (base constraint and base offset) and are not done yet.

### Live check to run (template copy only)

1. Copy an architectural template. Move the project base point 10 ft up. Add 2 levels at different heights. Place 3 one-level generic model instances (two targets and one reference) with different offsets and rotations.
2. Run the frame check with the two level elevations that you measured by hand. Run the preview for `nearest_level` on one target. Compare the preview elevation with the real insertion Z of the instance (for example with `inspect_elements`). This validates the level-elevation conversion. If the numbers differ, stop and report it.
3. Run the dry run, then the real run with Discard. Check that the instance equals the start.
4. Run the real run with Keep. Check that the instance has the new level and the same absolute Z.
5. Repeat for `offset` and `rotation` with the reference instance. Run each plan again after Keep. It must stop with "stale".
