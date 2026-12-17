# Restaurant (餐厅)

- Id: `restaurant`
- Set: core (one of the core 30)
- Aliases: dining, food service, bar
- Occupancy tendency (IBC): A-2. A-2 at 50 or more occupants. A small shop can be B.
- Separation intensity: medium-high
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Seat count against the 50-occupant line?
- Cooking type and exhaust route to the roof?
- Takeout and delivery share?

## Must-have spaces

- dining area
- kitchen in one-way order: storage, preparation, cooking, pass, dish return and washing
- bar by concept
- cold and dry storage
- staff changing
- refuse and grease room
- delivery access
- toilets
- takeout pickup point

## Circulation

- Streams: diners; servers and food; delivery riders; refuse
- Entrance hierarchy: diner entrance with waiting; staff and delivery entrance; takeout pickup point

Diners and staff-food run as two lines. Service from the pass to tables is short and step-free. Delivery riders split from dine-in waiting. The kitchen flows one way; dirty dish return does not cross the pass.

## Separation

- **clean-dirty**: Raw against cooked, clean dishes against dirty returns, inside the kitchen.
- **exhaust**: Cooking exhaust splits from dining and neighbours. Refuse smell splits from the entrance.
- **acoustic**: Kitchen and bar noise grade against dining.

## Scale variants

- **small**: Fast food or small restaurant: kitchen share high, seats few, back-of-house compressed. Exhaust and refuse decide success.
- **medium**: Full kitchen with bar, storage, and staff areas.
- **large**: Banquet or food hall: zoned kitchens, banquet service corridors, central-kitchen delivery. Pass distance and service-station spread drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Dining clear height is typically 3 to 4.5 m. The kitchen needs an exhaust shaft to the roof. Keep columns clear of table modules and the equipment line. Floor drainage, slip resistance, and cold-room load apply.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- A-2 at 50 or more occupants; small shops can be B
- kitchen hood suppression and grease separation
- health code often runs finer than building code
- accessible seats and toilets
- occupant load by seats or area

## Checks (question, then failure signal)

- `restaurant-kitchen-one-way` (pattern: clean-dirty)
  - Ask: Does the kitchen flow one way, with dirty returns clear of the pass?
  - Fail signal: Flow reverses across the pass.
- `restaurant-exhaust-path` (pattern: invisible-plans)
  - Ask: Is there an exhaust path to the roof, above all in a mixed building?
  - Fail signal: No path; the scheme fails.
- `restaurant-refuse-route` (pattern: clean-dirty)
  - Ask: Does the refuse route avoid dining and the main entrance?
  - Fail signal: It passes through one of them.
- `restaurant-takeout-blocking` (pattern: peak-not-average)
  - Ask: Does takeout pickup block waiting or the entrance?
  - Fail signal: It blocks.
- `restaurant-server-vs-toilet-queue` (pattern: front-back-of-house)
  - Ask: Do server routes cross the toilet queue?
  - Fail signal: They cross.
- `restaurant-storage-delivery-distance` (pattern: service-spine)
  - Ask: Do cold and dry storage sit near delivery, clear of dining?
  - Fail signal: Goods cross dining to reach storage.
