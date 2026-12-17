# Shopping Mall (购物中心)

- Id: `shopping-mall`
- Set: core (one of the core 30)
- Aliases: mall, shopping centre, shopping center, strip center, retail mall
- Occupancy tendency (IBC): M. M with covered-mall special rules. Cinema is A-1, food court is A-2.
- Separation intensity: high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Enclosed mall, open-air centre, or strip?
- How many anchors, and where?
- Cinema or entertainment with late hours?

## Must-have spaces

- anchor stores
- concourse or atrium internal street
- small shops
- food court and restaurants
- cinema and entertainment
- parking
- service corridor behind shops
- loading docks
- management, security, and plant

## Circulation

- Streams: shoppers; service and deliveries; late-night entertainment crowds
- Entrance hierarchy: mall entrances; anchor entrances; dock and service entrances; cinema late entrance

Shopper flow is a loop or a dumbbell: anchor to anchor pulls people past small shops. The service corridor behind the shops links docks to every shop rear door, so restock and refuse stay out of the concourse. Atrium escalators organize level change; egress stairs sit on the service face.

## Separation

- **public-service**: Two systems: concourse and service corridor.
- **food-waste**: Kitchen exhaust and refuse collect in the back zone.
- **fire**: Covered-mall rules on concourse width, shop separation, and smoke exhaust are the typology-specific code topic.

## Scale variants

- **small**: Community or strip centre: shops open to an external walkway, service by a rear lane. No internal street.
- **medium**: Enclosed mall with two anchors and one atrium.
- **large**: Regional mall or lifestyle centre: several anchors, multi-level atrium, more food and entertainment. An open-air form uses streets in place of the concourse; service moves below grade or to rear lanes.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 4.5 to 6 m (typical range)
- Grid: varies; see notes
- Notes: Shop levels run 4.5 to 6 m; the atrium is full height. Coordinate the grid with shopfront modules. Cinema and supermarket spans and loads form their own structural zone.
- Range strength: spot-checked. Retail ground floors 14-16 ft floor to floor in public floor-height guides; mall levels run higher.

## Code watch points

- M plus covered-mall clauses: egress through the concourse follows special rules
- shop fire separation
- accessible route and parking end to end
- A-group food and cinema separation

## Checks (question, then failure signal)

- `shopping-mall-shop-rear-door` (pattern: service-spine)
  - Ask: Does every shop have a rear door to the service corridor?
  - Fail signal: A shop has none; restock crosses the concourse.
- `shopping-mall-anchor-pull` (pattern: peak-not-average)
  - Ask: Do anchors pull flow past the small shops?
  - Fail signal: Anchors cluster at one end; dead-corner signal.
- `shopping-mall-food-waste-route` (pattern: clean-dirty)
  - Ask: Do food refuse or grease routes pass through the concourse?
  - Fail signal: They do.
- `shopping-mall-cinema-late-exit` (pattern: after-hours-zoning)
  - Ask: Can cinema crowds exit after the mall locks?
  - Fail signal: No independent exit.
- `shopping-mall-concourse-egress` (pattern: peak-not-average)
  - Ask: Do concourse exits spread in more than one direction?
  - Fail signal: Egress depends on one direction.
