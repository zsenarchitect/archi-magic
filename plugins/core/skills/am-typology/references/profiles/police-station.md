# Police Station (警察局)

- Id: `police-station`
- Set: appendix (outside the core 30; lookup and check work the same)
- Aliases: police headquarters, substation, precinct
- Occupancy tendency (IBC): B. B, with I-3 character in custody and interview areas.
- Separation intensity: extreme
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Holding cells on site, or transfer out?
- Evidence storage on site?
- Public reporting counter hours and risk level?

## Must-have spaces

- public reception and reporting
- patrol briefing and changing
- detective offices
- interview room group
- holding and booking
- evidence store, controlled
- armory
- vehicles and equipment
- command and dispatch (often separate)
- administration

## Circulation

- Streams: public reporting; officers and staff; people in custody; evidence
- Entrance hierarchy: public entrance; staff entrance; sallyport for custody vehicles

Public, staff, and detainee streams separate, on courthouse logic at smaller scale and higher crossing risk. The sallyport has its own entrance. Evidence runs receiving, logging, store, and does not pass public areas.

## Separation

- **public-secure**: A hardened reception face by risk level.
- **interview**: Interview rooms split in sound and observation from waiting.
- **evidence-chain**: Chain of custody has rooms: receiving, temporary store, long-term store, destruction. Weapons and ammunition store apart.

## Scale variants

- **small**: Substation: public counter, offices, one holding room. Streams separate by access control and time.
- **medium**: District station with booking, evidence, and briefing.
- **large**: Headquarters with full booking and custody group, forensics and evidence centre, training and command. Custody construction rules and the public face (open against fortress) drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Offices use ordinary floor height. Custody and interview areas need impact-resistant, self-harm-resistant construction and observation windows. Evidence store load, fire, and water protection follow museum-storage logic.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- B with I-3 character in custody areas
- accessible public areas and sound-private reporting rooms
- emergency power and communications
- vehicle area exhaust and fire separation

## Checks (question, then failure signal)

- `police-station-detainee-route` (pattern: three-stream-separation)
  - Ask: Does the detainee route pass public or office areas?
  - Fail signal: It does.
- `police-station-public-into-detectives` (pattern: public-private-gradient)
  - Ask: Can the reporting public see or reach detective offices directly?
  - Fail signal: They can.
- `police-station-evidence-counter` (pattern: controlled-boundary-buffer)
  - Ask: Does evidence receiving share the public counter?
  - Fail signal: It shares.
- `police-station-interview-crossing` (pattern: three-stream-separation)
  - Ask: Do interview-room entries cross waiting public?
  - Fail signal: They cross.
- `police-station-sallyport-sharing` (pattern: three-stream-separation)
  - Ask: Does the sallyport share public parking or entrance?
  - Fail signal: It shares.
