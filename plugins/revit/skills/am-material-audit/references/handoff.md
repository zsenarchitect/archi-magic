# Hand-off: findings for the next skill

After the material color audit or texture-path audit report, write one `findings` hand-off. `am-safe-change` reads it (for example for material cleanup or the `repath-texture-images` recipe). The hand-off is a local file. Never post it.

1. Make a JSON list of the findings (unused candidates, duplicate color groups, low-contrast materials, missing texture files, empty bitmap paths, unreadable assets). One item per finding group. Item fields: `check` (the finding kind), `severity` (`BAD` or `WARN`), `count`, `element_ids` (up to 200 material element ids).
   Write the list to `<work>\handoff-items.json` in your work folder.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-material-audit --kind findings --items "<work>\handoff-items.json" --file "<work>\audit.json" --app revit --document-id "<model title>" --next "am-safe-change"`
   - For the texture-path audit, pass `--file "<work>\textures-audit.json"` instead.
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The report is still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the preview or Keep/Discard of `am-safe-change`.
