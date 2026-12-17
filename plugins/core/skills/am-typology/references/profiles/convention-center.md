# Convention Center (会展中心)

- Id: `convention-center`
- Set: appendix (outside the core 30; lookup and check work the same)
- Aliases: exhibition center, conference center, expo center
- Occupancy tendency (IBC): A-3, A-2. Exhibition and meeting A-3, banquet A-2.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Exhibition, conference, banquet, or all three?
- Simultaneous separate events?
- Truck dock count for move-in peaks?

## Must-have spaces

- exhibition halls, long span and divisible
- meeting room groups
- banquet hall
- registration and pre-function lobby
- banquet-scale kitchen
- dock group with truck access
- storage for tables, chairs, and exhibit gear
- administration and operations
- parking

## Circulation

- Streams: attendees; exhibitors and freight; banquet service
- Entrance hierarchy: attendee entrance and registration; exhibitor and dock entrances; service entrances

Attendee flow (registration, pre-function, meeting or hall) and exhibit flow (dock to hall freight doors) are two systems. When a hall divides for simultaneous events, each part keeps its own entrance, toilets, and service. Banquet service uses service corridors and does not cross pre-function space.

## Separation

- **public-service**: Attendees against freight and service.
- **event-zoning**: Simultaneous events split by security and ticketing.
- **acoustic**: Exhibition and banquet noise isolate from meeting rooms; operable-wall sound rating is the key construction. Kitchen smell and refuse stay in the back zone.

## Scale variants

- **small**: Conference centre: meeting rooms and banquet stacked, exhibition absent or in a multi-use hall.
- **medium**: Exhibition hall plus meeting group and banquet kitchen.
- **large**: Exhibition centre: halls in a row, dock system, truck marshalling yard. Divisibility and move-in and move-out logistics peaks drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: 18 to 30 m (typical range)
- Notes: Exhibition clear height is typically 8 to 12 m on a wide grid, or column-free. Floor load is high for exhibits and forklifts. Meeting levels use ordinary height. Operable walls need track load and a storage pocket.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-3 exhibition and meeting, A-2 banquet
- very large occupant load with exits spread around hall perimeters
- accessible route end to end
- temporary booth power and fire management under operations rules

## Checks (question, then failure signal)

- `convention-center-freight-door-dock` (pattern: large-object-route)
  - Ask: Do hall freight doors align with docks, with truck routes clear of the attendee plaza?
  - Fail signal: Trucks cross the plaza.
- `convention-center-divided-hall-independence` (pattern: after-hours-zoning)
  - Ask: Does each divided hall keep independent egress, toilets, and entrance?
  - Fail signal: A part depends on the neighbour hall.
- `convention-center-meeting-acoustics` (pattern: invisible-plans)
  - Ask: Do meeting rooms isolate from exhibition and banquet noise?
  - Fail signal: Operable walls carry no sound rating.
- `convention-center-registration-queue` (pattern: peak-not-average)
  - Ask: Does the registration queue block main-entrance egress?
  - Fail signal: It blocks.
- `convention-center-banquet-service-route` (pattern: front-back-of-house)
  - Ask: Does banquet service avoid pre-function space?
  - Fail signal: It crosses pre-function space.
- `convention-center-storage-adjacency` (pattern: service-spine)
  - Ask: Do table, chair, and exhibit stores sit next to the halls they serve?
  - Fail signal: Storage is remote; operating failure.
