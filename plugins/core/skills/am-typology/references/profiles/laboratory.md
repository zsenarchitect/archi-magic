# Laboratory (实验室)

- Id: `laboratory`
- Set: core (one of the core 30)
- Aliases: lab, research laboratory, wet lab
- Occupancy tendency (IBC): B. B as the base. Chemical quantities past thresholds move to H. Biosafety levels grade separately.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Wet, dry, or both? Which hazards?
- Biosafety level or cleanroom class?
- Chemical quantities against control-area limits?

## Must-have spaces

- laboratory space, wet and dry
- fume hood group
- instrument rooms
- write-up offices outside the lab
- chemical and gas storage
- waste holding
- decontamination and sterilization
- cold rooms and ultra-low freezers
- receiving and gas-cylinder area
- safety showers and eyewash

## Circulation

- Streams: researchers; materials in; waste out
- Entrance hierarchy: staff entrance to write-up zone; receiving and gas entrance; controlled lab entries by hazard

People: write-up, gowning or PPE, lab. Materials: receiving, storage, lab, waste out; the waste route avoids offices. Generic open labs repeat a module around a shared support core. Biosafety, cleanroom, and animal facilities form controlled groups.

## Separation

- **hazard-grading**: Chemical, biological (BSL-1 to 4), radiation, and laser hazards each carry containment logic: exhaust, negative pressure, airlocks, sterilized exit.
- **write-up-split**: Write-up and food stay physically outside the lab, split by a door. This is the floor line.
- **pressure**: Labs tend negative to corridors. Cleanrooms reverse: positive-pressure gradients.

## Scale variants

- **small**: Teaching or quality lab: one room with a fume-hood wall, compressed support.
- **medium**: Open lab with support core and shared instrument rooms.
- **large**: Research complex: open labs, support cores, interstitial service level, exhaust shafts as a system. Exhaust volume, floor height, and module change drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 4.5 to 5.5 m (typical range)
- Grid: varies; see notes
- Notes: Lab module width is typically 3.2 to 3.4 m: two bench rows plus aisle. Ducts and exhaust fill the ceiling zone. Control floor vibration for microscopes and precision instruments. Make the grid divide the module.
- Range strength: spot-checked. University laboratory guidelines: floor-to-floor 14 ft 8 in minimum, 16 ft preferred, planning module 10 ft 8 in (3.25 m); WBDG module about 10 ft 6 in.

## Code watch points

- B base, H when chemical quantities pass thresholds
- control areas: chemical limits inside a fire compartment
- exhaust and make-up air energy
- eyewash and shower reach
- accessible benches

## Checks (question, then failure signal)

- `laboratory-write-up-in-lab` (pattern: clean-dirty)
  - Ask: Are write-up or food inside the laboratory zone?
  - Fail signal: They are.
- `laboratory-hood-at-door` (pattern: invisible-plans)
  - Ask: Do fume hoods sit at doors or high-traffic paths?
  - Fail signal: They sit there; performance signal.
- `laboratory-waste-route` (pattern: clean-dirty)
  - Ask: Do waste or gas cylinders pass offices or public areas?
  - Fail signal: They pass.
- `laboratory-bsl-airlock` (pattern: controlled-boundary-buffer)
  - Ask: Does a biosafety zone have airlock entry and a sterilized exit path?
  - Fail signal: It has none.
- `laboratory-exhaust-shaft-reserve` (pattern: service-spine)
  - Ask: Is exhaust shaft space reserved to the roof?
  - Fail signal: No reserve; retrofit fails.
- `laboratory-chemical-control-area` (pattern: threshold-flips-occupancy)
  - Ask: Does chemical storage match fire-compartment control-area limits?
  - Fail signal: Over-limit mixed storage.
