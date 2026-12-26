# More script failures: dimensions, tags and lookups (issue #689)

More rows for the table "Most frequent script failures" in SKILL.md. Read this before you read or write dimensions, spot dimensions or keynote tags. All rows come from Revit 2026 field sessions with IronPython.

| Error text you see | Cause | Fix |
|---|---|---|
| `ArgumentException: Input type(Autodesk.Revit.DB.WallSweepType) is not a recognized Revit API type` from `OfClass` | `WallSweepType` is a list of two values (sweep, reveal), not an element class. | Use the element class: `OfClass(DB.WallSweep)`. Or filter by category: `OST_Cornices` for sweeps, `OST_Reveals` for reveals. |
| `InvalidOperationException` with `SpotDimension has more than one segments` | The script read one value (for example `Value` or `Origin`) from a dimension that has segments. | Check `dim.NumberOfSegments` first. With 1 or more, read each item of `dim.Segments`. With 0, read `dim.Value`. |
| `ArgumentException: The input curve is not bound.` | The curve has no ends. | Check `curve.IsBound` before `GetEndPoint`. |
| `AttributeError: 'Document' object has no attribute 'GetWorksharingTooltipInfo'` | The method is static, in another class. | `DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, element_id)` |
| `AttributeError: 'FamilyInstance' object has no attribute 'TagText'` | The "tag" is a normal annotation family, not an `IndependentTag`. | Check `isinstance(e, DB.IndependentTag)`. For a keynote-style family, list its parameters and read the one that holds the text (`Key Value` in the field case). |
| `revit_failure: ... The References of the highlighted Dimension are no longer parallel.` in a dry run | The chosen references are not parallel to each other, or not at right angles to the dimension line. | Choose other references. See "References that worked" below. |
| `revit_failure: ... One or more dimension references are or have become invalid.` in a dry run | The reference comes from geometry that the view does not hold, or that the run changed. | Read the reference again in the target view, after `doc.Regenerate()`. |

## References that worked

For a mounting height in an elevation view:

- **Family instance (a fixture):** the center front/back reference, from `instance.GetReferences(DB.FamilyInstanceReferenceType.CenterFrontBack)`. Which reference is right depends on how the family was built. Read the available references of one instance first.
- **Filled region (a board):** the bottom edge of the region boundary.
- **Floor:** the level line.

Try one dimension in a dry run. Read its value back and compare it with the height that you calculated. Then do the rest.

Source for the reference names: [FamilyInstanceReferenceType](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/ab424c61-4b80-9dcd-3f9a-7b35fa670edf.htm). Source for the first row: [WallSweepType](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/f66354e5-a9c6-de97-695c-4a2fba036232.htm).

## The dry run shows more changes than planned

A dry run can list more changed elements than the script touched, for example 6 for 4 planned, or 10 for 5. In the field sessions, the extra items were a refresh of the view and of the Project Browser.

Do not say "this is only a refresh" without a check. List the category and the name of each extra item. A model element or an annotation in this list is not a refresh: stop and find the cause.
