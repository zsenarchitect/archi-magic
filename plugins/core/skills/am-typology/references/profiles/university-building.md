# University Building (大学建筑)

- Id: `university-building`
- Set: core (one of the core 30)
- Aliases: college building, faculty building, campus building, lecture hall building
- Occupancy tendency (IBC): B. Above grade 12 the base is B, not E. Lecture halls are A-3, dormitories R-2, laboratories B or H by hazard.
- Separation intensity: medium-high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Which faculty type: lecture, laboratory, or studio?
- Does research run 24 hours?
- Are dormitories or a large lecture hall in the same building?

## Must-have spaces

- lecture and seminar rooms
- laboratories or studios by faculty
- faculty and graduate offices
- student commons
- department administration
- server and storage rooms

## Circulation

- Streams: public for lectures and exhibitions; students; faculty and controlled research
- Entrance hierarchy: main entrance; large lecture hall entrance of its own; service entrance

Public, student, then controlled research: the gradient tightens. A large lecture hall has its own entrance and egress and does not pass laboratory zones. Graduate and laboratory areas can open 24 hours while teaching zones lock.

## Separation

- **noise**: Teaching noise splits from research focus.
- **hazard**: Laboratory hazard follows the laboratory profile. Studio dust and noise split from classrooms.
- **security**: Valuable equipment zones carry access control.

## Scale variants

- **small**: Department house: classrooms and offices mixed, commons as the social core.
- **medium**: Teaching wing and office wing with shared commons.
- **large**: College or research complex. Teaching and research split by wing or level. Shared cores (imaging, cleanroom, animal facility) sit on a service level. Sharing and expansion interfaces drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3.8 to 4.5 m (typical range)
- Grid: varies; see notes
- Notes: Classroom and office floors run 3.8 to 4.5 m; laboratory floors run higher. A raked lecture hall sets the section. Where one grid must serve classrooms and laboratories, use a common multiple of both modules.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- B base with A-3, R-2, or H parts by use
- accessible lecture seating and stage
- campus fire lanes and building separation

## Checks (question, then failure signal)

- `university-building-lecture-exit-conflict` (pattern: peak-not-average)
  - Ask: Does lecture-hall exit flow conflict with laboratory or office flow?
  - Fail signal: It conflicts.
- `university-building-research-lock-boundary` (pattern: after-hours-zoning)
  - Ask: Is there a lock boundary between 24-hour research and teaching zones?
  - Fail signal: There is none.
- `university-building-lab-exhaust-riser` (pattern: service-spine)
  - Ask: Is laboratory exhaust shaft space reserved to the roof?
  - Fail signal: It is not; retrofit will fail.
- `university-building-commons-on-route` (pattern: public-private-gradient)
  - Ask: Does the student commons sit on a natural route node?
  - Fail signal: It sits in a corner; idle-space signal.
- `university-building-expansion-reserve` (pattern: scale-is-logic)
  - Ask: Are an expansion direction and plant capacity reserved?
  - Fail signal: No reserve, above all in a research building.
