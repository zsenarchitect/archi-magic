# Wall, column and floor splits

This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail.

## Preview wall, column and floor splits

Use `python scripts/element_split_preview.py evidence.json > split-preview.json` for geometry review from prepared local evidence. Open the result with the existing change-preview renderer. The preview includes the input SHA-256 and reports proposed extents and exact-source cut identities. Keep the prepared evidence private. [Native qualification plan](https://github.com/zsenarchitect/archi-magic/blob/main/docs/plans/2026-11-12-split-walls-columns-floors.md)

For a disposable Revit 2026 qualification project, run `scripts/read_element_split_evidence.py` using the CPython bridge in query mode. Call it with `{"describe": true}` first. Pass the returned `host_identity` and a `scope` array. Each scope item has `source` with an `id` and `uid`, and `cuts` with one or more objects with those same identity fields. Use the exact reviewed host model element and native Level, Grid, ModelLine, or DetailLine IDs. The query requires a saved, unchanged, non-workshared project.

Save the exact decoded UTF-8 contents of `snapshot_json` as the CLI input, with no extra newline. Save `inventory_json` separately. It binds to the snapshot digest and contains typed parameter values and observed dependencies and joins. A blocked or incomplete query returns no snapshot. Recover a paged result through the bridge before saving either string. Use private fixture paths and keep both files local. A successful query remains a geometry and source inventory, with native split and parameter preservation subject to separate verification.

The evidence object has `kind: element-split-evidence`, `frame: revit_host_internal_feet`, `host_identity` with `project_uid` and `path_sha256`, a positive `minimum_piece_ft`, and `elements`. Each element has `id`, `uid`, `type_id`, `type_uid`, `category`, `geometry`, and `cuts`. Use decimal strings for Revit IDs.

- For `wall`, `architectural_column` and `structural_column`, give `base_ft` and `top_ft` in geometry. Each cut has `id`, `uid`, `kind: level`, and `elevation_ft` in the same project frame.
- For `floor`, give `elevation_ft` and a simple convex `boundary_xy_ft` with the first vertex listed once. Each cut has `id`, `uid`, `kind` of `grid` or `line`, and `start_xy_ft` and `end_xy_ft`. A finite line must span each seam it intersects. Grid lines are extended through the supplied profile.
- Exit 1 reports blocked rows. Exit 2 means the input or report exceeded a limit or had an invalid shape. Read the output as a geometry review. The query, dependency checks, result parameter comparison, and Keep/Discard workflow still require native qualification.

For independent piece readback during qualification, send the query `host_identity` and `readback`, an array of objects with `source_id` and `result`. Each result has the exact `id` and `uid` from the native effect record. Save `readback_json` as a local file. The query permits unsaved model edits for this read so a kept change can still be undone. The document must be outside any active transaction.

Run `python scripts/verify_element_split.py snapshot.json inventory.json approval.json readback.json --approval-sha256 <reviewed-digest>`. The approval file has `kind: element-split-readback-approval`, `snapshot_sha256`, `inventory_sha256`, and `piece_adjustments`. An adjustment has `source_id`, a one-based `piece` from the preview, and `values` keyed by parameter identity with exact expected typed values. Supply an empty adjustment array when every parameter is expected to stay the same. Only the documented geometry-derived and level-constraint parameters are adjustable. [Autodesk parameter identifiers](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/fb011c91-be7e-f737-28c7-3f1e1917a0e0.htm)

A matched comparison covers piece extents or floor boundaries, vertical footprints, original type, and typed instance parameters. Verify the complete transaction effects, solid geometry, dependent elements, and native approval separately before accepting the split.

### Disposable split trial

Qualify the installed Revit 2026 bridge's transaction nesting on a disposable control first. Use `scripts/probe_element_split.py` with `run_modify` in dry-run mode for an approved disposable fixture. Pass `mode: rollback_trial`, `disposable_fixture: true`, the original query arguments in `source_request`, and the exact approved file contents and digest as `approval_json` and `approval_sha256`. The trial accepts straight vertical columns and basic centerline walls without inserts, attachments, stacked hosts, dependencies, or joins. A top-constrained wall needs its original top level above the last split base. A point-located column needs a vertical insertion transform anchored at the measured base or top. The trial checks each resulting span and insertion orientation before continuing. Floor trials use the additional reviewed cascade described below.

The probe measures the resulting pieces and checks their types and typed parameters before rolling back the full transaction group. New wall pieces use their reviewed level, retain the source type and orientation, and restore writable instance values. The probe checks wall axes, footprints, end-join permissions, rectangular side faces, and conserved solid volume. For top-constrained walls, intermediate pieces end at the next cut level and the last piece retains the original top level and offset. Verify these checks in the disposable model as part of native qualification. Save `trial_json` privately. Its inner effects and rollback events are separate. Independently retrieve the complete bridge run and reread the original fixture and unrelated controls before accepting rollback. Stop on an unresolved outcome. Native trial and Keep/Discard verification remain required before release.

### Verify the trial with separate bridge runs

Before a trial, call the read query with a `rollback_audit` object containing `source_request`, a list of unrelated `controls` with exact IDs and UIDs, `trial_transaction: null`, and `absent_ids: []`. Supply the trial with `audit_context` containing those same `controls`, the returned `audit_token`, and the SHA-256 of the exact `controls_json` bytes as `controls_sha256`.

After the trial, issue a separate rollback audit with the actual transaction name and every added ID from `inner_effects.added`. Retrieve all three complete CPython run records, including their full effect lists, and save them privately. Run `python scripts/verify_split_trial_receipt.py before-run.json trial-run.json after-run.json approval.json`. For a floor replacement, add `--floor-cascade cascade.json`. The checker reconciles the raw bridge counts and effect IDs with the recorded native events, verifies that unrelated controls stayed the same, and recomputes the piece comparison. The result qualifies rollback only. Keep/Discard requires its own native evidence. [pyRevit change recorder](https://github.com/pyrevitlabs/pyRevit/blob/d85e4ae613e6b8a961852d794bdc32125ece71e7/dev/pyRevitLabs.PyRevit.Runtime/Agent/AgentRunGuard.cs#L443)

To compare a second disposable run, add `--replay-measurement replay-trial.json` using the exact decoded `trial_json` from that run. The verifier matches each new ID to its source and planned piece, compares measured geometry and parameters, and checks that the original element retained the same piece where applicable. Floor comparisons include each new sketch, profile curve, and sketch plane and their owning pieces. The comparison qualifies repeatability. The model-write workflow requires an installed bridge that enforces `ask` on the specific invocation and a separate native Keep/Discard qualification.

### Measure the floor deletion set on a disposable copy

For a separately approved disposable floor fixture, use `scripts/probe_floor_split_cascade.py` with `run_modify` in dry-run mode. Pass `mode: floor_cascade_trial`, `disposable_fixture: true`, the original single-floor query arguments as `source_request`, and the exact `snapshot_sha256` and `inventory_sha256` from the reviewed preview inputs. Start with an unblocked floor preview.

The probe reads the floor and its owned sketch members, obtains the full native deletion list inside a transaction, and rolls the transaction back. Save `cascade_json` privately only after a verified rollback. It identifies the actual floor and sketch deletions by ID and UID and binds them to the reviewed source digests. Reread the disposable project and unrelated controls independently. Use the exact observed deletion list for a separate approval before qualifying any floor replacement. [Autodesk deletion semantics](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/a0461dd1-71d9-4581-1604-2ef8c211dd60.htm)

After the separate deletion approval, run `probe_element_split.py` in dry-run mode for that same single-floor fixture. Add the exact `cascade_json` bytes as `floor_cascade_json` and the separately reviewed digest as `floor_cascade_sha256`. The trial compares the current deletion set with the approval before creating any pieces. It recreates the reviewed profiles with the original type, level, structural flag, and offset, then compares the typed instance values, thickness, volume and complete effects. The trial restores the original floor and sketch. Independently verify that restoration before proceeding. [Autodesk floor creation and profile requirements](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/0013a9e5-a9c4-bb2c-f29d-aa4b732b815a.htm)

## Apply a wall or column split (issue #151)

Status: **partly verified live** (Live check on a copy of the default template: Revit 2026 (build 26.5.10.38), pyRevit 7.0.0, CPython engine). The evidence query works for walls and a point-located column. The dry run now splits the walls and the column up to the reviewed readback, then stops and rolls back: the readback differs from the approval (an empty adjustment list), and Revit reports helper elements and, for the column, one deleted element. No split is verified as kept yet. Issue #151 stays open.

Scope: walls and straight vertical columns, split at levels. The script stops when a floor is in the scope. A floor split deletes and recreates the floor, so a floor needs the reviewed replacement trial above. Splitting at a grid is not done by this script.

Do these steps first: the preview, the evidence query, the approval file and the unblocked rollback trial of this file. A new piece keeps the type, the orientation and the writable instance parameters of its source. The approval file lists the parameters that may change (for example the base level).

1. Run `scripts/apply_element_split.py` with `run_modify`, `dry_run:true`, the CPython engine and the scripts directory as workspace. Inputs: `source_request` (the same object as for the evidence query), `approval_json` (the exact approved text) and `approval_sha256` (its digest).
2. Run the same inputs for the real run. Follow am-safe-change step 7: Keep or Discard in Revit.

The script reads the evidence again before it changes anything. It stops with no change when a source id or UniqueId, a type, a geometry value, a parameter, a join or a dependency differs from the preview. It then splits in ONE transaction inside a transaction group, reads every piece back, and compares the pieces with the preview and the approval (extents, type, instance parameters, wall faces, volume, joins). Revit must report the new pieces as added, the sources as modified and nothing deleted. If anything differs, it rolls back the whole group and stops. The result lists each piece with its id and UniqueId. Verify by a fresh read of each source id and piece id.

### Live check to run (template copy only)

1. Copy an architectural template. Make 3 levels, one 3-level-high wall, one tall structural column and one wall that already has 3 non-default instance parameter values.
2. Run the evidence query, the preview and the rollback trial. Approve the digest.
3. Run the dry run, then the real run with Discard. Check that the model equals the start.
4. Run the real run with Keep. Check that the wall and the column have one piece for each level span, that each piece has the same type, and that the instance parameter values are the same.
5. Run the same inputs again. It must stop with "stale".
6. Join a second wall to the first wall end and try again. The script must stop with no change.
