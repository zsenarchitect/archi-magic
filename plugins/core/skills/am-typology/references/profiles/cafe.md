# Cafe (咖啡馆)

- Id: `cafe`
- Set: core (one of the core 30)
- Aliases: coffee shop, coffeehouse, espresso bar
- Occupancy tendency (IBC): A-2, B. A-2 at 50 or more occupants. A small cafe can be B. Full cooking moves it toward the restaurant profile.
- Separation intensity: medium
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Seat count against the 50-occupant line?
- Warming only, or full cooking with exhaust?
- Grab-and-go, dwell and work, or both?

## Must-have spaces

- counter with separate order and pickup points
- barista bar and back counter
- quick seats near the counter
- dwell seats with power
- pastry and food preparation
- cold and dry storage
- dish return point
- toilets
- refuse point
- outdoor seats by concept

## Circulation

- Streams: customers in the queue; customers who dwell; staff behind the counter; delivery riders
- Entrance hierarchy: customer entrance; pickup point clear of the queue; staff and delivery entrance

Two customer speeds share one room: the queue moves, dwell seats stay. Order and pickup split so the queue does not cross seated customers. The counter is the front/back boundary; dish return sits on the customer side of it.

## Separation

- **queue-dwell**: The queue and pickup crowd stay clear of dwell seats.
- **order-pickup**: Order, payment, and pickup are three points, not one crowd.
- **noise-smell**: Grinder, steam, and music grade against quiet work seats. Cooking smell needs an exhaust path.

## Scale variants

- **small**: Kiosk or small cafe: production takes about half the area, seats are few. Queue and pickup decide success.
- **medium**: Neighbourhood cafe: seating share grows past production. Dwell zones, power, and acoustic comfort drive the plan.
- **large**: Flagship or roastery cafe: retail, training, events, and visible production join. Production separates from seating like a small factory.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3.2 to 4.5 m (typical range)
- Grid: varies; see notes
- Notes: Clear height is typically 2.8 to 4 m. The counter run, queue depth, and seat modules set the plan before the grid does. Water, drainage, and power cluster at the bar; moving the bar later is a rebuild.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-2 at 50 or more occupants; small cafes can be B
- health code for food preparation
- grease and exhaust if cooking is added
- accessible counter, seats, and toilets
- outdoor seat permits and pavement clear width

## Checks (question, then failure signal)

- `cafe-order-pickup-collision` (pattern: front-back-of-house)
  - Ask: Do order and pickup crowds collide at one counter point?
  - Fail signal: They collide.
- `cafe-queue-blocking` (pattern: peak-not-average)
  - Ask: Does the queue block the entrance or the dwell seats?
  - Fail signal: It blocks one of them.
- `cafe-dish-return-crossing` (pattern: clean-dirty)
  - Ask: Does dish return cross the pickup crowd?
  - Fail signal: Dirty dishes cross pickup.
- `cafe-exhaust-path` (pattern: invisible-plans)
  - Ask: Is there an exhaust path if the menu needs cooking?
  - Fail signal: No path; the menu fails.
- `cafe-rider-blocking` (pattern: peak-not-average)
  - Ask: Do delivery riders block the queue or the door?
  - Fail signal: They block.
- `cafe-dwell-power-noise` (pattern: invisible-plans)
  - Ask: Do dwell seats lack power or sit in the noise zone?
  - Fail signal: Work seats fail on power or noise.
