# Recipe: the full accessibility plan set

Use this recipe after the read-only steps in `SKILL.md` for a pilot level. It lists the parts of a full set: route, symbols, clearances, accessible rooms, legend, sheets. Each drawing part goes through `am-safe-change`. This skill has no apply script.

The thresholds, the code basis and the symbol sizes come from the user. Do not decide them. This recipe is not a code review.

## A. Read-only steps (this skill)

1. Ask the pilot level, the code basis and the entrance room (`SKILL.md`, "Before you start").
2. Run `read_accessibility.py` for the level. Save `read.json`.
3. Confirm the thresholds with the user. Save the confirmed copy.
4. Run `accessibility_checks.py` with `--start`. Show the three tables.
5. List the items the user must settle before drawing:
   - doors that fail or are unknown (change the door, measure it, or accept it);
   - rooms with `NO_DOOR`, `ONLY_FAILING`, `BLOCKED` or `NO_ROUTE`;
   - the entrance doors, from the user and not from a hint;
   - the turning space size and the clearance box sizes for the code basis.
6. Write the agreed list as a draw list (one line for each part below, with the room numbers and door marks). Get a "yes" in chat for the list.

## B. Drawing steps (am-safe-change)

Run every row as its own `am-safe-change` change: 8 steps, preview, dry run, Keep or Discard, re-read. After each row, run the checklist in [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) and the checks in [check-and-verify](../../am-safe-change/recipes/check-and-verify.md).

| Part | What to draw | Which am-safe-change recipe |
|---|---|---|
| Plan view and template | A new plan view of the level, a view template that greys the base, shows the new graphics and hides graphics that do not belong | No recipe for this. Follow the 8 steps for a change with no recipe. Then use [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) items 2, 3 and 6 (hidden subcategories, lines that must not show, markers of other views). Revit does not duplicate a view template through the API. In one earlier session, a duplicated view detached from its template, with a new template made from it, worked. Test it on the pilot view first |
| Accessible route | Dashed route lines from the entrance through the doors that pass to each target room | No recipe. Follow the 8 steps. Build the line points from the `path` in the route table, with the door locations from `read.json`. Then [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) item 1 (lines through walls and door leaves) and item 4 (overlaps). The route table has no geometry: draw each line, then check it |
| Symbols | The accessibility symbol at accessible entrances and rooms | No recipe. Follow the 8 steps. Use the symbol family the project already has. Check the symbol size at plan scale: a symbol drawn at real size can be too small to read. [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) items 2 and 4 |
| Clearances | Turning space circles in the rooms and at corridor ends; maneuvering boxes at the doors on the route | No recipe. Follow the 8 steps. Compute each door box from the door's `facing`, `hand_flipped` and `location` in `read.json`, and check the swing in a capture. The user supplies the sizes. Read the circle type's real size before you place it. [plan-graphics](../../am-safe-change/recipes/plan-graphics.md) items 2 and 4 |
| Accessible rooms | Filled regions in the accessible rooms (single-user toilet rooms, stalls, lifts), in one family of colors that stay readable on the plan | No recipe. Follow the 8 steps. Use the fill types the project already has. Check the fill type names with the `am-fill-standards` skill when it applies. Copy the fills of one reviewed level to the other levels by room, not by position |
| Legend | One legend entry for each graphic on the plans | No recipe to create a legend view. Follow the 8 steps. Ask whether the user wants a real legend view or a drafting view. Place the legend view on each sheet with [place-sheet-views](../../am-safe-change/recipes/place-sheet-views.md) (a legend placed again at the same coordinates). Have the project architect review the legend text |
| Sheets | New sheets for the plans and the legend | [create-sheets](../../am-safe-change/recipes/create-sheets.md) for the sheet numbers and title blocks. Then [place-sheet-views](../../am-safe-change/recipes/place-sheet-views.md) for the plan views, with the same viewport positions on every sheet |
| Other levels | The same set for each other level | Only after the user reviews the pilot. Reuse the template and the styles. Run the read-only steps again for each level, with its own entrance or lift lobby as `--start`. Then repeat the rows above |

## C. Close

1. Capture each plan and each sheet. A capture is the last check, not the only check (plan-graphics item 7).
2. Report each plan-graphics item as "checked: <how>" or "not checked: <why>".
3. Say which items need a person: code notes, the legend text, doors that fail, and rooms with no route.
4. End with the sync hand-off from `am-safe-change`.
