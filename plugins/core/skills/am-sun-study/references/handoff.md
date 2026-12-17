# Hand-off: findings for the next skill

After the answer, write one `findings` hand-off. The hand-off is a local file. Never post it. Keep client, office, and project facts out of it.

1. Make a JSON list of the facades or test points that miss the sun-hours target the user named. One item per miss. Item fields: `check` (the date and facade or point, for example "2026-12-21 facade 180"), `severity` (`BAD` for zero sun hours, `WARN` for under target but above zero), `count` (1 for one item). If all pass, write an empty list.
   Write the list to `<work>\handoff-items.json` in your work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-sun-study --kind findings --items "<work>\handoff-items.json" --app none`
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The answer is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A sun-hours number is advice, not a scope decision.
