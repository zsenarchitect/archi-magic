# Apartment / Multifamily (公寓 / 多户住宅)

- Id: `apartment-multifamily`
- Set: core (one of the core 30)
- Aliases: multifamily, apartment building, residential tower, condominium
- Occupancy tendency (IBC): R-2. Multifamily housing is R-2.
- Separation intensity: medium
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- How many units, and is a lift required?
- Is there retail or parking in the same building?
- What share of units must be accessible?

## Must-have spaces

- dwelling units with living, bedrooms, kitchen, bathrooms, storage, balcony
- corridor, stair, and lift core
- lobby with mail and parcels
- amenity space
- management and maintenance
- refuse and recycling
- parking and bicycle storage
- plant rooms

## Circulation

- Streams: residents; visitors and deliveries; service, refuse, and moves
- Entrance hierarchy: resident lobby with access control; service entrance; parking entrance

Public street, semi-private lobby, corridor, then the unit: the gradient tightens step by step. Forms: double-loaded corridor, point tower core, walk-up, townhouse entries. Refuse, moves, and repairs use a service lift or set hours.

## Separation

- **unit-to-unit**: Fire and sound separation between units is the core separation. Unit doors to the corridor are fire doors.
- **noise**: Amenity noise splits from bedrooms.
- **mixed parts**: Parking and retail split from housing by fire, with independent egress.

## Scale variants

- **small**: Walk-up, roughly 4 to 20 units. One stair. Through-units and daylight come first.
- **medium**: Corridor building with one core, amenity, and a refuse room.
- **large**: High-rise or large complex. Several cores; corridor length hits egress limits. Unit module repetition sets structure and riser efficiency.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 2.9 to 3.2 m (typical range)
- Grid: varies; see notes
- Notes: Align columns or shear walls with unit partitions. Stack kitchens and bathrooms on wet walls. A transfer level over a podium is a cost and risk point.
- Range strength: spot-checked. Residential floor-to-floor 9.5-10.5 ft in public floor-height guides.

## Code watch points

- R-2 sprinklers, corridor fire rating, smoke and CO alarms in units
- accessible unit share and an accessible route end to end
- bedroom daylight, ventilation, and emergency escape by jurisdiction

## Checks (question, then failure signal)

- `apartment-multifamily-corridor-dead-end` (pattern: public-private-gradient)
  - Ask: Do corridor dead ends and egress distances stay in limit?
  - Fail signal: They exceed the limit.
- `apartment-multifamily-bedroom-noise-source` (pattern: invisible-plans)
  - Ask: Do bedrooms touch lift shafts, refuse chutes, or the gym?
  - Fail signal: They touch; noise failure.
- `apartment-multifamily-wet-wall-stack` (pattern: service-spine)
  - Ask: Do kitchens and bathrooms stack floor over floor?
  - Fail signal: Offsets force pipes through the ceiling of the unit below.
- `apartment-multifamily-parcel-access` (pattern: controlled-boundary-buffer)
  - Ask: Can visitors or couriers reach unit floors with no control?
  - Fail signal: They can; security fails.
- `apartment-multifamily-refuse-through-lobby` (pattern: front-back-of-house)
  - Ask: Does the refuse route pass through the lobby?
  - Fail signal: It does.
