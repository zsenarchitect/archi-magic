# Hand-off: findings for am-safe-change

After showing the shared text check table (or wording preview or keynote audit), write one `findings` hand-off. `am-safe-change` reads it for approved text edits (and `am-issue-board` edits board notes). The hand-off is a local file. Never post it.

1. Make a JSON list of the findings grouped by kind (`term`, `personal_path`, `email`, `at_name`, `first_name`, `wording`, `missing_keynote`). Item fields: `check` (the finding kind), `severity` (`BAD` or `WARN`), `count`, `element_ids` (up to 200 text note or tag element ids). Keep firm terms and personal paths out of the item summary; keep the full detail in the local check JSON listed in `--file`.
   Write the list to `<work>\handoff-items.json` in your private work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-shared-text-check --kind findings --items "<work>\handoff-items.json" [--file "<work>\wording.preview.json"] --app revit --document-id "<model title>" --next "am-safe-change"`
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The report is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the preview or Keep/Discard of `am-safe-change`.
