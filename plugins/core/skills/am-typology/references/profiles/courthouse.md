# Courthouse (法院)

- Id: `courthouse`
- Set: core (one of the core 30)
- Aliases: court building, court
- Occupancy tendency (IBC): A-3, B. Courtrooms A-3, offices B. Holding areas carry I-3 character.
- Separation intensity: extreme
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Criminal cases with custody, or civil and appeals only?
- How many courtrooms repeat?
- Jury trials or judge-only?

## Must-have spaces

- courtroom groups: courtroom, judge chambers, jury deliberation, witness waiting, holding
- public lobby with security screening
- clerk public counter
- lawyer and public waiting
- prosecution and public defender offices
- records
- security and custody transfer (sallyport)

## Circulation

- Streams: public, lawyers, and media; restricted: judges, jury, court staff; secure: people in custody
- Entrance hierarchy: public entrance with screening; restricted entrance and parking; sallyport for custody vehicles

Three streams never meet: public, restricted, secure. Each has its own corridors, lifts, and entrance, and its own door into the courtroom near its seats. Any uncontrolled intersection is a security breach. This is the defining rule of the type.

## Separation

- **three-stream**: Public, restricted, and secure split in plan and section.
- **jury-witness**: Jury splits from parties and media. Witness waiting splits from the public.
- **acoustic**: Courtroom sound isolation and deliberation secrecy. Judge parking splits from public parking.

## Scale variants

- **small**: Local or magistrate court: public and restricted streams, small custody volume handled by time and escort.
- **medium**: Several courtrooms on a repeating group, holding on one level.
- **large**: Federal or combined court: full three streams, custody level of its own. Appeals and bankruptcy courts usually have no custody and need two streams. Section stacking of the three streams drives efficiency.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 4.5 to 6 m (typical range)
- Grid: varies; see notes
- Notes: Courtroom levels run 4.5 to 6 m for clear height and acoustics; office levels run lower. Keep columns out of courtrooms. Custody areas need impact-resistant, self-harm-resistant construction.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-3 courtrooms, B offices, I-3 character in holding
- screening queue space at the public entrance
- accessible jury box, witness stand, and public seating
- egress must not break the three-stream split in daily use

## Checks (question, then failure signal)

- `courthouse-three-stream-crossing` (pattern: three-stream-separation)
  - Ask: Do the three streams cross in plan or section in daily use?
  - Fail signal: Any daily crossing exists.
- `courthouse-judge-route` (pattern: three-stream-separation)
  - Ask: Does the judge reach the bench from chambers without public areas?
  - Fail signal: The route passes public areas.
- `courthouse-custody-route` (pattern: three-stream-separation)
  - Ask: Does the sallyport to holding to courtroom route avoid public and restricted areas?
  - Fail signal: It passes one of them.
- `courthouse-jury-route` (pattern: three-stream-separation)
  - Ask: Does the jury enter deliberation without public waiting?
  - Fail signal: The route passes public waiting.
- `courthouse-screening-queue` (pattern: controlled-boundary-buffer)
  - Ask: Does the screening queue block main-entrance egress?
  - Fail signal: It blocks.
