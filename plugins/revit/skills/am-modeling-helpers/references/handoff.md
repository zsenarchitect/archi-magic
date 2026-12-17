# Hand-off: findings for am-safe-change

After the read-only room, key-schedule, floor-coverage or door-threshold checks finish, write one `findings` hand-off. `am-safe-change` reads it before applying any approved change. The hand-off is a local file. Never post it.

1. Make a JSON list of the findings (broken, sliver or ring rooms, key-schedule-driven parameters, finish floors in scope, door sill matches and skipped doors). One item per finding group. Item fields: `check` (the check name), `severity` (`BAD` or `WARN`), `count`, `element_ids` (up to 200 room, floor or door element ids).
   Write the list to `<work>\handoff-items.json` in your work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-modeling-helpers --kind findings --items "<work>\handoff-items.json" [--file "<work>\preview.json"] --app revit --document-id "<model title>" --next "am-safe-change"`
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The report and preview are still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the preview, dry run or Keep/Discard of `am-safe-change`.
