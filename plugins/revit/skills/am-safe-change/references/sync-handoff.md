# Sync to Central hand-off

This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail.

An agent run cannot synchronize with central. Revit blocks Synchronize with Central while a script runs, so the user must do it. "Central" is the shared model file that the team saves to.

Guarded runs cannot sync. Ask once at the end of a batch of Keeps, not after each Keep. Give the comment text from all Kept runs, for example "Agent: <title 1>; <title 2>". Read the borrowed elements once for the whole batch: pass each Kept run to `ownership.py inputs --run <run folder>` (step 2).

If Revit was closed or killed after a Keep, do not guess from file times. Run `scripts/read_ownership.py` for each Kept run id, with the ids of that run (step 5). `NotYetInCentral` means that run is not in central. Open the model first. If the model is not open, report "cannot check, model closed".

1. Check `doc.IsWorkshared` (in the read result, or with one `run_query`). If it is false, there is no central model. Tell the user to save the model, and stop here.
2. Report what the user now borrows. A change also borrows dependent elements, for example views and tags that show a changed type. So read the targets and the categories of the dry run:
   1. `python scripts/ownership.py inputs --preview <preview.json> --dryrun <dryrun.json> --unique-ids <work>/unique-ids.json --out <work>/own-after-inputs.json`. Add `--run <run folder or response.json>` to include the ids in `changes.added` and `changes.modified` of the real run. If the record lists fewer added ids than `added_count`, the command says so. Pass the other ids with `--ids`. Leave out `--unique-ids` if step 8 saved no file. The command adds the ids in that file to the target ids, and records the UniqueIds to re-find elements that Sync renumbered. It prints the `inputs` object for the next step: `{"inputs_path": "<work>/own-after-inputs.json", "out_path": "<work>/own-after.json"}`.
      - After a deletion, do not use the deleted ids as the after-run targets (#429). In one field case, a change deleted 144 tags and modified 17 elements (sheets, title blocks and one element with no category). The inputs held the 144 deleted ids as targets. After the run, all 144 read as missing, and the 17 regenerated elements were not checked, so the borrowed report said nothing real. Take the after-run targets from `changes.modified` of the real run: pass `--run` so the command adds those ids, or pass them with `--ids`. Check the printed target count and category count before you read ownership. A target list that is only deleted ids, or 0 categories for a run that modified elements, is a bad input, not a clean result.
      - The 50-id limit also applies to `changes.deleted` (#429): `deleted_count` can be larger than the number of listed ids (144 deleted, 50 listed in the case above). Never treat the listed deleted ids as the full delete list.

   2. Run `scripts/read_ownership.py` with `run_query` and that `inputs` object, as in step 4.2. The script writes the full read to `<work>/own-after.json` and returns a short summary. It checks at most 5000 elements in those categories (the query budget in `am-revit-api-docs`).
   3. `python scripts/ownership.py borrowed --read <work>/own-after.json`. Show its line, for example "You now borrow 211 elements: Views 180, Text Notes 31. Synchronize with Central and tick Borrowed Elements to give them back." If the scan hit its limit, the line says the real count can be higher.
3. Give the user these exact steps:
   1. In Revit, click **Collaborate > Synchronize with Central > Synchronize and Modify Settings**.
   2. Tick **Borrowed Elements**. This gives back the elements that the change borrowed.
   3. Type a comment, for example "Agent: <title>".
   4. Click **OK**.
   After a Discard, give only the Relinquish step: click **Collaborate > Relinquish All Mine**. Nothing changed, so there is nothing to synchronize.
4. Offer a read-only check after the sync. Use AskUserQuestion: **Check the sync (Recommended)** / **Skip**.
5. For the check, run the check on the changed model, not on `doc`. Before the check, compare the `get_context` document title with the step 1 title. If the titles differ, ask the user to switch windows to the changed model, then run the check. If the changed model is not open, report "cannot check, model closed". Run `scripts/read_ownership.py` again with the `inputs_path` from step 2 and a new `out_path`, for example `<work>/own-sync.json`. The `elements` in that file give `status` (`GetCheckoutStatus`) and `updates` (`GetModelUpdatesStatus`) for each changed id. Run `ownership.py borrowed --read <work>/own-sync.json` for the dependents. Report the counts and the `document` title from the result. If the result title is not the changed model, discard the result. The check ran on the wrong model. Then act on each result:
   - `id_changed`: "Sync gave N new elements new ids. This is normal for elements created since the last sync. Use the new ids from now on." The check found them by `UniqueId`. `ownership.py borrowed` lists the first 10 pairs (old id -> new id).
   - `id_reused`: the old id now belongs to another element. It is not part of this change. Do not report that element. Without a `UniqueId` in `<work>/unique-ids.json`, the check cannot tell the two apart. Say so.
   - The `UniqueId` re-find (found, `id_changed`, missing, `id_reused`) is verified in Revit 2026 on a document that is not workshared. A real Sync that renumbers ids is not verified yet.
   - `CurrentWithCentral` and `NotOwned`: the sync is complete. Say so.
   - `OwnedByCurrentUser`: the elements are still borrowed. Tell the user to click **Collaborate > Relinquish All Mine**. Then offer the check again.
   - `NotYetInCentral`: the change is not in central yet. Tell the user to do the sync steps again.
   - `UpdatedInCentral`: central has a newer version. Tell the user to click **Collaborate > Reload Latest**, or to sync again.
   - `OwnedByOtherUser`: another user owns the element. Report it only. Do not ask the user to take it.
   - `DeletedInCentral` on the changed model: report it, and ask the user what they expect. A `DeletedInCentral` result from any other document has no meaning. Never report it.
6. Never synchronize, relinquish or reload from a script. These are the user's actions.

## Optional Keep alert

The user can miss the Keep/Discard prompt in Revit. Offer the alert once per session, with AskUserQuestion: **Alert me when a run waits (Recommended)** / **No alert**. It is optional.

Before a real `run_modify`, start `python scripts/keep_alert.py --run-dir <runs folder> --run-id <run id>` in the background. Or give `--run <run folder>`. The script plays a sound and flashes the Revit taskbar button every 60 seconds (`--interval`). It stops when `response.json` appears in the run folder, and after 1 hour (`--max-seconds`). It does not call Revit. The user can stop it at any time. It works on Windows only; elsewhere it rings the terminal bell. The tests use a fake run folder. A real wait in Revit is not tested.
