# Hand-off: findings for the next skill

After step 5 reports the accessibility checks, write one `findings` hand-off. `am-safe-change` reads it to draw approved plan graphics, and `am-issue-board` can record open items. The hand-off is a local file. Never post it.

1. Make a JSON list of the accessibility findings (failing doors, blocked or unreachable rooms, narrow corridors, failing door clearances, failing ramp slopes). One item per check group. Item fields: `check` (the check name), `severity` (`BAD` or `WARN`), `count`, `element_ids` (up to 200 ids of the affected doors, rooms or ramps).
   Write the list to `<work>\handoff-items.json` in your work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-accessibility-plan --kind findings --items "<work>\handoff-items.json" [--file "<work>\read.json"] --app revit --document-id "<model title>" --next "am-safe-change am-pdf-set-compile"`
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The report is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the preview or Keep/Discard of `am-safe-change`.
