# Library (图书馆)

- Id: `library`
- Set: core (one of the core 30)
- Aliases: public library, branch library, central library
- Occupancy tendency (IBC): A-3. A-3. Stack areas carry high floor load.
- Separation intensity: medium
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Branch or central library?
- Open stacks, closed stacks, or both?
- Children area and event space share?

## Must-have spaces

- open reading areas
- stacks, open or closed
- children area
- study and seminar rooms
- service desk
- event and lecture space
- cafe in a modern library
- acquisitions and repair back rooms
- loading and administration
- self-service borrow and return

## Circulation

- Streams: readers; children and families; staff and book flow
- Entrance hierarchy: main entrance past the service desk; staff and delivery entrance

Public loop: entrance, service desk, open stacks and reading, study areas. The children area sits near the entrance under its own management. Book flow runs dock, acquisitions, shelving, and does not cross reading areas at length. Theft gates sit at the single exit point.

## Separation

- **noise-gradient**: Noise grades from event, children, and cafe (loud) through browsing (middle) to silent reading (quiet). This gradient is the core separation.
- **special-collections**: Rare collections sit in a controlled environment zone.
- **light**: Reading seats go near windows; shelves avoid direct sun.

## Scale variants

- **small**: Branch library: one open level, stacked functions, high community-event share.
- **medium**: Two levels: loud functions below, quiet reading above.
- **large**: Central library: zoned levels, closed stacks (dense shelving or off site), special collections and research reading, event centre role. Noise gradient across levels and stack load drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 4 to 5 m (typical range)
- Grid: varies; see notes
- Notes: Floor height fits shelf height plus lighting. Coordinate the grid with shelf-row spacing. Stack floor load is far above reading load; dense shelving more again. Fix structural zones first.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-3 occupant load and egress in stack areas
- accessible shelf aisles, reading tables, and service desk
- children area sight lines and exit control

## Checks (question, then failure signal)

- `library-noise-gradient-inverted` (pattern: invisible-plans)
  - Ask: Is silent reading placed against the event area or entrance?
  - Fail signal: The gradient is inverted.
- `library-children-exit-sightline` (pattern: controlled-boundary-buffer)
  - Ask: Can children leave around the service desk sight line?
  - Fail signal: They can.
- `library-stack-load-zone` (pattern: large-object-route)
  - Ask: Do dense shelves sit on a floor designed for that load?
  - Fail signal: Dense shelving sits on an ordinary floor.
- `library-book-route-through-quiet` (pattern: front-back-of-house)
  - Ask: Does the book service route cross silent reading?
  - Fail signal: It crosses.
- `library-after-hours-zone` (pattern: after-hours-zoning)
  - Ask: Can study and event areas open at night as a locked-off zone?
  - Fail signal: No zone split is possible.
