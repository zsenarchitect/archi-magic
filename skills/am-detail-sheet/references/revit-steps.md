# am-detail-sheet: Revit steps and spec shape

Detail for `SKILL.md`. Source: the field report in
`docs/feedback/2026-10-28-detail-section-to-sheet.md` (one live
session, Revit 2026.4) and the `am-safe-change` detail-views
recipe. The planner is fixture-tested. The Revit read and apply
scripts are **not verified on a live Revit yet**.

## Spec shape for detail_sheet_plan.py

All lengths are Revit internal feet. Plan coordinates are (x, y).
Sheet coordinates are feet on the sheet.

```json
{
  "marks": [
    {"name": "Detail A", "start": [0, 10], "end": [4, 10],
     "bar_side": [2, 12], "source": "screenshot",
     "bottom_z": 0, "top_z": 9, "depth": 4, "padding": 0.5}
  ],
  "edges": [
    {"start": [0, 10.2], "end": [6, 10.2],
     "label": "floor sketch edge at y=10.2"}
  ],
  "snap_tolerance_ft": 1.0,
  "detail_types": [{"id": 101, "name": "Detail", "family": "Detail"}],
  "template_usage": [{"template": "Detail - Standard", "count": 40}],
  "neighbour_sheet": {
    "number": "A-470", "title_block_type_id": 55,
    "series": "A-400", "group": "Details", "order": 12,
    "viewport_type_id": 77, "label_offset": [0.01, 0.01],
    "label_line_length": 0.81},
  "existing_sheet_numbers": ["A-470", "A-471"],
  "existing_detail_numbers": [],
  "title_block_bounds": {"min_x": 0, "min_y": 0, "max_x": 4, "max_y": 3},
  "viewport": {"width": 1.1, "height": 0.7, "gap_x": 0.25,
               "gap_y": 0.15, "margin": 0.25},
  "numbering": {"scheme": "row", "row_base": 1, "units_start": 0,
                "count_from": "right", "temp_prefix": "TMP-"},
  "plan_marker": {"template": "Finish Plan", "sections_hidden": true,
                  "plans_using_template": 12,
                  "existing_marker_count": 130},
  "sheet_name": "Floor Transition Details"
}
```

Mark fields: `look` (unit plan direction) or `bar_side` (any point
on the thick bar or arrow). The bar side decides the look, not the
order of the ends. Reviewers draw head and tail mirrored.
`source` is `model`, `markup`, or `screenshot`. A screenshot mark
with no snapped edge stays an estimate and is flagged.
`flag` adds a user note to the mark row. It never removes the mark.

## Read: floor sketch edges near a mark

Exact transition edges beat pixel estimates. For each floor near a
mark, read its sketch profile:

```python
sketch = doc.GetElement(floor.SketchId)
for curve_array in sketch.Profile:
    for curve in curve_array:
        p0, p1 = curve.GetEndPoint(0), curve.GetEndPoint(1)
        # keep straight segments near the mark as spec "edges"
```

Scope this read to the mark area. A large workshared model can
hold thousands of floors. Say which edge each cut snapped to.
Say when a mark has no edge near it. One field mark showed a
plain slab. The detail was still made, and flagged.

Screenshot scale: when only the image holds the line, one known
model line in the image gives a pixel-to-foot scale. The result
is approximate. Tell the user. Better: ask for a detail line or
a reference point in the model, or confirm with a capture overlay
before any write.

## Read: neighbour sheet and templates

`scripts/read_detail_sheet.py` returns Detail-family types,
template counts over Detail views, the neighbour setup, and all
sheet numbers. Template choice: the field model used about 30
templates on Detail views. The pick was the template of the most
recent sheet in the same area. The planner ranks by count.
Show the top 3. Let the user swap in one step.

Series, group and order are office parameters. Their names differ
per model. The read script tries common names. When it finds
none, ask the user. Do not invent parameter names.

## Apply: order and why

`scripts/apply_detail_sheet.py`, one transaction, dry run first:

1. `create_detail_view(origin box, type, look, name)` per mark.
   `ViewSection.CreateDetail(doc, type_id, BoundingBoxXYZ)`.
   CreateDetail reads BasisZ as the look-into direction.
   BasisY is up. BasisX is up cross look (right-handed).
   The first field attempt used the opposite sign. Revit silently
   flipped the view. The user saw nothing wrong until a resize.
   So assert at once: the new `ViewDirection` must equal `-look`.
   Also print `CropBox.Transform.BasisX` (right) and `-BasisZ`
   (look) and compare with the intended compass direction.
2. Name and template. Template by exact name from the top 3 pick.
3. Sheet: `ViewSheet.Create(doc, title_block_type_id)`, then
   number, name, and series/group/order when the parameters exist
   and are writable.
4. Viewports: `Viewport.Create`, then `ChangeTypeId` to the
   neighbour type, then `doc.Regenerate()`, then `SetBoxCenter`.
   New viewports start as a no-title type. The neighbour type
   carries the title. The box size changes with the title, so
   center after the type change, not before. Copy `LabelOffset`
   and `LabelLineLength` from the neighbour viewport.
5. Numbers: temporary unique values for all viewports, regenerate,
   then final numbers. Duplicates on one sheet are refused.
6. Optional plan-marker filter. Only after the user agrees.
   See SKILL.md step 5.

Stale guards run before the transaction: sheet number still free,
view names still free, plan not blocked, Detail type present.

## Plan markers: facts

- Marker elements report category Views. The Sections category
  controls whether they draw.
- `Category.GetCategory(doc, OST_Viewers)` returns None.
- Filterable parameters on Sections include Sheet Number, View
  Name, Family, Family and Type, and Title on Sheet.
- The Views category offers only Workset. A filter rule on Sheet
  Number there fails: the parameter does not apply.
- A template change affects every plan that uses the template.
  Name the count. Offer a per-plan template copy.
- A dry run cannot show this. Apply, then capture the plan.
- Template and filter edits list as many modified Views elements
  in the change set (44 in the field session). Normal. The
  summary says "dependent plans refreshed".

Alternative when markers must show on finish plans only: hide at
coarser scales plus reference sections. That path is in the
`am-safe-change` detail-views recipe, step 9 of the markup path.
Reuse it by name. Do not copy its scripts here.

## Verify

- Capture each new view. Real content must show.
- Capture the sheet by name. A sheet number gives `view_not_found`.
- Re-read numbers and centers. Compare with the plan.
- Marker audit from the detail-views recipe: markers whose target
  view is on no sheet show `-/---` with no Revit warning.
- Open the sheet: `ui.request_view_change(sheet)` in `run_query`.
  After that, `doc.ActiveView` is the sheet. Later queries find
  views by id or name.
- Tell the user nothing was synchronised with central.

## API traps

- `ViewFamilyType.Name` raises `AttributeError` in IronPython.
  `DB.Element.Name.GetValue(t)` works for it. It raises on
  FloorType. `SYMBOL_NAME_PARAM` works for types in both cases.
- `DB.ElementId(14254608)` is ambiguous in IronPython.
  Use `DB.ElementId(System.Int64(14254608))`.
- `ElementId.IntegerValue` is gone in Revit 2026. Use `.Value`.
- Detail vs Section family: a section tool makes a Section-family
  view. House detail sheets use Detail-family views. Check
  `ViewFamilyType.ViewFamily == ViewFamily.Detail`.
- The Detail Number parameter lookup: built-in
  `VIEWPORT_DETAIL_NUMBER`, fallback `LookupParameter`. The apply
  script sets text first, then integer. Which storage type a
  given Revit year exposes is part of the first live check.

## Not verified yet

- Read and apply scripts on a live Revit (any year).
- Series/group/order parameter names in a real model.
- Detail Number parameter storage type and temporary text values.
- The Sections filter creation calls (`FilterStringRule` shape
  differs by Revit year; the constructor with a case flag is the
  2026 shape in the field report era).
- Title-block bounds read: the spec takes bounds as input. Reading
  them from the title block instance is a manual read step today.
