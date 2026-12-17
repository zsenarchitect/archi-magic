# Clinic (诊所 / 门诊中心)

- Id: `clinic`
- Set: core (one of the core 30)
- Aliases: outpatient clinic, medical office building, MOB, ambulatory care, surgery center, ASC
- Occupancy tendency (IBC): B. Ambulatory care is usually B. Surgery or anesthesia can move the project to the I-2/B boundary; confirm with the authority.
- Separation intensity: medium-high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Does it include surgery or anesthesia (an ASC)?
- Does it include imaging or dialysis?
- Do infectious and non-infectious patients share a waiting room?

## Must-have spaces

- reception and waiting
- exam rooms in groups
- treatment and procedure rooms
- basic laboratory and imaging (by scope)
- pharmacy or dispensing point
- staff office and workroom
- clean and soiled storage
- records and IT

## Circulation

- Streams: patients; clinical staff; clean and soiled goods
- Entrance hierarchy: main patient entrance; staff and service entrance where size allows

Public front, semi-controlled treatment zone, staff back zone. Exam rooms often have two doors: patient side and staff corridor side. One entrance can still split infectious, pediatric, and adult waiting.

## Separation

- **clean-dirty**: Soiled goods and specimens do not pass through waiting. Clean and soiled storage stay apart.
- **privacy**: Acoustic and visual privacy is the clinic-specific separation. An isolation room runs at negative pressure.

## Scale variants

- **small**: One corridor. One door separates front and back.
- **medium**: Specialty pods share imaging and laboratory. Flow nears a small hospital, with no inpatient chain.
- **large**: A medical office building or an ambulatory surgery center (ASC). An ASC needs a small copy of the OR three-zone logic plus PACU. Do not plan it as ordinary exam rooms.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3.7 to 4.3 m (typical range)
- Grid: varies; see notes
- Notes: Exam rooms repeat on a small module. Keep columns out of exam-room walls, or make the grid divide the module. Imaging and day-surgery zones need local height and load.
- Range strength: spot-checked. Medical office floor-to-floor about 12 ft 8 in in public floor-height guides.

## Code watch points

- B occupancy, with an upgrade path when anesthesia enters
- accessible exam rooms and wheelchair waiting places
- hearing and vision support

## Checks (question, then failure signal)

- `clinic-patient-through-back` (pattern: front-back-of-house)
  - Ask: Must patients pass through the staff back zone?
  - Fail signal: They must.
- `clinic-soiled-through-waiting` (pattern: clean-dirty)
  - Ask: Do soiled goods or specimens leave through the waiting room?
  - Fail signal: They do.
- `clinic-exam-door-sightline` (pattern: public-private-gradient)
  - Ask: Does an exam-room door open to a direct view of the exam table from waiting?
  - Fail signal: It does; privacy fails.
- `clinic-isolation-waiting` (pattern: controlled-boundary-buffer)
  - Ask: Is there separate waiting and exhaust for fever or isolation triage?
  - Fail signal: There is none, above all in a respiratory clinic.
- `clinic-asc-one-way` (pattern: clean-dirty)
  - Ask: Does an ASC run one way: pre-op, OR, PACU?
  - Fail signal: The flow reverses or crosses itself.
