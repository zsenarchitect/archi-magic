# Museum (博物馆 / 美术馆)

- Id: `museum`
- Set: core (one of the core 30)
- Aliases: art museum, gallery, exhibition hall building
- Occupancy tendency (IBC): A-3. Galleries are A-3. Storage and offices are S and B support.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Does it hold a permanent collection on site?
- What is the largest crate or object?
- Are events and food part of the program?

## Must-have spaces

- galleries
- lobby and ticketing
- education and lecture space
- shop and cafe
- collection storage
- conservation laboratory
- exhibit preparation and workshop
- quarantine receiving
- loading dock with freight lift
- administration and security control

## Circulation

- Streams: visitors; collections handling; secure storage access; staff
- Entrance hierarchy: public entrance; collections dock; staff entrance

Three layers: public lobby-to-gallery loop, collections route from dock through preparation to gallery or storage, and secure storage as the most controlled layer. Size doors, the freight lift, and turns for the largest crate. Egress does not depend on the collections route.

## Separation

- **public-secure**: Visitors never share the collections route.
- **environment**: Storage and galleries control humidity, light, pests, water, and vibration. Keep water pipes and toilets off the ceiling above storage.
- **events**: Food and event space split from collections by fire and smell. New objects pass quarantine first.

## Scale variants

- **small**: One gallery loop and one storage room. One controlled door separates front and back.
- **medium**: Several gallery wings. A temporary gallery can empty and rebuild from its back face.
- **large**: Storage may move off site to a collections centre. Exhibit preparation becomes its own level.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Gallery clear height is typically 4 to 7 m, more for large objects. Wide grid, walls that take hanging loads. Storage and stone sculpture floors carry far more than office floors; dense shelving carries more again.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-3 occupant load by gallery area
- accessible viewing heights and touch or audio alternatives
- fire system choice weighs water damage against collection risk, never below code

## Checks (question, then failure signal)

- `museum-crate-route` (pattern: large-object-route)
  - Ask: Does the largest crate pass every door, lift, and turn from dock to gallery?
  - Fail signal: One bottleneck is smaller than the crate.
- `museum-collections-through-lobby` (pattern: front-back-of-house)
  - Ask: Does the collections route pass through the lobby or cafe?
  - Fail signal: It does.
- `museum-water-above-storage` (pattern: invisible-plans)
  - Ask: Do water pipes or toilets sit above collection storage?
  - Fail signal: They do; leak risk over the collection.
- `museum-gallery-close-off` (pattern: after-hours-zoning)
  - Ask: Can one gallery close for installation without blocking egress?
  - Fail signal: It cannot.
- `museum-shared-return-air` (pattern: invisible-plans)
  - Ask: Do event or food areas share return air with storage?
  - Fail signal: They share it; environment control fails.
