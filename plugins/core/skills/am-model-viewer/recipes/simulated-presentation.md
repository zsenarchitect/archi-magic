# Recipe: simulated presentation page (issues #324, #325)

Use this recipe when the user wants a live page that shows a model with life in it: people on a floor plan, traffic on a site, a walk-through, a guided tour or a video. It is the working method and the list of known traps. The schema and loop foundation is in the viewer page; the agents are not. Build on the foundation, and follow these steps.

Status: the viewer in this skill has no ambient occlusion or post-processing yet. The foundation is in: the schema carries an element `layer`, top-level `paths` and a `simulation` config, and the page runs a deterministic fixed-step loop with `debug.frame(t)` when a simulation is present (see `references/simulation.md`). Site traffic (#318) is in (see `references/site-traffic.md`). The walk-through mode (#322) is in: walls, doors, cores, ceiling and door signs from plan surfaces, a minimap, and a smoothed follow camera (see `references/walkthrough.md`). Foot traffic (#321) is in: surface walking, role rulebooks, a configurable operating plan, dispatch, the efficiency card, heat in the floor shader and a 24 h timeline (see `references/foot-traffic.md`). People reach the walk-through through `__bim.walkthrough.setPeople`. Entourage figures (#323) are in: neutral procedural figures rigged in the vertex shader, dressed by role, instanced with a level of detail and the override-pass guard (see `references/entourage.md`).

## 1. Organise the work

- **Use a live review loop.** The designer watches the page and sends short notes, for example "the label is in the wall". Edit, load, look. Do not add review agents or review packages to a loop where a person reviews at a glance.
- **Keep one running list.** Requests often arrive during a task. When one message holds several separate requests, file them first as one epic with one item for each request. Then do them in order.
- **Use subagents only for independent work.** Good examples are web research with cited sources, an asset licence check and a colour palette. Keep all edits to the one page script in the main session.
- **Make small pull requests.** Merge each one with a merge commit. Deploy from a clean checkout of `main`.

## 2. Put the plan in config, not in code

The client team will change the plan. So every number that the team can change goes into one config object, with its source in a comment.

- Examples: head counts by hour as `[from, to, count]` ranges, staff-to-room ratios, call rates, task minutes, station positions as points, and the plan's label.
- A page overrides any part of the default plan. Objects merge. Arrays replace.
- Generate the rule text that the page shows from the same numbers. Then a new plan reads correctly with no code change.
- Write each default with its source. Every number on an efficiency card must trace to a config value or a cited source.
- **Read back each config edit.** A comment pasted into a one-line object can remove a value. That is still valid syntax, so a syntax check does not find it.

## 3. The verification ladder

Each check must be able to fail. Show it failing once on a known-bad input before you trust a pass.

| Step | What to do | Why |
|---|---|---|
| 1. Independent oracle | Test sampled positions (walkers, cars) against the designer's own outlines from the model, not against the simulation's own grid. Ask for at least 99% inside. | The simulation's grid can be wrong in the same way as the simulation. An approximate outline gives an approximate result: do not accept it as evidence. |
| 2. Positive controls | Run the private-data scan and the syntax check once on a known-bad file. | A check that never fails proves nothing. This is how the `node --check` trap below was found. |
| 3. Behaviour metrics | Compare rates with the source: events per hour, waits (mean and 90th percentile), distance per shift, where people gather. | A count that looks right can give the wrong behaviour. Compare rates per hour with the source, not the number of people on screen. |
| 4. Deterministic stepping | Give the page a debug hook, for example `debug.frame(t)`, that draws one frame at time `t`. Step tour shots and motion phases by hand. | A background tab throttles animation frames. Free-running captures are not repeatable. |
| 5. Render hooks for short-lived artefacts | Count what each render pass draws with a `scene.onBeforeRender` hook, for 10 frames. | Some artefacts show only with moving content. A screenshot of a moving crowd is not a reliable test. A count is. |
| 6. Side views for motion | Judge a walk cycle from the side, at four phases. | A chase camera behind the figure hides knee and arm errors. |
| 7. Live state | After each deploy, hash the files at the public URL. Compare them with the merged commit. Check that a retired file returns 404. Open the live page. | A merged pull request is not a deployed page. |

## 4. Known traps

### Rendering

- **An ambient-occlusion pass renders rigged meshes without the rig.** GTAO (three.js `GTAOPass`) draws the scene again with its own normal material through `renderOverride`. That material does not know the vertex-shader rig. So the AO buffer holds each figure in its rest pose, and a still "ghost" shows behind each walker.
  - Fix: wrap the pass's `renderOverride` and hide the rigged meshes for that pass only. Shadows still come from the rigged depth material.
  - Rule: any pass that renders with an override material (AO, outlines, picking, depth pre-pass) must apply the same vertex deformation, or leave the deformed meshes out.
  - Check: count the figure meshes that are visible in each pass (step 5 of the ladder). Expect 0 in the AO normal pass.
- **Sprites under an orthographic camera.** A sprite with `sizeAttenuation: false` is sized in world units under an orthographic (plan) camera, so it becomes very small. A canvas texture can also show dark boxes around the text. Use HTML labels that you project each frame. They stay sharp and keep their size in plan and in perspective.
- **Signs on walls.** A camera-facing sprite cuts into the wall at an angle. Use a flat sign mounted on the corridor face of the wall.
- **Do not put a ground overlay on its own plane.** This applies to a heat map, a focus veil, a zone tint and a selection highlight on the floor.
  - A large `polygonOffset` on the overlay plane (for example -8) stops the flicker at a distance. But at an angle it draws the overlay in front of wall bases, feet and tinted floors.
  - A small offset (-1 or -2) and a small lift (about 0.1 ft) is also not safe. When the floor layers are stacked with their own polygon offsets (here down to -15 / -63), the overlay disappears at most angles. Polygon offset is `factor x depth slope` plus `units x smallest depth step`. Looking straight down, the slope is near 0. At an angle, the factor part is worth many feet at overview distance, so the floor layers move in front of the overlay.
  - Fix: paint the overlay inside the floor material. Use `onBeforeCompile`, sample the overlay texture by world x and y, and mix it in before the colour-space step. Patch the materials of every display mode too, because each mode has its own material objects. Walls and people then cover the overlay by the normal depth test, at every angle. The other fix is to stack the floor layers by render order, not by depth offsets.
  - Check: fill the overlay texture with one solid colour (for example magenta) and pause the simulation. Look at the floor from a low angle. If no magenta shows inside the building, the overlay is hidden.
- **Edge lines can count as floor.** `LineSegments2` objects have `isMesh` true. Filter `isLineSegments2`, `isLine2` and `LineMaterial` before you sample surfaces. Take the floor height from the top of the surfaces.
- **Ambient occlusion at eye level.** Site-scale AO shows as grain on interior walls. Turn it off while the camera is at eye level.

### Geometry and pairing

- **Nearest-only pairing leaves every other item out.** Doors were placed between partition ends that face a corridor. When each end paired only with its nearest neighbour, evenly spaced ends paired off two by two, and every other room got no door. Pair each end with its nearest neighbour and also with the nearest end in the opposite direction.
  - Spacing was not the cause: 83 of 89 partition ends had a neighbour 8 to 22 ft away. With the fix, numbered rooms went from 57 to 74.
  - Known limit: a room next to a core, at the end of a partition run, still gets no door. Count the rooms with no door and show the list to the designer.
- **Check what a layer holds before you use it.** A layer with "room" in its name held the partitions. The rooms were one zone surface.
- **Check a morph before you plan it.** Two exported poses can have the same vertex count and a different vertex order. Compare edge lengths between the two meshes before you plan to morph one into the other.
- **Check an asset before you build on it.** Read the GLB JSON for `skins` and `animations`. "The figures are rigged" was not true.

### Motion and camera

- **Do not fake a walk by mirroring.** A mirrored pose (negative scale) flips the normals, so the light jumps each step, and it reads as a flip-book.
- **Keep the modelled normals.** Normals recomputed on a non-indexed triangle list give flat shading.
- **Ease by elapsed time.** A fixed share per frame drags at a low frame rate. Use `k = 1 - (1 - k60) ** (dt * 60)`, where `k60` is the share for one 60 Hz frame.
- **Turn the heading by angle.** A vector lerp passes through zero on a U-turn and flips the camera. Ease the angle the short way round, and cap the turn rate.
- **Hide people near an eye-level camera.** Do not draw people within about 3 ft of the camera.
- **Pick small things by distance to the ray.** People are a few pixels wide. Pick the nearest one within about 18 px, not by mesh raycast.

### Elevators and lobbies (issue #325)

Real elevator behaviour made the lobby read right. A random wait time did not. Do not use a random wait as a stand-in for the elevators.

- **Model the cars.** Give each car a capacity, a position and a state (idle, moving, doors open, doors closed). Put the values in the config (section 2). Mark any example value as an example. Take real values from the project's elevator design or a cited source.
- **Model the doors.** Give each car a door open time and a door close time. A car that arrives does not take people at once. A car that leaves does not wait for a late person.
- **Let people arrive in groups.** People reach a lobby in groups, for example after a shift change or a lift trip from another floor. Do not send them one by one at a steady rate. Take the group size and the gap between groups from the source of the plan.
- **Check against a design wait time.** The elevator design has a wait time or an interval to meet. Put that value in the config with its source. Measure the wait of each simulated person. Compare the mean and the 90th percentile with the design value (ladder step 3).
- **Check the lobby crowd.** A random wait gives the wrong crowd. Compare how many people stand in the lobby at the busiest time with the source.

### Tooling and release

- **`node --check` is not an ES module check.** `node --check file.js` does not parse a browser ES module as a module. Use `node --input-type=module --check < file.js`. For a script inside an HTML page, copy the script body to a `.mjs` file and check that.
- **Merged is not deployed.** Hash the files at the public URL and compare them with the merged commit (ladder step 7). Better: let the hosting deploy `main`, or let the merge step start the deploy and the hash check.

### Performance (issue #319)

Note: the viewer in this skill has no AO. This is guidance for project pages that add it. The viewer measures GPU time with a timer query already (see "Adaptive resolution" in `SKILL.md`).

- **Measure with timer queries, not the frame rate.** A throttled browser pane drew about one frame every 2 s, so frame counts and `requestAnimationFrame` gaps measured the throttle. `gl.finish()` timing was also wrong. Wrap one frame in an `EXT_disjoint_timer_query_webgl2` query. It gives GPU milliseconds that throttling does not change. Ignore a result when `gl.getParameter(ext.GPU_DISJOINT_EXT)` is true. Repeat each setup twice: single runs varied by 2 times. Safari has no timer query: use frame gaps there.
- **Example result** (integrated laptop GPU, 1,309 x 1,244 CSS px, pixel ratio 1.5, soft shadows, AO, anti-aliasing, a few hundred animated vehicles): 28.5 ms before. 20.6 ms with half-resolution AO. 12.0 ms at pixel ratio 1. 9.6 ms at pixel ratio 1 with half-resolution AO. 5.4 ms with no anti-aliasing (jagged). The vehicles and their shadows cost about 1 ms. AO and the pixel count were the cost. Measure your own page: these numbers are one machine.
- **Render AO at half resolution.** Call `ao.setSize(w * pr / 2, h * pr / 2)` after each composer resize, with `w` and `h` in CSS pixels and `pr` the pixel ratio. AO is soft, so the loss is small.
- **Do not allocate in the animation loop.** One new `Vector3` for each object on each frame caused garbage-collection stutter. Make the temporary vectors, matrices and colours once, outside the loop. Reuse them. Check: record a performance profile for 10 s and look for a saw-tooth in the memory line.
- **Time-ease the camera.** See "Ease by elapsed time" under "Motion and camera". It applies to the orbit damping and to any follow camera.

## 5. Rigged walking figures (issue #323, built in the viewer)

Use this when the page shows people as static figures with no skeleton. `SkinnedMesh` does not instance, so do the rig in the vertex shader. The viewer ships this pattern; its contract is `references/entourage.md`. This section stays as the method for a project page.

1. **Start from neutral figures.** Assign roles in data, so any figure can take any role. Offer the generic path first. A ready-made avatar library can tie roles to one look, and a team can reject it for that.
2. **Rig at load.** Measure the joints on each mesh as a share of its height.
   - Legs: assign by side (+1 or -1 from the lateral position). Fade the leg weight over the hips. Add a shin weight below the knee.
   - Arms: below the armpit, each arm is its own connected piece of the mesh. The largest piece is the body. Measure the shoulder and elbow pivots on the mesh.
3. **Give each instance a gait attribute.** The phase comes from the ground covered. The amplitude comes from the speed.
4. **Deform in the vertex shader.** Rotate the shin about the knee, then the leg about the hip. Swing the arms against the legs. Lift the body a little at mid-stance. Typical ranges: thigh about +/- 23 degrees, knee 6 to 60 degrees with the peak in the swing.
5. **Use the same deformation in every material that draws the figure.** That is the colour material and the shadow depth material. Hide the figures in every other override pass (see "An ambient-occlusion pass renders rigged meshes without the rig").
6. **Dress by role with vertex colours.** Split each mesh by height bands and connected pieces. Keep one palette for each role. Share the position, normal and rig buffers between the variants, so only the colours cost memory.
7. **Choose role colours by hue distance.** Keep the interface accent colour for the interface only. Note: the viewer in this skill uses grays only (`design/DESIGN-SYSTEM.md`). Role colours need an exception from the maintainer.
8. **Check from the side at four phases** (ladder step 6), and count the figures in each render pass (ladder step 5).

## 6. Acceptance checks

- A new floor or building type can be set up from this recipe alone.
- At least 99% of sampled positions are inside the designer's outlines.
- The hashes of the live files match the merged commit.
- The console shows no errors.
- Each number on the efficiency card traces to a config value or a cited source.
