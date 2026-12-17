# Church / Worship (教堂 / 宗教建筑)

- Id: `church-worship`
- Set: core (one of the core 30)
- Aliases: church, worship, chapel, mosque, synagogue, temple
- Occupancy tendency (IBC): A-3. A-3. Classroom and childcare parts can be E or I-4.
- Separation intensity: medium
- Scale sensitivity: medium-high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Which tradition or denomination? Ask first; do not assume.
- Peak attendance against weekday use?
- Classrooms, childcare, or a school attached?

## Must-have spaces

- main worship hall (sanctuary or nave)
- altar, platform, or focal zone by tradition
- choir or music area
- foyer and gathering space
- classrooms
- offices
- kitchen and fellowship or multi-use hall
- nursery or childcare
- storage and parking

## Circulation

- Streams: congregation; children with controlled pickup; kitchen and service
- Entrance hierarchy: main gathering entrance; children wing entrance with controlled pickup; service entrance

Gathering flow runs entrance, foyer, worship hall. The education wing keeps controlled child pickup. Ritual flow (weddings, funerals, communion, baptism, and equivalents by tradition) needs waiting and procession paths. Tradition-specific needs come first: orientation, washing, shoe areas, and gender or purity rules differ widely and must never default.

## Separation

- **children-security**: Children zone: single pickup point, clear sight lines.
- **acoustic-smell**: Worship hall acoustics split from hall and classroom noise. Kitchen smell splits from the hall.

## Scale variants

- **small**: Community congregation: worship hall and multi-use space stacked, classrooms double as offices.
- **medium**: Worship hall with education wing and fellowship hall.
- **large**: Megachurch or cathedral: several halls, education, sports, and cafe complex, parking at scale. Sunday peak parking and exit flow against low weekday use drive function stacking.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Worship hall clear height is typically 6 m and above, by size, on a long span. Classroom wings use ordinary floor height. Keep columns out of hall sight lines. Acoustic volume and reverberation set the section.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-3 fixed-seat occupant load and egress
- E or I-4 separation for classrooms and childcare
- accessible platform and seating
- parking ratios often bind through zoning

## Checks (question, then failure signal)

- `church-worship-child-pickup-point` (pattern: controlled-boundary-buffer)
  - Ask: Is child pickup single-point controlled, clear of hall exit flow?
  - Fail signal: It is not.
- `church-worship-peak-parking-exit` (pattern: peak-not-average)
  - Ask: Do peak parking and exit pedestrian flow conflict?
  - Fail signal: They conflict.
- `church-worship-hall-noise-smell` (pattern: invisible-plans)
  - Ask: Do multi-use hall or kitchen noise and smell enter the worship hall?
  - Fail signal: Rooms touch with no isolation.
- `church-worship-tradition-spaces` (pattern: threshold-flips-occupancy)
  - Ask: Were tradition-specific spaces confirmed with the congregation?
  - Fail signal: The wrong tradition was assumed; the whole scheme fails.
- `church-worship-weekday-zoning` (pattern: after-hours-zoning)
  - Ask: Can weekday areas open with the worship hall locked off?
  - Fail signal: No zone split is possible.
