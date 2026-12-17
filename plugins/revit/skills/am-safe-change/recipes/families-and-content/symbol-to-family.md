# Turn a drawn 2D symbol into a detail item family

Use this recipe when a symbol is drawn by hand (filled regions and detail lines) in many views, and the user wants one detail item family with size types, and the drawn copies replaced by instances. Example request: "make this symbol a detail component family, then replace the drawn copies."

Every model change in this recipe goes through the `am-safe-change` steps (read, preview, confirm, dry run, Keep, verify). Load, placement and deletion happen in one run, with the deletion approval (`deletions` list and `scripts/delete_approval.py`, see SKILL.md steps 5 to 7).

What a field session checked: Revit 2026, pyRevit 7.0, IronPython 2.7, the `Detail Item.rft` template, one family with two types, 13 drawn copies. Everything else (other templates, other Revit years, CPython engine, other categories) is **not verified**. Say so in the preview.

## 1. Read the drawn copies

1. Find the drawn elements: filled regions and detail curves that make up the symbol, in each view. Use the user's selection or the filled region type and line style that the user names.
2. Group the copies by size. Compare the outline of each copy, relative to its center. Copies with the same outline are one size.
3. Put the result in the preview: one row per view with the size group, the insertion point, and the id of every element to delete. Include dependent elements and tags in the deletions.
4. Ask the user, and wait for the answers:
   - the family name,
   - one type name per size group,
   - the insertion point (the center of the outline, or another point), and
   - whether the view scale should change the size (usually not: the family has one type per size).

## 2. Build the family in memory

Build the family document from the detail item template. Do not call `SaveAs`. A guarded run blocks it: `InvalidOperationException: Saving failed.` The run record then shows `"blocked": [{"operation": "save_as", ...}]`.

```python
app = doc.Application
tpl = os.path.join(app.FamilyTemplatePath, "Detail Item.rft")
fd = app.NewFamilyDocument(tpl)
```

Create the types with `fd.FamilyManager`. To show one size per type, add a Yes/No family parameter per size. Associate the `IS_VISIBLE_PARAM` of every element in that size's set with it (`fm.AssociateElementParameterToFamilyParameter`). Set one parameter to Yes in each type.

### Name clash

A new family document is titled `Family<N>`. If the project already has a family with that name, `LoadFamily` would overwrite it. Check first:

1. Read the names of all `DB.Family` elements in the project.
2. Take the document title (without `.rfa`). If it is in the list, close that document with `Close(False)` and make a new one. Repeat until the name is free.
3. Load the family under that free name.
4. In the project transaction, rename the loaded `Family` element to the name the user chose: `fam.Name = "<family name>"`. Check that no other family has that name first.

## 3. Graphics rules for a 2D symbol family

- **A solid fill region in a family is always masking.** Setting `IsMasking = False` on a solid type raises `ArgumentException: In a family a FilledRegionType with a solid fill pattern isMasking must always be true.` A masking region hides the lines of the family that lie under it. Changing the draw order inside the family made no visible change in the field session, so do not rely on it. Do this instead:
  1. Draw the first region as the outer shape with the figure cut out as a hole. Give `FilledRegion.Create` a list of loops: the outer loop first, then one loop per hole.
  2. Draw a second solid region of the other color inside each hole (the figure).
  3. Set the border line style of both regions to `<Invisible lines>`. Find it in `DB.FilledRegion.GetValidLineStyleIdsForFilledRegion(fd)`.
- **Lines on `Lines` styles take the project's Detail Items color.** In the project, a family line on `<Thin Lines>` or another `Lines` style showed in the object style color of the Detail Items category, not black. Make a family subcategory with its own color, and put the border lines on it:

```python
cat = fd.OwnerFamily.FamilyCategory
sub = fd.Settings.Categories.NewSubcategory(cat, "<subcategory>")
sub.LineColor = DB.Color(0, 0, 0)
sub.SetLineWeight(1, DB.GraphicsStyleType.Projection)
gs = sub.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
dc = fd.FamilyCreate.NewDetailCurve(fview, curve)
dc.LineStyle = gs
```

- Copy the fill color and the pattern from the user's drawn region type. Read them in step 1 and show them in the preview.
- Give the user a before/after capture plan (step 6). A family can look right in the Family Editor and wrong in the project.

## 4. Error handling in the family edit

Roll back the open family transaction in `finally`, before `Close`. Otherwise `Close` fails with `InvalidOperationException: Close is not allowed when there is any open sub-transaction, transaction or transaction group.` and that error hides the first error.

```python
err = None
t = None
try:
    t = DB.Transaction(fd, "Build symbol")
    t.Start()
    # ... build the family ...
    t.Commit()
    fam = fd.LoadFamily(doc, FamilyLoaderOptionsHandler())
except Exception:
    err = traceback.format_exc()
finally:
    if t is not None and t.HasStarted() and not t.HasEnded():
        t.RollBack()
    fd.Close(False)
if err:
    raise Exception("Family edit failed: " + err[-900:])
```

`FamilyLoaderOptionsHandler` is in `pyrevit.revit.db.create`. Or write an `IFamilyLoadOptions` class yourself.

## 5. Load, place, delete: one run

1. Load from memory with `fd.LoadFamily(doc, <IFamilyLoadOptions>)`. The `.rfa` file is not on disk. Tell the user:
   - "The family is in the model only. To keep a file, open the family in the Family Editor (select an instance, **Edit Family**), then **File > Save As**."
2. In the project transaction: rename the loaded family (step 2), activate each type (`symbol.Activate()`, then `doc.Regenerate()`), and place one instance per copy with `doc.Create.NewFamilyInstance(point, symbol, view)`.
3. Delete the drawn elements with `doc.Delete(ids)`. Compare the returned ids with the planned deletion ids. Report extra and missing ids.
4. Check inside the transaction, before `Commit`:
   - the instance count equals the number of planned copies,
   - the deleted count equals the planned count, with no extra ids,
   - no element of the drawn line style or region type is left in the views that you changed.
5. Raise an error if a check fails. The dry run then shows the error and nothing is kept.

## 6. Verify after Keep

1. Re-read by id (SKILL.md step 8): the instances, their types and their views.
2. Ask the user to press **Esc** to clear the selection. Selected elements show the selection color in a capture, and the color check fails.
3. Capture each kind of view with `capture_view`. Sample the colors of the figure and of the border in the capture. Compare them with the colors in the preview.
4. If the figure is not visible, do not edit the family by hand. Go to step 7.

## 7. A later fix of the family

The user can edit the family by hand between two sessions. Before a fix script changes the family:

1. Open the family with `doc.EditFamily(fam)`. Use the same `try/finally` as in step 4.
2. Guard the content. Check the expected number of filled regions, the expected number of detail lines and their line style, and the visibility parameter on each. Raise an error with a clear message if anything differs. Do not guess.
3. If the content is different, read the real content, show it to the user, and write a new fix for it.
4. Reload with `fd.LoadFamily`. Then count the instances before and after and compare them. They must be the same.

## 8. Ids after a reload and a sync

Loading the family again gives the `Family` element a new id. After the next **Synchronize with Central**, new instances can also get new ids. See "Post-sync verification" in the recipe "restore deleted areas and area tags" in SKILL.md, and the "Sync to Central hand-off" section. Do not store instance ids for later steps. Find the instances again by family and type name.

## Not verified

- Other family templates and categories, other Revit years, and the CPython engine.
- Saving the family from the Family Editor. The field session did not test it.
- Nested or parametric sizes (one type with a size parameter) and 3D content.
