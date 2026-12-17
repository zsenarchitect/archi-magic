# Construction systems (CON)

A system checklist for scheme review: site, foundation, floor, wall, roof, moisture and thermal protection, doors and windows, special construction, finish work, mechanical and electrical systems, materials. Source concept: Building Construction Illustrated, chapter The Building and the system chapters. All numeric ranges in this file are general-knowledge values. They are not values copied from the book. Verify each value against local code and the project engineers.

Thresholds in this file are adjustable defaults for review. They are heuristics set for checkability, not claims from the cited books. Record any change in the review input (see SKILL.md).

## CON-01 Systems checklist

- Check: Walk the system list: site, foundation, floor, wall, roof, moisture and thermal protection, doors and windows, special construction, finish work, mechanical and electrical, materials. For each system, record: decided or open, and the junction with neighbor systems.
- Failure signal: The scheme looks complete, but roof drainage, service shafts, or foundation type are blank. A system first appears in construction documents and overturns the scheme.
- Applies: Scheme review; all building types.
- Source concept: Building Construction Illustrated, The Building.
- Scripted check: no, agent judgment

## CON-02 Structural system naming

- Check: Name the structural system: bearing wall, frame, frame and shear wall, truss, arch, shell, cable or membrane, space grid. Trace the load path from roof to foundation, level by level.
- Failure signal: The load path breaks: a column lands in air, a transfer has no account. The name contradicts the drawing. A large span has no structural idea.
- Applies: Concept and scheme; all buildings.
- Source concept: Building Construction Illustrated, The Building.
- Scripted check: no, agent judgment

## CON-03 Structure and space grid

- Check: Overlay three grids: structural columns, spatial organization (ORG-06), and partitions with facade joints. Check that columns stay out of room use faces, door openings, and corridor clear width.
- Failure signal: A column stands at a room center, in a doorway, or in corridor clear width. Column grids change per floor with no transfer account.
- Applies: Scheme stage; frame buildings.
- Source concept: Building Construction Illustrated, The Building.
- Scripted check: yes, scripts/review.py

## CON-04 Lateral system

- Check: Name what resists wind and earthquake load: shear walls, bracing, rigid frames, or cores. Check both directions, positions, and eccentricity.
- Failure signal: Only a gravity system exists. One core sits in a corner with no balancing measure.
- Applies: Scheme stage; multi-storey and tall buildings.
- Source concept: Building Construction Illustrated, The Building.
- Scripted check: no, agent judgment

## CON-05 Enclosure duties

- Check: Check walls and roof for four duties: water control (drainage path, flashing, drip), thermal continuity (no breaks, no thermal bridges), air tightness, and daylight with ventilation openings. Trace water from roof to ground.
- Failure signal: The roof has no drainage slope or outlet. Insulation breaks at slab and column edges. A large west glass wall has no shade and no opening light.
- Applies: Scheme development; all buildings.
- Source concept: Building Construction Illustrated, Moisture & Thermal Protection.
- Scripted check: no, agent judgment

## CON-06 Stair dimensions

- Check: General-knowledge ranges; verify against local code. Riser about 150 to 175 mm. Tread about 250 to 300 mm. Comfort relation: 2 times riser plus tread about 600 to 640 mm. Headroom at least about 2.0 to 2.1 m. Width about 1.0 m housing, 1.2 m public. Limit risers per flight (commonly 16 to 18) with a landing. Measure each item.
- Failure signal: 2R+T sits clearly outside the comfort range. Headroom strikes heads. Width misses the escape load. Riser heights vary within a flight.
- Applies: Scheme development; all buildings.
- Source concept: Building Construction Illustrated, Special Construction.
- Scripted check: yes, scripts/review.py

## CON-07 Ramp dimensions

- Check: General-knowledge ranges; verify against local code. Accessible ramp slope commonly at most 1:12, gentler is better. Check single-run length, landings, handrails, and edge protection. Measure whether the true length fits the plan.
- Failure signal: The drawing shows a short arrow for a long ramp; real length is under half of need. Slope is steeper than code with no handrail. The ramp ends at a door with no landing.
- Applies: Scheme stage; public buildings, accessible routes.
- Source concept: Building Construction Illustrated, Special Construction.
- Scripted check: yes, scripts/review.py

## CON-08 Material joints

- Check: At each junction of unlike materials, check for a trim, a gap, or a transition piece. Check how thermal movement and settlement absorb. The joint must be buildable, maintainable, and replaceable.
- Failure signal: Unlike materials butt with no trim. Large surfaces have no movement joints. The joint does not exist in the drawing.
- Applies: Construction documents; facades, interiors.
- Source concept: Building Construction Illustrated, Notes on Materials.
- Scripted check: no, agent judgment

## CON-09 Wet zones and shafts

- Check: Check that bathrooms and kitchens stack between floors. Shafts must run through with access for repair. Reserve drainage slope and slab depression.
- Failure signal: A bathroom sits over a bedroom or dining room with no measure. Shafts shift per floor. Drainage runs have no slope space.
- Applies: Scheme stage; housing, hotels, offices.
- Source concept: Building Construction Illustrated, Mechanical & Electrical Systems.
- Scripted check: no, agent judgment

## CON-10 MEP space allowance

- Check: Reserve plant rooms, shafts, ceiling void depth, and equipment delivery routes at scheme stage. Count them in the area. Coordinate roof plant with structure and landscape.
- Failure signal: The area budget is full and services have no place. Ducts eat the ceiling void and floor height fails. Large equipment has no delivery route.
- Applies: Scheme stage; public buildings.
- Source concept: Building Construction Illustrated, Mechanical & Electrical Systems.
- Scripted check: no, agent judgment

## CON-11 Foundation and site

- Check: Check the foundation type against soil, water table, frost depth, and neighbor buildings. Coordinate basement extent with structure above, landscape, and buried services.
- Failure signal: The foundation type is fixed with unknown soil. The basement reaches the boundary with no work space. Foundations fight retained trees or services.
- Applies: Concept and scheme; all buildings.
- Source concept: Building Construction Illustrated, Foundation Systems.
- Scripted check: no, agent judgment

## CON-12 Member size sanity

- Check: General-knowledge magnitude check. Beam depth is roughly span divided by 12 to 18. Slab thickness grows with span. Column size grows with floors and span. Use magnitudes to catch clearly wrong sizes; a structural engineer confirms all sizes.
- Failure signal: A 15 m span has a 400 mm beam. Columns are thin against the floor height. One member size serves the whole building at every span.
- Applies: Scheme review; structural coordination.
- Source concept: Building Construction Illustrated, The Building.
- Scripted check: no, agent judgment
