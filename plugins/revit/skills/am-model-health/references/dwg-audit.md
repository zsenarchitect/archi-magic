# CAD and DWG audit (issue #188 Phase 1)

Read this file from [SKILL.md](../SKILL.md) when the user wants to audit a local DWG or DXF file without AutoCAD. The core rules in SKILL.md still apply to everything here.

## CAD and DWG audit (issue #188 Phase 1)

Audit a local drawing before linking it. This workflow reads the drawing without starting AutoCAD. Keep drawing data and audit results private.

- DXF. Use local Python with ezdxf 1.4.5. Run `python scripts/dwg_cad_audit.py drawing.dxf`.
- DWG. Use a trusted local LibreDWG 0.14 `dwgread` executable. Run `python scripts/dwg_cad_audit.py drawing.dwg --dwgread "/absolute/path/to/dwgread"`. The qualified DWG versions are AC1015 and AC1032.
- Add `--output findings.json` to save the report at a new path. Without it, the command prints JSON. Existing inventory JSON inputs still work.
- Check the inventory for layers, external references, block definitions and attributes, and unit settings. The report gives layer colors and linetypes, attribute definitions and stored values. In DXF reports, `purge_candidates` lists named block definitions with no known references. Use AutoCAD to confirm purge eligibility before proposing an edit.
- Add `--layer-policy standards.json` to check named layers that appear in the drawing. For example, `{"layers":{"A-WALL":{"aci":3,"linetype":"Continuous"},"A-DOOR":{"rgb":"#225588"}}}`. Choose one color mode per layer. ACI is the indexed color. RGB is the explicit true color. Policy names absent from the drawing appear under `unmatched_layers`. Review `CAD-LAY-02` findings and the policy SHA-256 in the report. A color value the decoder cannot establish appears under `unchecked_fields` and makes coverage incomplete.
- Add `--attribute-policy title-tags.json` to check required tags on each inserted block. For example, `{"blocks":{"Title":["SHEET","DRAWN_BY"]}}`. The report identifies missing, blank and duplicate tags by insert handle. A nonblank constant definition can supply a tag. Ordinary definition defaults require a value on the insert. Review unmatched blocks and unchecked attribute evidence alongside the `CAD-BLK-02` findings.
- Review the declared insertion units before linking the drawing. Use `--expected-insunits 4` to require millimeters, or supply another AutoCAD insertion-unit code. Use `--expected-measurement 1` to require the metric hatch and linetype standard. The audit compares these settings independently. Confirm unit support in the receiving application, especially for survey units.
- An external reference is an Xref. The default audit checks saved paths under the drawing directory and identifies direct self-references. On POSIX, pass `--xref-root /absolute/approved/drawing-root` to inspect nested local saved references and cycles. Supply `--dwgread` when the graph includes DWGs. Read the host and path for each graph edge. Nested overlays are excluded from the root view. The scan uses literal saved paths and keeps the drawing files unchanged.
- Exit 0 means the supported checks ran with no errors. Exit 1 means they ran and found an error. Exit 2 means the audit failed. Exit 3 means the report has incomplete coverage. Read its notes and findings.
