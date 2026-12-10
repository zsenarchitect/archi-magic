## Slow scans

One live query ran about 190 seconds. It called `GetMaterialIds` on about 552,000 elements. Revit stays frozen for the whole run, and a longer scan can end in `pipe_error` (issue #25).

- Ask which elements can hold the thing, and read only those. For "is this material used", read the compound-structure layers of types in the four layer categories (floors, walls, roofs, ceilings), then family materials. This is the scoped check in `am-material-audit`.
- Read types, not instances, when the answer lives on the type.
- Use `OfCategory` or `OfClass` first. A filter that Revit runs itself is much faster than a Python loop over every element.
- Do not call `GetMaterialIds`, `Parameters` or geometry on every element. Time a sample of 200 elements, multiply, and say the estimate to the user before the full run.
- Split the work into several queries (one category each), save results between them, and set `timeout_s`.
- Use `engine="cpython"` for large loops. Save or sync the model first.
- After a `revit_busy` stop, call `get_context` first. Make the first queries light: one category or one view, in small batches. Run a whole-model scan only after those answer. Ask the user to save before the first heavy query. In one real session, Revit closed after a whole-model query that followed a closed dialog. The cause is not known. Only the order of events is known.

### Named slow patterns and their fast forms (issue #259)

These patterns froze Revit for 5 to 20 minutes in field sessions. Do not start them on a whole model.

| Slow pattern | What happened | Fast form |
|---|---|---|
| A view-scoped collector, `FilteredElementCollector(doc, view.Id)`, on every plan, section, elevation and detail view (for example, to find the views that show a section marker) | `timeout` at the 1200 s limit. Revit was frozen for about 20 minutes. | Find the candidate views by geometry first: view type, level, and a crop box that contains the target. Run the view-scoped collector only on those views. |
| Spatial point sampling in a Python loop (for example, sample points to match rooms to floors) | `timeout` at the 900 s limit. Revit was blocked for 15 minutes. | Find the candidates with `BoundingBoxIntersectsFilter` first. It is a quick filter. Then use `ElementIntersectsSolidFilter` on the candidates only. It is a slow filter, but Revit runs it, not Python. A bounding-box prefilter took the rerun to 140 s. |
| Areas by point-in-polygon in a Python loop (for example, the floor area in each room) | `timeout` at the 300 s limit | Use solids. Extrude the room outline up (`GeometryCreationUtilities.CreateExtrusionGeometry`). Intersect it with the floor solid (`BooleanOperationsUtils.ExecuteBooleanOperation`, `BooleanOperationsType.Intersect`). Read the area of the top face. |
| Geometry for every instance on every level (for example "check all guards") | The user stopped it after about 8.5 minutes. There was no result. | Do one level by default. |
| Every type and instance parameter of a large linked model | `pipe_error` after 186 s. The user had to restart Revit (issue #25). | Name the categories and the parameters first. |
| A Python loop over every element id (or every element above an id threshold) in two open documents, to diff two copies of one model | 148 s for both documents and 77 s for one, with Revit frozen each time (issue #281) | Do not diff element by element. Compare by content first: the element count per category in each owner view, text note strings, and area counts and totals by scheme and level (see the rescue recipe in `am-revit-crash-doctor`). When you need the elements, let Revit filter them: `WhereElementIsNotElementType()` with `OfCategory`, and leave out sketches, sketch planes and automatic sketch dimensions. Not verified: an id threshold as a native rule, `ParameterFilterRuleFactory.CreateGreaterRule(ElementId(BuiltInParameter.ID_PARAM), <id>)`, or `engine="cpython"` for the loop. Time one category first. |

When the user says "all" (all views, all levels, all rooms):

1. Time one item first: one view, one room or one level.
2. Multiply by the count. Tell the user the estimate in minutes.
3. Ask "One level first?" with AskUserQuestion. Put "One level first (Recommended)" first. Run all levels only when the user picks it.
4. Set `timeout_s` for the run. `timeout_s` stops Python code. It does not stop one long Revit API call, so a slow API call on every element can still freeze Revit.
