# Recipe: wheelchair spaces in assembly rooms with fixed seats

Read only. Use it when the user asks if an assembly room (for example a lecture hall) has enough wheelchair spaces, or if the marks that somebody drew are enough. Issue: #492. This recipe finds numbers. It never decides code compliance. The user supplies every code value.

**Status: Not verified.** The steps and the code below were not run in a live Revit. Owed: one run in Revit 2026 (name the build) on a model with a loaded linked furniture model, where the per-room count is compared with a schedule in the link. Until then, say "not verified" in the report.

## Before you start

Follow "Before you start" in `SKILL.md` (`get_context`, `get_skill("revit-scripting")`). Ask these questions with AskUserQuestion. Do not guess.

1. **Which rooms are assembly rooms?** The user gives room numbers, or a name pattern. Show the matching rooms and ask the user to confirm.
2. **Where are the seats?** The host model, or one linked model. Ask which link (by name). Ask which categories hold the seats (for example Furniture or Specialty Equipment), and whether the family name or a parameter tells a fixed seat from a loose chair. List the categories you count in the report.
3. **Which ratio table applies?** The user gives the code basis and the table: for each seat count range, how many wheelchair spaces and how many companion seats. Write the table in the work folder as the user gave it. This skill holds no value. Do not fill a gap in the table yourself.
4. **How were the spaces marked?** Detail items (the family name), filled regions (the type name), or text notes (the words). Ask for the names.

## Steps

1. **Read the rooms.** Query the rooms that the user confirmed. Take each room's level, number, name and boundary box in host coordinates. Skip unplaced and not enclosed rooms. List them as "not checked".
2. **Check the link.** Find the `RevitLinkInstance` of the named link. If `GetLinkDocument()` returns `None`, the link is not loaded. Report every room that depends on it as "not checked: link not loaded". Do not report a count of 0. Ask the user to load the link. If the link has more than one instance, ask which one.
3. **Count the seats per room.** Collect the seat elements of the chosen categories in the link document. Take each element's location point. Move the point to host coordinates with `link_instance.GetTotalTransform().OfPoint(point)`. Test the room in the host: `room.IsPointInRoom(point)`. Count only the seats whose point is in the room. A seat with no location point goes to a "no point" count. Count by room, not by level.

   ```python
   # Sketch. Not verified. IronPython 2.7: no f-strings.
   from Autodesk.Revit.DB import FilteredElementCollector, BuiltInCategory, LocationPoint
   tr = link_inst.GetTotalTransform()
   ldoc = link_inst.GetLinkDocument()          # None when the link is not loaded
   seats = FilteredElementCollector(ldoc).OfCategory(BuiltInCategory.OST_Furniture) \
       .WhereElementIsNotElementType().ToElements()
   counts = {}
   for s in seats:
       loc = s.Location
       if not isinstance(loc, LocationPoint):
           continue
       p = tr.OfPoint(loc.Point)
       for room in host_rooms:                 # host rooms the user confirmed
           if room.IsPointInRoom(p):
               counts[room.Id.IntegerValue] = counts.get(room.Id.IntegerValue, 0) + 1
               break
   ```

   If a seat point sits on the floor and the room does not report it inside, say so. Do not move the point to make the count fit. Ask the user.
4. **Compare with a schedule.** Ask the user to show a schedule of the seats in the link (or open one). A total that differs is a finding. Report both numbers.
5. **Find the marks already drawn.** In the plan view of each level, collect the detail items, filled regions and text notes with the names from the questions. Keep those whose bounding box lies in a room's box. Report them per room. List their ids so the user can look at them. Do not judge whether a mark is a correct space.
6. **Report** one row per room:

   | Room | Seats counted | Required wheelchair spaces (from the user's table) | Spaces marked | Difference | Note |
   |---|---|---|---|---|---|

   - "Required" comes only from the user's table. If the seat count falls outside the table, write "not in the table". Do not extend the table.
   - Difference = marked minus required. A negative number means fewer marks than the table asks for. Do the same for companion seats if the user's table has them.
   - Say: "This is a count, not a code review. The user checks the table against the code and the edition."
   - Rooms with a link that is not loaded show "not checked".
   - List the categories counted, the link name, and what the count does not see: nested families, seats that are in a second link, and loose chairs that look like fixed seats.
7. **Drawing work.** If the user wants spaces drawn, or marks added, moved or deleted, hand it to `am-safe-change` with the agreed room list. Follow the 8 steps there. Ask for the symbol family and the sizes. Do not decide them. Do not draw anything in this recipe.

## Do not

- Do not write a code ratio, a number of spaces or a size into this recipe or into the report on your own. They come from the user.
- Do not report a count for a room when the link is not loaded.
- Do not call a room compliant or not compliant. Say what the count shows against the user's table.
