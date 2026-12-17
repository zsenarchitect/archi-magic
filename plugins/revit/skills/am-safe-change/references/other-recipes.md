# Other inline recipes

This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail.

## Model version compare: snapshot and diff (issue #183)

Compare model elements across dates, syncs, or milestones to identify added, deleted, modified, and moved elements:

- **Run comparison**:
  `python plugins/revit/skills/am-safe-change/scripts/model_compare.py <before.json> <after.json> [--out <report.md>] [--json]`
- **Report structure**:
  - `added`: newly created elements.
  - `deleted`: removed element IDs.
  - `modified`: parameter, family, or type changes with previous and new values.
  - `moved`: location shifts.
  - Elements deleted and recreated with a new ID report as 1 delete + 1 add (never as a modify).

## Team recipe library and proven fast path (issue #179)

Teams save successful agent runs as reusable, versioned recipes. After a
kept change, am-safe-change step 8 offers "Save as recipe".

- **Store folder**: `python plugins/revit/skills/am-safe-change/scripts/recipe_library.py dir`
  prints it. `set-dir <folder>` saves the choice as `recipe_dir` in
  `%LOCALAPPDATA%\archi-magic\settings.json`. Point it at a shared team
  folder (repo or project folder) so the team shares one library. With no
  setting, recipes go to `%LOCALAPPDATA%\archi-magic\recipes`, never inside
  the installed skill folder.
- **Save a recipe**:
  `python plugins/revit/skills/am-safe-change/scripts/recipe_library.py save --name "<name>" --desc "<description>" --script <path> --author <owner> --years <years it ran on> --inputs-schema <json|@file> --preview-format "<preview shape>" --stale-guard "<guard>" --run-id <id> --matched`
  Add `--matched` only when the dry run matched the preview; a run id alone
  does not count as a clean run. Name only the years the recipe ran on. An
  update bumps the version (1.0.0, then 1.0.1).
- **List team recipes** (keyword search in chat):
  `python plugins/revit/skills/am-safe-change/scripts/recipe_library.py list [--keyword <text>]`
- **Run a recipe in a new session**:
  `python plugins/revit/skills/am-safe-change/scripts/recipe_library.py run "<name>" --inputs <json|@file> --baseline-hash <h> --current-hash <h> --out <work folder>`
  The runner checks the inputs against the schema and the stale guard, then
  writes the script and `recipe-run.json`. Run that plan through this skill's
  gate: preview, dry run, Keep/Discard. A hash mismatch stops with "Model
  changed since the preview".
- **Record the run** after the gate:
  `python plugins/revit/skills/am-safe-change/scripts/recipe_library.py record "<name>" --run-id <id> --matched|--mismatch [--warnings-differ] [--baseline-hash <h> --current-hash <h>]`
- **Fast path for proven recipes**:
  - A recipe earns `[PROVEN]` status after 3 consecutive clean runs where the dry run matches the preview, with no new warnings and the stale guard held.
  - `check-fast-path "<name>" --baseline-hash <h> --current-hash <h>` says if the fast path is open.
  - A proven recipe skips chat confirmation questions and runs straight to the dry run. The Revit Keep/Discard prompt always stays.
  - Any stale-guard failure, mismatch or new warning resets the recipe to normal mode.

## Recipe: join geometry by category rules with preview (issue #130)

Join or switch join order for intersecting element pairs based on category hierarchy rules:

1. **Category priority**: define priority order (e.g. Columns cut Floors; Floors cut Walls; Structural framing cuts Walls).
2. **Intersection query**: use `ElementIntersectsElementFilter` or `BoundingBoxIntersectsFilter` to find overlapping pairs.
3. **Join status check**: inspect `JoinGeometryUtils.AreElementsJoined(doc, a, b)` and `JoinGeometryUtils.IsCuttingElementInJoin(doc, a, b)`.
4. **Change preview**: display table of candidate pairs, current join state, target cutting element, and action (`join`, `switch order`, `unjoin`).
5. **Dry run & Keep/Discard**: execute `JoinGeometryUtils.JoinGeometry(doc, a, b)` or `JoinGeometryUtils.SwitchJoinOrder(doc, a, b)` inside transaction. Keep/Discard approval confirms.

## Recipe: renumber any category by path, order, or location (issue #131)

Renumber elements (rooms, doors, parking spaces, grids) sequentially with duplicate prevention:

1. **Element collection**: collect target category elements in selected views or model.
2. **Sort order calculation**:
   - By sketched model curve or detail line pick order.
   - By spatial coordinate: sort by Level elevation, then Y (North/South), then X (East/West).
   - By selection pick order.
3. **Prefix and padding**: apply user prefix (e.g. `101`, `102` or `P1-01`), number padding, and step intervals.
4. **Temporary renumbering**: assign temporary intermediate numbers (`_TEMP_123`) when swapping numbers to avoid Revit duplicate mark/number warnings.
5. **Dry run & Keep/Discard**: preview old vs new numbers, confirm 0 duplicate collisions, and present in Revit Keep/Discard.

## Recipe: transfer standards between open models (issue #137)

Transfer project standards (view templates, wall types, filters, materials) between open Revit models:

1. **Locate source model**: identify source document by title in `app.Documents` (can be background or linked model).
2. **Read standards inventory**: read source element types and definitions. Compare names and properties against target active model.
3. **Collision handling**: report duplicate type names upfront. Ask the user whether to overwrite existing types or rename duplicates.
4. **Copy execution**: copy selected element types into target model using `ElementTransformUtils.CopyElements(src_doc, element_ids, target_doc, Transform.Identity, copy_options)`.
5. **Read-back verification**: confirm copied types exist in target model and verify parameter consistency.

## Recipe: restore deleted areas and area tags (issue #197)

Use this workflow to check area scheme dependents before deleting a scheme, or to restore deleted areas and their tags from an earlier model version:

1. **Pre-delete cross-scheme check and backup**: run `plugins/revit/skills/am-area-report/scripts/area_scheme_dependents.py` with `--export-restore` to record each area's scheme, level, location point, area, perimeter, workset, name, filled parameters, and each tag's owner view (by `UniqueId`, not name), tag type, head position, and leader state.
2. **Even-odd boundary hole test**: when testing if a target point is already covered by an existing area (`GetBoundarySegments`), count how many loops of that area contain the point (`point_in_area_loops` in `area_scheme_dependents.py`). A point inside an outer loop and inside an interior courtyard/hole loop is inside 2 loops (even) and is not covered.
3. **Re-place areas**: call `doc.Create.NewArea(view, UV)` in one non-dependent area plan per level, then restore number, name, workset, and parameters.
4. **Re-place area tags (Revit 2026 rules)**:
   - `doc.Create.NewAreaTag(view, area, UV)` ignores the UV point and places the tag head at `(0, 0)`.
   - **Tag without leader**: call `doc.Regenerate()`, then `ElementTransformUtils.MoveElement(doc, tag.Id, target - tag.TagHeadPosition)` (setting `TagHeadPosition` directly fails when `(0, 0)` is outside the area).
   - **Tag with leader**: call `tag.MoveToReferenceLocation()`, `doc.Regenerate()`, set `tag.HasLeader = True`, then set `tag.TagHeadPosition = target` (so the leader end stays on the area location point).
5. **Five pre-commit guards**: run `verify_restore_guards()` in `area_scheme_dependents.py` inside the transaction: count guard, per-area size check (`0.0 sf` tolerance), parameter read-back, a self-test that plants one wrong value and requires 1 difference, and an "all other areas unchanged" check. Only then commit and present Keep/Discard.
6. **Post-sync verification**: after Synchronize with Central, Revit can assign new `ElementId` values to newly created areas and tags. Use the sync check in "Sync to Central hand-off": it re-finds them by `UniqueId`.
