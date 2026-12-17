# Site traffic (issue #318)

Site traffic puts cars on the roads of a site model. The designer draws
curves and points in Rhino. The viewer drives on them. The schema and the
fixed-step loop are in [simulation.md](simulation.md). The code is the
site traffic section at the end of `viewer/viewer-core.mjs`, tested by
`tests/traffic.test.mjs` on `tests/scenes/sample-site.json`.

## The Rhino layer convention

Put curves and points on `...::Car Paths::<kind>` layers. The kinds are:

`City Road`, `Site Road`, `Parking`, `Drop-off`, `EM Self-drive`,
`Ambulance`, `Loading`, `Parked`, `Parked Truck`, `Helipad`.

- A curve is a one-way lane in its drawn direction. Draw one curve for
  each direction. Do not use a two-way lane with an offset.
- A point on a lane kind is the stop point of that kind. A point on
  `Parked` is one stall. A point on `Parked Truck` is a parked truck.
  A point on `Helipad` is the pad centre.
- Tune the site in Rhino. Move a curve, then export again.
- An unknown kind stops the export. The error lists the valid names.
  Rename the layer or remove it, then export again.

The Rhino exporter writes each curve and point as one top-level path.
The path `kind` is the layer kind. The points are in feet. A private
export keeps the full layer path. A public export names the layer
`Car Path - <kind>` and keeps the numeric `heading` and `stall` fields.
Car path objects never become elements. The viewer never draws the
paths. It drives on them.

## The network

- A link joins a lane that ends on another curve. A link also joins a
  curve to a lane that starts on it. The tolerance is 8 ft. Snap the
  curves in Rhino. A wide tolerance links opposite lanes.
- Links are smooth cubic turns. Drawn corners turn in an arc.
- A link that turns more than 100 degrees is refused. The turn is
  measured on the lanes, not on a short link curve. This stops U-turns.
- Cars appear only where a lane has nothing feeding its start. Cars
  leave only where a lane leads nowhere, or from a lot aisle.

## Trips and routes

Each car has one trip kind and one shortest route:

- `through`: entry to exit. Minor roads carry a weight, so through
  traffic prefers the main road.
- `drop-off`, `em`, `ambulance`, `delivery`: entry to the stop point of
  the same kind, a dwell, then the exit.
- `parking`: entry to a free stall, a long dwell, then the exit. Some
  stalls start full. Those cars back out and leave.
- `helicopter`: fly in, land on the pad centre, wait, and leave.

A car stops only at the stop point of its own kind. The stop point
projects onto the lane segment, not onto the nearest vertex. At most
3 cars wait before one stop. The queue cap gates the spawn, so a queue
cannot grow without end. Car following is per lane. Merges do not yield.

Set the rates in the file when the defaults do not fit:

```json
"simulation": { "seed": 7, "traffic": {
  "intervals": { "through": 4, "ambulance": 130 },
  "dwells": { "drop-off": 6, "delivery": 30 },
  "queueCap": 3, "maxCars": 80 } }
```

## Special moves

Special moves are short scripted manoeuvres:

- Ambulance: drive in, back into the bay at the stop point, wait with
  flashing lights, then drive out onto the exit curve.
- Delivery truck: unload at the dock, back out in a swing, then leave.
- Parking: stalls sit beside the aisle. The aisle is on the right of
  the drawn stall-row direction. Cars pull in forward. Cars back out
  into the aisle.
- Helicopter: fly in, land on the pad centre, wait, and leave.

A car faces its motion, or backs along it. It never leaves sideways.

## Stall rows from site geometry

`generateStallRows` traces rows along walks and islands:

```js
generateStallRows({
  traces: [{ points, width, side }],  // walk centre line, width, stall side
  pavement: [polygon],                // plan polygons, in feet
  sidewalks: [polygon],
})
```

The spine is the least squares line through the trace points. The row
offsets by half the measured walk width plus half a car. Only stalls
fully on pavement and off sidewalks stay. `stallCompanionPaths` writes
the rows in exporter shape, as `Parked` paths on the same layer path.
Write those rows into a companion `.3dm` file. The designer Imports the
companion file once. Rhino merges layers by full path. Nothing rewrites
the designer file. The companion write in Rhino is not verified here.

## Vehicles

Box cars are the default. Clay colour shows the trip kind. That colour
is a design-system exception: vehicles use hue, the page chrome does not. Click a car
to follow it. Double-click a car for the driver's seat. The header has
Pause/Play and Cars on/off when the file has car paths.

The CC0 Kenney Car Kit models are not in this repository. Do not bundle
them. A page that supplies the models must:

1. Load one model for each trip kind in `KENNEY_HANDOFF.models`.
2. Scale each model per axis to `VEHICLE_SIZES`. The kit is
   toy-proportioned. One scale for all axes makes a sedan 8 ft tall.
3. Merge each model into one instanced mesh.
4. Keep box cars as the fallback, with a console warning.

The viewer page warns on the console and draws box cars. That is the
fallback, not an error.

## Headless checks

Step the simulation with no rendering. Each check has a number. The
results use the `am-sim-stats/1` shape from [simulation.md](simulation.md):

- `exits-only`: cars leave only at network exits or lot aisles.
- `no-stuck`: no car is stuck for more than 30 s.
- `queue-bounded`: stop queues stay at or under the cap over 10 minutes.
- `main-road`: the main road carries more car-seconds than minor roads.
- `heading`: a car faces, or backs along, its motion. Bad steps are 0.

`tests/traffic.test.mjs` runs all five on the sample site for 10
simulated minutes. In the page, `__bim.traffic.get()` returns the cars,
the checks, and the stats. `__bim.debug.frame(t)` steps to time `t`.

## Not verified

- Sites much larger than one campus block.
- Very dense traffic. Car following is per lane. Merges do not yield.
- A live Rhino export of Car Paths layers, and the companion `.3dm`
  write. The exporter logic is unit-tested with stub objects.
- Kenney model loading. The models are not bundled. Box cars ship.
