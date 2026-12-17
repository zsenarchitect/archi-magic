# Airport Terminal (机场航站楼)

- Id: `airport-terminal`
- Set: core (one of the core 30)
- Aliases: terminal, airport, concourse
- Occupancy tendency (IBC): A-3, B, M. Waiting areas are A-3 with B and M mixed in. Aviation security zoning sits on top of occupancy.
- Separation intensity: extreme
- Scale sensitivity: extreme

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Domestic only, or international with border control?
- Hub with transfers, or origin-and-destination only?
- How many aircraft gates drive the concourse?

## Must-have spaces

- processor: check-in, security screening, baggage claim, border control
- concourse with holdrooms and gates
- retail and food airside
- baggage handling system (BHS)
- apron and jet bridges
- curb, parking, and rail landside
- airline and airport back-of-house
- cargo (often separate)

## Circulation

- Streams: departing passengers; arriving passengers; transfer passengers; staff; baggage; goods
- Entrance hierarchy: landside curb (departures and arrivals apart); staff and service entrances; airside gates

Landside (public) to airside or sterile zone is one controlled, one-way boundary at security. Departures often sit above arrivals. Forms: linear, pier, satellite by people mover or tunnel, midfield.

## Separation

- **public-secure**: The security line is the boundary. Its completeness is the core of aviation security.
- **sterile splits**: Inside the sterile zone, international and domestic, arriving and departing, split again.
- **baggage**: Screened and unscreened baggage stay apart, the baggage form of clean and dirty.

## Scale variants

- **small**: One-level linear terminal. Departures and arrivals share a level, split by partitions and time.
- **medium**: Pier concourses with level separation and a full baggage system below.
- **large**: Hub with satellites. Transfer passengers stay airside. Aircraft parking geometry drives the plan, not floor area.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 5 to 7 m (typical range)
- Grid: varies; see notes
- Notes: Long-span roof, tens of metres. Baggage conveyors and service layers drive floor height. Keep columns clear of check-in islands, screening lanes, and claim carousels.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-3 waiting with very large occupant load
- egress and smoke control at terminal scale
- accessible route end to end, including gates and baggage
- aviation security rules with the same weight as fire rules

## Checks (question, then failure signal)

- `airport-terminal-uncontrolled-crossing` (pattern: three-stream-separation)
  - Ask: Is every landside-to-airside crossing controlled?
  - Fail signal: An uncontrolled door or corridor exists.
- `airport-terminal-arrivals-into-sterile` (pattern: three-stream-separation)
  - Ask: Can arriving passengers walk into the departures sterile zone by mistake?
  - Fail signal: They can.
- `airport-terminal-baggage-vs-passengers` (pattern: service-spine)
  - Ask: Does the baggage system cross passenger areas in section?
  - Fail signal: Carousels or conveyors cut through holdrooms.
- `airport-terminal-curb-mixing` (pattern: peak-not-average)
  - Ask: Are curb vehicles, pedestrians, departures, and arrivals split by level or segment?
  - Fail signal: They mix with no split.
- `airport-terminal-transfer-back-landside` (pattern: peak-not-average)
  - Ask: Must transfer passengers go back landside and screen again at a hub?
  - Fail signal: They must; the layout fails its hub role.
