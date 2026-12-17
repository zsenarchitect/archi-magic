# Hand-off: findings for the next skill

Not legal advice. This skill does not copy AIA contract text. Check the current AIA list for each form edition.

After the answer, write one `findings` hand-off. The hand-off is a local file. Never post it. Keep client, office, and project facts out of it.

1. Make a JSON list of the findings. One item per recommended form, red flag, or CA task. Item fields: `check` (the form number, red-flag id, or CA task name), `severity` (`BAD` for a red flag that is present, `WARN` for an open check), `count` (1 for one item).
   Write the list to `<work>\handoff-items.json` in your work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-aia-contracts --kind findings --items "<work>\handoff-items.json" [--file "<work>\checklist.md"] --app none`
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The answer is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off is not a legal opinion.
