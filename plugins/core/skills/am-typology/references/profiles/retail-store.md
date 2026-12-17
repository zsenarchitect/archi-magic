# Retail / Store (零售店)

- Id: `retail-store`
- Set: appendix (outside the core 30; lookup and check work the same)
- Aliases: shop, store, retail
- Occupancy tendency (IBC): M. Retail is M. Food parts can be A-2.
- Separation intensity: medium
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Single level or several levels?
- Food retail with cold chain?
- Anchor size or small shop?

## Must-have spaces

- sales floor
- fitting rooms or service counter
- checkout
- stockroom
- staff area
- delivery rear door
- shopfront and sign face

## Circulation

- Streams: customers; staff and restocking
- Entrance hierarchy: customer entrance at the shopfront; delivery rear entrance

Customers browse in a loop or one-way path: entrance, main goods, checkout, exit. Staff and restocking use the short stockroom-to-sales line and do not block the main customer aisle; use set hours or a back corridor.

## Separation

- **public-staff**: Checkout and the stockroom door form the boundary.
- **security**: High-value goods sit in a controlled zone. Fitting rooms balance privacy against theft sight lines.
- **food**: Food retail splits raw from cooked and keeps the cold chain apart.

## Scale variants

- **small**: One space, stockroom in a corner. The shopfront is the advertisement.
- **medium**: Sales floor with a real stockroom and staff area.
- **large**: Anchor store: several levels and entrances, stock system, escalators organize vertical flow. Department zoning and restock efficiency drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 4.5 to 6 m (typical range)
- Grid: 8 to 12 m (typical range)
- Notes: Ground retail floors run 4.5 to 6 m with 3.6 to 5 m clear. Wide, sparse grid. Floor load above office load. Shopfront width is commercial value.
- Range strength: spot-checked. Retail ground floors 14-16 ft floor to floor in public floor-height guides.

## Code watch points

- M occupant load, exit count and width
- accessible aisles and checkout
- stockroom fire separation and sprinklers; high racking adds rules

## Checks (question, then failure signal)

- `retail-store-restock-through-aisle` (pattern: front-back-of-house)
  - Ask: Does restocking cross the main customer aisle?
  - Fail signal: It crosses.
- `retail-store-checkout-queue` (pattern: peak-not-average)
  - Ask: Does the checkout queue block the entrance or egress?
  - Fail signal: It blocks.
- `retail-store-fitting-blind-zone` (pattern: public-private-gradient)
  - Ask: Are fitting rooms a full blind zone for staff sight lines?
  - Fail signal: They are.
- `retail-store-delivery-vs-customer` (pattern: service-spine)
  - Ask: Does delivery share the customer entrance in a large store?
  - Fail signal: It shares.
- `retail-store-deep-store-egress` (pattern: peak-not-average)
  - Ask: Does a deep sales floor rely on one visible exit?
  - Fail signal: Single-exit deep store; egress signal.
