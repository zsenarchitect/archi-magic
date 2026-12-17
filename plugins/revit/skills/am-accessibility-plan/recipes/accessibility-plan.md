# Recipe: the full accessibility plan set

Use this recipe after the read-only steps in `SKILL.md` for a pilot level. It lists the parts of a full set: route, symbols, clearances, accessible rooms, legend, sheets. Each drawing part goes through `am-safe-change`. Four parts (route, clearances, symbols, legend) have scripts in this skill. They draw on one pilot plan view.

The thresholds, the code basis and the symbol sizes come from the user. Do not decide them. This recipe is not a code review.

## A. Read-only steps (this skill)

1. Ask the pilot level, the code basis and the entrance room (`SKILL.md`, "Before you start").
2. Run `read_accessibility.py` for the level. Save `read.json`. Read the levels that a ramp or a lift joins in the same run (`level_names` with several levels). The read includes the ramps of loaded links. Tell the user about links that it skipped (`links_skipped`).
3. Confirm the thresholds with the user. Save the confirmed copy.
4. Run `accessibility_checks.py` with `--start`. Add `--level` for each level and `--link` for each lift or ramp that the model cannot show. Show the tables.
5. List the items the user must settle before drawing:
   - doors that fail or are unknown (change the door, measure it, or accept it);
   - rooms with `NO_DOOR`, `ONLY_FAILING`, `BLOCKED` or `NO_ROUTE`;
   - corridors that fail or are unknown, and doors whose pull side or push side clear floor fails or is unknown;
   - lift suggestions that the route did not use, and ramps with a slope that fails or is unknown;
   - the entrance doors, from the user and not from a hint;
   - the turning space size and the clearance box sizes for the code basis.
6. Write the agreed list as a draw list (one line for each part below, with the room numbers and door marks). Get a "yes" in chat for the list.

## B. Drawing steps (am-safe-change)

Run every row as its own `am-safe-change` change: 8 steps, preview, dry run, Keep or Discard, re-read. After each row, run the checklist in [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) and the checks in [check-and-verify](../../am-safe-change/recipes/check-and-verify.md).

| Part | What to draw | Which am-safe-change recipe |
|---|---|---|
| Plan view and template | A new plan view of the level, a view template that greys the base, shows the new graphics and hides graphics that do not belong | No recipe for this. Follow the 8 steps for a change with no recipe. Then use [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) items 2, 3 and 6 (hidden subcategories, lines that must not show, markers of other views). Revit does not duplicate a view template through the API. In one earlier session, a duplicated view detached from its template, with a new template made from it, worked. Test it on the pilot view first |
| Accessible route | Dashed route lines from the entrance through the doors that pass to each target room | Section B1 below (`draw_plan.py`, `apply_accessibility_graphics.py`) and the 8 steps of `am-safe-change`. The lines follow the route `steps` in the `--json` output, through the door locations of `read.json`. Then [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) item 1 (lines through walls and door leaves) and item 4 (overlaps) |
| Symbols | The accessibility symbol at accessible entrances and rooms | Section B1 below and the 8 steps. Use the symbol family the project already has (the script never loads a family). Check the symbol size at plan scale: a symbol drawn at real size can be too small to read. [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) items 2 and 4 |
| Clearances | Maneuvering boxes at the doors on the route (pull side and push side) | Section B1 below and the 8 steps. Each box is the rectangle that the check tested (`corners` in `door_clearances` of the `--json` output). Each box starts at the wall face, at the mullion face for a curtain-wall door. Check the swing in a capture. The user supplies the sizes in the thresholds copy. Turning space circles have no script: follow the 8 steps, and read the circle type's real size before you place it. [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) items 2 and 4 |
| Accessible rooms | Filled regions in the accessible rooms (single-user toilet rooms, stalls, lifts), in one family of colors that stay readable on the plan | No recipe. Follow the 8 steps. Use the fill types the project already has. Check the fill type names with the `am-fill-standards` skill when it applies. Copy the fills of one reviewed level to the other levels by room, not by position |
| Legend | One legend entry for each graphic on the plans | Section B1 below and the 8 steps. The script draws a sample and a text note for each drawn kind into a legend or drafting view that already exists and that the user names. It never creates a view. Ask whether the user wants a real legend view or a drafting view. Place the legend view on each sheet with [place-sheet-views](../../am-safe-change/recipes/sheets-and-views/place-sheet-views.md) (a legend placed again at the same coordinates). Have the project architect review the legend text |
| Sheets | New sheets for the plans and the legend | [create-sheets](../../am-safe-change/recipes/sheets-and-views/create-sheets.md) for the sheet numbers and title blocks. Then [place-sheet-views](../../am-safe-change/recipes/sheets-and-views/place-sheet-views.md) for the plan views, with the same viewport positions on every sheet |
| Other levels | The same set for each other level | Only after the user reviews the pilot. Reuse the template and the styles. Run the read-only steps again for each level, with its own entrance or lift lobby as `--start`. Then repeat the rows above |

## B1. The drawing step on the pilot level (scripts)

Use this for the rows route, clearances, symbols and legend. All script paths are in the folder of this skill. `<work>` is your work folder (absolute path, forward slashes).

Ask the user these questions first. Do not guess the answers. The scripts never create any of these things:

- the plan view of the pilot level (id and name), and the level it belongs to;
- the line style for route lines and the line style for clearance boxes;
- which doors get a clearance box (`clearance_doors`): `route` (default, doors on a drawn route and the entrance doors), `all`, or `rooms` (doors that the room-name patterns `clearance_include_room_regex` and `clearance_exclude_room_regex` select; the checks mark each door `scope` `in` or `out`). Ask this before you compute boxes for more than one level. A reviewer's "all doors" is a request, and the user decides the scope against the code basis;
- whether boxes already exist that the user drew by hand. Ask for their line style. Read the detail lines of that style in the pilot view with `scripts/read_detail_lines.py` (`run_query`, `inputs = {"view_id": <id>, "style": "<style name>", "out_path": "<work>/lines.json"}`). It writes their end points (feet) as `lines.json`, a list of `[[x1, y1], [x2, y2]]`. Run `python scripts/draw_plan.py match --lines <work>/lines.json --read <work>/read.json --level "<level>" --out <work>/sizes.json`. It groups the lines into boxes, finds the nearest door of each box and prints the pull and push depth and latch extension that the boxes use. Show the values. After the user agrees, copy them into the thresholds copy, run the checks again, and draw with the same line style as `clearance_line_style`. Verified in Revit 2026 (pyRevit 7.0.0, IronPython 2.7.12, a test model from a default template): the lines of 3 drawn boxes were read, and `match` gave back the pull depth, push depth and latch extensions that had been drawn. Not verified: hand-drawn boxes that are not closed rectangles, and boxes of a curtain-wall door;
- whether to draw the boxes that do not fit (FAIL). The default is no: only boxes that fit (PASS) are drawn, and the report lists the others. For a review set, set `draw_fail_boxes` to `true` and ask for a second line style in `clearance_fail_line_style`. It must differ from the first one;
- the symbol family and type, and the text note type for the legend;
- which parts to draw: route, clearance, symbols, legend;
- the legend view (a legend or a drafting view that exists), and its sizes in paper inches if the user wants other sizes than the defaults.

Write the answers to `<work>/choices.json`. The field names are in the header of `scripts/draw_plan.py`.

The 8 steps of `am-safe-change` apply as follows:

1. Context. `get_context` and `get_skill("revit-scripting")`, as the skill says.
2. Clarify. Ask the questions above.
3. Read. Run `read_accessibility.py`, then `accessibility_checks.py ... --start <room> --json > <work>/checks.json`, as in `SKILL.md`. The routes need `--start`. Tell the user to save or sync first.
4. Compute. Run `python scripts/draw_plan.py plan --read <work>/read.json --checks <work>/checks.json --choices <work>/choices.json --out <work>/plan.json`. It prints a table with the count of each kind, and the items it skipped with the reason. It skips a route that uses a lift, a ramp or another level. It skips a box that the check could not compute. Read its warnings. One warning counts the boxes that start at the room boundary, farther from the door than half the host wall thickness. Half the host thickness alone starts those boxes inside a deep wall or a curtain-wall mullion. One warning for each drawn box names a box that still overlaps a wall at its start edge. Then do the ownership check of `am-safe-change` for the plan view and the legend view.
5. Preview. Run `python scripts/draw_plan.py svg --plan <work>/plan.json --read <work>/read.json --out <work>/plan.svg`. Open the picture in the Browser pane. The user looks at the picture before Revit changes. Boxes that fit have a solid stroke. If `draw_fail_boxes` is `true`, boxes that do not fit have a dashed red stroke. Show the counts table in chat as well. Check that each box starts in free floor, at the wall face. Check one curtain-wall door at the mullion face. The room boundary is a stand-in for the face. It can sit inside a mullion, and then no script sees the overlap.
   Confirm the entrance doors before you go on. The script finds the doors that join a start room to the outside and that pass the width check. It lists them as `entrance_candidates` and prints them. Without a confirmed list, the plan is marked `"entrance_confirmed": false`, and the apply script stops with no change. Do these steps:
   1. Show the user the candidates (door id, mark, inside room, width status) and the picture.
   2. Ask the user to confirm the list or to change it. A door that is not a candidate is allowed, but the plan then shows a warning. A door that fails the width check is refused.
   3. Write the doors that the user confirmed to `entrance_doors` in `<work>/choices.json` (door ids or marks). Write `[]` if the user wants no entrance.
   4. Run the plan command of step 4 again, and the picture command of this step. Show the new counts table.
6. Confirm. Ask Apply, Change scope or Cancel, as the skill says.
7. Execute. Call `run_modify` with `dry_run: true`, the loader for `scripts/apply_accessibility_graphics.py` ("Script loader" in SKILL.md) and `inputs = {"plan_path": "<work>/plan.json"}`. Save the full record with `get_run`, not the `run_modify` response (issue #387). Check the content of the dry run: each new element in the view, no Error in `failures`. Report the boxes that still overlap a wall at the start edge (the plan warnings name them). Do not let the user click Keep before they see that list. Then do the real run with the same inputs and `"receipt_path": "<work>/receipt.json"`. The user clicks Keep or Discard in Revit. After a Discard, delete the receipt file.
8. Verify. Run `read_drawn_graphics.py` with `run_query` and `inputs = {"receipt_path": "<work>/receipt.json"}`. Save the full record with `get_run`. Then run
   `python scripts/draw_plan.py verify --plan <work>/plan.json --dry-run <work>/dry.json --run <work>/run.json --fresh <work>/fresh.json`.
   It checks four things. Every key was drawn once, and the element counts match. The new element ids of each run are exactly the ids in the receipt of that run (the dry run and the real run get different ids: a rolled-back run uses up ids). No existing element was modified or deleted. Revit lists the plan view as modified when a line is added to it: that is allowed. Each drawn element is in the planned place, with the planned style. After a Discard, add `--decision discarded`: then no drawn element may remain. Put its result line in the summary. It also lists the boxes that still overlap a wall at the start edge. Put that list in the summary too.

Then do the checklist in [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) and the sync hand-off of `am-safe-change`.

Facts to tell the user:

- Verified in Revit 2026 (pyRevit 7.0.0, IronPython 2.7.12, a test model from a default template, policy auto): the draw, the real run (committed, receipt written), the read-back and `verify` passed for 2 route lines and 3 boxes (15 detail lines). The 12 box lines in the model had exactly the corners of the plan. A box on the push side of an exterior door got no box because the checks have no room there (reported in `skipped`). Not verified: symbols, the legend, filled regions, a Discard, a workshared model.
- The built-in line styles are named with angle brackets in the model, for example `<Medium Lines>`. Use the name as the model lists it.

- A door in a curtain panel has no location point. The read uses the origin of the door instance, or the center of its bounding box, and sets `location_source`. Verified in Revit 2026: the origin of the door instance gives the right point. The bounding box of a curtain door can be a degenerate point away from the origin, so the bounding-box fallback is weak. A door that has none of these keeps `location` null and gets UNKNOWN clearance.
- A box that does not fit (FAIL) is not drawn unless `draw_fail_boxes` is `true`. The plan lists each one in `skipped`.
- Each box starts at the wall face. The checks move the start out to the room boundary when half the host wall thickness falls inside a deep wall or a curtain-wall mullion. The start never moves in. In earlier real use, 90 of 154 boxes started inside a mullion or a wall, and a second change moved 106 of 154 boxes to the face. Not verified in a live Revit: a boundary that sits inside a mullion. The check cannot see that overlap, so look at one curtain-wall door in the model.
- A route line is a chain of detail lines, not one polyline. A hop between two rooms is drawn once, also when several target rooms use it.
- Each new element carries the text `am-access:<key>` in its Comments parameter. A detail line has no Comments parameter in Revit 2026 (verified), so a line carries no key. A second run with the same plan stops for two reasons. A symbol or a text note carries the key. A line of the same style with the same end points exists in the view. The receipt file also stops a second real run.
- The route goes from a room point (the centroid, or the nearest point inside the room) through the door location. It does not avoid furniture and it does not follow a corridor center line. Check item 1 of plan-graphics.
- A symbol type that is not active gets activated. This is the only change to an existing element. The receipt lists it.

## C. Close

1. Capture each plan and each sheet. A capture is the last check, not the only check (plan-graphics item 7).
2. Report each plan-graphics item as "checked: <how>" or "not checked: <why>".
3. Say which items need a person: code notes, the legend text, doors that fail, and rooms with no route.
4. End with the sync hand-off from `am-safe-change`.
