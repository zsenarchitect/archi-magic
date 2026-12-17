# Gym (健身房)

- Id: `gym`
- Set: core (one of the core 30)
- Aliases: fitness center, fitness centre, health club, workout gym
- Occupancy tendency (IBC): A-3. Exercise rooms are typically A-3. Pool, childcare, and cafe parts carry their own groups.
- Separation intensity: medium-high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Wet areas: pool, sauna, steam?
- Staffed hours only, or 24-hour unstaffed access?
- Class studios, childcare, or cafe inside?

## Must-have spaces

- controlled entry and reception
- cardio zone
- weights zone
- class studio
- locker rooms with showers
- toilets
- staff and trainer room
- equipment storage
- first aid point
- mechanical room for ventilation and humidity
- pool and wet zone by program

## Circulation

- Streams: members in dry shoes; members barefoot in wet zones; class groups at changeover; staff cleaning and maintenance
- Entrance hierarchy: member entrance with access control; staff entrance; after-hours locked zone boundary

Members flow entry, locker, exercise zone, locker, exit. The locker room is the hinge between street clothes and exercise, and between dry and wet. Class changeover is a pulse: one class leaves as the next arrives.

## Separation

- **wet-dry**: Wet barefoot routes and dry shoe routes do not cross. Pool air stays out of dry zones.
- **noise-vibration**: Dropped weights and class music split from neighbours below and beside.
- **privacy-security**: Locker privacy, controlled entry, and after-hours lock-off work as one system.

## Scale variants

- **small**: Boutique studio: one room, time-shared classes. Entry, lockers, and toilets compress to the minimum.
- **medium**: Full gym: cardio, weights, and studio zones replicate by equipment type. Locker capacity at peak drives the plan.
- **large**: Large club: pool, courts, childcare, and cafe join. Each part needs its own zone, hours, and lock-off line.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3.6 to 6 m (typical range)
- Grid: 7.5 to 12 m (typical range)
- Notes: Exercise clear height is typically 3 to 5 m, more for courts and climbing. Weights zones need floor load and vibration control beyond office floors. Humidity control sizes the mechanical plant in wet zones.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-3 tendency for exercise rooms
- pool and wet-area health rules
- occupant load and egress by equipment layout
- accessible equipment, lockers, and showers
- ventilation rates for exercise and pool air

## Checks (question, then failure signal)

- `gym-wet-dry-crossing` (pattern: clean-dirty)
  - Ask: Do wet barefoot routes cross dry shoe routes?
  - Fail signal: They cross.
- `gym-weights-vibration` (pattern: invisible-plans)
  - Ask: Do dropped weights sit over or beside noise-sensitive rooms with no isolation?
  - Fail signal: Impact noise reaches neighbours.
- `gym-locker-peak` (pattern: peak-not-average)
  - Ask: Does locker capacity fail at the evening peak?
  - Fail signal: Members queue for lockers and showers.
- `gym-class-pulse` (pattern: peak-not-average)
  - Ask: Does class changeover block the entry or the locker doors?
  - Fail signal: The pulse blocks circulation.
- `gym-after-hours-lockoff` (pattern: after-hours-zoning)
  - Ask: Can the open zone lock off with its own egress and toilets at unstaffed hours?
  - Fail signal: The whole building must stay open.
- `gym-pool-air` (pattern: invisible-plans)
  - Ask: Does pool air reach dry zones or the structure?
  - Fail signal: Humid air spreads past the wet zone.
