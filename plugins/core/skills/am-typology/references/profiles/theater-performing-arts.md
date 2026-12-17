# Theater / Performing Arts (剧场 / 演艺)

- Id: `theater-performing-arts`
- Set: core (one of the core 30)
- Aliases: theatre, theater, concert hall, opera house, performing arts center
- Occupancy tendency (IBC): A-1. A-1 for fixed-seat assembly with a stage.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Black box, drama, concert, or opera?
- Fly tower and orchestra pit needed?
- Scenery built on site or toured in?

## Must-have spaces

- auditorium with raked seating and boxes
- stage with wings and fly tower
- orchestra pit
- foyer and box office
- rehearsal rooms
- dressing rooms
- costume, props, and scenery workshops and storage
- scene dock
- control booth
- administration

## Circulation

- Streams: audience (front of house); performers and crew (backstage); scenery and goods
- Entrance hierarchy: audience entrance and foyer; stage door; scene dock doors

Front of house (foyer to auditorium through vomitory entries) and backstage (stage door to dressing rooms to stage) are two systems. They meet only at the stage face. Scenery runs dock, scene dock, stage through same-level large doors.

## Separation

- **audience-performer**: Audience and performers never share corridors or toilets.
- **fire**: Stage splits from auditorium by fire separation at the proscenium, with a safety curtain in the classic pattern.
- **acoustic**: Auditorium sound isolation. Rehearsal and workshop noise split from performance.

## Scale variants

- **small**: Black box: flat floor, flexible seating, no fly tower, stacked functions.
- **medium**: Drama theatre with wings, dressing rooms, and a scene dock.
- **large**: Opera or concert hall: full fly tower, typically at least about 1.5 times the proscenium height, several rehearsal and workshop systems, lift orchestra pit. Backstage area often exceeds audience area.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Auditorium and stage are column-free long spans. The fly tower is the tallest volume. Raked seating structure, sight lines, and acoustic section set the plan. Dressing and backstage levels stack at ordinary height.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-1 fixed-seat occupant load, aisle and row spacing, vomitory egress spread
- accessible seats spread through the hall; accessible stage and backstage
- stage fire rules and scenery flame treatment

## Checks (question, then failure signal)

- `theater-performing-arts-audience-backstage-crossing` (pattern: front-back-of-house)
  - Ask: Do audience and performer routes cross, including shared toilets?
  - Fail signal: They cross.
- `theater-performing-arts-scenery-route` (pattern: large-object-route)
  - Ask: Does scenery reach the stage same-level through large doors?
  - Fail signal: It needs tight turns or a small lift.
- `theater-performing-arts-dressing-to-stage` (pattern: front-back-of-house)
  - Ask: Does the dressing-room-to-stage route avoid public areas?
  - Fail signal: It passes public areas.
- `theater-performing-arts-egress-spread` (pattern: peak-not-average)
  - Ask: Do auditorium exits spread around the hall, not only at the back?
  - Fail signal: Single-end egress.
- `theater-performing-arts-rehearsal-noise` (pattern: invisible-plans)
  - Ask: Does rehearsal noise reach the auditorium with no acoustic isolation?
  - Fail signal: Rooms touch with no isolation.
- `theater-performing-arts-accessible-seat-spread` (pattern: public-private-gradient)
  - Ask: Are accessible seats spread, not only in the last row?
  - Fail signal: Last row only.
