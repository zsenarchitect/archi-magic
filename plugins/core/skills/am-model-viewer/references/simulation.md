# Simulation foundation (issue #324, steps 1 and 2)

The schema fields, the fixed-step loop, and the shared results shape that
#318 (site traffic), #321 (foot traffic and the efficiency card), #322
(walk-through) and #323 (figures) build on. The walk-through mode (#322),
foot traffic (#321) and entourage figures (#323) are built on this
foundation. Their contracts are in [walkthrough.md](walkthrough.md),
[foot-traffic.md](foot-traffic.md) and [entourage.md](entourage.md). The method and the traps for a
simulated page stay in [recipes/simulated-presentation.md](../recipes/simulated-presentation.md).
This page is the contract. The code is the simulation section at the end of
`viewer/viewer-core.mjs`, tested by `tests/simulation.test.mjs`.

## Schema additions (`am-model-viewer/1`, backward compatible)

Old files with none of these fields load as before. The page renders on
demand for them. No field here is required.

### Element `layer`

One optional string per element: the group the element belongs to, as a
`::`-joined path.

- Rhino private export: the full layer path, for example `Option A::Walls`.
- Rhino public export: the leaf name only, for example `Walls`. A public
  export that holds a full path in `layer` is refused on read-back, the same
  as a full path in `category`.
- Revit export: rooms, areas and departments name the layer. A family
  instance in a room reads `Rooms::<Department>::<Room name>` (the
  department part drops out when the room has none). A room, area or space
  element reads `Rooms::<Department>`, `Areas::<Department>` or
  `Spaces::<Department>`. Any other element with a Department parameter
  reads `Departments::<Department>`. Everything else gets no `layer` field.
- Read it with `elementLayer(el)` (trimmed string or `null`) and group with
  `groupElementsByLayer(elements)` (no layer groups under `""`). The element
  panel shows a Layer row when the element has one.

### Top-level `paths`

One optional list. A path is one polyline (2 or more points) or one point
(1 point), in feet, in the same Z-up frame as the elements:

```json
"paths": [
  { "id": "p1", "kind": "car-path", "name": "Entry", "layer": "Site::Roads",
    "closed": false, "points": [[0, 0, 0], [40, 0, 0], [40, 30, 0]] },
  { "kind": "station", "points": [[12, 8, 0]] }
]
```

- `kind` (non-empty string) and `points` are required. A point is `[x, y]`
  or `[x, y, z]`; a missing z reads as 0. `id`, `name`, `layer` and
  `closed` are optional. `closed: true` needs 3 or more points.
- Unknown keys pass through unchanged, so #318 can add per-path data (for
  example a speed limit) without a schema change. Group with
  `pathsByKind(paths)`.
- Invalid paths are **dropped and counted, never thrown**. One bad path must
  not stop the model from loading. `normalizePaths(data)` returns
  `{ paths, dropped, errors }` with one reason per dropped entry. The page
  logs the count to the console, and `__bim.sim.get().droppedPaths` holds
  it. The build check (`validateData` in `viewer/build.mjs`) rejects only
  the outer shape: `paths` not an array, `simulation` not an object, or an
  element `layer` that is not a string.
- Exporters pass paths through: Rhino `INPUTS["paths"]`, Revit the `PATHS`
  setting at the top of `export_bim_json.py`. A Rhino public export keeps
  `id`, `kind`, `points`, `closed` and a leaf `layer` only; the name and
  every other key drop out. Car Paths layers are the exception: the
  exporter writes them as paths itself, a public export names the layer
  `Car Path - <kind>`, and the numeric `heading` and `stall` fields stay.
  See [site-traffic.md](site-traffic.md).

### Top-level `simulation`

One optional config object. Every field is optional:

```json
"simulation": { "enabled": true, "seed": 7, "step": 0.05, "speed": 2, "startTime": 0 }
```

- A simulation is present when `enabled` is `true`, when the file holds
  at least one valid path, or when it holds a `footTraffic` plan.
  `"enabled": false` always wins. Only then does
  the page run a continuous loop. See `hasSimulation(data)` and
  `simulationConfig(data, overrides)`; page overrides win over file values.
- `seed` is a number or a string. `step` is the fixed step in simulation
  seconds (default 1/30, clamped to 1/240 to 1). `speed` multiplies wall
  time (default 1, clamped to 0 to 100). `startTime` is the clock start in
  simulation seconds (default 0). Bad values fall back to the defaults.
- Exporters pass the config through: Rhino `INPUTS["simulation"]`, Revit
  the `SIMULATION` setting.
- One optional sub-object, `simulation.walkthrough`, holds the walk-through
  config: clear height, door size, chase distance and the layer map. See
  [walkthrough.md](walkthrough.md). The build check rejects only a
  `walkthrough` value that is not an object.
- One optional sub-object, `simulation.footTraffic`, holds the foot-traffic
  operating plan. Its presence switches the loop on, unless
  `"enabled": false` is set in the plan or the simulation. See
  [foot-traffic.md](foot-traffic.md). The build check rejects only a
  `footTraffic` value that is not an object.
- One optional sub-object, `simulation.figures`, holds the entourage
  figure config: height, looks, the full-figure cap and the level of
  detail distances. See [entourage.md](entourage.md). The build check
  rejects only a `figures` value that is not an object.

## Loop mode

- The loop runs only when a simulation is present. Every other file keeps
  the on-demand render, unchanged. In the loop, each animation frame
  advances the clock by the wall gap and renders. Frame gaps also feed the
  adaptive resolution (#319), which then gets steady samples.
- Simulation time moves in **fixed steps** only. Wall time collects in an
  accumulator; whole steps run now, the remainder stays as `alpha` (the
  share of one step, for interpolation). The same seed and the same number
  of steps give the same state on every machine and at every frame rate.
- One wall frame counts at most 0.25 s, so a hidden tab does not jump the
  clock when it returns. When more than 8 steps are owed in one frame, the
  extra whole steps are dropped and counted (`droppedSteps`,
  `droppedTime`), so a slow frame cannot make the next frame slower.
- Randomness comes from `createSeededRng(seed)` (mulberry32): call it for a
  number in [0, 1), or use `.range(a, b)`, `.int(a, b)` (both ends
  included), `.pick(list)`, `.reset(seed)`. Agents must use this source,
  never `Math.random`, or a run cannot be repeated.
- Headless use: `createSimulation({ data, config, onStep, onReset })` has
  no wall clock and no DOM. `onStep` gets `{ time, dt, stepIndex, rng,
  stats, paths }` once per fixed step, with `time` at the start of the
  step. `advance(wallSeconds)` runs the wall path. `frame(t)` is the
  deterministic seek below. `reset()` reseeds and starts over. `get()`
  returns plain data.
- In the page, later steps register agent updates with
  `__bim.sim.onStep(fn)` and `__bim.sim.onReset(fn)`. Site traffic (#318) registers its step here. See
  [site-traffic.md](site-traffic.md).

### Test hooks

- `__bim.debug.frame(t)`: step in whole fixed steps to simulation time
  `t` and render. A `t` behind the clock resets and replays from the start,
  so the same `t` always gives the same state for the same seed. A `t`
  between steps stops at the last whole step at or before `t`. A bad `t`
  (not finite, or before `startTime`) throws. With no simulation present
  it does nothing and returns `enabled: false`. This is the hook the recipe
  verification ladder step 4 asks for.
- `__bim.sim.get()`, `.paths()`, `.frame(t)`, `.step(wallSeconds)`,
  `.freeze(on)`, `.reset()`, `.onStep(fn)`, `.onReset(fn)`, in the
  `get` / `step` / `freeze` shape of [test-hooks.md](test-hooks.md).

## Results shape (`am-sim-stats/1`)

One shape for the #321 efficiency card and the #318 checks, so both read
the same numbers. `createSimStats`, `recordSimEvent`, `addSimCheck` and
`simStatsSnapshot(stats, clock)` build it. The snapshot is plain JSON:

```json
{ "schema": "am-sim-stats/1", "seed": 7, "step": 0.0333, "time": 3600,
  "steps": 108000,
  "counts": { "call": 120, "arrival": 40 },
  "totals": { "distanceFt": 52000 },
  "waits": { "count": 120, "mean": 42.5, "p90": 95, "max": 180 },
  "byGroup": { "nurse": { "counts": { "call": 120 }, "totals": { "distanceFt": 52000 } } },
  "checks": [ { "id": "wait-p90", "label": "Wait p90", "pass": true,
                "value": 95, "limit": 120, "unit": "s" } ] }
```

- `counts` holds events by kind. `totals` holds sums by name. `byGroup`
  repeats both per group (a role for #321, a path kind for #318).
- `recordSimEvent(stats, { kind, group, wait, totals })` records one
  event. `wait` is in seconds. The snapshot reports wait count, mean, p90
  (nearest rank) and max; the values are `null` when no wait is recorded.
  Wait samples are kept up to 10,000 for the p90; count, mean and max stay
  exact past the cap.
- `addSimCheck(stats, { id, label, pass, value, limit, unit })` adds or
  replaces one check line by `id`. Every number on a card must still trace
  to a config value or a cited source (recipe section 2).
- A bad wait, total or check is a programming error and throws. It is
  never silent.

## Scale bounds and degradation

These are design bounds for the steps that add agents. They come from the
pilot evidence in #324 and the recipe, not from a measurement of this
foundation, which has no agents yet. Measure again when agents land.

- **Walkers:** about 150 were shown on the pilot page. CPU cost per frame
  on a synthetic 160 x 64 ft floor (Node 22 and headless Chromium, cloud
  CPU): the simulation step takes 0.3, 0.4 and 1.2-1.5 ms at 150, 300
  and 600 walkers. The page walker update takes 0.3, 0.9 and 1.1 ms. Use
  `advance()` when you do not need the results of `step()`. GPU time and
  frame rate above 150 walkers are not verified.
- **Cars:** a few hundred animated vehicles cost about 1 ms of GPU time in
  the recipe example; pixels and ambient occlusion were the cost. Design
  #318 for tens to a few hundred cars.
- **Step:** 1/30 s by default. At 60 frames a second and speed 1, one step
  runs every second frame. Use a larger step (1/10 s) for slow traffic and
  long runs, a smaller step (1/60 s) only when motion needs it. Agent work
  per step must stay well under the frame budget; the 8-step cap and the
  dropped-step counters show when it does not.
- **Caps:** at most 10,000 paths and 100,000 points per path pass
  normalization; the rest drop and count. Export caps stay as they are
  (5,000 elements, 1,500,000 triangles).
- **Degrade in this order:** first the pixel ratio (adaptive resolution,
  already in the page), then the step rate (a larger step), then agent
  detail (fewer gait or shadow updates), and only then the agent count.
  Never degrade by making time non-deterministic: a degraded run with the
  same seed and step still repeats.
- **Not verified here:** walker or car counts above the pilot numbers, a
  live Revit export of the new layer field (the helpers are unit-tested
  with fakes), and the loop in a real browser tab. The headless tests cover
  the schema, the clock, the seed and the stats shape.
