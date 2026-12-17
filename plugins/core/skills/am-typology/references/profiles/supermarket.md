# Supermarket (超市)

- Id: `supermarket`
- Set: core (one of the core 30)
- Aliases: grocery store, grocery, food store, hypermarket
- Occupancy tendency (IBC): M. Retail food sales are M. Seating for prepared food can be A-2 at the assembly line.
- Separation intensity: medium-high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Prepared-food seating against the 50-occupant line?
- Fresh preparation on site, or delivered ready to sell?
- Online order picking from the sales floor, or from a back room?

## Must-have spaces

- sales floor with fresh departments on the perimeter
- dry-goods aisles
- entrance with cart storage
- checkout and self-checkout zone
- produce, meat, deli, and bakery preparation
- cold and dry storage
- receiving dock and back room
- waste and compactor area
- staff changing and break room
- toilets
- order pickup point

## Circulation

- Streams: customers with carts; staff replenishment; goods from dock to storage to shelf; waste and returns
- Entrance hierarchy: customer entrance with carts; receiving dock; staff entrance

Customers run a loop: entrance, fresh perimeter, aisles, checkout. Goods run the other way: dock, storage, preparation, shelf. The two systems meet at the shelf face, not in the aisle. Checkout is a controlled boundary with a queue, not a wall.

## Separation

- **customer-service**: Replenishment carts and pallets stay out of customer aisles at peak hours, or use a back corridor.
- **food-hygiene**: Raw meat, ready-to-eat food, and waste keep separate preparation and storage zones.
- **cold-chain**: Cold goods move dock to cold room to case with no warm break.

## Scale variants

- **small**: Small grocery: fresh perimeter compressed, storage minimal, deliveries frequent. The dock and waste point decide success.
- **medium**: Full supermarket: perimeter fresh departments, aisle grid inside, checkout bank, back room behind the sales wall.
- **large**: Hypermarket or warehouse club: non-food departments, food court, and order picking grow. Picking needs its own zone and route.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 4.5 to 6 m (typical range)
- Grid: 7.5 to 12 m (typical range)
- Notes: Sales clear height is typically 3.5 to 5 m. Cart aisles run wider than the accessible minimum, typically 1.8 to 2.4 m. Keep columns out of aisle and checkout modules. Refrigeration plant, floor drainage, and dock levellers are structure, not fit-out.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- M base; prepared-food seating can be A-2
- refrigeration and cold-room rules
- high-piled storage in the back room
- health code for preparation areas
- egress past checkout barriers

## Checks (question, then failure signal)

- `supermarket-receiving-crossing` (pattern: service-spine)
  - Ask: Does receiving cross the sales floor to reach storage?
  - Fail signal: Goods cross customer aisles.
- `supermarket-checkout-egress` (pattern: peak-not-average)
  - Ask: Do checkout barriers and queues block a required exit route?
  - Fail signal: The exit route is blocked.
- `supermarket-raw-cooked` (pattern: clean-dirty)
  - Ask: Do raw and ready-to-eat preparation share one zone or one route?
  - Fail signal: They share.
- `supermarket-cold-chain-break` (pattern: clean-dirty)
  - Ask: Does the cold route break between dock, cold room, and case?
  - Fail signal: Cold goods wait in a warm zone.
- `supermarket-waste-entrance` (pattern: front-back-of-house)
  - Ask: Does waste leave through the customer entrance?
  - Fail signal: It passes the entrance.
- `supermarket-picking-conflict` (pattern: peak-not-average)
  - Ask: Does order picking block aisles at the customer peak?
  - Fail signal: Pickers and carts block each other.
