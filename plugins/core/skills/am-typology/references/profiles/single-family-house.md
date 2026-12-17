# Single-Family House (独栋住宅)

- Id: `single-family-house`
- Set: core (one of the core 30)
- Aliases: house, detached house, villa, residence
- Occupancy tendency (IBC): R-3. R-3, or the residential code (IRC) where it applies.
- Separation intensity: low
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Who lives there, and for how long (aging in place)?
- Is a home office or guest suite part of the program?
- Attached garage or detached?

## Must-have spaces

- living space
- kitchen and dining
- bedroom group with a primary suite
- bathrooms
- laundry
- storage
- garage or parking
- entry transition (hall or mudroom)
- outdoor space

## Circulation

- Streams: household daily route; guest route; service route from garage to kitchen
- Entrance hierarchy: main entrance; garage and mudroom entrance; garden doors

Public living and dining, semi-private family space, private bedrooms. The guest toilet stays out of the bedroom zone. The garage-to-mudroom-to-kitchen service line splits from the guest line. Stair position decides the floor split.

## Separation

- **noise**: Bedrooms split from living space and the garage.
- **smell and fire**: Kitchen and bathroom exhaust out. Garage splits from living space by fire and carbon monoxide.
- **privacy**: Primary bedroom splits from children and guest rooms in sound and sight.

## Scale variants

- **small**: Open plan, one bathroom, stacked functions. Storage is the scarce resource.
- **medium**: Clear public and private zones, a guest toilet, a mudroom.
- **large**: Function rooms multiply: study, gym, guest suite, second living room. Risk shifts to long routes, idle rooms, and energy use.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 2.7 to 3.2 m (typical range)
- Grid: varies; see notes
- Notes: Clear height is typically 2.4 to 3.0 m. Timber or masonry bearing walls use a small module; open spans need beams. Roof form decides attic and basement use.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- R-3 or IRC: bedroom escape windows, smoke and CO alarms, stair geometry
- garage separation
- accessibility is often not mandatory; a ground-floor bedroom with a full bathroom and wide doors is the aging-in-place reserve

## Checks (question, then failure signal)

- `single-family-house-guest-through-bedrooms` (pattern: public-private-gradient)
  - Ask: Must guests cross the bedroom zone to reach a toilet?
  - Fail signal: They must.
- `single-family-house-bedroom-door-sightline` (pattern: public-private-gradient)
  - Ask: Does a bedroom door open to a direct view from living or dining?
  - Fail signal: It does; privacy signal.
- `single-family-house-service-crosses-living` (pattern: front-back-of-house)
  - Ask: Does the grocery route from car to kitchen cross the living room?
  - Fail signal: It does.
- `single-family-house-bedroom-escape` (pattern: threshold-flips-occupancy)
  - Ask: Does every bedroom have escape and daylight?
  - Fail signal: A bedroom has no window.
- `single-family-house-storage-places` (pattern: scale-is-logic)
  - Ask: Is storage present at the entry, bedrooms, and cleaning points?
  - Fail signal: It is missing; daily friction follows.
