# Hand-off: findings for the next skill

After the answer, write one `findings` hand-off. `am-issue-board` can record open items, and `am-study-plan` can use the gap list. The hand-off is a local file. Never post it.

1. Make a JSON list of the routed objectives. One item per objective. Item fields: `check` (the objective number, for example `PDD 4.2`), `severity` (`BAD` for a gap route, `WARN` for a checklist route), `count` (1 for one item), `route` (the skill name, `checklist`, or `gap`).
   Write the list to `<work>\handoff-items.json` in your work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-are --kind findings --items "<work>\handoff-items.json" --app none --next "am-issue-board am-study-plan"`
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The answer is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off makes no code, contract, or ethics judgement.
