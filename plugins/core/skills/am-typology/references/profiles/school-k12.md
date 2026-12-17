# School (K-12) (中小学)

- Id: `school-k12`
- Set: core (one of the core 30)
- Aliases: school, elementary school, high school, primary school
- Occupancy tendency (IBC): E. K-12 is E. Auditorium and gym parts can be A support.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Which age bands share the site?
- Do the gym or auditorium open to the public at night?
- Bus loop, parent drop-off, or both?

## Must-have spaces

- classroom groups by age band
- science, art, and music rooms
- library or media center
- gym
- cafeteria with kitchen
- auditorium (often stacked with cafeteria or gym)
- administration and nurse
- teacher workrooms
- toilet groups
- outdoor play and sports
- bus loop and parent drop-off, apart

## Circulation

- Streams: students; teachers; visitors; service
- Entrance hierarchy: controlled main entrance with secure vestibule; student entrances by age band; service and kitchen entrance

Visitors pass one controlled point before the teaching zone. Younger children sit near the entrance and play areas; older students take their own wing. Stairs and corridors size for egress and class-change flow together. Wide corridors or a learning commons double as social space.

## Separation

- **public-secure**: Campus boundary with a single controlled entrance.
- **noise**: Music, gym, and cafeteria split from classrooms or carry acoustic isolation.
- **age**: Toilets and play areas split by age band.
- **hazard**: Chemicals and workshop hazards stay controlled. Kitchen service splits from student dining, front and back.

## Scale variants

- **small**: Elementary school, one or two levels, classrooms around a court. Functions stack: cafeteria, gym, and auditorium in one volume.
- **medium**: Wings by age band or subject, shared library and cafeteria.
- **large**: High school with subject wings. Sports and performing arts form a public zone that locks off from teaching at night. Class-change flow and zone locking drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: 7 to 9 m (typical range)
- Notes: Classroom clear height is typically 3.0 to 3.6 m. Gym and auditorium are long-span, high volumes. Align the grid with the classroom module; classroom width is typically 7 to 9 m. Corridors run wider than office corridors for lockers and flow.
- Range strength: spot-checked. State school-facility guide: classroom ceiling at least 8 ft 8 in to 9 ft, minimum classroom width 24 ft (7.3 m). Range here is a quality typical, above the minimum.

## Code watch points

- E occupancy egress from classrooms both ways, corridor fire rating
- sprinklers and alarm
- accessible route across the whole school
- laboratory and workshop hazard and ventilation
- drop-off traffic safety as a site and operations problem

## Checks (question, then failure signal)

- `school-k12-visitor-bypass` (pattern: controlled-boundary-buffer)
  - Ask: Can a visitor enter the teaching zone around the controlled entrance?
  - Fail signal: They can.
- `school-k12-drop-off-crossing` (pattern: peak-not-average)
  - Ask: Do bus, parent car, and walking student routes cross with no control?
  - Fail signal: They cross.
- `school-k12-night-lock-off` (pattern: after-hours-zoning)
  - Ask: Can the teaching zone lock off whole when gym or auditorium opens at night?
  - Fail signal: It cannot.
- `school-k12-age-mixing` (pattern: public-private-gradient)
  - Ask: Do young and old students share toilets or play areas?
  - Fail signal: They share.
- `school-k12-kitchen-dock-route` (pattern: service-spine)
  - Ask: Does kitchen delivery pass through student activity areas?
  - Fail signal: It does.
- `school-k12-class-change-bottleneck` (pattern: peak-not-average)
  - Ask: Is there a single stair or corridor node for class-change flow?
  - Fail signal: One node congests at every change.
