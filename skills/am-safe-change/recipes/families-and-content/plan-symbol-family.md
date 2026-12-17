# Make a small plan symbol family

Use this recipe when the user wants a new small symbol family for plans: a circle, an arrow and letters, for example to mark where a floor tile pattern starts. The symbol is new content, not a drawn symbol copied from many views. For that case, use [symbol-to-family](symbol-to-family.md).

Every model change in this recipe goes through the `am-safe-change` steps (read, preview, confirm, dry run, Keep, verify).

What a field session checked: one symbol with a circle, an arrow and two letters, first built as a Detail Item and then rebuilt as a Generic Annotation. The paper-size check in a live plan, other templates and other Revit years are **not verified**. Say so in the preview.

## 1. Ask the category first

Ask before you draw anything. Do not pick in silence.

- **Detail Item** keeps its model size. A 1/4 in circle is a dot in a 1/8 in = 1 ft plan view. The user places it with Detail Component.
- **Generic Annotation** keeps its paper size at every view scale. The user places it with **Annotate > Symbol**, not Detail Component. Say this in the preview, so the placing command is not a surprise.

Default to Generic Annotation for marks and tags. Use a Detail Item only when the symbol must keep a real model size.

## 2. Say the save limit first

Tell the user this before any drawing: the guard cannot save an `.rfa` file. `app.NewFamilyDocument(...)` and then `SaveAs` inside `run_modify` fails with `InvalidOperationException: Saving failed.`

So the work splits in three parts:

1. The user makes the empty family: **File > New > Family**, from the template for the category from step 1.
2. The agent draws into that open family with `run_modify`.
3. The user saves the family, and loads it into the project if it is not loaded yet.

Do not promise a saved `.rfa` from the agent run.

## 3. Draw at paper size

1. Set the family view scale to 1 before you add text. At another scale, text at its type size looks many times larger than the lines, and the size check in the editor means nothing.
2. Use real text, not letters drawn as lines, when the user asks for text. Use a text type of 3/32 in for a small plan mark, unless the user names another size.
3. Draw the lines and the text at the paper size from step 1. A Generic Annotation shows at that size on the sheet.

## 4. Use an explicit Transaction

Wrap the family edit in an explicit `DB.Transaction` on the family document. `Categories.NewSubcategory` without one raises `A sub-transaction can only be active inside an open Transaction`.

```python
t = DB.Transaction(fd, "Draw plan symbol")
t.Start()
# ... lines, text, subcategories ...
t.Commit()
```

Roll the transaction back in `finally` if it is still open, as in [symbol-to-family](symbol-to-family.md) step 4.

## 5. State the rotation limit

Revit rotates family text with the symbol. When the user rotates the symbol with the Space key, the letters rotate too. Keep Readable does not keep the text horizontal. Say this before you draw, not after the user finds it in the project.

Offer the alternative: one text for each direction, each with its own Yes/No visibility parameter, and a direction parameter that the user sets per instance. Only the text for the chosen direction shows, and it stays horizontal.

Not verified: whether Keep Readable changes the 90 degree case in Revit 2026. One session saw the limit; the 90 degree case was not tested in a project.

## 6. Verify the paper size

1. Load the family into the project (the user does this when the save is theirs, step 2).
2. Place one instance in a 1/8 in = 1 ft plan view.
3. Capture the view with `capture_view`. Check that the symbol shows at the paper size from step 3, and that the text is the same size as the lines.
4. Report the check as verified by capture, or as not verified when no live plan was available. A right look in the Family Editor is not proof of the paper size.
