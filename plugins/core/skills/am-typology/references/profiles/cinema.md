# Cinema (电影院)

- Id: `cinema`
- Set: core (one of the core 30)
- Aliases: movie theater, movie theatre, multiplex, picture house
- Occupancy tendency (IBC): A-1. Fixed-seat assembly with a screen is A-1. Lobby food and retail are support uses.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- How many screens and seats?
- Standard seats, recliners, or dine-in service?
- Standalone building, or inside a mall with shared egress?

## Must-have spaces

- lobby with box office
- concessions counter and queue
- auditoria with raked floors
- sound and light locks at auditorium doors
- projection or server room
- toilets sized for intermission peaks
- manager and staff rooms
- storage and janitor rooms
- party or event room by concept

## Circulation

- Streams: audience arriving; audience leaving at credits; concessions queue; staff and service
- Entrance hierarchy: main lobby entrance; auditorium exit routes; service and projection access

The audience moves in pulses: arrive, queue, sit in the dark, leave at once. Show times stagger the pulses. The lobby holds the queue; the sound lock holds the boundary between lobby noise and the film.

## Separation

- **sound-light-lock**: Every auditorium door is a sound and light lock. Screens do not hear each other.
- **pulse-egress**: Exit routes take the full house at once and stay clear of the concessions queue.
- **projection**: Projection heat, noise, and access split from the audience.

## Scale variants

- **small**: Single-screen or art-house cinema: the lobby is a social room. One pulse at a time.
- **medium**: Multiplex: screens share one lobby and concessions. Staggering show times is a spatial decision.
- **large**: Large megaplex: premium formats, dine-in kitchens, and lounges join. Each format needs its own service route.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Auditorium clear height is typically 6 to 12 m by screen size and rake. The span is column-free. Raked floors, acoustic wall build-up, and seat-row modules fix the section before the plan.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-1 for fixed-seat assembly
- egress width by seat count
- accessible seating positions and sight lines
- hearing assistance and caption systems
- projection room fire and ventilation rules

## Checks (question, then failure signal)

- `cinema-sound-lock` (pattern: controlled-boundary-buffer)
  - Ask: Does any auditorium open to the lobby with no sound and light lock?
  - Fail signal: Lobby noise and light enter the film.
- `cinema-exit-pulse` (pattern: peak-not-average)
  - Ask: Does the exit pulse cross the concessions queue?
  - Fail signal: Leaving and queuing crowds collide.
- `cinema-accessible-sightline` (pattern: public-private-gradient)
  - Ask: Are accessible seats only in the front row with a poor sight line?
  - Fail signal: Accessible seats are the worst seats.
- `cinema-screen-to-screen` (pattern: invisible-plans)
  - Ask: Can one screen hear the next through a shared wall or door?
  - Fail signal: Sound crosses between screens.
- `cinema-projection-access` (pattern: front-back-of-house)
  - Ask: Does projection access pass through the auditorium during a film?
  - Fail signal: Staff cross the audience in the dark.
- `cinema-lobby-peak` (pattern: peak-not-average)
  - Ask: Do lobby and toilets fail when several films start together?
  - Fail signal: Queues block doors at peak.
