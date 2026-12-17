# Senior Living (老年居住 / 护理)

- Id: `senior-living`
- Set: appendix (outside the core 30; lookup and check work the same)
- Aliases: assisted living, CCRC, memory care, retirement community
- Occupancy tendency (IBC): R-4, I-1, I-2. R-4, I-1, or I-2 by care level, headcount, and self-evacuation ability.
- Separation intensity: medium-high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Care levels: independent, assisted, skilled, memory care?
- Can residents self-evacuate?
- Headcount against the R-4 / I-1 line?

## Must-have spaces

- residential units across care levels
- shared dining
- activity and fitness space
- medical and care stations
- rehabilitation
- life services such as salon
- administration
- kitchen and laundry back-of-house
- family visiting and hospice space by positioning

## Circulation

- Streams: residents on daily loops; care and service staff; visitors through reception
- Entrance hierarchy: main entrance with reception control; service entrance; ambulance access by care level

Resident daily loop: unit, dining, activity; short, step-free, with rest seats on the way. Care and service flow (drugs, linen, food carts, soiled goods) avoids resident peak areas. Memory care is a controlled group with a loop corridor and no dead ends, for wandering.

## Separation

- **care-levels**: Independent, assisted, skilled, and memory care zone apart, matched to fire and egress strategy.
- **infection**: Isolation capacity for infection control.
- **noise-smell**: Activity and kitchen split from bedrooms. Soiled goods and laundry stay in the back zone.

## Scale variants

- **small**: Board-and-care house: domestic scale, shared living room.
- **medium**: Assisted living building with dining, activity, and care stations.
- **large**: Continuing care community (CCRC): buildings by care level, medical and rehab centre, retail support. Transfers between levels and staff distance drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3 to 3.4 m (typical range)
- Grid: varies; see notes
- Notes: Residential floors run 3.0 to 3.4 m. Corridors run wider than apartments for two wheelchairs plus handrails, typically 1.8 to 2.4 m. Units repeat; bathrooms are fully accessible.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- R-4 / I-1 / I-2 grading by headcount and self-evacuation; wrong grading is the largest code risk
- defend-in-place and smoke compartments at nursing level
- full accessibility and fall prevention: handrails, lighting, zero thresholds

## Checks (question, then failure signal)

- `senior-living-care-occupancy-match` (pattern: threshold-flips-occupancy)
  - Ask: Does the care level match the occupancy grading?
  - Fail signal: They mismatch.
- `senior-living-memory-care-loop` (pattern: public-private-gradient)
  - Ask: Does memory care loop with no dead ends and controlled exits?
  - Fail signal: Dead ends exist.
- `senior-living-care-station-distance` (pattern: service-spine)
  - Ask: Is the farthest unit close to and visible from a care station?
  - Fail signal: Distance is long; operating failure.
- `senior-living-resident-loop-barriers` (pattern: public-private-gradient)
  - Ask: Is the resident loop free of steps, thresholds, and long stretches with no rest seat?
  - Fail signal: Barriers exist.
- `senior-living-soiled-route` (pattern: clean-dirty)
  - Ask: Do soiled goods or the deceased avoid dining and lobby?
  - Fail signal: They pass through one of them.
- `senior-living-visitor-control` (pattern: controlled-boundary-buffer)
  - Ask: Can visitors reach residential floors with no control?
  - Fail signal: They can.
