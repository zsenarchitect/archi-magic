# Stadium / Arena (体育场 / 体育馆)

- Id: `stadium-arena`
- Set: appendix (outside the core 30; lookup and check work the same)
- Aliases: stadium, arena, ballpark, sports venue
- Occupancy tendency (IBC): A-5, A-4. A-5 outdoors, A-4 indoors.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Outdoor stadium or indoor arena?
- Capacity and peak exit flow?
- Multi-use conversion (ice, court, concerts)?

## Must-have spaces

- playing field or floor
- seating bowl
- concourse ring with food, retail, and toilets
- suite and club level
- athlete zone: changing, medical, training
- media zone
- operations back-of-house and loading
- security command
- parking and transit gathering plaza

## Circulation

- Streams: general spectators; suite and club guests; athletes and officials; media; operations
- Entrance hierarchy: spectator gates with screening and ticket check; athlete and official entrance; media entrance; operations and loading entrance

Spectators circulate on concourse rings by level and ticket class. Screening and ticket checks sit at the perimeter; exit flow discharges to a plaza. Athletes, officials, and media keep their own entrances and vertical cores.

## Separation

- **crowd-athlete-media**: Spectators, athletes, and media separate. Home and away changing rooms split from fan areas.
- **premium**: Suite level splits from general seating by security.
- **neighbours**: Noise and floodlight split from neighbours at an outdoor venue.

## Scale variants

- **small**: Community arena: one concourse level, stacked functions, floor converts between sports and events.
- **medium**: Regional arena with a club level and full back-of-house.
- **large**: Professional stadium: several concourse levels plus a suite ring, operations as a system, fixed or opening long-span roof. Peak exit flow and city transport interface drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 4 to 6 m (typical range)
- Grid: varies; see notes
- Notes: Concourse levels run 4 to 6 m. Raked seating structure plus a long-span roof (cantilever, truss, or cable). Keep columns out of sight lines, or behind the last row.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-5 outdoors, A-4 indoors
- smoke-protected assembly seating egress rules
- accessible seats spread with sight lines over standing spectators
- crowd management and screening queue space

## Checks (question, then failure signal)

- `stadium-arena-exit-bottleneck` (pattern: peak-not-average)
  - Ask: Does exit flow pass concourse, gates, and plaza with no single bottleneck?
  - Fail signal: One point congests.
- `stadium-arena-athlete-route` (pattern: three-stream-separation)
  - Ask: Does the athlete route avoid spectator concourses?
  - Fail signal: It passes through one.
- `stadium-arena-premium-core-sharing` (pattern: public-private-gradient)
  - Ask: Do suite or media guests share vertical cores with general spectators?
  - Fail signal: They share.
- `stadium-arena-accessible-sightline` (pattern: peak-not-average)
  - Ask: Do accessible seats keep sight lines over standing crowds?
  - Fail signal: Standing spectators block the view.
- `stadium-arena-loading-vs-gates` (pattern: service-spine)
  - Ask: Does loading or concert load-in share spectator gates?
  - Fail signal: It shares.
