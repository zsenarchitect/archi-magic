# Walk-through from plan surfaces (issue #322)

The plan model holds flat surfaces only. This mode builds the eye-level
model from those surfaces: walls, doors, cores, a ceiling and door signs.
It also gives a minimap and a follow camera that does not jump.
The pure logic is the walk-through section at the end of
`viewer/viewer-core.mjs`. The tests are `tests/walkthrough.test.mjs`, on a
synthetic plan. The schema and loop it builds on are in
[simulation.md](simulation.md).

## Input: what counts as a plan surface

One flat element is one plan surface. The kind comes from the config layer
map first. Then the layer leaf, the category and the name decide.

| Kind | Name or layer holds | Walls |
|---|---|---|
| `room` | `room`, category `Rooms` or `Spaces`, layer `Rooms::...` | outline |
| `corridor` | `corridor`, `hallway`, leaf `circulation` | none |
| `core` | `core`, `shaft` | outline |
| `elevator` | `elevator`, `lift` | outline, steel door pair |
| `stair` | `stair` | outline, door, two flights |
| `exterior` | `exterior` with `wall`, `outline`, `envelope` or `footprint` | outline |
| `partition` | `partition`, or a layer called `room walls` | centerline |

Check what a layer holds before you use it as rooms. In the pilot, the
patient rooms were one zone surface. The per-room quads on a "room walls"
layer were the partitions. A zone surface with no room name is not a room.
Map its layer in the config when it does hold rooms.

Partition lines also come from `paths`. Use kind `partition`, with the line
points in feet. A thin partition element (1.5 ft wide or less) reads as its
centerline. A wide partition surface is a zone, not a line.

## Config

Put the config in the model file. Every field is optional.

```json
"simulation": { "seed": 7, "walkthrough": {
  "clearHeight": 12, "floorToFloor": 15, "wallThickness": 0.42,
  "doorWidth": 3, "doorHead": 7.5, "elevatorDoorWidth": 3.5,
  "chaseDistance": 8, "cellSize": 1,
  "layers": { "room": ["Zone A"], "corridor": ["Circulation"] }
} }
```

| Limit | Default | Rule |
|---|---|---|
| Wall thickness | 5 in | two faces, a top, end caps as door jambs |
| Clear height | 12 ft | ceiling height above the floor surface |
| Floor to floor | 15 ft | two stair flights rise this much |
| Door width and head | 3 ft, 7.5 ft | gap plus a head piece above |
| Elevator door pair | 3.5 ft wide, 7 ft high | lobby face only |
| Chase distance | 8 ft | steps back only over walkable cells |
| Park distance | 4 ft | camera at the door while the person is in a room |
| Turn rate cap | 1.6 rad/s | heading eases the short way round |
| Pick radius | 18 px | nearest person to the ray at their distance |
| Hide radius | 3 ft | people this close to an eye-level camera are not drawn |
| Supersample cap | 1.6x | eye-level pixel ratio with GPU headroom |

Bad config values fall back to the defaults, field by field. The build
check rejects only a `simulation.walkthrough` value that is not an object.

## Walls, doors, cores and ceiling

Every outline edge of a room, core, elevator, stair or exterior surface
becomes a wall once. A shared edge of two rooms merges into one wall.
Both rooms stay named as its sources. Partial overlaps and crossings split
at the joint first. Corridor surfaces make no walls. Partition lines
become walls too.

Walls, ceiling and signs show only at eye level: follow mode, a tour
eye-level shot and the eye-level still.
The model views keep the flat plan, unchanged.

Each room gets one door. The door sits on the longest corridor-facing
edge. A sample along the edge steps out of the room. The sample faces a
corridor when the stepped point lies in a corridor surface. The door is a
gap in the wall, with a head piece from 7.5 ft to the ceiling. A room
with no corridor-facing edge gets no door. The page names it in the
console and in `__bim.walkthrough.get().noDoorRooms`. It is not hidden.

Room fronts can also come from partition ends. This is for a plan where
the rooms are one zone surface. Each partition end that faces a corridor
pairs with its nearest neighbour. It also pairs with the nearest neighbour
in the opposite direction. Nearest-only pairing pairs evenly spaced ends
two by two. Every other room then gets no door. That was a live-review
bug. Do not simplify the pairing. A pair across a core or across the
corridor makes no front. A room next to a core, at the end of a partition
run, can still get no door. Count those rooms and show the list.

Elevators are solid shafts. A pair of sliding steel panels sits on the
lobby face only. Shaft faces toward a corridor behind the bank stay plain
walls, with no opening. The simulation drives the doors. They open in
1.2 s, hold 4 to 7 s, and close in 1.2 s. Then the car is away 15 to
40 s. Hold and away come from the seeded source, per cycle. The same
simulation time gives the same door state.

Stairs get a door on the corridor-facing edge. Inside, two flights of
steps rise one floor-to-floor. The flight shape comes from the surface
bounds. A stair that is not a rectangle gets a bounds-shaped flight.

The ceiling is the floor surfaces lifted to the clear height. The
exterior footprint is not a floor, so it makes no ceiling. No wall or
ceiling shadow runs. Shadow maps stay off in the page. Generated walls
and the ceiling neither cast nor receive a shadow. Shadows darkened
everything in the pilot.

## Door signs

The room number or name sits over each door. The sign is a flat plane on
the corridor face of the wall. It is not a sprite. A camera-facing sprite
cuts into the wall at an angle. The corridor-side normal is the mean of
the walkable directions around the door.

The page also draws an HTML tag at the sign center. It projects the tag
each frame. HTML tags stay sharp and keep their size in plan and in
perspective. A `sizeAttenuation: false` sprite is sized in world units
under an orthographic camera. It shrank to about 0.2 ft in the pilot. Its
canvas texture also showed black boxes around the text. The tag hides
when the camera is behind the wall. In plan, from above, it reads again.

## People, minimap and picking

Foot traffic (#321) moves people and supplies them through the page
API. Entourage figures (#323) draw them. Call the API from a
simulation step, or by hand in the console. See
[foot-traffic.md](foot-traffic.md) and [entourage.md](entourage.md).

```js
__bim.walkthrough.setPeople([
  { id: 'n1', role: 'nurse', pos: [30, 24, 0], heading: 0 },
]);
__bim.walkthrough.setCalls([{ id: 'c1', pos: [10, 12, 0] }]);
__bim.walkthrough.follow('n1');
```

`pos` is the feet, in feet, in the model frame. `heading` is the plan
angle from +X toward +Y, in radians. The page draws a rigged figure
per person, dressed by role, with a level of detail by distance and
count. See [entourage.md](entourage.md). A person with `hidden: true` is
inside a room: no figure is drawn, but follow still parks at the door.
People within 3 ft of an eye-level camera (walk or follow) are not
drawn. The tour camera walked through people in the lobby in the pilot.
Calls take a `kind`: `call` rings red, `alarm` rings amber.

The minimap sits in the right column while following. It shows corridors
and walls from above, north up. People are role-coloured dots. Nurse
calls are rings. The camera position and its field-of-view cone show the
view direction. One layout projects walls, people and the cone, so the
cone matches the view by construction. Click a dot to follow that person.
Role colour is the one hue exception in the viewer. A gray role dot does
not read at minimap size. The interface itself stays gray.

Click a person in the view to follow them. People are a few pixels wide.
The pick takes the person nearest the ray, within about 18 px at their
distance. It does not raycast the figure mesh. In plan, the pixel scale
comes from the parallel view height.

## Follow camera that does not jump

Press F, click **follow**, or click a person. Press Esc to stop. The old
camera comes back.

- Ease the camera pose and target toward the wanted pose. The easing uses
  elapsed time, so it does not follow the frame rate.
- Ease the heading by angle, the short way round. A vector lerp passes
  through zero on a U-turn. It flips the camera.
- Cap the turn rate for people, at 1.6 rad/s.
- Step the chase camera back only over walkable cells. Walkable cells are
  corridor cells and door thresholds. At a corridor end or in a bend, the
  camera takes the nearest walkable cell with a clear line to the person.
- Keep following while the person is inside a room. The camera parks at
  the door, on the corridor side, and looks at the person.

Camera jumps in the pilot came from three causes at once: steering
heading changes, wall clearance changing in steps, and follow stopping
when the person entered a room. Each cause has a rule above.

For a capture from a fixed angle, override the aim for one frame. Hide
the generated walls only for the capture.

```js
__bim.walkthrough.debugAim({ pos: [10, 26, 5.5], target: [10, 20, 4], hideWalls: true });
__bim.walkthrough.debugAim(null);
```

## Image quality at eye level

The renderer already runs with antialias on. That is MSAA on the default
framebuffer. The sample count is the browser and GPU choice. It is not a
page setting, so the page cannot ask for 8x.

There is no post-processing composer in the page. So there is no SMAA
pass after an output pass. There is also no site-scale ambient occlusion
to turn off while following. The offline page embeds only the three.js
core module. The SMAA and ambient-occlusion passes live in three.js
addons. Add them only with a plan for the offline build. Site-scale
ambient occlusion at eye level was grain on the walls in the pilot. Turn
it off while following, in any page that adds it.

What the page does instead is adaptive supersampling. It measures GPU
time with a timer query, as in the adaptive resolution. With headroom,
the eye-level pixel ratio rises above the device ratio, up to 1.6x on a
1x display. When frames get slow, it drops back to the adaptive ratio.
Read the state with `__bim.walkthrough.get().quality`.

The heat map in #321 paints inside the floor shader. It is not a
separate plane with a polygon offset. A heat plane vanished at an
angle, and a larger offset drew it over walls and feet. The full rule
is in [foot-traffic.md](foot-traffic.md) and the recipe. This mode
draws no heat layer.

## Test hooks

`__bim.walkthrough` holds `get()`, `step(dt)` and `freeze(on)`, in the
shared shape. It also holds `follow(id)`, `stop()`, `setPeople(list)`,
`people()`, `setCalls(list)`, `calls()`, `pick(x, y)`, `minimap()`,
`model()` and `debugAim(aim)`. `get()` returns plain data: whether the
mode is available, the followed person, the parked state, the camera pose,
wall and minimap visibility, counts, rooms with no door, and the quality
state. See [test-hooks.md](test-hooks.md).

## Not verified

- A follow run in a real browser, over a full route with U-turns. The
  headless tests cover the wall, door, camera and minimap logic. They do
  not prove the page feel.
- Curved walls drawn as arcs. Outline edges here are polylines. A curved
  wall stays as its polyline segments.
- Multi-storey stairs and stacked floors. One floor is the design case.
  Surfaces at other heights keep their own wall base and ceiling.
- Mobile performance. The minimap and signs add DOM work per frame while
  following.
- Memory at pilot scale. The pilot held about 45 MB of JS heap with 107
  signs and 33 figure variants. This mode was not measured at that scale.
