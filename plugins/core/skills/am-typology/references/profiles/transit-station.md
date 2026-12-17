# Transit Station (交通枢纽站)

- Id: `transit-station`
- Set: core (one of the core 30)
- Aliases: station, metro station, subway station, rail station, bus station
- Occupancy tendency (IBC): A-3. A-3 waiting with B and M support. Track areas carry their own rule set.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Surface, elevated, or underground?
- Transfer between lines or modes?
- Retail inside the paid area?

## Must-have spaces

- concourse: tickets, screening, waiting
- platforms
- transfer passages
- retail support
- operations and equipment rooms
- staff back areas
- surface interchange: bus, taxi, parking, bicycles
- accessible vertical core with lifts

## Circulation

- Streams: passengers in and out; transfer passengers; staff and equipment
- Entrance hierarchy: street entrances; interchange entrances; staff and equipment entrances

Passenger flow: street entrance, concourse across the fare gate (paid against unpaid), platform. Transfers stay inside and do not return to street. In and out flows collide at stair and escalator mouths; size those nodes for the peak. Staff and equipment routes stay in back areas.

## Separation

- **paid-unpaid**: The fare gate is the boundary.
- **track-public**: Track zone splits from public zone by platform doors or edge marking.
- **plant-fire**: Equipment, substation, and ventilation rooms split by fire. Noise and vibration split from buildings above in a transit-oriented development.

## Scale variants

- **small**: Bus or light-rail stop: platform, shelter, tickets. Circulation is the street.
- **medium**: Single-line station with concourse and retail.
- **large**: Metro transfer or rail hub: several lines and levels, retail at scale, links to city underground space. Transfer distance, peak flow, and underground egress and smoke exhaust drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Concourse and platform clear height is typically 4 to 6 m, more underground with service layers. Keep columns clear of platform waiting and the train envelope. Underground structure, waterproofing, and construction method set the section.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-3 waiting with mixed support
- underground egress, smoke exhaust, and emergency lighting under specialist rules (NFPA 130 concept level)
- accessible route end to end with lift redundancy; one failed lift must not cut the route
- screening and blast rules by jurisdiction

## Checks (question, then failure signal)

- `transit-station-transfer-inside` (pattern: peak-not-average)
  - Ask: Can passengers transfer without exiting and re-entering?
  - Fail signal: They must exit and re-enter.
- `transit-station-stair-mouth-collision` (pattern: peak-not-average)
  - Ask: Do stair and escalator mouths collide with platform waiting areas?
  - Fail signal: They overlap.
- `transit-station-lift-redundancy` (pattern: public-private-gradient)
  - Ask: Does the accessible route depend on a single lift?
  - Fail signal: It does; single point of failure.
- `transit-station-paid-area-egress` (pattern: peak-not-average)
  - Ask: Do paid-area exits spread in more than one direction?
  - Fail signal: Egress depends on one direction.
- `transit-station-interchange-crossing` (pattern: three-stream-separation)
  - Ask: Do bus, taxi, and pedestrian routes cross with no control at the surface?
  - Fail signal: They cross.
- `transit-station-retail-blocking` (pattern: front-back-of-house)
  - Ask: Does retail block main passenger paths?
  - Fail signal: It blocks.
