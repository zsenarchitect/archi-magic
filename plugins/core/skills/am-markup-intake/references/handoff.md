# Hand-off: tracker for the next skill

After step 5 writes `tracker.json` and `tracker.csv`, write one `tracker` hand-off. `am-safe-change` and `am-issue-board` read it. The hand-off is a local file. Never post it.

1. Make the items from the tracker rows. Only a hash of each text is kept. The verbatim text stays in `tracker.json`.
   `python "<skill dir>\scripts\handoff.py" tracker-items "<work>\tracker.json" --out "<work>\handoff-items.json"`
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-markup-intake --kind tracker --items "<work>\handoff-items.json" --file "<work>\tracker.json" --file "<work>\tracker.csv" --app revit --document-id "<model title>" --next "am-safe-change am-issue-board"`
   - Use `--app none` and leave out `--document-id` if no Revit model was used.
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If the script fails, say so in one line. The tracker files are still good. Continue without the hand-off.

Item fields: `id` (the `n` of the row), `sheet`, `ref` (the location text), `text_hash`, `status`.

If you change the tracker after the user confirms the list (step 9), write the hand-off again.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the preview or Keep/Discard of `am-safe-change`.
