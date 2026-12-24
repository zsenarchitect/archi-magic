# Foot traffic (issue #321)

People walk on the floor plan surfaces. No path is drawn.
Each role follows a rulebook. One operating plan holds every number.
The page shows an efficiency card, a heat map and a 24 h clock.
The pure logic is the foot-traffic section at the end of
`viewer/viewer-core.mjs`. The tests are `tests/foot-traffic.test.mjs`,
on a synthetic hospital floor. The schema and loop are in
[simulation.md](simulation.md). The walls, minimap and follow camera
are in [walkthrough.md](walkthrough.md). The method and the traps stay
in [recipes/simulated-presentation.md](../recipes/simulated-presentation.md).

## Turn it on

Put the operating plan in the model file. Every field is optional.
An empty object runs the default hospital plan.

```json
"simulation": { "seed": 7, "footTraffic": {
  "label": "Option B, lean nights", "startHour": 14,
  "stations": [[40, 40], [120, 40]],
  "staffing": { "roomsPerNurseDay": 6 },
  "calls": { "perPatientDay": 8 }
} }
```

A page overrides any part of the plan. Objects merge. Arrays replace.
The rulebook text in the page comes from the same numbers.
A new plan reads right with no code change.
The build check rejects only a `footTraffic` value that is not an object.
Bad numbers fall back to the defaults, field by field.

## Surfaces, grid and doors

| Kind | Layer or name holds | Use |
|---|---|---|
| `corridor` | `corridor`, `hallway`, leaf `circulation` | walkable |
| `lobby` | `lobby` | walkable, heat measure |
| `passage` | `passage` | walkable |
| `room` | `room`, `patient`, category `Rooms` | destination |
| `support` | `support`, `station`, `utility`, `office`, `core` | destination |
| `imaging` | `imaging`, `radiology` | destination |
| `mep` | `mep`, `mechanical`, `electrical`, `shaft` | destination |
| `elevator` | `elevator`, `lift` | destination |
| `stair` | `stair` | destination |

Fat-line edges are not floor. `LineSegments2` and `Line2` objects
report `isMesh` true in three.js. They pulled the floor height down
in the pilot, and people sank. The code filters them, and
`LineMaterial`, before it rasterizes. The floor height comes from
the top of the walkable surfaces.

The walkable surfaces rasterize to a 2 ft grid. The grid erodes one
cell, so people keep off walls. A corridor too narrow for erosion
keeps its raw cells. The model flag `grid.eroded` says so.
Routes run by breadth-first search. A diagonal step needs both side
cells walkable. There is no corner cutting. Line of sight then
straightens the route. The sight test reads the source outlines,
not only the grid.

One door per destination comes from geometry. An edge faces the
corridor when a point 3 ft outside its midpoint is walkable.
The door sits at the midpoint of the longest corridor edge.
The walking goal is the walkable cell nearest the door.
When rooms are one zone split by partition strips, the door is
centred between two partition ends that face the corridor.
Each end pairs with its nearest neighbour. It also pairs with the
nearest neighbour in the opposite direction. Nearest-only pairing
loses every other room. Destinations with no door are named in
`model.noDoor` and in the page console. They are not hidden.

Rooms are numbered from the elevator lobby, by walking distance.
Care teams are k-means clusters of the room positions. The seeds sit
at the far ends of the plan. One team covers one wing or segment.
Splitting by room number put all stations in one bend in the pilot.
Config station points win over k-means.
Station points read back from the model come between them.
See [plan-config.md](plan-config.md). Station rooms are tinted.
An HTML tag marks each station in every view.

## Rulebooks and the operating plan

Each person has an agenda of tasks. A task is place, purpose,
minutes and rule number, in priority order. Calls and alarms
interrupt the agenda. The engine is generic. A preset names its
roles, one primary role, a default plan and one agenda list per
role. Hospital, office, school, lab and transit presets ship with
content. See [plan-config.md](plan-config.md).

| Role | Rulebook |
|---|---|
| nurse | handover and bedside report; calls first; med pass; rounding; charting at the team station; breaks off the floor |
| doctor | rounds a patient list, then charts |
| visitor | sees one patient, then leaves by elevator |
| patient | in bed, walks out to the lobby, back to bed |
| support | trays, lab draws, cleans, restocking; therapists, RT and case managers visit rooms by day |
| wheelchair | discharge and imaging trips, one trip at a time by default |

Head counts by hour are `[from, to, count]` ranges.
Nurses come from the room ratio unless a range list is given.
Doctors come from patients per doctor. Defaults carry sources in
code comments: Hendrich 2008, Tzeng 2012, California Title 22,
Tipping 2010, MIL-HDBK-1191, and the pilot rates.

| Default | Value | Source |
|---|---|---|
| Call lights | 6.43 per patient-day | Tzeng 2012 |
| Nurse walking | about 3 mi per 10 h; 38.6% at the station | Hendrich 2008 |
| RN ratio | 1 per 5 rooms by day | California Title 22 |
| Patients per doctor | about 13 | Tipping 2010 |
| Occupancy | about 87% | academic units, issue #321 |
| Monitored beds | about 40% | issue #321 |
| Alarm concentration | 25% of monitored beds give 71% | issue #321 |
| Med window | scheduled time +/- 1 h | CMS window |
| Discharge | about 13 a day on 89 beds, 75% 13:41-17:46 | issue #321 |
| Terminal clean | 40-45 min, before admission | issue #321 |
| Wheelchair trip | 10-20 min, 1 at a time | throughput calibration |
| Elevator wait | 15-55 s, design about 35 s | MIL-HDBK-1191 |

Calibrate throughput, not head count. Four wheelchair trips at once
gave about 6.8 discharges an hour in the pilot. One trip at a time
gave about 2.4 an hour. The research rate is about 2.5 an hour.
Compare rates per hour with the source. Do not compare head counts.

## Dispatch, meds, alarms and discharge

A nurse call goes to the nearest staffed station first.
Distance is walking distance on the grid. A nurse charting at that
station gets up. If that station is empty, the room's own nurse
goes. Then the next station. Then any free nurse. With nobody free,
the own nurse takes it next and the call waits in queue.
The card counts dispatch sources, so the rule can be checked.

Each RN starts a med pass at an own offset in the CMS window.
Med passes do not spike on the hour. Rounding is hourly by day and
2-hourly at night.

Monitor alarms dispatch like calls. They show amber on the minimap
and count on the card. About 40% of beds are monitored. A quarter
of those are alarm-prone. Their weight makes them give 71% of alarms.

A discharge flags its room. The wheelchair takes the patient to the
elevator. Housekeeping does the terminal clean first. It jumps the
support queue. Admission follows, in the evening wave when the
clean ends before it. Admissions arrive by elevator in groups.

## Elevators, clock and heat

Arrivals step out in groups of 2-5, one car at a time.
One waiting person holds for a group, up to 10 min.
Arrivals cross the lobby between the facing banks.
They do not use the corridors behind the banks.
Departures wait at a car door for 15-55 s. Without the wait, the
lobby stops being a hot spot. Measure lobby heat where people stand.

The schedule clock runs at 10x. Dwell runs at 10x too.
Walking is real speed. A fast schedule with real dwell collapsed
room times in the pilot, and nobody was ever inside.
The 10x rule gives a readable share of people inside rooms.
People inside rooms are hidden. They show again at the door.

The 24 h clock has a timeline bar: people on the floor by hour.
Drag the slider to jump. A jump respawns that hour's people already
spread out. Heat and the card start again at the jump.
Day and night change staffing, rounding and the scene light.

Heat is time spent per cell, visible people only.
The colour scale caps at the 98th percentile of nonzero cells.
The heat paints inside the floor layers' own shader. The page uses
`onBeforeCompile`, samples by world x/y, and mixes in before the
colour-space step. It is never a separate plane. The floor layers
use stacked polygon offsets. A heat plane vanished at an angle.
A larger offset drew it over walls and people. In the shader, walls
and people cover the heat by the normal depth test, at every angle.
Category and material colour modes share the floor materials here.
A page with separate display-mode materials must patch each one.
Click the heat bar for heat focus. The floor dims in the same
shader, and people hide. Click again to go back.

## Avoidance

Avoidance is a search zone, not contact pushing.
Each walker looks ahead in a 14 ft fan. Neighbours are predicted
3 s ahead from velocity. The walker tries 11 headings.
The cheapest heading wins: closeness to predicted neighbours, turn
from the goal, keep-right, and wall. A step never leaves the
walkable outlines. The hidden segment from a room centre to its
door cell is the one exception, and the person stays hidden on it.

## Efficiency card and results

The card shows the plan label and:

- nurse miles per 12 h shift, against the benchmark band
- RN room visits per shift, and rooms per RN
- nurse-call wait, average and 90th percentile
- calls made, answered and waiting; alarms the same
- discharges per hour, arrivals, departures, people on the floor
- lobby heat against corridor heat, in seconds per cell

Results use the `am-sim-stats/1` shape from
[simulation.md](simulation.md). Checks cover sampled positions
inside the walkable outlines, lobby heat, and call-wait p90.
The 10x clock with real-speed walking undercounts nurse miles
against the Hendrich band. The card shows that gap. It does not
scale the miles up to hide it.

People wire into the walk-through with `setPeople`. Calls and
alarms wire in with `setCalls`. Follow, minimap dots and call rings
work as in [walkthrough.md](walkthrough.md). A followed nurse stays
followed inside a room. The camera parks at the door. Each person
record also carries `speed` and `distanceFt`, so the entourage gait
phase comes from the ground covered and its amplitude from speed.
See [entourage.md](entourage.md).

## Test hooks

`__bim.footTraffic` holds `get()`, `step(dt)` and `freeze(on)`, in
the shared shape. It also holds `jumpTo(hour)`, `people()`,
`calls()`, `card()`, `heat()`, `rulebook()`, `heatFocus(on)` and
`reset()`. See [test-hooks.md](test-hooks.md).

## Limits and not verified

| Limit | Value |
|---|---|
| Grid cell | 2 ft, eroded one cell |
| Clock rate | 10x schedule and dwell, real walking speed |
| Avoidance fan | 14 ft, 3 s prediction, 11 headings |
| Heat scale | 98th percentile of nonzero cells |
| Walkers | about 150 in the pilot |

Not verified:

- Other floor types. Office, school, lab and transit presets run
  on experience defaults, not measurements.
- Plans with more than one floor. One floor is the design case.
- Frame rate and GPU cost above about 150 walkers. CPU cost is measured;
  see [simulation.md](simulation.md).
- A run in a real browser tab. The headless tests cover the grid,
  doors, rulebooks, dispatch, heat data and the card. They do not
  prove the page feel, the shader cost, or the heat at a low angle.
  The solid-colour check from the recipe still applies by hand:
  fill the heat texture with one colour, pause, and look from a
  low angle. Colour must show inside the building.
- Response times as a sampled long-tail distribution. Waits here
  are emergent from dispatch and queues.
- The plan panel feel in a real browser tab. The panel edits,
  saves and compares plans; see [plan-config.md](plan-config.md).
