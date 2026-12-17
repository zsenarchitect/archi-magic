# Factory / Industrial (工厂 / 工业)

- Id: `factory-industrial`
- Set: core (one of the core 30)
- Aliases: factory, industrial building, plant, manufacturing
- Occupancy tendency (IBC): F-1, F-2. F-1 or F-2. High hazard quantities move to H.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- What process, and what hazards (fire, dust, chemicals)?
- Clean production (food, drug, electronics)?
- Crane or heavy equipment loads?

## Must-have spaces

- production area on a line layout
- raw material and finished goods stores
- quality laboratory
- maintenance workshop
- utilities: compressed air, boiler, power, wastewater
- office and research support
- staff changing and dining
- loading and hazardous-material store

## Circulation

- Streams: materials; workers; forklifts or automated vehicles; visitors
- Entrance hierarchy: staff entrance; visitor and office entrance; material docks

Material flow runs raw in, production, finished out, in a U or straight through. People split from forklift and automated-vehicle routes. Visitors and offices stop at an access boundary to production. Process layout against product layout sets the grid and the expansion direction.

## Separation

- **hazard**: Flammable, toxic, and dust zones split by fire and explosion zoning.
- **clean-production**: Food, drug, and electronics production uses cleanroom gradients with gowning airlocks for people and materials.
- **noise-vibration**: Noise and vibration sources split from offices and quality labs. Wastewater and exhaust sit downwind and isolated.

## Scale variants

- **small**: Light industrial or flex space: production, storage, and office in one divisible unit.
- **medium**: Single-plant factory with stores, utilities, and offices.
- **large**: Heavy or process industry: zoned buildings linked by pipe racks, utilities as a system. Process flow and safety distances drive the site plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: 12 to 24 m (typical range)
- Notes: Light production clear height is typically 5.5 to 9 m; crane halls run higher. Long-span grid with crane beam loads. Floor load, equipment foundations, and vibration isolation strengthen locally.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- F-1 or F-2, H when hazard quantities pass thresholds
- dust explosion and hazardous storage
- worker health: ventilation, noise, light
- large-floor egress distance
- environmental permits often constrain the site more than building code

## Checks (question, then failure signal)

- `factory-industrial-material-reverse-flow` (pattern: clean-dirty)
  - Ask: Do raw and finished goods share one dock and route with no split?
  - Fail signal: They share; reverse-flow signal.
- `factory-industrial-pedestrian-forklift` (pattern: three-stream-separation)
  - Ask: Do pedestrian paths cross forklift routes with no rails or signals?
  - Fail signal: They cross.
- `factory-industrial-cleanroom-airlock` (pattern: controlled-boundary-buffer)
  - Ask: Do clean-zone people and material entries have gowning airlocks?
  - Fail signal: They have none.
- `factory-industrial-hazmat-distance` (pattern: invisible-plans)
  - Ask: Does the hazardous store keep distance and separation from dense work areas?
  - Fail signal: Distance or separation is short.
- `factory-industrial-expansion-direction` (pattern: scale-is-logic)
  - Ask: Can the line extend in the expansion direction?
  - Fail signal: Expansion is blocked.
- `factory-industrial-utility-maintenance-route` (pattern: service-spine)
  - Ask: Does utility maintenance pass through clean or production zones?
  - Fail signal: It passes through.
