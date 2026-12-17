# Nursing Home (护理院)

- Id: `nursing-home`
- Set: core (one of the core 30)
- Aliases: skilled nursing facility, SNF, nursing facility, care home
- Occupancy tendency (IBC): I-2. Skilled nursing with residents who cannot self-evacuate is I-2. Lighter care levels sit in the senior-living appendix profile.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Skilled nursing beds, or lighter assisted care?
- Can residents self-evacuate?
- Secured memory-care households inside?

## Must-have spaces

- resident rooms with private bathrooms
- household living and dining for a small resident group
- nursing station
- medication and treatment rooms
- rehabilitation gym
- kitchen with clean and soiled sides
- laundry with clean and soiled sides
- staff changing and break rooms
- family visiting space
- ambulance access
- discreet holding room

## Circulation

- Streams: residents on short daily routes; care staff with medication and linen; visitors through reception; clean goods in, soiled goods out; deceased leaving discreetly
- Entrance hierarchy: main entrance with reception control; ambulance entrance; service entrance for kitchen, laundry, and waste

Residents live in households, not wards: a small group shares living and dining near their rooms. Care, food, and laundry serve the household from behind. Clean and soiled routes never cross, and the deceased never pass dining or lobby.

## Separation

- **household-institution**: Household rooms feel domestic; institutional service stays behind them.
- **clean-soiled**: Clean linen, food, and medication split from soiled linen, waste, and the deceased.
- **memory-care**: Secured households loop with no dead ends and controlled exits.
- **infection**: Isolation capacity and hand-hygiene points sit inside each household.

## Scale variants

- **small**: Small home: one household, domestic scale, shared living room.
- **medium**: Several households share therapy, kitchen, and laundry. Household size stays small; the building grows by copying households.
- **large**: Large campus: short-stay rehabilitation and long-stay households split. Central services grow, household logic does not change.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3 to 3.6 m (typical range)
- Grid: 6 to 9 m (typical range)
- Notes: Residential floors run typically 3.0 to 3.6 m floor to floor. Corridors run wider than apartments for beds and two wheelchairs, typically 1.8 to 2.4 m. A bed lift, not only a passenger lift, sizes the core.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- I-2 tendency for skilled nursing
- defend-in-place egress and smoke compartments
- licensing rules for rooms, ratios, and areas
- full accessibility and fall prevention
- infection-control requirements

## Checks (question, then failure signal)

- `nursing-home-ward-scale` (pattern: scale-is-logic)
  - Ask: Is the resident group a ward, not a household?
  - Fail signal: Too many residents share one living space.
- `nursing-home-clean-soiled-crossing` (pattern: clean-dirty)
  - Ask: Do clean and soiled routes cross?
  - Fail signal: They cross.
- `nursing-home-station-distance` (pattern: service-spine)
  - Ask: Is the farthest room close to and visible from the nursing station?
  - Fail signal: Distance and blind corners slow care.
- `nursing-home-soiled-lobby` (pattern: clean-dirty)
  - Ask: Do soiled goods or the deceased pass dining or the lobby?
  - Fail signal: They pass through public space.
- `nursing-home-memory-loop` (pattern: public-private-gradient)
  - Ask: Does memory care loop with no dead ends and controlled exits?
  - Fail signal: Dead ends or open exits exist.
- `nursing-home-room-bath-daylight` (pattern: public-private-gradient)
  - Ask: Does every resident room have a private bathroom and daylight?
  - Fail signal: Rooms share bathrooms or lack windows.
