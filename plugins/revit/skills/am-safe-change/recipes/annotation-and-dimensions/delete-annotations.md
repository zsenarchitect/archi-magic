# Recipe: delete tags by text

Example request: "Delete all tags with keynote value K-01 in the floor finish plans. Keep the tagged elements."

Status: **not run in Revit.** The preview, approval and change-list logic have tests on JSON fixtures. Qualify the two Revit scripts on a disposable copy before you use them on a real model.

Files (paths relative to the am-safe-change skill folder):

| Step | File | Where it runs |
|---|---|---|
| 3 Read | `scripts/read_annotations.py` | Revit, `run_query` |
| 4 Preview | `scripts/delete_annotations_preview.py` | Terminal, CPython 3 |
| 5 Approve | `scripts/delete_approval.py` | Terminal, CPython 3 |
| 6 Execute | `scripts/apply_delete_annotations.py` | Revit, `run_modify` (dry run, then real) |
| 7 Check | `scripts/dry_run_checks.py change-list` | Terminal |
| 8 Verify | `scripts/read_annotations.py` | Revit, `run_query` |

The deletion rules of am-safe-change apply in full. Every tag is one entry in the Delete list. The user approves the exact list. The tagged elements stay.

## Step 2: questions to ask

1. **Which views?** Exact view names, or the name of a view template.
2. **Which tags?** The exact tag text. Optionally the tag category (for example Keynote Tags).

## Step 3: read

1. Call `get_context` and `get_skill("revit-scripting")`.
2. Run `scripts/read_annotations.py` with `run_query` and the inputs below. Use an absolute `out_path` for a long list.

   ```json
   {"views": ["Plan A", "Plan B"], "out_path": "C:/work/annotations.read.json"}
   ```

   Or use `{"view_template": "Template A", "out_path": "..."}`.
3. The script reads the tags of each chosen view (owner view first, text second). It also tells which views are on a sheet.

## Step 4: preview

```sh
python delete_annotations_preview.py --read annotations.read.json --text "K-01" --out preview.json --annotations-out annotations.json
```

Add `--category "Keynote Tags"` or `--view "Plan A"` to narrow the plan. The command prints the count for each view. It writes one `deletions` entry for each tag. It blocks when no tag matches.

The preview also names what Revit regenerates when the tags go:

- `Views`: the view that owns each tag.
- `Sheets` and `Title Blocks`: when a chosen view is on a sheet. Revit regenerates the sheet and its title block.
- One uncategorized element named "Keynote Tags On Sheets Tracker" (class `Element`), when the tags are keynote tags. It is in `expected_uncategorized`, so it is not a stop. Any other uncategorized element is still a stop.

Not verified: whether deleting other tag kinds also changes the tracker element.

## Step 5: approve the Delete list

```sh
python delete_approval.py preview.json
```

Record the printed preview SHA-256 with the approval. Show the full **Delete** list in chat (am-safe-change step 6).

## Step 6: dry run, then real run

1. Run `scripts/apply_delete_annotations.py` with `run_modify`, `dry_run:true` and the inputs below. Use absolute paths. Save the `get_run` record.

   ```json
   {"preview_path": "C:/work/preview.json", "read_path": "C:/work/annotations.read.json",
    "receipt_path": "C:/work/delete.receipt.json"}
   ```

   The script guards each id: the tag exists, it is a tag, its text and its owner view still match the read. It stops with no change when one id fails. It compares the ids that `doc.Delete()` returned with the preview.
2. Check the dry run against the approved list. The runtime record lists at most 50 deleted ids. Pass the receipt for the full list (issue #443).

   ```sh
   python delete_approval.py preview.json --run-id <run_id> --approved-preview-sha256 <digest> --receipt delete.receipt.json
   ```

3. Read the change list. Every deleted tag is named with its text before:

   ```sh
   python dry_run_checks.py change-list --preview preview.json --dryrun dry-run.json --annotations annotations.json
   ```

   A changed category that the preview does not expect is a stop.
4. Run the same inputs for the real run. Follow am-safe-change step 7: Keep or Discard in Revit. Under auto policy, get the second approval.

## Step 8: verify

Run `scripts/read_annotations.py` again with the same views. Check that no deleted id is in `tags` and that the tagged elements are still there (read them by id with `read_values_by_id.py`). Report "Verified by re-read: N tags are gone and the tagged elements remain" or "Not verified: <reason>". For the ownership check, pass the regenerated sheets and title blocks with `--ids`: `ownership.py inputs` covers only the deleted tags otherwise (issue #429). Then follow the Sync to Central hand-off in `SKILL.md`.

## Not covered

- Text notes, detail items and other annotation kinds. Use the same steps with a new read.
- Tags in views that are not chosen.
