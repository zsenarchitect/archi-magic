# Office (办公楼)

- Id: `office`
- Set: core (one of the core 30)
- Aliases: office building, workplace, headquarters
- Occupancy tendency (IBC): B. Office is B. High-rise rules add a full second layer.
- Separation intensity: medium
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Single tenant or many tenants?
- Low-rise or high-rise?
- How much meeting and focus space against open desks?

## Must-have spaces

- office floors, open and enclosed
- core with lifts, toilets, and risers
- lobby
- meeting and collaboration space
- pantry and rest space
- IT and server rooms
- building management and service space
- parking and bicycle storage
- loading dock in a large building

## Circulation

- Streams: visitors; staff; service and deliveries
- Entrance hierarchy: main lobby; service and dock entrance; parking entrance

Public lobby, controlled lift lobby, then the floor. Visitors and staff split at the access line. A central core gives two-sided depth; an offset core gives one-sided or atrium floors. Stair positions set the rentable depth.

## Separation

- **public-secure**: The access-control line is the boundary.
- **acoustic**: Meeting and phone rooms grade away from focus space.
- **tenant**: Tenants split by fire and security. Server and archive loads split from ordinary office load.

## Scale variants

- **small**: One core. Stairs serve daily use and egress together.
- **medium**: One or two cores with a service lift and a dock.
- **large**: High-rise or campus. Lift zoning by low, mid, and high bands, or destination dispatch. The problem becomes vertical capacity and core-to-floor ratio.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3.8 to 4.3 m (typical range)
- Grid: 7.5 to 9 m (typical range)
- Notes: Ceiling clear height is typically 2.7 to 3.0 m. Make the grid divide the facade module (about 1.5 m). Window-to-core depth, typically 9 to 15 m, sets daylight and desk layout.
- Range strength: spot-checked. Office floor-to-floor 12.5-14 ft and a common 30 ft (9.1 m) bay in public guides.

## Code watch points

- B occupancy; high-rise triggers smoke control, fire lift, and emergency power
- accessible workstations, meeting rooms, and toilets
- egress travel distance and dead-end corridor limits shape floor splits

## Checks (question, then failure signal)

- `office-dead-end-floor` (pattern: public-private-gradient)
  - Ask: Does the core position make any work area a dead end?
  - Fail signal: It does.
- `office-dock-through-lobby` (pattern: front-back-of-house)
  - Ask: Do deliveries or the freight lift pass through the main lobby in a large building?
  - Fail signal: They do.
- `office-lift-peak` (pattern: peak-not-average)
  - Ask: Does lift zoning match floor headcount at the morning peak?
  - Fail signal: Queues spill into the lobby.
- `office-acoustic-buffer` (pattern: invisible-plans)
  - Ask: Do dense meeting areas sit against focus areas with no acoustic buffer?
  - Fail signal: They do; complaint risk.
- `office-tenant-egress` (pattern: after-hours-zoning)
  - Ask: Does each tenant keep independent egress after a floor split?
  - Fail signal: Egress depends on the neighbour tenant.
