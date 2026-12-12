# Rules: full text

This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail. It holds all the rules of `SKILL.md` with their full wording.

- Never skip steps 5, 6 and 7. A user's "just do it" does not remove the preview. It only makes the questions shorter.
- Never start a dry run or a run when the ownership check in step 4 found an element that another user owns. Revit refuses it. Do the check again for every new compute.
- Never skip the dry run. A preview in chat or an earlier "apply" does not replace it. Every model write gets its own dry run, even the second group after the first.
- Probes stay dry runs. A probe (a test of what the API does, for example a test tag) runs with `dry_run: true`. Never commit a test element (issue #256). A dry run cannot show what Revit would delete to resolve an Error. Use the read-only pattern in `am-revit-api-docs` (see "Read what a failure would delete").
- An Error-severity entry in `failures` is a stop, also when the decision is `committed`. Re-read the model and tell the user (issue #255).
- After a change that draws on a plan or a sheet, check [recipes/plan-graphics.md](../recipes/plan-graphics.md). A capture of the sheet alone is not a check.
- Dry run rollback check (#79): after a dry run, if the script commits its own transaction, read back the elements or check `doc.IsModified`. If the dry run left changes in the model, stop immediately and report before proceeding.
- Never change the model without an approval. Under policy `ask`, Keep/Discard in Revit is the approval. Under policy `auto`, the chat yes after the dry run is the approval. Never set the agent policy for this skill. If the policy changed since the last run, tell the user before the next real run.
- Under policy `ask`, never use an AskUserQuestion answer in place of Keep/Discard. The answer in step 6 approves the plan. Keep/Discard approves the actual model change. Under policy `auto`, there is no Keep/Discard prompt. The chat yes after the dry run approves the actual model change.
- If the model changed between the read and the apply, the apply script stops with "Model changed since the preview". Start again at step 3.
- Do not change the user's active view or selection.
- If Revit answers `revit_busy`, read the open windows in the error first. A window whose name ends in `Monitor` during a sync or a reload is a progress window, not a dialog. Tell the user to wait until it closes. Do not ask the user to answer it. If it names a dialog, stop. Tell the user which dialog blocks Revit, in plain words. Do not try again. Do not close windows. If it names another agent run or another client instead, wait 20 to 30 seconds and try again. Try at most 8 times, then stop and report. If the error names no windows, call `get_context` once, then stop and ask the user what is open in Revit.
- `run_modify` and `show_elements` act on the active document only. Before each modify or select step, compare the `get_context` document title with the step 1 title. If the title changed, stop. Ask the user to switch windows. Do not assume the active document stays the same.
- `run_query` also reads the active document only. When more than one project model is open, call `get_context` before each read query too. Make the script target the step 1 model: compare `doc.Title` (or `doc.PathName`) with the step 1 title, or pick that document by title from `doc.Application.Documents`. Put the document title in the result. If the title does not match, stop and do not use the answer (issue #281).
- If `list_revit_instances` returns an empty list after a pipe or connection error, Revit closed. Tell the user unsaved work may be lost. Offer to run `am-revit-crash-doctor` once Revit is closed. If `get_context` fails because no Revit answers, treat it the same way.
- If something fails part way, report the state and how to undo it:
  - The apply script uses one transaction. If it fails, Revit rolls back all of it, and the model stays as it was.
  - If the user clicked Keep and the verify step finds a difference, tell them to use Revit **Undo** ("Agent: <title>") right away, before other edits.
- Everything the scripts read from the model goes to the AI provider. Use this skill only on projects where that is allowed.
