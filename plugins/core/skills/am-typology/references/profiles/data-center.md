# Data Center (数据中心)

- Id: `data-center`
- Set: core (one of the core 30)
- Aliases: datacenter, server farm, colo, colocation
- Occupancy tendency (IBC): B, S. Occupancy rulings vary by place: B or S tendency, with battery and generator areas as special zones.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Edge, enterprise, colo, or hyperscale?
- Redundancy level (concurrently maintainable or fault tolerant)?
- Power capacity and cooling method?

## Must-have spaces

- data halls (white space): cabinet rows, cold and hot aisles
- gray space: switchgear, UPS and batteries, generators, cooling plant
- meet-me room for carrier fiber
- network operations center (NOC)
- security mantrap
- loading, staging, and burn-in
- office support
- outdoor generator, fuel, and cooling yard

## Circulation

- Streams: operations staff; customers and visitors; equipment deliveries
- Entrance hierarchy: site gate; lobby with mantrap; loading dock; customer entrance apart from operations

People enter by security layers: site gate, lobby mantrap, data-hall access control; visitors, customers, and operations grade apart. Equipment runs dock, staging for unpacking and dust removal, data hall. Cardboard does not enter the hall. Maintenance inside gray space without entering white space is the better pattern.

## Separation

- **white-gray**: White space (IT) splits from gray space (power and cooling).
- **redundancy**: A and B power and cooling paths isolate physically. Tier language grades this from concurrently maintainable to fault tolerant.
- **fire-security**: Batteries and fuel split by fire. Hot-aisle containment splits air. Halls have no windows.

## Scale variants

- **small**: Edge or enterprise room: one hall, compressed gray space, low redundancy.
- **medium**: Colo building with several halls and a meet-me room.
- **large**: Hyperscale campus: halls phase in, gray area can match or exceed white area, campus power and water intakes. Power capacity, heat path, and no-shutdown expansion drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Data-hall clear height is typically 3.7 to 5.5 m; high-density halls run taller, with raised floor or overhead busway and tray layers. Floor load is high for cabinets, batteries, and UPS. Align the grid with cabinet rows and aisles. Size the dock-to-hall route for the largest equipment.
- Range strength: spot-checked. Data-center design guide: data-hall clear height 12-18 ft typical, 14-16 ft preferred for airflow and overhead services.

## Code watch points

- occupancy ruling varies; confirm locally
- fire system choice weighs gas suppression against pre-action sprinklers
- battery thermal runaway
- generator emissions, noise permits, and fuel storage
- accessible support areas

## Checks (question, then failure signal)

- `data-center-ab-single-point` (pattern: service-spine)
  - Ask: Do A and B power or cooling paths share a room or route as a single point of failure?
  - Fail signal: They share; redundancy fails.
- `data-center-staging-outside-hall` (pattern: clean-dirty)
  - Ask: Is unpacking staging outside the data hall?
  - Fail signal: Cardboard enters the hall.
- `data-center-equipment-route` (pattern: large-object-route)
  - Ask: Does the largest equipment pass every door, turn, and floor load from dock to place?
  - Fail signal: One bottleneck is smaller than the equipment.
- `data-center-visitor-vs-gray` (pattern: three-stream-separation)
  - Ask: Do visitor or customer routes cross operations gray space?
  - Fail signal: They cross; security signal.
- `data-center-generator-separation` (pattern: invisible-plans)
  - Ask: Do generators and fuel keep fire separation and a refuelling route?
  - Fail signal: Separation or route is short.
- `data-center-phased-expansion` (pattern: scale-is-logic)
  - Ask: Can expansion connect with no shutdown at the stated redundancy level?
  - Fail signal: Connection needs a shutdown.
