# Recipe: purge unused types and their materials

Example request: "Delete the floor types Floor A and Floor B, and the materials they use."

Status: **not run in Revit.** The preview logic has tests on JSON fixtures. Qualify the two Revit scripts on a disposable copy before you use them on a real model. This recipe is a small slice of issue #140 (model cleanup).

Files (paths relative to the am-safe-change skill folder):

| Step | File | Where it runs |
|---|---|---|
| 3 Read | `scripts/read_type_usage.py` | Revit, `run_query` |
| 4 Preview | `scripts/purge_preview.py` | Terminal, CPython 3 |
| 5 Approve | `scripts/delete_approval.py` | Terminal, CPython 3 |
| 6 Execute | `scripts/apply_purge.py` | Revit, `run_modify` (dry run, then real) |
| 8 Verify | `scripts/read_type_usage.py` | Revit, `run_query` |

The deletion rules of am-safe-change apply in full. Every type and every material is one entry in the Delete list. The user approves the exact list. A dry run must return the same IDs.

## Step 2: questions to ask

Ask only what the request leaves open. One decision per question.

1. **Which categories?** Floors, Walls, Roofs or Ceilings. Name the categories of the types the user gave.
2. **Which types and which materials?** Use the exact names the user gave. Do not add any name yourself.

## Step 3: read

1. Call `get_context` and `get_skill("revit-scripting")`.
2. Run `scripts/read_type_usage.py` with `run_query`, the scripts directory as workspace, and the inputs below. Put the materials the user named in `materials`. The read also lists every material that a named type uses.

   ```json
   {"categories": ["Floors"], "materials": ["Material A"]}
   ```

3. Save the full result as `read.json`. Read the result file with a tool, not by hand.
4. For each material in the plan, run a dependent-elements check before you show the Delete list. Use `run_query` with `Document.GetDependentElements(<material id>)` on that material. Some references are not parameters. For example, a pipe segment keeps its material in `Segment.MaterialId`. The read above does not see it. List every element the check returns. Ask a separate question for each one that is not in the plan. Do not put the material in the Delete list until the user answers. In Revit 2026, this check does not list the wall or floor types that use the material in their layers. It lists only the material. So it cannot prove that a material is unused. Keep the layer read from `read_type_usage.py` as the main check.

The read gives, for each type of the named categories, the number of placed instances and the materials of its layers. For each material it gives every type that uses it: types of Floors, Walls, Roofs and Ceilings, and loaded family types with a material parameter. It does not read instance material parameters or view filters. The dry run in step 6 covers those.

## Step 4: preview

Run this from the scripts directory. Repeat `--type` and `--material`. Each value is an exact name or an element ID.

```sh
python purge_preview.py --read read.json --type "Floor A" --type "Floor B" --material "Material A" --out preview.json
```

The command prints the table and writes `preview.json`. It puts all types before the materials. It blocks the plan when:

- a type has placed instances,
- a material is still used by a type that is not in the plan (the message names that type),
- a name is not found, or matches two items,
- the plan deletes every type of one category (Revit keeps one).

Do not offer Apply for a blocked plan. Show the message. When a material is blocked by an unplaced type that the user did not name, ask a separate question: "Also delete type <name> (ID <id>)?" Add it to the command only after a yes. Then run the preview again.

Show the table with the am-safe-change preview step, and print the compact chat table.

## Step 5: approve the Delete list

```sh
python delete_approval.py preview.json
```

Record the printed preview SHA-256 with the approval. Show the full **Delete** list in chat. Follow am-safe-change step 6. Invalidate the approval if the list changes.

## Step 6: dry run, real run

1. Run `scripts/apply_purge.py` with `run_modify`, `dry_run:true`, and `{"preview_path": "<preview.json>"}`. Save the full result as `dry-run.json`.
2. Check the dry run against the approved list.

   ```sh
   python delete_approval.py preview.json --dry-run dry-run.json --approved-preview-sha256 <recorded-digest>
   ```

   The runtime record lists at most 50 deleted ids. For a plan of more than 50 elements, add `"receipt_path": "<absolute path>"` to the apply inputs and pass `--receipt <file>` here (issue #443).
3. The script stops and rolls back when Revit would delete an ID that is not in the preview. It then names the extra IDs. Read those elements. Ask a separate question for each one. Make a new preview before you run again.
4. Run the same inputs for the real run. Follow am-safe-change step 7: Keep or Discard in Revit. Under auto policy, get the second approval.

The script reads the model again before it deletes. It stops with no change if a type now has placed instances, if a material is used by a type outside the plan, or if a name changed.

## Step 8: verify

Run `scripts/read_type_usage.py` again with the same inputs. Check that no deleted ID is in `types` or `materials`. Report "Verified by re-read: N types and M materials are gone" or "Not verified: <reason>". If a name still shows, report the difference. Then follow the Sync to Central hand-off in `SKILL.md`.

## Not covered

- Pipe and duct segments, and other references that are not parameters. The `am-material-audit` read checks pipe segments (verified in Revit 2026). `read_type_usage.py` does not. The dependent-elements check in step 3 is the guard.
- Types of other categories (for example Stairs or Railings). Add them to `HOST` in `read_type_usage.py` after a qualification run.
- Instance material parameters, view filters, and element-level overrides.
- Purge of unused families (the rest of #140). For views, view templates, filters, scope boxes and CAD imports, see the next section.

## Unused views, view templates, filters, scope boxes and CAD imports (issue #140)

Status: **not run in Revit.** The delete plan has tests on JSON fixtures. Qualify `apply_cleanup.py` on a disposable copy first, after the rollback probe in `am-model-health` ("Model cleanup inventory").

1. **Read.** Run the inventory from `am-model-health` (`read_model_cleanup.py`, `selected_ids` up to 20). Save the response as `inventory.json`.
2. **Preview.** Run `scripts/cleanup_preview.py` in am-model-health with `inventory.json <id> [...] --delete-plan > preview.json`. The plan has one `deletions` entry per item. It is blocked, with no deletions, when one item is placed on a sheet, is referenced by a view or template, has dependents, is not confirmed by Revit's Purge Unused, is pinned, or is a drafting view or CAD import with content or possible visibility. One blocked item blocks the plan. Pick a new selection.
3. **Approve.** `python delete_approval.py preview.json`. Show the full Delete list. Follow am-safe-change step 6.
4. **Execute.** `scripts/apply_cleanup.py` with `run_modify`, `dry_run:true`, `{"preview_path": "<abs>/preview.json", "receipt_path": "<abs>/receipt.json"}`. The script re-checks each item (exists, same `UniqueId` and `VersionGuid`, not pinned) and rolls back when Revit would delete an element that the preview lacks. Check the record with `delete_approval.py ... --receipt receipt.json`. Then the real run with Keep or Discard.
5. **Verify.** Run the inventory again with the same IDs. Check that no deleted ID is in the rows. Then follow the Sync to Central hand-off in `SKILL.md`.

Not covered: the inventory rows have no element names, so the Delete list shows kind and `UniqueId`. Read names by id before you show the list to the user. Unused families are not covered.
