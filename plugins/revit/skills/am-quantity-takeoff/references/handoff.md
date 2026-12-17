# Hand-off: findings for the next skill

After Step 6 reports the merged quantity takeoff, write one `findings` hand-off when you want to pass the takeoff summary, notes or incomplete issues to another skill (such as `am-issue-board` or `am-safe-change`). The hand-off is a local file. Never post it.

1. Make a JSON list of the takeoff issues, notes, or summary rows. Item fields: `check` (for example `batch_missing`, `no_geometry_materials`, `level_unknown` or `takeoff_summary`), `severity` (`BAD` for incomplete issues, `WARN` for notes), `count`, `element_ids` (up to 200 affected element ids).
   Write the list to `<work>\handoff-items.json` in your takeoff work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-quantity-takeoff --kind findings --items "<work>\handoff-items.json" [--file "<work>\takeoff.csv"] --app revit --document-id "<model title>" [--next "am-safe-change am-issue-board"]`
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The report and CSV are still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the preview or Keep/Discard of `am-safe-change`.
