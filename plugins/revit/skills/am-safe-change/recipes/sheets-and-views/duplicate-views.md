# Recipe: plan views per level from a template, then sheets

Example request: "Make a floor plan view for Levels 1 to 4 with the same view template, then put each level on its own sheet."

Status: **not run in Revit.** The preview logic has tests on JSON fixtures. Qualify the two Revit scripts on a disposable copy before you use them on a real model. This recipe covers the view-making part of issue #143. It links to #144 (create sheets) and #145 (place views on sheets).

This recipe makes NEW plan views, one for each level. To copy one existing view (with or without detailing), use `scripts/duplicate_views.py` and `scripts/view_duplicate_preview.py` instead. A copy stays on the level of its source.

Files (paths relative to the am-safe-change skill folder):

| Step | File | Where it runs |
|---|---|---|
| 3 Read | `scripts/read_plan_view_setup.py` | Revit, `run_query` |
| 4 Preview | `scripts/duplicate_views_preview.py` | Terminal, CPython 3 |
| 6 Execute | `scripts/apply_level_views.py` | Revit, `run_modify` (dry run, then real) |
| 8 Verify | `scripts/read_plan_view_setup.py` | Revit, `run_query` |

## Step 2: questions to ask

Ask only what the request leaves open. One decision per question.

1. **Which source plan view?** It gives the plan view type (for example Floor Plan), and the view template when the user names none.
2. **Which levels?** All levels, or a list. The preview sorts them by elevation.
3. **Which view template?** The template of the source view (Recommended), or another template of the same plan kind.
4. **Which name rule?** The rule has two fields: `<prefix>` and `<level>`. The default is `<prefix> <level>`, for example `Floor Plan Level 2`.

## Step 3: read

1. Call `get_context` and `get_skill("revit-scripting")`.
2. Run `scripts/read_plan_view_setup.py` with `run_query`, the scripts directory as workspace, and `{}`.
3. Save the full result as `read.json`. It lists levels with elevations, plan view types, plan view templates, and every view (so the name check sees all names).

## Step 4: preview

Run this from the scripts directory.

```sh
python duplicate_views_preview.py --read read.json --source "<source view>" --all-levels --prefix "Floor Plan" --out views.json
python duplicate_views_preview.py --read read.json --source 10 --level "Level 1" --level "Level 2" --template "<template>" --prefix "Floor Plan" --rule "<prefix> <level>" --out views.json
```

Use `--exclude-level` with `--all-levels` to leave levels out. The command prints the table (level, elevation, new view name, view type, template, status) and writes `views.json`. It blocks the plan when:

- the source is not a plan view, or the template is not a template for the same kind of plan,
- a new name is empty, has a character Revit refuses (`\ : { } [ ] | ; < > ? backtick ~`), or is used by any view or view template (the check ignores letter case),
- two new views get the same name,
- a level name is used by two levels, or a level was not found.

A level that already has a plan view of the same type gets a note, not a block. Show the table with the am-safe-change preview step. Do not offer Apply for a blocked plan.

## Step 6: dry run, real run

1. Run `scripts/apply_level_views.py` with `run_modify`, `dry_run:true`, and `{"preview_path": "<views.json>"}`. Save the full result. Check that `count` equals the rows of the preview, and each name matches.
2. Run the same inputs for the real run. Follow am-safe-change step 7: Keep or Discard in Revit. Under auto policy, get the second approval.

The script reads the model again before it creates anything. It stops with no change if a level, view type or template changed, or if a name is used now. It makes the views in one transaction: `ViewPlan.Create`, then the view template, then the name.

## Step 8: verify

Run `scripts/read_plan_view_setup.py` again. For each created ID, check the name, the level and the template. Report "Verified by re-read: N views" or "Not verified: <reason>". Then follow the Sync to Central hand-off in `SKILL.md`.

## Then: sheets

After Keep, the `created` list holds the new view IDs, one for each level.

1. Make one sheet for each level with [create-sheets.md](create-sheets.md) (issue #144). Use the level in the sheet name.
2. Place each new view on its sheet with [place-sheet-views.md](place-sheet-views.md) (issue #145). Use one `placements` entry for each view, with the sheet of its level.

Run each of the two recipes as its own approved change.

## Not covered

- Crop regions, scope boxes and view range. The new view uses the defaults of the view type and the template. Check these in the dry run capture.
- Area plans and 3D views.

## Live check of `duplicate_views.py`

Revit 2026 build 26.5.10.38, pyRevit 7.0.0, IronPython 2.7, throwaway template copy. Two plain duplicates with a pattern and a view template gave the approved names (no "(1)" copies) and the template. The read stops for a template that controls any setting outside the list in `template_state` (for example a standard architectural plan template). Use a template that controls only scale, detail level and the other listed settings. The `detailing` and `dependent` modes are not verified in Revit.
