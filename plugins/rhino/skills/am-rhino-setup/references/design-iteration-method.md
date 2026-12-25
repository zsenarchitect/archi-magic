# Method: change a block-based design in Rhino, one comment at a time (#383)

Use this method when the user gives short design comments for a model that is made of block instances. Examples: "swap the fin material", "make the bands darker", "make every facade that faces the drop-off double height", "move the lobby under the tower back 3 ft". Read `rhino-gotchas.md` first. For a new option file of a massing model, use `massing-iteration.md` (#290). This page is for edits to a model that must stay editable.

Every change in Rhino goes through the ask rules of am-rhino-setup. Ask the user to save the file first.

## The six steps

1. **Read first.** Run a read-only script. List the block definitions, the layers, the render materials, the position of each instance and its local axes. Do not change anything yet.
2. **Select by geometry.** Do not select by hand or by words. Compute the selection from the geometry (see "Selection patterns").
3. **Check the selection on a plan image.** Export the selected items to JSON. Draw a plan outside Rhino with matplotlib (see `plan-picture.md`). Show it to the user. Wait for the user's mark on the plan or a clear yes. Do not change the model before that.
4. **Decide the scope, then change the blocks.** Swap a definition, move a transform, or delete an instance. These changes stay at the selected places. A change inside a block changes every instance of it. Read `block-scope.md` first: it tells when to make the block unique and when to change every place. Never explode a block. An exploded model cannot be edited later.
5. **Verify with a second script.** Look for leftovers, gaps and overlaps (see "Verify"). Fix them. Report the counts: swapped, moved, deleted, and the leftovers found.
6. **Save a new version every time.** Set every viewport to Shaded first (see "Raytraced hangs Rhino (#382)" in `rhino-gotchas.md`). Save with `-_SaveAs` to a new file name. Never overwrite. The version files are the safe way back, in addition to the undo record below.

## Check the local axes first

A block instance has a transform. Its local axes can show the direction of the item. In some models, local +Y is the outward normal of a facade bay. That is true only for some blocks. Check it on each model before you use it:

1. Take five or more instances from different faces of the building.
2. Compute the local +Y of each instance, and the direction from the model center to the instance.
3. If +Y points away from the center for every sample, you can use it. If not, find the real normal (for example from the definition geometry), or ask the user.
4. Say in your report which axis you used and how you checked it.

```python
import Rhino
G = Rhino.Geometry
doc = __rhino_doc__
rows = []
for o in doc.Objects:
    if o.ObjectType != Rhino.DocObjects.ObjectType.InstanceReference:
        continue
    xf = o.InstanceXform
    origin = G.Point3d(0, 0, 0)
    origin.Transform(xf)
    y_axis = G.Vector3d(0, 1, 0)
    y_axis.Transform(xf)
    rows.append([str(o.Id), o.InstanceDefinition.Name,
                 [origin.X, origin.Y, origin.Z], [y_axis.X, y_axis.Y, y_axis.Z]])
print("AM_RESULT " + repr(rows[:5]) + " total " + str(len(rows)))
```

Do not print thousands of rows. Write the full list to a JSON file, and read the file outside Rhino. `doc.Objects` does not list objects on hidden layers (see the table in `rhino-gotchas.md`).

## Selection patterns

### Ray to a target curve ("faces the drop-off")

1. For each bay, take its midpoint and its outward normal (checked above).
2. Cast a ray from the midpoint along the normal.
3. Keep the bay if the ray reaches the target curve within a set distance. Show the distance that you used, or ask the user for it.

```python
import Rhino
G = Rhino.Geometry

def faces_curve(mid, normal, curve, max_dist, tol):
    line = G.Line(mid, mid + normal * max_dist)
    flat = curve.DuplicateCurve()
    flat.Translate(G.Vector3d(0, 0, mid.Z - flat.PointAtStart.Z))
    events = Rhino.Geometry.Intersect.Intersection.CurveCurve(
        line.ToNurbsCurve(), flat, tol, tol)
    return events is not None and events.Count > 0
```

Not tested live.

### "Has something above it" ("under the tower")

1. Take each ground bay and its position in plan.
2. Look for upper-floor elements whose plan position is inside the width of the bay, and whose height is above the bay.
3. Keep the bay if the search finds one or more elements.

### Same face, by normal and line offset

Use this when "the same facade" has no name in the model.

1. Group the bays that have the same normal (within a small angle).
2. In each group, measure the distance from each bay midpoint to one line along the face.
3. Put the bays with the same offset (within a tolerance) in the same face.

## The plan check

1. Write the selected items to a JSON file: id, midpoint, outward normal, width, and the reason for the selection.
2. Draw the plan outside Rhino. `plan-picture.md` has the package, the install question and a drawing script. Show the whole footprint in gray, the selected bays in a strong color, and the target curve. Add a scale.
3. Show the picture to the user. Every picture goes to the AI provider (see "Viewport pictures" in `rhino-gotchas.md`).
4. Wait. The user can mark the plan by hand (for example "those") or write a yes. Follow the mark. If the mark and your selection differ, use the mark.
5. Do not describe a long selection in words when a picture can show it.

## Block-edit recipes

These recipes change instances. For a change inside a block, use `block-scope.md`.

Do each recipe in one undo record (see "Undo record"), in a file that you will save as a new version.

### Swap the definition with the same transform

Use this when one block must become another block (for example a 15 ft glass bay becomes a 30 ft glass bay).

1. Get the new definition by name: `doc.InstanceDefinitions.Find("<name>")`. Stop if it is None.
2. For each selected instance, read `o.InstanceXform` and the attributes.
3. Add the new instance with `doc.Objects.AddInstanceObject(definition.Index, xform, attributes)`.
4. Delete the old instance only after the new one exists. Count both.

```python
import System
import Rhino
doc = __rhino_doc__

def swap(doc, old_obj, new_def_index):
    xform = old_obj.InstanceXform
    attrs = old_obj.Attributes.Duplicate()
    new_id = doc.Objects.AddInstanceObject(new_def_index, xform, attrs)
    if new_id == System.Guid.Empty:
        return False
    doc.Objects.Delete(old_obj, True)
    return True
```

Not tested live.

### Offset along the local axis

Use this for "push back 3 ft".

1. Take the local axis from the instance transform (checked in "Check the local axes first"). Make it a unit vector.
2. Build the move in document units: `G.Transform.Translation(axis * distance)`.
3. Compose it in world space: `composed = move * old_xform`. Then call `doc.Objects.Transform(obj, composed, True)`. Check the direction of the move on one instance. Then do the rest.

### Trim with a rebuilt transform

Use this for an end bay that is too long at a corner.

1. Find the new length from the geometry (for example the distance to the face of the neighbor).
2. If the definition has fixed details (mullions, frames), do not scale it. Swap to a definition of the right length when you have one.
3. If you must scale, rebuild the transform. Keep the start point. Keep the local axes. Scale only along the local length axis. Check that the start point did not move.
4. Check the result against the neighbor in the verify step.

### Add a return piece

Use this to close a corner gap after a trim.

1. Find the gap: the end of one bay and the start of the next bay do not meet.
2. Pick a short block definition of the right depth.
3. Place it with a transform. Its origin is the end of the first bay. Its local axes turn the piece 90 degrees toward the second bay.
4. Check that the piece touches both bays within the tolerance of the document.

## Verify

Run a second read-only script after the change. Report each item as a count.

- Leftovers: for example, short mullions that remain on new double-height glass.
- Gaps and overlaps at corners: compare the end point of each bay with the start point of its neighbor.
- Instance counts before and after, by definition. The change must match the swapped, moved and deleted counts.
- Items that you did not select: their transforms must be the same as before.

## Undo record

Wrap each script change in an undo record. Then one Ctrl+Z in Rhino removes the whole change. Use `doc.BeginUndoRecord(<description>)`. It returns a serial number. Close the record with `doc.EndUndoRecord(<serial>)`. A serial of 0 means that Rhino declined the record: undo is off, or another record is already open. Then do not call `EndUndoRecord`, and tell the user that this change has no undo record of its own. The names and the 0 rule come from the RhinoAI source (`rhino/plugin/Agents/TurnUndoCheckpoint.ai.cs` at the pinned commit), not tested live. The issue reporter did not test the wrapper. In that session, script changes did not give a clean undo record.

```python
doc = __rhino_doc__
serial = doc.BeginUndoRecord("am: swap glass bays")
try:
    pass  # the change goes here
finally:
    if serial != 0:
        doc.EndUndoRecord(serial)
if serial == 0:
    print("AM_NOTE undo record declined; the new version file is the way back")
```

Do not depend on Undo. The new version file is the safe way back. Test the wrapper on one instance before you use it on many. Then ask the user to press Ctrl+Z, and count again.

## Report

After each design comment, tell the user:

- the plan image that the user approved;
- the axis that you used, and how you checked it;
- the scope for each changed block (this place, a group or every place), and why;
- the counts: swapped, moved, deleted;
- the leftovers and corner problems that you found, and what you did;
- the new file name, and that the viewports were Shaded.
