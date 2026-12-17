# Circulation (CIR)

Five circulation elements: approach, entrance, configuration of the path, path-space relationships, and form of the circulation space. Source concept: Architecture: Form, Space, and Order, chapter Circulation.

Thresholds in this file are adjustable defaults for review. They are heuristics set for checkability, not claims from the cited books. Record any change in the review input (see SKILL.md).

## CIR-01 Approach type

- Check: State the approach: frontal, oblique, or spiral. Check the path geometry against the main facade and the entry.
- Failure signal: The path misses the entry. The entry is out of view at arrival. A claimed frontal approach bends with no account. Cars and people mix with no separation.
- Applies: Site plan and concept; all building types.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment

## CIR-02 Entrance legibility

- Check: Stand at the decision point on the approach. The entry must read by size change, depth, material emphasis, canopy, or steps. Recheck with the three hierarchy devices in ORD-05.
- Failure signal: The entry matches a plain window opening. Several entries have equal weight. The entry hides behind a corner with no sign or guide.
- Applies: Scheme stage; public, commercial, and school buildings.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment

## CIR-03 Entrance placement

- Check: Check the internal layout that the entry point creates. The entry must distribute to the main spaces, or sit at an end to start a sequence on purpose.
- Failure signal: The entry lands at the geometric center when the function needs a sequence, or the reverse. You meet a wall or a stair at the door. Entry and core force crossing routes.
- Applies: Scheme stage; all building types.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment

## CIR-04 Path configuration

- Check: Name the path configuration: linear, radial, spiral, grid, network, or composite. Check congruence with the spatial organization (ORG-11).
- Failure signal: No name fits, which usually means circulation is leftover space. Composite parts meet with no node treatment.
- Applies: Scheme stage; large buildings.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: yes, scripts/review.py

## CIR-05 Decision-point hierarchy

- Check: Mark every path crossing. Rank crossings by flow. Separate main and secondary paths by width, height, length, or placement.
- Failure signal: All crossings look the same. Main and secondary paths match in width and height. Dead ends have no sign.
- Applies: Scheme stage; hospitals, airports, malls, schools.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: yes, scripts/review.py

## CIR-06 Pass by, pass through, or terminate

- Check: For each main space, state the path relation: pass by, pass through, or terminate in. Check the choice against the character of the space.
- Failure signal: A quiet space takes a through-route across its center. A terminal space (hall, gallery end) works as a through space. A pass-by space opens on the blind side of the path.
- Applies: Scheme stage; exhibitions, libraries, housing, offices.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment

## CIR-07 Pass-through zoning

- Check: When a path crosses a space, check the crossing line: axial, along the edge, or diagonal. Furniture must show a clear movement zone and a clear quiet zone.
- Failure signal: The crossing cuts the space into two unusable fragments. Quiet seats face the flow.
- Applies: Scheme development; atriums, reading rooms, offices.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment

## CIR-08 Circulation space form

- Check: Classify each main circulation space: enclosed corridor, open on one side, or open on both sides. Check width, height, light, and view against flow and rank.
- Failure signal: The main public route is a dark narrow corridor. A service route takes the best window wall. Width clearly misses peak flow.
- Applies: Scheme stage; public buildings.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment

## CIR-09 Boundary definition

- Check: State how each circulation boundary reads: wall, colonnade, floor material, level change, or ceiling change. Check how entries open to it: aligned, offset, or enlarged into a node.
- Failure signal: Flow spills into work areas. All doors open the same way, with no node. Boundary devices change across the building with no system.
- Applies: Scheme development.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment

## CIR-10 Vertical circulation placement

- Check: Stairs, lifts, and ramps must land on horizontal route nodes and stay visible. Check alignment between floors. The sequence must continue with no new search on each floor.
- Failure signal: The stair hides at a corridor end with no sign. You exit the stair and lose orientation. The main stair disconnects from the main entry route.
- Applies: Scheme stage; multi-storey buildings.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment

## CIR-11 Level-change handling

- Check: State the device at each level change: steps, ramp, or lift. Steps need marking by light, material, or handrail. Check ramp slope and length (CON-07). Check a continuous accessible route.
- Failure signal: A single unmarked step waits to trip people. The accessible route detours to a back door. The ramp is an arrow; the real length does not fit.
- Applies: Scheme stage; public buildings, landscape.
- Source concept: Architecture: Form, Space, and Order, Circulation.
- Scripted check: no, agent judgment
