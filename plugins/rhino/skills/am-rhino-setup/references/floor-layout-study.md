# Recipe: typical floor layout study on a tower outline (#320)

Use this recipe when the user asks for a rough typical-floor layout in Rhino: rooms along the facade, corridors, cores, a support band, MEP and smoke compartments, on a tower outline. Read `rhino-gotchas.md` first. To write results back into the working file, use `write-back-working-file.md`.

Terms:
- **Plate**: the closed outline of one floor, cut from the tower.
- **Zone**: a band of the plate at a fixed depth from the facade (wall, room zone, corridor, support band).
- **Partition**: a cut line that divides a zone into rooms.
- **Sliver**: a piece of a zone that is too small to be a room.

## 1. Ask the key questions once

Ask in one AskUserQuestion round (max 4 questions):

1. The reference: which Revit view or drawing shows the zones and the room count.
2. The tower: which Rhino file, layer and levels.
3. The limits: the sliver area, and the largest smoke compartment area (from the code that applies).
4. Where the cores go. A core position is a design rule, not a centroid. Offer to mark candidate positions on a plan picture.

Do not ask for facts you can read from the model (layer names, units, level heights).

## 2. Read the reference in Revit (read-only)

- Use a read-only query. Filled regions (category "Detail Items") in a drafting view are usually zones, not rooms. A zone can only imply rooms, for example with a room count written on it.
- Measure each region as a minimum-area rotated rectangle. This also works for angled wings.
- Read the dimensions and their positions.
- Get the module: room depth = zone depth, room width = zone length / room count. Confirm it in another view where rooms are drawn, if there is one.
- Check that the cross-section adds up to the plate width: wall, room zone, corridor, support band, corridor, room zone, wall. If it does not add up, ask the user.

## 3. Cut the tower in Rhino

- Use `Brep.CreateContourCurves` at each level to get the plate.
- Check that the plate is the same on all typical floors. Use the lowest closed plate.
- A podium level gives more than one loop. That shows where the podium joins the tower.

## 4. Make the zones

- Offset the real outline inward: wall, then room zone, then corridor. Bends and bar ends then get the same zones.
- Pick the inward side by area: the inward offset of a closed curve has the smaller area.
- Make middle split lines from a smooth curve (an offset of a G1 curve). Never offset a kinked polyline: it gives bumps.

## 5. Divide the zones into rooms (default rules)

Each rule came from a review round with a designer. Apply them before the first review, not after.

- **No diagonal partitions.** Put partitions square to the facade.
- **Outside corner:** make one enlarged corner room of zone depth x zone depth.
- **Inside corner:** join the leftover square to the next room.
- **Curved bar:** divide radially about the true arc centre, at equal angles. Do not divide by length along a run that mixes lines and arcs. That gives local diagonals.
- **Lines and arcs:** divide each line piece and each arc piece on its own. Put a partition at each line/arc joint.
- **Split at the arc/line joint first.** Split a region at the arc/line transition before you divide it. Otherwise an arc split line runs on into the straight bar.
- **Spine with a drifting radius:** use a true arc, concentric with the facade arcs. Where the bar axes differ, join them with a short radial jog. Never put a cut inside the jog.
- **Keep cuts apart:** at least about 0.6 of a room width from each other and from region ends.
- **Merge slivers:** join a piece under the sliver area into its smallest neighbour.

## 6. Count and check the programme

- Count rooms by splitting the room zone with the partition curves and counting the faces. Do not count partition lines: that is wrong at corners.
- Scale the reference's area ratios per room (rooms, support, circulation, vertical circulation, MEP) to the room count. Compare them with the plan.
- Report one table: room count, gross area per room, area per programme against the target, and each compartment area.

## 7. Place the smoke compartment barriers

- Every compartment must stay under the area limit.
- No barrier may cross a core.
- Equal-area barriers that you then snap to core edges can break the limit. Instead, choose the fewest compartments where each barrier sits at the allowed position nearest an equal share, and all compartments stay under the limit.

## 8. Work with the designer's file safely

- The working file is often open in Rhino. Check for the lock file `<file>.3dm.rhl` next to it. Never write to the file while the lock file exists.
- While the file is open, deliver the study as a separate `.3dm`. Use the study's own layer paths, so Import merges it into the existing layers.
- When the user closes the file and asks for a write-back, follow `write-back-working-file.md`.

## What cost time

- Diagnostic plots drawn from stale geometry (an earlier version) showed a bump that was not in the model. The designer had to check it in Rhino. Always draw diagnostics from the current source file.
- The designer found each rule of step 5 in a review round. Apply them as defaults, and check them before you show a plan.
- The core position took rounds until candidate positions went on a plan picture for the designer to mark up.

## Not verified

- Bars that are not orthogonal and have no arcs.
- Plans with more than one bend centre.
