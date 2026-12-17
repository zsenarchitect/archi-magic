# Hand-off: geometry for the next skill

After step 6 verifies exported geometry files (IFC, DAE, DWG or OBJ), write one `geometry` hand-off. `am-ifc-check` reads IFC exports and `am-rhino2revit` reads DWG or OBJ exports after Rhino import. The hand-off is a local file. Never post it.

1. Make a JSON list with one item per verified exported file in the new output folder. Item fields: `file` (full path to the exported file), `format` (`"ifc"`, `"dae"`, `"dwg"` or `"obj"`), `units` (model units from `result.json`, noting that SketchUp internal units are inches).
   Write the list to `<output folder>\handoff-items.json`.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-sketchup-scripting --kind geometry --items "<output folder>\handoff-items.json" --file "<export 1>" [--file "<export 2>" ...] --app sketchup --next "am-ifc-check am-rhino2revit"`
   - Pass `--document-id "<source id>"` only when you want a hash of the source model. The script stores a hash, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The exported files are still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips checks, previews or Keep/Discard in Revit.
