# Plan config panel, presets and station read-back (issue #324)

The client team edits the operating plan in the page.
No config file edit is needed in the meeting.
The pure logic is the plan section at the end of
`viewer/viewer-core.mjs`.
The tests are `tests/plan-presets.test.mjs` and
`tests/test_station_paths.py`.
Foot traffic itself is in [foot-traffic.md](foot-traffic.md).

## Edit the plan in the side panel

Open **plan config** in the foot-traffic section.
The fields are the plan name, the preset, staffing ratios,
occupancy, the call rate, rooms per team, the start hour and
the station points.
One edit rebuilds the simulation at the same clock hour.
The efficiency card, heat map, timeline and rulebook update at once.
Bad numbers clamp to sane bounds.
An unreadable station line drops and the panel says so.
Nothing is hidden.

Station points in the panel are one `x, y` per line, in feet.
An empty station box means model points or auto stations.
See station read-back below.

## Save a named plan

Type a name and click **save plan**.
Plans save in browser storage on this machine.
They do not write back into the model file.
A corrupt store reads as empty.
It never stops the page.

## Compare two plans

Pick plan A and plan B.
Each side is the current plan or a saved plan.
Click **compare**.
Both plans run headless for the same simulated time.
The table shows the two efficiency cards side by side, with deltas.
Heat buttons swap the heat map between plan A, plan B and live.
The live simulation does not change.

## Presets

The engine is generic.
A preset names its roles, one primary role, a default plan and
one agenda list per role.
The primary role answers calls.
All presets use the same rulebook and config shape.

| Preset | Roles | Primary |
|---|---|---|
| hospital | nurse, doctor, visitor, patient, support, wheelchair | nurse |
| office | worker, visitor, support | worker |
| school | teacher, student, support | teacher |
| lab | researcher, technician, visitor | researcher |
| transit | staff, passenger, support | staff |

Hospital numbers carry researched sources.
See the source table in [foot-traffic.md](foot-traffic.md).
Office, school, lab and transit numbers are experience defaults.
Counts, ratios and task minutes are starting points.
A client team edits them in the panel.
The rulebook in the page says so, per preset.
No citation is invented for them.

Set a preset in the file or in the panel:

```json
"simulation": { "footTraffic": { "preset": "office" } }
```

A preset switch in the panel starts from that preset default plan.
The plan name the user typed stays.
File values merge over the preset default plan.
One edited number wins over the default.

Agenda places are `station`, `room`, `rooms`, `lobby`,
`support` and `elevator`.
A `rooms` step visits the assigned rooms in turn.
An `elevator` step with `leave` ends that person.
The staffing counts respawn the role, so flow continues.
Transit passengers use this: wait, platform, depart.

## Read stations and teams back from the model

Put point objects on a `Stations` layer in Rhino.
Use `Stations::<team>` to name the care team.
The object name is the station label.
The exporter writes each point as a path:

```json
"paths": [
  { "kind": "station", "name": "West station", "team": "Team West",
    "points": [[20, 40, 0]] }
]
```

Move the point in the model.
The next publish uses the new place.
Rooms join the nearest station team by walking distance.
The round trip closes.

Precedence is fixed:

1. Station points in the plan config win.
2. Station points read back from the model come next.
3. K-means care teams are the fallback.

A public export keeps the point and drops the words.
No station name or team name survives a public export.
Revit files carry the same path shape through the exporter
`PATHS` setting.
A live Revit station export is not verified.

## Test hooks

`__bim.plan` holds `get()`, `step(dt)`, `freeze(on)`,
`edit(key, value)`, `apply(config)`, `save(name)`, `list()`
and `compare()`.
See [test-hooks.md](test-hooks.md).

## Limits and not verified

| Limit | Value |
|---|---|
| Compare run | 120 step seconds per plan, same seed and hour |
| Saved plans | browser storage on this machine only |
| Preset numbers | experience defaults outside hospital |

Not verified:

- The panel feel in a real browser tab.
  Field layout and compare timing need a human look.
- Preset numbers against a real office, school, lab or hall.
  They are starting points, not measurements.
- A live Rhino or Revit station export.
  The Rhino exporter is unit-tested with fakes.
  Revit carries the path shape only.
