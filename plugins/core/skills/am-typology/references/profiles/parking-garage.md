# Parking Garage (停车楼)

- Id: `parking-garage`
- Set: core (one of the core 30)
- Aliases: parking structure, car park, garage
- Occupancy tendency (IBC): S-2. S-2. Open against enclosed is the fundamental fork.
- Separation intensity: medium
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Open (natural ventilation) or enclosed?
- How many spaces and levels?
- EV charging share and van-accessible route?

## Must-have spaces

- parking levels: stalls, aisles, ramps
- entries, exits, and payment or access control
- stair and lift cores
- payment and management room
- accessible spaces group
- bicycle and EV charging in a modern garage
- drainage and ventilation if enclosed

## Circulation

- Streams: cars; pedestrians to cores; bicycles
- Entrance hierarchy: vehicle entries and exits; pedestrian core entrances; bicycle entrance

Car flow (enter, search, exit) and pedestrian flow (space to core to exit) design apart: pedestrian routes short, visible, and clear of ramps. Forms: flat plate with external ramps, split-level, single or double helix. One-way circulation cuts conflict points.

## Separation

- **car-pedestrian**: Pedestrian routes do not cross ramps or main car aisles unprotected.
- **fire**: Open garages meet natural-ventilation openings; enclosed garages need mechanical ventilation and sprinklers. The garage splits by fire from the building it serves, with independent egress.
- **ev**: EV charging fire risk is a new zoning topic.

## Scale variants

- **small**: One level or ground plus one. Ramps eat a high share of area.
- **medium**: Several flat levels with external or internal ramps.
- **large**: Multi-level helix. Efficiency in area per space drives the plan; about 300 to 350 sq ft per space is the efficient band, as a typical range. Ramp system must fit the site proportions; a narrow site collapses efficiency.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3.1 to 3.7 m (typical range)
- Grid: varies; see notes
- Notes: Double-loaded bay width is typically 16 to 18 m. Clear height floor is about 2.13 m (7 ft); the van-accessible route needs about 2.5 m. Ramp slope up to about 6.7 percent (1:15) is the code-limit order; express ramps run steeper with transition zones. Columns divide the stall width (about 2.7 m) and land on stall lines.
- Range strength: spot-checked. Parking guides: floor-to-floor 10 ft 2 in to 12 ft, double-loaded bay 54-60 ft, car clear height 7 ft, van clearance 98 in, ramp about 6.7 percent.

## Code watch points

- S-2 open-garage ventilation openings and egress distance
- accessible space count, size, and van height
- vehicle barriers, drainage with oil separation
- CO ventilation in enclosed garages

## Checks (question, then failure signal)

- `parking-garage-pedestrian-vs-ramp` (pattern: three-stream-separation)
  - Ask: Do pedestrian routes to cores cross ramps or main aisles unprotected?
  - Fail signal: They cross.
- `parking-garage-column-in-door-swing` (pattern: large-object-route)
  - Ask: Do columns land in car-door swing zones?
  - Fail signal: They do; efficiency and complaint signal.
- `parking-garage-ramp-slope` (pattern: threshold-flips-occupancy)
  - Ask: Do ramp slope and top and bottom transitions stay in limit?
  - Fail signal: Slope over limit or cars ground out.
- `parking-garage-accessible-route` (pattern: public-private-gradient)
  - Ask: Do accessible spaces reach the lift within slope and clear-height limits?
  - Fail signal: Slope or height over limit.
- `parking-garage-area-per-space` (pattern: scale-is-logic)
  - Ask: Is area per space far above the efficient band?
  - Fail signal: It is; plan efficiency fails.
- `parking-garage-entry-queue` (pattern: peak-not-average)
  - Ask: Does the entry queue spill into the street?
  - Fail signal: It spills.
