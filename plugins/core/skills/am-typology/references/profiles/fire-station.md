# Fire Station (消防站)

- Id: `fire-station`
- Set: core (one of the core 30)
- Aliases: firehouse, fire hall
- Occupancy tendency (IBC): B, S-2. B with S-2 garage character; dormitory parts carry residential character. Mixed rulings vary by place.
- Separation intensity: high
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Career crew sleeping on site, or volunteer?
- How many apparatus bays?
- Public education or headquarters functions included?

## Must-have spaces

- apparatus bay, long span and high clear height
- turnout gear storage
- decontamination: showers and laundry
- dormitory
- kitchen, dining, and dayroom
- fitness room
- office and public reception
- training and meeting room
- storage, outdoor training, and parking

## Circulation

- Streams: crew turnout route; return and decontamination route; public visitors
- Entrance hierarchy: public entrance apart from the apparatus apron; apparatus doors; crew entrance

Turnout route: dormitory and living areas to the bay to the street, shortest distance, no obstacles or threshold delays. Return route: bay to decontamination to showers to living areas, one way. The public does not enter living or bay areas.

## Separation

- **hot-warm-cold**: Hot zone is the bay and contaminated areas. Warm zone is decontamination, showers, and gear cleaning. Cold zone is living and office. This cancer-prevention zoning is the modern pattern.
- **air**: Bay at negative pressure, living areas positive, separate air systems. No bay door straight into kitchen or dormitory.
- **noise**: Alarm and turnout noise against dormitory and neighbours.

## Scale variants

- **small**: Volunteer or single-bay station. Living areas compress; zones simplify to doors and airlocks.
- **medium**: Career station with dormitory, decontamination, and public reception.
- **large**: Multi-company or headquarters: several bays, training tower, administration and public education as their own zone. Apron width and site entry drive the plan; drive-through bays beat reversing in.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Bay clear height is typically 4.5 to 6 m for vehicles and exhaust extraction, column-free. Living areas use ordinary floor height. Size doors, floor load, and drainage with oil separation for the largest vehicle.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- mixed B and S-2 ruling varies; confirm locally
- source-capture exhaust, emergency power
- essential-facility resilience after earthquake or storm
- accessible public areas

## Checks (question, then failure signal)

- `fire-station-turnout-route` (pattern: peak-not-average)
  - Ask: Is the dormitory-to-bay route short and obstacle-free?
  - Fail signal: It detours or passes public areas.
- `fire-station-decon-one-way` (pattern: clean-dirty)
  - Ask: Does the return route run one way through decontamination before living areas?
  - Fail signal: It passes living areas first.
- `fire-station-bay-door-to-living` (pattern: clean-dirty)
  - Ask: Does a bay door open straight into kitchen or dormitory?
  - Fail signal: It does.
- `fire-station-apron-vs-pedestrians` (pattern: three-stream-separation)
  - Ask: Does the apparatus apron cross public or pedestrian routes with no signal control?
  - Fail signal: It crosses.
- `fire-station-gear-in-exhaust` (pattern: clean-dirty)
  - Ask: Is turnout gear stored in the bay exhaust zone?
  - Fail signal: It is; health failure.
