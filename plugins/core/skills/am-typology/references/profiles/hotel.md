# Hotel (酒店)

- Id: `hotel`
- Set: core (one of the core 30)
- Aliases: resort, motel, lodging
- Occupancy tendency (IBC): R-1. Guest rooms are R-1. Banquet and restaurant parts are A-2, retail is M.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Select-service or full-service?
- Banquet and conference share?
- Laundry on site or outsourced?

## Must-have spaces

- guest room floors on a repeating module
- lobby and front desk
- restaurant, bar, banquet and meeting rooms
- fitness and pool
- back of house: kitchen, laundry and linen, receiving dock
- staff changing and dining
- engineering plant
- administration, luggage, and concierge

## Circulation

- Streams: guests; banquet guests; staff and service
- Entrance hierarchy: guest main entrance; banquet entrance of its own; staff and receiving entrance at the back

Guest and service systems run apart: guest lifts and corridors against service lifts and back corridors. Linen, food carts, and refuse do not pass guest areas. A central core with double-loaded corridors is the common room floor; each floor keeps a housekeeping pantry.

## Separation

- **front-back**: Front and back of house is the governing separation.
- **clean-dirty**: Laundry splits soiled in from clean out. The kitchen splits raw from cooked and clean dishes from returns.
- **noise-smell**: Banquet, plant, and laundry split from guest rooms. Kitchen exhaust does not enter guest-room fresh air.

## Scale variants

- **small**: Select-service or boutique. Back of house compresses, laundry outsources, one food outlet. A service lift may share by time, but the linen route still avoids the lobby.
- **medium**: Full-service with banquet rooms and a service core.
- **large**: Resort or convention hotel. Several restaurants and banquet halls; back of house is typically about a fifth of area, by positioning. Back-of-house efficiency is operating cost.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3 to 3.4 m (typical range)
- Grid: varies; see notes
- Notes: Guest floors run 3.0 to 3.4 m; lobby and banquet levels run far higher. Make the grid divide the room bay, typically 3.6 to 4.2 m. Stack bathroom risers. A transfer level sits between podium and tower.
- Range strength: spot-checked. Hotel guest floors 10-11 ft floor to floor in public floor-height guides.

## Code watch points

- R-1 corridor fire rating and full sprinklers
- accessible room share and accessible banquet space
- kitchen hood suppression and pool rules
- high-rise set where it applies

## Checks (question, then failure signal)

- `hotel-linen-through-lobby` (pattern: clean-dirty)
  - Ask: Do linen or refuse routes pass the lobby or guest lifts?
  - Fail signal: They do.
- `hotel-banquet-crossing` (pattern: front-back-of-house)
  - Ask: Do banquet guests, resident guests, and kitchen service cross?
  - Fail signal: They cross.
- `hotel-service-lift-distance` (pattern: service-spine)
  - Ask: Is the service lift far from the farthest room, with no floor pantry?
  - Fail signal: Pantry missing or distance long; operating failure.
- `hotel-room-noise-source` (pattern: invisible-plans)
  - Ask: Do guest rooms touch lift shafts, plant, or the banquet ceiling?
  - Fail signal: They touch; noise signal.
- `hotel-dock-vs-arrival` (pattern: three-stream-separation)
  - Ask: Does the receiving dock share the guest arrival drive?
  - Fail signal: It shares.
