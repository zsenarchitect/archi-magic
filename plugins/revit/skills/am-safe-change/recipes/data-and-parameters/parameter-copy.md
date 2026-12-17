# Copy or combine instance parameters

Use this recipe in Revit 2024 through 2026. Choose one built-in category and an instance destination parameter. Enter exact parameter names as shown in Revit. Save or sync before reading the model.

1. Follow the am-safe-change context and policy steps. Use `scripts/parameter_copy.py` in `run_query`. Set the scripts directory as the workspace. Pass `{"mode":"read","request":{"category_id":"-2000014","source":"Comments","destination":"Description"}}`. Add `element_ids` to select specific instances within that category. Write element IDs as decimal strings.
2. To combine values, replace `source` with `"parts":[{"parameter":"Level"},{"literal":" / "},{"parameter":"Number"}]`. Use a text destination. Revit supplies display values for numeric and reference parts. The recipe joins the parts in order.
3. Save the full run record as `read.json`. Recover the result with `get_run` if needed. From the scripts directory, run `python parameter_copy_preview.py compute read.json changes.json --preview preview.json`. Render `preview.json` with am-schedule-view. Stop if the preview is blocked or there are no changes. The plan in `changes.json` records category, design-option counts, and a target ID hash.
4. Check ownership with `ownership.py`. Use `preview.json` for the target IDs. Add the ownership result to that preview. Review and approve the exact changes.
5. Run `parameter_copy.py` with `run_modify` and `dry_run: true`. Pass `mode: "apply"`, the `plan` from `changes.json`, and the current contents of `preview.json` as `preview`. Save the full run record as `dry-run.json`. Run `python parameter_copy_preview.py side-effects changes.json dry-run.json`. Review any reported differences or additional elements before proceeding.
6. Repeat the original query. Run `python parameter_copy_preview.py baseline changes.json fresh-read.json`. Check the current model and policy before the real run.
7. Run the same approved input with `run_modify`. Use Keep or Discard in Revit. Follow the am-safe-change approval instructions if policy is `auto`.
8. After Keep, repeat the query and run `python parameter_copy_preview.py compare changes.json kept-read.json`. After Discard, use `baseline` to verify the original values. Finish with the am-safe-change ownership hand-off.

A category run supports up to 500 instances. A copy requires compatible Revit storage and data types. The recipe reports missing, ambiguous, unset, read-only, grouped, or unsupported targets before a write. Select a smaller batch when the read exceeds its budget.

## Set a numeric value (`mode: "set"`)

Use this path to give one numeric parameter the same value on a chosen set of instances. Example: "Set the height offset of the floors we just changed to 1/4 inch." The steps are the same as above. These parts change:

1. **Write the request.** The request has `category_id`, `parameter` (the exact name), `value` (text) and `element_ids`. Write the value as you type it in Revit, with its unit marks: `0' 1/4"` or `6 mm`. A bare number needs a unit, because the recipe does not guess feet, inches or millimeters. To use the ids that earlier steps changed, save them in a file. The file can be a JSON list, one id per line, or an earlier `preview.json` (its `ownership_ids`). Then run:
   `python parameter_copy_preview.py request --category-id <id> --parameter "<name>" --value "0' 1/4\"" --ids-file touched.json --out request.json`
   Add more ids with `--ids`.
2. **Read.** Run `parameter_copy.py` with `run_query` and the content of `request.json` (`mode: "read"`). In set mode, the read also asks Revit to read the value text with the project units (`UnitFormatUtils.TryParse`), and to show the new value in the project format (`UnitFormatUtils.Format`). The result holds this as `units_check`.
3. **Compute.** The step is the same as in the copy path. The recipe also reads the text with its own parser (feet-inch and metric text). If Revit and the recipe read the text differently, the plan is blocked. Write the unit marks, then read again.
4. **Preview.** The preview shows each old and new value in the project format. An element that already has the value shows "(no change)" and has no step.
5. The ownership check, dry run, baseline, Keep or Discard, and the compare step are the same as above. The compare step accepts a rounding difference below 0.000000001 foot.

Blocking warnings:

- The parameter stores text or an element reference. A numeric value cannot go into it.
- The parameter is read-only, comes from a global parameter, or sits on a group member.
- The value text cannot be read, or Revit cannot read it.
- An integer parameter gets a value that is not a whole number.

A plain number is only read without Revit for a length. For any other unit type, the plan needs Revit's reading from `units_check`.
