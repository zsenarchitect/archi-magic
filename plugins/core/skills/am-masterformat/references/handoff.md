# Hand-off: findings for the next skill

After the answer, write one `findings` hand-off. The hand-off is a local file. Never post it. Keep client, office, and project facts out of it.

1. Make a JSON list of the classified items. One item per work item. Item fields: `check` (the division number and name), `severity` (`WARN` for an abstain or boundary case, `BAD` for an item with no division), `count` (1 for one item).
   Write the list to `<work>\handoff-items.json` in your work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-masterformat --kind findings --items "<work>\handoff-items.json" --app none`
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The answer is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A classification is advice, not a scope decision.
