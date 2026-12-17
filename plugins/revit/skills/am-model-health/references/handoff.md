# Hand-off: findings for the next skill

After the report, write one `findings` hand-off. `am-safe-change` and `am-issue-board` read it. The hand-off is a local file. Never post it.

1. Make a JSON list of the ranked findings, BAD first, then WARN. One item for each metric that is BAD or WARN. Item fields: `check` (the metric id), `severity` (`BAD` or `WARN`), `count`, `element_ids` (the ids of the biggest offenders, at most 200).
   Write the list to `<work>\handoff-items.json`. Use the snapshot folder when you wrote a snapshot. Else use `$env:TEMP\am-model-health`.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-model-health --kind findings --items "<work>\handoff-items.json" [--file "<snapshot>.json"] --app revit --document-id "<model title>" --next "am-safe-change am-issue-board"`
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The report is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the preview or Keep/Discard of `am-safe-change`.
