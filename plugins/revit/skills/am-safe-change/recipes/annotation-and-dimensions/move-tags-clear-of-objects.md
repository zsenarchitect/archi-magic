# Recipe: move tags clear of objects

Use the eight steps in [am-safe-change](../../SKILL.md). This guidance comes from one field observation; qualify behavior for the tag family and Revit version in a rolled back probe first.

1. Read each tag's host, view, leader state, head, leader end and bounding box. Read the view level and room boundary. Set the Z used for room lookup from the view level; a stored head Z of zero can give a false outside result on an upper level.
2. Keep a leaderless room tag head inside its host. A leader end must also be inside the spatial element. Revit may report `Head position of the tag with no leader could not be located outside of the host element.` or `The point is located outside of the spatial element.` If the tag is wider than the room, use an approved leader or smaller type.
3. If switching off a leader, regenerate and read the head and box centre again. Move using the measured difference, regenerate and measure the residual. Repeat within the plan tolerance; stop if it does not converge. Do not assume an old head offset remains valid.
4. Plan outside Revit, preview the moves and obtain approval. Prove overlap checks on a known bad position in a rolled back dry run. Verify the head and count return to baseline. Include walls and other relevant obstacles or report the gap.
5. Run the approved dry run and compare actual heads, bounds and overlap counts to the plan in each view. Check exactly one door tag per door per intended view; report missing or duplicate tags. Inspect exported views before reporting clean. Stop on an unexplained mismatch. Use the normal Keep/Discard and verification steps for the real change.
