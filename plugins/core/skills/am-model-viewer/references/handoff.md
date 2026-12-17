# Hand-off: change-set for am-safe-change

When the user moves or rotates elements with the gumball and wants to apply those transforms in Revit, write one `change-set` hand-off. Only `am-safe-change` reads a `change-set`. The hand-off is a local file. Never post it.

1. Save the confirmed `element-transforms` JSON (from "copy changes for revit" or the confirmed "PENDING CHANGES" table) to `<work>\element-transforms.json`.
2. Make a JSON list of `change-set` items from those rows, one item per element. Item fields: `element_id` (decimal id), `operation` (`"transform"`), `old` (the `pivot` coordinates in feet), `new` (an object with `move` `[dx, dy, dz]` in feet and `rotateZ` in degrees).
   Write the list to `<work>\handoff-items.json`.
3. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-model-viewer --kind change-set --items "<work>\handoff-items.json" --file "<work>\element-transforms.json" --app revit --document-id "<model title>" --next "am-safe-change"`
   - The script stores a hash of the document id, not the title or the path.
4. The script prints the path of `handoff.json`. Tell the user the path in one line.
5. If there is no Python or the script fails, say so in one line. The `element-transforms.json` file is still good. Continue without the hand-off.

`am-safe-change` shows the hand-off to the user before it acts. A hand-off never skips the preview, dry run or Keep/Discard of `am-safe-change`.
