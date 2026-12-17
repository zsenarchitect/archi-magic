# Warehouse / Logistics (仓库 / 物流)

- Id: `warehouse-logistics`
- Set: core (one of the core 30)
- Aliases: warehouse, distribution center, logistics center, fulfillment center
- Occupancy tendency (IBC): S-1, S-2. S-1 or S-2 by goods. Office parts are B.
- Separation intensity: medium-high
- Scale sensitivity: high

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- What goods and commodity class for sprinklers?
- Rear-load or cross-dock?
- Automation: conveyors or automated storage?

## Must-have spaces

- storage zone, racking or bulk
- dock group for receiving and shipping
- staging areas
- picking and packing
- office support
- staff rest and changing
- forklift charging and repair
- fire pump room
- truck court and trailer parking
- staff parking apart from trucks

## Circulation

- Streams: goods; forklifts; pedestrians; trucks
- Entrance hierarchy: dock doors; staff and office entrance; truck court gates

Goods flow: dock, staging, storage, picking, dock. Rear-load puts docks on one face; cross-dock runs straight through two faces. People, forklifts, and trucks separate: pedestrian paths marked and railed, staff parking clear of the truck court.

## Separation

- **fire**: High-piled commodity class sets sprinklers (ESFR and similar) and fire-area size.
- **conditioned**: Food and drug zones control temperature. Hazardous goods isolate.
- **nuisance**: Noise and exhaust split from neighbours and offices.

## Scale variants

- **small**: Urban or last-mile warehouse: lower clear height, frequent small vehicles, few docks and more grade doors.
- **medium**: Regional warehouse with racking and a dock group.
- **large**: Distribution center: high clear height, cross-dock, trailer spaces at scale, automation across the floor. Truck court depth, site size, and dock count against throughput drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: 12 to 17 m (typical range)
- Notes: Grid 12 to 17 m typical range: older stock near 12 m, modern Class-A spacing near 15 to 17 m. Modern distribution clear height is typically 9.8 to 12 m; older or light stock runs 5.5 to 8.5 m. The dock face speed bay runs deeper. Dock height about 1.2 m aligns with trailers. Truck court depth starts at about 40 m, deeper with trailer spaces. Floor flatness and load decide forklift and racking use.
- Range strength: spot-checked. Logistics operator guide: Class-A clear height 32-36 ft, column spacing about 50-56 ft (15.2-17.1 m); older stock grids run smaller.

## Code watch points

- S-1 or S-2 by goods; high-piled storage fire rules
- egress distance from the middle of a large floor
- sprinkler water supply
- office separation and accessible staff areas

## Checks (question, then failure signal)

- `warehouse-logistics-staff-vs-truck-court` (pattern: three-stream-separation)
  - Ask: Do staff parking or walking routes cross the truck court?
  - Fail signal: They cross.
- `warehouse-logistics-dock-throughput` (pattern: peak-not-average)
  - Ask: Do dock count and trailer spaces match throughput?
  - Fail signal: Queues spill in front of docks.
- `warehouse-logistics-clear-height-sprinkler` (pattern: large-object-route)
  - Ask: Does clear height keep the sprinkler gap above racking?
  - Fail signal: The gap is short.
- `warehouse-logistics-mid-floor-egress` (pattern: peak-not-average)
  - Ask: Does egress distance from the floor centre stay in limit?
  - Fail signal: It exceeds the limit.
- `warehouse-logistics-forklift-charging` (pattern: invisible-plans)
  - Ask: Is forklift charging ventilated and fire-separated from storage?
  - Fail signal: It mixes with storage.
- `warehouse-logistics-cross-dock-courts` (pattern: service-spine)
  - Ask: Do both cross-dock faces keep full court depth?
  - Fail signal: One face is short; function fails.
