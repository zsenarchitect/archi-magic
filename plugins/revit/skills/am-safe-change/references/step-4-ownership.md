# Step 4: compute and check ownership

This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail. The change-preview format is in [change-preview-format.md](change-preview-format.md).

4. **Compute and check ownership.** First look for saved decisions. Run `python plugins/core/skills/am-feedback/scripts/decisions.py match --project "<document title>" --category <category> --family <family> --parameter <parameter>`. Leave out a key that you do not know. If records match, show each rule with its date. Ask with AskUserQuestion: **Use this rule (Recommended)** / **Not this time** / **It changed**. Never apply an old rule without this answer. After **Use this rule**, run `decisions.py touch <id>`. After **It changed**, ask for the new rule, then run `decisions.py supersede <id> --rule "<new rule>"`. Then calculate the change outside Revit with the recipe's pure function. Write the change-preview JSON (format below) to the work folder. Do not change Revit in this step. Then check worksharing ownership (#97). In a workshared model, Revit refuses to change an element that another user borrows. "Borrow" means a user has the right to edit one element until they synchronize and relinquish it. One refused element rolls back the whole run, after the user approved the preview. Do this check for every recipe. The script paths are in this skill's folder.
   1. Write the read inputs: `python scripts/ownership.py inputs --preview <preview.json> --out <work>/own-inputs.json`. `<work>` is the absolute path of the work folder. For a change with no recipe, add the edited ids with `--ids 123,456`, or put them in the preview as `"ownership_ids"`. The command also prints the `inputs` object for the next step, with absolute paths.
   2. Run `scripts/read_ownership.py` with `run_query`. Pass the two file paths that step 1 printed, not the ids (issue #278):
      ```
      run_query(
        script=<the loader for scripts/read_ownership.py ("Script loader" below)>,
        inputs={"inputs_path": "<work>/own-inputs.json", "out_path": "<work>/own.json"},
        engine="ironpython"
      )
      ```
      - Use the loader. Do not write your own ownership read. A substitute script can give a result that `ownership.py check` accepts, but nobody reviewed it. The result and `own.json` have `scriptVersion`. Compare it with `SCRIPT_VERSION` near the top of the file. If they differ or the value is missing, stop and tell the user.
      - The script reads the ids from `inputs_path`. It writes the full read to `out_path` (UTF-8 JSON). It returns only a short summary: the counts, the owners and `out_path`.
      - Use absolute paths with forward slashes, for example `C:/.../own.json`. The script refuses a relative path or `%TEMP%`, because such a path resolves inside the Revit process (issue #85).
      - If the result has `status` `bad_inputs` or `write_failed`, read its `error`, correct the path and run again.
      - Never copy ownership data from the chat into a file by hand. The script writes `own.json` itself.
      - The script reads `WorksharingUtils.GetCheckoutStatus` for each target. For `OwnedByOtherUser` it reads the owner with `WorksharingUtils.GetWorksharingTooltipInfo(doc, id).Owner`.
      - The older call with `ids` in `inputs` and no `out_path` still works. It returns the full read in the tool result. Use it only for a few ids, because a large result can exceed the tool output limit (the result-size rule in `am-revit-api-docs`, "Query budget").
   3. Run `python scripts/ownership.py check --read <work>/own.json --preview <preview.json>`. It prints one line, for example "0 of 12 elements owned by others.", and the owner of each blocked element. It adds this line to the preview notes. For each element that another user owns, or that central has updated, it adds a blocking warning to the preview. Exit code 1 means blocked. Exit code 2 means a bad or failed read: read the printed message.
      - `--read` also accepts the run envelope (`{"status", "run_id", "result"}`, also when `result` is a JSON string) and a Claude Code tool-results file. It also accepts the short summary: the command then reads the file at its `out_path` and checks the element count. Do not unwrap these files by hand.
   4. If the model is not workshared, the command says so. Continue.
