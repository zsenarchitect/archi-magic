# Publish-set preflight and area scheme dependents

Read this file from [SKILL.md](../SKILL.md) when the user wants preflight checks on export or publish sets, or the area scheme cross-dependent check. The core rules in SKILL.md still apply to everything here.

## Publish-set preflight checker (issue #135)

Run preflight checks on sheets and views in export or publish sets before exporting to PDF, DWG, or IFC:

- **Run preflight**:
  `python plugins/revit/skills/am-model-health/scripts/publish_preflight.py check --data <publish_set.json> [--out <preflight.json>]`
- **Preflight checks**:
  - `PRE-01 (Error)`: empty sheets with zero placed viewports.
  - `PRE-02 (Warning)`: missing title block metadata (Sheet Number, Sheet Name, Drawn By, Checked By).
  - `PRE-03 (Warning)`: visible crop boundaries on placed views.
  - `PRE-04 (Info)`: documentation views not placed on any sheet.

## Area scheme cross-dependent standing check (issue #197)

Check whether any `AreaScheme.GetDependentElements()` list contains `Areas` belonging to a different `AreaScheme` (`AREA-DEP-01`: `"Scheme '<X>' will take <N> area(s) of scheme '<Y>' with it"`).

- Run: `python plugins/revit/skills/am-area-report/scripts/area_scheme_dependents.py <schemes.json>`
