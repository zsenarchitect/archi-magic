# Townhouse (联排住宅)

- Id: `townhouse`
- Set: core (one of the core 30)
- Aliases: rowhouse, row house, terraced house, townhome
- Occupancy tendency (IBC): R-3. Townhouses are typically R-3 or under the residential code. Stacked flats over parking can move toward R-2.
- Separation intensity: medium
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- How many units share party walls?
- Garage in the unit, or shared parking?
- How many stories, and which rooms need egress windows?

## Must-have spaces

- entry with coat and storage space
- living room and kitchen
- bedrooms
- bathrooms stacked on one wet wall
- stair
- laundry
- storage
- garage or parking space
- private outdoor space
- mechanical space

## Circulation

- Streams: household members moving between floors; guests at the entry level; cars and service at the garage
- Entrance hierarchy: front door from street or court; garage door; rear door to private outdoor space

The plan is narrow, so the section does the work: public rooms low, private rooms high, stair and wet rooms stacked. Solve the stair, the wet stack, and daylight to the middle of the plan before room sizes.

## Separation

- **party-wall**: Party walls separate fire and sound between units. Penetrations break both.
- **privacy-gradient**: Guest rooms sit low; bedrooms sit high and away from the entry.
- **garage**: Garage air and fire split from living space.

## Scale variants

- **small**: Small two-story unit: one wet wall, stair along the party wall, rooms front and back.
- **medium**: Three-story unit: garage and entry low, living in the middle, bedrooms high. The stair run sets the width.
- **large**: Terraced block: end units gain side light; middle units depend on front and back. Shared courts and parking need their own rules.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 2.7 to 3.2 m (typical range)
- Grid: varies; see notes
- Notes: Unit width is typically 4.8 to 7.9 m. Floor to floor is typically 2.7 to 3.2 m. The stair, the wet stack, and the party-wall structure repeat unit to unit; variety comes from the section, not the grid.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- R-3 or residential-code tendency
- party-wall fire separation
- egress windows in bedrooms
- garage-to-house separation
- sprinklers and alarms by jurisdiction

## Checks (question, then failure signal)

- `townhouse-stair-width` (pattern: public-private-gradient)
  - Ask: Does the stair eat the width and block daylight to the middle rooms?
  - Fail signal: Middle rooms are dark and borrowed-light only.
- `townhouse-wet-stack` (pattern: service-spine)
  - Ask: Do bathrooms and kitchen stack on one wet wall?
  - Fail signal: Wet rooms scatter; plumbing crosses the unit.
- `townhouse-party-wall-penetrations` (pattern: invisible-plans)
  - Ask: Do pipes, ducts, or sockets penetrate the party wall?
  - Fail signal: Fire and sound separation is broken.
- `townhouse-garage-air` (pattern: clean-dirty)
  - Ask: Can garage air reach living space through the connecting door or floor?
  - Fail signal: Fumes enter the house.
- `townhouse-bedroom-egress` (pattern: threshold-flips-occupancy)
  - Ask: Does every bedroom have an egress window or door?
  - Fail signal: A bedroom has no second way out.
- `townhouse-privacy-gradient` (pattern: public-private-gradient)
  - Ask: Must guests pass bedrooms to reach living space or a toilet?
  - Fail signal: The privacy gradient is inverted.
