# Hand-off: findings for the next skill

After the report, write one `findings` hand-off. The hand-off is a local file. Never post it. Keep client, office, and project facts out of it.

1. Make a JSON list of the acceptance checks. One item per check: `clashes-zero`, `code-issues-zero`, `plan-review-clear`, `all-disciplines-ran`. Item fields: `check` (the check id), `severity` (`BAD` for fail, `WARN` for warn or unknown), `count` (the counter value, or 1 for one item), `result` (`pass`, `warn`, `fail`, or `unknown`).
   Write the list to `<work>\handoff-items.json` in your work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-coord-round --kind findings --items "<work>\handoff-items.json" --app none`
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The report is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. Unknown never counts as pass. A refused report is a fail, not a pass.
