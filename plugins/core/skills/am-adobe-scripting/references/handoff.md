# Hand-off: image-set for the next skill

After step 6 verifies the exported or converted images, write one `image-set` hand-off. `am-portfolio-layout` reads it. The hand-off is a local file. Never post it.

1. Make a JSON list of the verified output images in the new output folder. One item per image file. Item fields: `file` (the output file path), `caption` (short neutral label or artboard name), `width` (pixels, when known), `height` (pixels, when known).
   Write the list to `<output folder>\handoff-items.json`.
2. Write the hand-off.
   `python "<skill dir>\scripts\handoff.py" write --skill am-adobe-scripting --kind image-set --items "<output folder>\handoff-items.json" --file "<output 1>" [--file "<output 2>" ...] --app adobe --next "am-portfolio-layout"`
   - Pass `--document-id "<source id>"` only when you want a hash of the source document. The script stores a hash, not the title or the path.
3. The script prints the path of `handoff.json`. Tell the user the path in one line.
4. If there is no Python or the script fails, say so in one line. The exported files are still good. Continue without the hand-off.

The next skill shows the hand-off to the user before it acts. A hand-off never skips the image check or mockup approval of `am-portfolio-layout`.
