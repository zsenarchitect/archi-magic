# Recipe: interior elevations and sections for rooms

Example request: "Make the interior elevations for rooms 101 to 105 with the interior elevation template."

Status: **verified live** for 8 interior elevations of 2 rooms (one room has a wall that is not at 90 degrees). Live check on a copy of the default template: Revit 2026 (build 26.5.10.38), pyRevit 7.0.0, CPython engine. The view template must not control the view scale or the far clip, or the script stops. Revit adds helper elements for each elevation (sun path, work plane grid), so the check requires the new views and markers in the added ids and allows the helpers. Not verified: sections with a cut line, a Keep/Discard click by a person.

Use Revit 2026, the CPython engine and a saved project. The plan is in [docs/plans/2026-11-12-room-interior-views.md](https://github.com/zsenarchitect/archi-magic/blob/main/docs/plans/2026-11-12-room-interior-views.md).

Files (paths relative to the am-safe-change skill folder):

| Step | File | Where it runs |
|---|---|---|
| 3 Read | `scripts/read_room_finish_boundaries.py` with `room_views` | Revit, `run_query` |
| 4 Preview | `scripts/room_views_preview.py` | Terminal, CPython 3 |
| 4 Preflight | `scripts/read_room_finish_boundaries.py` with `room_view_preflight` | Revit, `run_query` |
| 6 Apply | `scripts/apply_room_views.py` (uses `scripts/apply_guard.py`) | Revit, `run_modify` |
| 8 Verify | `scripts/read_kept_room_views.py` | Revit, `run_query` |

## Step 2: questions to ask

Ask only what the request leaves open. One decision per question.

1. **Which rooms?** Room numbers or ids. The preview takes up to 20 rooms and 12 views for each room.
2. **Which views?** One elevation for each wall side of the room (default), or named sections with a cut line.
3. **Which view type and which template** for the elevations and for the sections? The template must be a template for that view type.
4. **Crop padding, view scale and far clip.** Use the values of the project's existing interior elevations when the user does not know.

## Step 3: read

1. Call `get_context` and `get_skill("revit-scripting")`.
2. Run `scripts/read_room_finish_boundaries.py` with `run_query` and the `room_views` input. Save the result as `snapshot.json`.

## Step 4: preview

```sh
python room_views_preview.py --snapshot snapshot.json --out room-views.preview.json --preflight-out preflight.json
```

The names are `<room number> Interior Elevation 01`, `02` and so on, and `<room number> Interior Section 01`. The preview blocks a room with no supported prismatic shape, a name that exists, and a room number with a character that Revit refuses in a view name. Show the table with the am-safe-change preview step. Do not offer Apply for a blocked preview.

Then run `read_room_finish_boundaries.py` once with the `room_views` and `room_view_preflight` objects from `preflight.json`. A `verified` answer means the rooms, view types, templates and names still match the preview.

## Step 6: dry run, real run

1. Run `scripts/apply_room_views.py` with `run_modify`, `dry_run:true`, the CPython engine and the scripts directory as workspace.
   Inputs: the two objects of `preflight.json`, `approved_proposal_sha256` (the `proposal_sha256` that the user approved) and `settings` with `scale` and `far_clip_mode` (1 or 2).
2. Check the result. Each view in `views` must have the preview name, the template, the far clip and the crop.
3. Run the same inputs for the real run. Follow am-safe-change step 7: Keep or Discard in Revit. Under auto policy, get the second approval.

What the script does:

- It reads the rooms again and stops with no change when a room, host plan, phase, view type, template or view name differs from the preview.
- It makes all views in ONE transaction inside a transaction group. For each view it makes the elevation marker and the elevation (or the section), sets the template, the name, the crop, the far clip, the scale and the phase.
- It measures every view after the commit: name, type, template, direction, crop and far clip, and the marker slot of an elevation.
- It lets Revit report the changed ids. Only the new views and markers may be added. Nothing may be modified or deleted.
- If anything differs, it rolls the whole group back and stops with the reason. If everything matches, it keeps one undo step named "Agent: Room interior views".

## Step 8: verify

Read each new view again by its id from `added_ids` and `views`: name, template, crop and far clip. For the full persisted check, use `scripts/read_kept_room_views.py` as the plan describes. Report "Verified by re-read: N views" or "Not verified: <reason>". Then follow the Sync to Central hand-off in `SKILL.md`. Put each new view on a sheet with [place-sheet-views.md](place-sheet-views.md) when the user asks.

## Live check to run (template copy only)

Use a COPY of a Revit template. Never open the template itself.

1. Make a copy of an architectural template. Save it as a test project. Add four walls that make a closed 12 ft by 14 ft room, one room with number `T1`, and one more room with a wall that is not at 90 degrees.
2. Run steps 3 and 4. Check that the preview has 4 elevations for the square room and one for each side of the other room.
3. Run the dry run. Check the rolled-back result lists every view. Then run the real run and choose Discard. Check that no view and no marker remain.
4. Run the real run again and choose Keep. Open each view. Check that it looks into the room, the crop covers the wall side and the template is set.
5. Run the same inputs again. It must stop with "stale" because the names exist now.
6. Try one forced failure: set the scale to a value that the template controls. The script must roll back and leave no view.
