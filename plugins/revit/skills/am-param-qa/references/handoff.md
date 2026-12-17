# Hand-off: findings for the next skill

After Step 2 reports the parameter QA check (or the inventory report), write one `findings` hand-off. `am-safe-change` and `am-issue-board` read it. The hand-off is a local file. Never post it.

1. Make a JSON list of the findings, one item per category and problem group (MISSING, EMPTY, duplicate-name, group-other, name-rule violation). Item fields: `check` (for example `OST_Doors:Fire Rating:EMPTY` or `duplicate-name`), `severity` (`BAD` or `WARN`), `count`, `element_ids` (up to 200 offender element ids, or empty when none apply).
   Write the list to `<work>\handoff-items.json` (use `$env:TEMP\am-param-qa` when you have no work folder).
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-param-qa --kind findings --items "<work>\handoff-items.json" [--file "<parameter-inventory.csv>"] --app revit --document-id "<model title>" --next "am-safe-change am-issue-board"`
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The report is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the preview or Keep/Discard of `am-safe-change`.
