# Hand-off: sheet-list for the next skill

After reading a sheet schedule (drawing list), write one `sheet-list` hand-off so `am-pdf-set-compile` can build the PDF set in schedule order. The hand-off is a local file. Never post it.

1. Make a JSON list from the sheet schedule body rows, in schedule order (skip group, blank and total rows). One item per sheet. Item fields: `sheet` (sheet number), `title` (sheet name), `file` (empty string `""` when no PDF path is known yet).
   Write the list to `<work>\handoff-items.json` (use `$env:TEMP\am-schedule-view` when you have no work folder).
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-schedule-view --kind sheet-list --items "<work>\handoff-items.json" [--file "<sheet-list.csv>"] --app revit --document-id "<model title>" --next "am-pdf-set-compile am-safe-change"`
   - The script stores a hash of the document id, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The rendered table and CSV are still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the dry run or approval steps of `am-pdf-set-compile` or `am-safe-change`.
