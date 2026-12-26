# Local document workflows

This page belongs to `am-markup-intake`. Read the section for your task before you start. Keep the files and the reports private and local.

## Compare a local project document with a Revit schedule

Run this workflow on your own computer. Use a local XLSX, DOCX, or PDF file. A file already synced from ACC or SharePoint is also local. Do not send files, raw cell values, or raw reports to chat or any external service. The CLI reads only local files and makes no model changes.

1. Install the local reader dependencies with `python -m pip install -r requirements-documents.txt`.
2. Read the matching itemized schedule through `am-schedule-view`. Save its full, non-truncated JSON outside this repository.
3. Select the document table. Use `--sheet <name>` for XLSX, `--table <number>` for DOCX, or `--page <number> --table <number>` for PDF. These numbers start at 1. Use `--header-row <number>` if the headers are below the first row.
4. Match each identifying column and compared column by name. Repeat `--key` for a composite key, such as room number and level. Repeat `--field` for each compared value.

```powershell
python scripts/project_document_cli.py compare "Room data.xlsx" --sheet "Room Data" --schedule-json "schedule.json" --schedule "Room Finish Schedule" --key "Room=Room Number" --field "Floor=Floor Finish" --field "Wall=Wall Finish"
```

Use `extract` instead of `compare` to read the selected table alone. Omit the schedule, key, and field arguments in that mode. Save the JSON locally if you need a copy.

The comparison lists each changed value with the file, sheet or table, and document row. The schedule row is a position in the saved snapshot. It also lists missing expected keys and rows found only in the snapshot. The check covers those two inputs. It cannot identify rooms excluded by the schedule filter.

The CLI compares trimmed display text. Enter leading-zero room IDs as text. Normalize units and formatted numbers in the source before you compare. Duplicate keys, formulas, merged cells, and scanned PDFs require a clean source table. The PDF reader supports selectable-text tables with visible rules.

Exit code 0 means extraction worked or the inputs match. Exit code 1 means the comparison found differences. Exit code 2 means the inputs could not be checked.

## Compare a local BIM execution plan with Revit model facts

Save the complete JSON from `am-model-health`'s model-facts query to a private local folder. Run this check locally against the selected DOCX with the document dependencies installed.

```powershell
python scripts/bep_document_cli.py "BEP.docx" --facts "model-facts.json"
```

Review reported document locations against Word. Add `--field "body/block:3=central"` when that exact paragraph is the central model field. Use `current`, `central`, or `cloud` to select the corresponding observed host path. Use `--former-host "Old Project.rvt"` for a confirmed former host alias. An unfamiliar reference stays unresolved until its role or former alias is confirmed. Quote a filename containing spaces when it appears inside prose.

Report `not_in_live_model_count` first, as "N model-file references are not in the live model." This count needs no `--field` or `--former-host`, so it also catches a stale name that the user does not know. It counts each `mismatch` and each `unrecognized_reference`. It does not count an `ambiguous_alias`, because that name is in the model. The `summary` object gives the count for each status and reason. The JSON identifies filename and folder mismatches and includes the document location and a short excerpt. It reports incomplete coverage for unsupported content such as text boxes, tracked revisions, and merged or nested table cells. Keep both input and output files private. Without a DOCX, the check reports that it did not run.

To edit a BEP or other project document (Word, Excel, questionnaire), or to search all its deliverables for a changed fact, use `am-bep-docs`. This skill only reads.

## Confirm dimensions from a local product PDF

Run this workflow on your own computer. Keep the PDF and output files private. Use the same local document requirements as the schedule comparison. The PDF must have a selectable-text table. Choose one product variant. Find the exact table cells that describe it.

1. Make a mapping JSON file. Give each field a one-based page, table, row and column. Count the header as a row. Supply the source unit for a number whose label has the unit. Length units are mm, cm, m, in and ft. Use one decimal or fractional length per cell. The parser accepts inch and foot marks.
2. Map width, depth and height. Also map a connector field, such as connector_service, or all six clearance sides. The sides are clearance_left, clearance_right, clearance_front, clearance_back, clearance_below and clearance_above. Enter each side as its own nonnegative offset from the equipment face. A zero offset must come from the mapped source. Additional product fields start with parameter_.
3. Generate and inspect the preview and decision template. Show the numbered rows as a table with field, PDF cell, extracted text and confirmed units. Compare each row with the original PDF. To correct a field, fix its mapping and generate a new preview. Set each decision action to "accept" only after checking that row. Keep the decision order.

```sh
python scripts/spec_family_cli.py preview Equipment.pdf --mapping mapping.json > preview.json
python scripts/spec_family_cli.py template --preview preview.json > decisions.json
python scripts/spec_family_cli.py confirm Equipment.pdf --mapping mapping.json --preview preview.json --decisions decisions.json > confirmed.json
```

Example mapping for one product variant.

```json
{
  "product": "Example unit",
  "variant": "Demo-1",
  "fields": [
    {"name": "width", "page": 1, "table": 1, "row": 2, "column": 2},
    {"name": "depth", "page": 1, "table": 1, "row": 3, "column": 2, "unit": "cm"},
    {"name": "height", "page": 1, "table": 1, "row": 4, "column": 2},
    {"name": "connector_service", "page": 2, "table": 1, "row": 2, "column": 2}
  ]
}
```

The confirmed report gives lengths as decimal strings in millimetres. It includes the PDF name and each value's page and table position. It authorizes no model writes. The [Revit qualification steps](https://github.com/zsenarchitect/archi-magic/blob/main/docs/plans/2026-11-09-spec-family.md#rollback-only-family-geometry-probe) exercise family geometry, saved RFA readback, and placement in disposable files. Use them for rollback-only trials. After those trials pass, `scripts/apply_spec_family.py` is the Keep/Discard step: `build_family` in the family document, then save and verify the RFA, then `load_place` in the project. It is not verified in live Revit yet. Read the plan file before you run it.
