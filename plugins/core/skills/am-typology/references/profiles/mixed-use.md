# Mixed-Use (混合用途)

- Id: `mixed-use`
- Set: appendix (outside the core 30; lookup and check work the same)
- Aliases: mixed use, TOD, urban complex, podium tower
- Occupancy tendency (IBC): multiple. Several occupancy groups combined, separated or nonseparated by code strategy. Mixed-use is a combination, not one occupancy.
- Separation intensity: high
- Scale sensitivity: extreme

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Which uses combine, in podium and towers?
- Separated or nonseparated occupancy strategy?
- Phasing: which use opens first?

## Must-have spaces

- no fixed list: the combination defines it
- common form: retail, food, or office podium with housing, hotel, or office towers
- independent entrance, core, and egress per use
- independent metering and management boundary per use
- shared parking and plant with clear splits

## Circulation

- Streams: one public-to-private gradient per use; shared service and loading by time or zone; parking by use
- Entrance hierarchy: street entrance per use, housing lobby clear of the retail concourse; shared dock with time or zone splits; parking entrances by use

Each use keeps its own gradient and street entrance. Loading and refuse may share a dock with time or zone splits. Parking zones and access control match uses. Each tower keeps its own core; the podium roof often becomes housing amenity or terrace.

## Separation

- **occupancy-fire**: Fire separation between occupancies, or a nonseparated strategy with the stricter limits.
- **cross-use-nuisance**: Noise, smell, and vibration across uses: food exhaust, gyms, and parking exhaust against housing.
- **hours-ownership**: Operating hours differ (retail at night, housing quiet). Ownership and management boundaries align with space boundaries.

## Scale variants

- **small**: Ground retail with housing above. Separation by floor slab and independent stairs; exhaust and refuse decide success.
- **medium**: Podium with one tower, shared parking and plant.
- **large**: Transit-oriented or urban complex: several towers and podiums, underground links, shared energy centre. Structural transfer, shared plant, phasing, and cross-use egress and fire systems drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Podium wide grid and high floors against tower small grid and low floors: the transfer level or transfer beams are the cost and risk point. Stacked floor heights fight the zoning height limit. Coordinate parking levels with retail and housing modules.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- multi-occupancy area and height rules, by strictest use or by separation
- accessible route and egress independent per use
- food exhaust, refuse, and loading effects on neighbours often bind approval

## Checks (question, then failure signal)

- `mixed-use-independent-cores` (pattern: three-stream-separation)
  - Ask: Do uses keep independent entrances, cores, and egress?
  - Fail signal: Housing and retail share a core.
- `mixed-use-exhaust-vs-housing` (pattern: invisible-plans)
  - Ask: Does food exhaust avoid housing windows and terraces with a real path to the roof?
  - Fail signal: No path exists.
- `mixed-use-transfer-vs-units` (pattern: scale-is-logic)
  - Ask: Does the transfer level clash with unit or room modules?
  - Fail signal: Columns land mid-unit.
- `mixed-use-parking-access-split` (pattern: controlled-boundary-buffer)
  - Ask: Does parking zoning match use access control?
  - Fail signal: Retail customers can reach housing floors.
- `mixed-use-shared-dock-management` (pattern: service-spine)
  - Ask: Do shared dock and refuse carry time or zone management boundaries?
  - Fail signal: No management boundary exists.
- `mixed-use-phasing-independence` (pattern: after-hours-zoning)
  - Ask: Can the first-phase use egress and run plant without later phases?
  - Fail signal: It depends on a later phase.
