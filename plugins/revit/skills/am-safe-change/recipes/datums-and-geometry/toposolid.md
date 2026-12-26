# Recipe: align Toposolid vertices and make a floor from a Toposolid

Example requests: "Move these Toposolid points onto the pad edge." "Make a floor from this Toposolid region."

Status: **verified live** for `alignment` (2 vertices moved onto a floor edge) and for `floor` (flat Toposolid). Live check on a copy of the default template: Revit 2026 (build 26.5.10.38), pyRevit 7.0.0, CPython engine. A second run of the same alignment input stops with "stale". Revit also changes two housekeeping elements (System Data, AutoJoin Tracker, GCS Tracker); the guard ignores them. Not verified: a shaped Toposolid for `floor`, a Keep/Discard click by a person.

Use Revit 2026 and a saved project. The review steps and the rollback probes are in [docs/plans/2026-11-12-toposolid-workflows.md](https://github.com/zsenarchitect/archi-magic/blob/main/docs/plans/2026-11-12-toposolid-workflows.md). This recipe adds the apply step. Do the preview first. Qualify the probe on a disposable copy when the plan says so.

Files (paths relative to the am-safe-change skill folder):

| Step | File | Where it runs |
|---|---|---|
| 3 Read | `scripts/read_toposolid_vertices.py`, `scripts/read_toposolid_floor_region.py` | Revit, `run_query` |
| 4 Preview | `scripts/toposolid_preview.py` | Terminal, CPython 3 |
| 4 Bind | `scripts/toposolid_apply_plan.py` | Terminal, CPython 3 |
| 6 Apply | `scripts/apply_toposolid.py` (uses `scripts/apply_guard.py`) | Revit, `run_modify` |
| 8 Verify | `scripts/read_toposolid_vertices.py`, `scripts/read_toposolid_floor_region.py` | Revit, `run_query` |

## Step 3 and 4: read, preview, bind

1. Read and preview as the plan says (`toposolid_preview.py alignment` or `floor`). The command prints the probe input. Save it as `probe-input.json`. A blocked preview prints nothing to apply. Fix the blocked rows first.
2. Show the preview table. The user approves the rows.
3. Run `python toposolid_apply_plan.py alignment probe-input.json > apply-input.json` (or `floor`). The file holds the plan and its digest `approved_input_sha256`. A plan with no change, or a floor with no shape, is refused here.

## Step 6: dry run, real run

1. Run `scripts/apply_toposolid.py` with `run_modify`, `dry_run:true`, the CPython engine, the scripts directory as workspace and `apply-input.json` as inputs.
2. Run the same inputs for the real run. Follow am-safe-change step 7: Keep or Discard in Revit. Under auto policy, get the second approval.

What the script does for `alignment`:

- It reads the terrain again. The vertices, the support (id, UniqueId and version) and the rows must equal the plan. Any difference stops the run with no change.
- In ONE transaction inside a transaction group, it moves each selected vertex in Z only (`ModifySubElement`). XY does not change.
- After the commit it reads the terrain again. Each selected vertex must be at the planned Z and within the tolerance of the support. Every other vertex must be unchanged. Revit must report only the Toposolid as modified.

What the script does for `floor`:

- It reads the Toposolid region, floor type and level again. They must equal the plan. Revit must accept the profile as a horizontal floor boundary.
- In ONE transaction inside a transaction group, it makes the floor with `Floor.Create`, sets the height offset, and shapes the floor (boundary vertices, interior points, grade breaks) from the plan.
- After the commit it reads the new floor and compares it with the Toposolid: coverage, elevation, profile, type, level and offset. The Toposolid must be unchanged. Revit must report the new floor as added, and nothing modified or deleted.

If anything differs, the script rolls the whole group back and stops with the reason. If everything matches, it keeps one undo step.

## Step 8: verify

Run the read scripts again. For `alignment`, check the selected vertices against the plan rows. For `floor`, read the new floor id from the result and compare with `toposolid_grade_check.py` as the plan describes. Report "Verified by re-read" or "Not verified: <reason>". Then follow the Sync to Central hand-off in `SKILL.md`.

## Live check to run (template copy only)

Use a COPY of a Revit 2026 template. Never open the template itself.

1. In the copy, make a Toposolid with at least 6 vertices on a nonzero level, with one vertex that has an offset already. Add a floor or wall-based pad edge near 2 vertices.
2. Run the alignment preview for those 2 vertices and the edge. Bind it. Run the dry run. Then run the real run and choose Discard. Check that every vertex has its first Z.
3. Run the real run again and choose Keep. Check that the 2 vertices touch the edge within the tolerance and the other vertices did not move.
4. Run the same input again. It must stop with "stale".
5. Make a Toposolid with a flat top and a closed boundary. Run the floor preview with an offset of 0. Run the real run and choose Keep. Check that the floor covers the Toposolid top and the Toposolid did not change.
6. Check the transaction events. If Revit reports a modified element on the floor run (for example the level), write down which one. The script rolls back on any modified id, so this tells us if the check is too strict.
