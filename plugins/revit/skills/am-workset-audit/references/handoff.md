# Hand-off: findings for the next skill

After Step 1 reports the workset audit findings, write one `findings` hand-off. `am-safe-change` (or `am-issue-board`) reads it when the user wants to track or apply changes in a separate step. The hand-off is a local file. Never post it.

1. Make a JSON list of the findings, one item per rule that has elements off target (`links`, `cad_links`, `levels_grids`, `workset1`, `categories`, or `cannot_move`). Item fields: `check` (the rule name), `severity` (`BAD` or `WARN`), `count`, `element_ids` (up to 200 element ids).
   Write the list to `<work>\handoff-items.json` (use `$env:TEMP\am-workset-audit` when you have no work folder).
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-workset-audit --kind findings --items "<work>\handoff-items.json" --app revit --document-id "<model title>" --next "am-safe-change"`
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The audit report is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the dry run or Keep/Discard in Revit.
