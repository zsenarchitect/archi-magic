# Interior design (INT)

Interior space, program, design vocabulary, building elements,
environmental systems, lighting and acoustics, finish materials, and
furnishings form one interior system. Source concept: Interior Design
Illustrated, chapters Interior Space; Interior Design; A Design
Vocabulary; Interior Building Elements; Interior Environmental Systems;
Lighting and Acoustics; Finish Materials; Furnishings.

Thresholds in this file are adjustable defaults for review. They are
heuristics set for checkability, not claims from the cited books.
Clearance values are general-knowledge ranges. Verify each value
against local code, accessibility rules, and the project engineers.
This file is not an accessibility-route review. Use
am-accessibility-plan for route compliance. Record any threshold
change in the review input (see SKILL.md).

## INT-01 Interior space definition

- Check: For each room, state how floor, walls, and ceiling define the space. State the degree of enclosure: open, partly open, or closed. Check ceiling height, room proportion, and openings against the use. A focus room and a social space need different enclosure.
- Failure signal: Leftover space has no name and no use. A quiet room is fully open to a noisy route. A social space is closed with no visual link. Ceiling height fights the room size with no reason.
- Applies: Interior scheme and test fit; all room types.
- Source concept: Interior Design Illustrated, Interior Space.
- Scripted check: no, agent judgment

## INT-02 Interior passage and turning clearances

- Check: Measure clear width on each interior passage, with furniture and door swings in place. Adjustable defaults: main passage 1.20 m, secondary passage 0.90 m, accessible passage 0.915 m. Check a clear turning circle of 1.50 m diameter where a wheelchair user must turn. Values are general knowledge; verify against local code.
- Failure signal: A passage narrows below the fail default of 0.80 m. Furniture or a door swing cuts the clear width. The turning circle overlaps fixed furniture. The accessible route detours through service space.
- Applies: Interior test fit and scheme development; housing, office, public interiors.
- Source concept: Interior Design Illustrated, Interior Space.
- Scripted check: yes, scripts/review.py

## INT-03 Program to plan traceability

- Check: List each program need with its space, area, and key dimension. Trace each need to a room or a zone in the plan. Trace each room back to a need. Check storage, service, and support space; programs often omit them.
- Failure signal: A program need has no space. A room has no program need. Areas match the program but room shapes cannot hold the use. Support space is missing and takes area from main rooms later.
- Applies: Brief, test fit, and scheme stage; all interior projects.
- Source concept: Interior Design Illustrated, Interior Design.
- Scripted check: no, agent judgment

## INT-04 Interior zoning and adjacency gradient

- Check: Zone rooms by public to private and by noisy to quiet. Check each adjacency pair against the program: near, far, or separated. Put a buffer space or a door between zones that conflict. Check service rooms against the rooms they serve.
- Failure signal: A quiet room opens to a noisy room with no buffer. Private rooms sit on a public route. Service space is far from its users. Guests must cross private zones to reach a shared room.
- Applies: Test fit and scheme stage; housing, office, school, clinic interiors.
- Source concept: Interior Design Illustrated, Interior Design.
- Scripted check: no, agent judgment

## INT-05 Design vocabulary coherence

- Check: State the interior vocabulary: line, shape, texture, color, and light. Each room must use the same vocabulary system, with stated accents. Check repetition and variation across rooms, doors, and built-in elements.
- Failure signal: Each room uses a different style with no system. Accents appear everywhere, so no accent reads. Shapes and lines change at each door with no account.
- Applies: Interior scheme and design development; all room types.
- Source concept: Interior Design Illustrated, A Design Vocabulary.
- Scripted check: no, agent judgment

## INT-06 Color, texture, and perceived scale

- Check: Check color value, texture scale, and pattern size against room size and light. Dark and coarse surfaces make a space read smaller. Light and fine surfaces make a space read larger. Test samples under the real light of the room, not only in a catalogue.
- Failure signal: A small dark room gets dark coarse finishes on all planes. A large pattern repeats at a scale that fights the furniture. Colors shift badly under the installed light. Contrast is too low at steps, edges, and signs.
- Applies: Design development; small rooms, corridors, and feature spaces.
- Source concept: Interior Design Illustrated, A Design Vocabulary.
- Scripted check: no, agent judgment

## INT-07 Floor, wall, and ceiling plane coordination

- Check: Treat floor, walls, and ceiling as one coordinated set of planes. Align joints, grids, and material changes across planes where they meet. The ceiling plane is shared: lights, air outlets, sprinklers, speakers, and structure compete for it. Draw the ceiling with all systems on one plan.
- Failure signal: Floor joints, wall panels, and ceiling grid each follow a different module. Ceiling devices collide or land at random. A material change stops mid-plane with no joint or datum.
- Applies: Design development; office, retail, and public interiors.
- Source concept: Interior Design Illustrated, Interior Building Elements.
- Scripted check: no, agent judgment

## INT-08 Partitions, openings, and built-in elements

- Check: State what each partition must do: divide, carry load, block sound, hold services, or hold storage. Check door and window openings against furniture, daylight, and privacy. Built-in elements must earn their fixed position; loose furniture keeps the plan flexible.
- Failure signal: A partition blocks daylight or air flow with no gain. Doors clash with furniture or with each other. Built-in storage blocks a future layout change. Openings land where furniture must stand.
- Applies: Scheme development and design development; all interior projects.
- Source concept: Interior Design Illustrated, Interior Building Elements.
- Scripted check: no, agent judgment

## INT-09 Environmental systems integration

- Check: Give heating, cooling, ventilation, plumbing, and electrical systems planned space: shafts, ceiling void, plant access, and routes. Align wet rooms and shafts across floors. Check that system routes do not cut structure or block maintenance access.
- Failure signal: Ducts and pipes have no route and steal ceiling height later. Wet rooms stack at random across floors. Valves, filters, and panels have no access. Outlets and controls land behind fixed furniture.
- Applies: Scheme development; all interior projects with services.
- Source concept: Interior Design Illustrated, Interior Environmental Systems.
- Scripted check: no, agent judgment

## INT-10 Thermal comfort and indoor air

- Check: Zone temperature control by use, orientation, and occupancy. Check the air path: supply, return, and fresh air must reach each occupied zone. Check solar gain, drafts at seats, and heat from equipment and people. State the comfort target as a project value; it is not a book claim.
- Failure signal: One control zone serves rooms with opposite sun exposure. Seats sit in a cold draft or in direct sun with no shade. Air short-circuits from supply to return. A crowded room has no fresh-air account.
- Applies: Design development; office, school, housing, and assembly interiors.
- Source concept: Interior Design Illustrated, Interior Environmental Systems.
- Scripted check: no, agent judgment

## INT-11 Lighting layers and daylight

- Check: Give each main space three light layers where the use needs them: ambient light, task light, and accent light. Check daylight depth, glare control, and shade devices. Zone controls by daylight and by use. Check light at the task surface, not only at the ceiling.
- Failure signal: One ceiling grid does all lighting work. Screens face unshaded windows and take glare. Task surfaces sit in shadow. Lights near windows and lights deep in the room share one switch.
- Applies: Design development; office, housing, retail, and gallery interiors.
- Source concept: Interior Design Illustrated, Lighting and Acoustics.
- Scripted check: no, agent judgment

## INT-12 Acoustics and sound control

- Check: State the acoustic need of each room: quiet, speech clarity, or lively. Check sound absorption on room surfaces, sound isolation between rooms, and background noise from systems. Seal gaps at doors and partitions where isolation matters. State numeric targets as project values; they are not book claims.
- Failure signal: Hard parallel surfaces make speech unclear. A quiet room shares a thin partition and an unsealed door with a noisy room. System noise masks speech. Sound travels over a partition through a shared ceiling void.
- Applies: Design development; office, school, clinic, and housing interiors.
- Source concept: Interior Design Illustrated, Lighting and Acoustics.
- Scripted check: no, agent judgment

## INT-13 Finish material suitability

- Check: Match each finish to use, wear, moisture, slip risk, cleaning, and repair. Check transitions between materials: level, joint, and edge protection. Align finish module and cuts with room dimensions. Check fire and health requirements against local code.
- Failure signal: A soft or slippery finish sits in a wet or high-wear zone. Transitions create a trip edge. Off-module cuts waste material at every wall. A finish cannot be cleaned or repaired in place.
- Applies: Design development and specification; wet rooms, entries, and public interiors.
- Source concept: Interior Design Illustrated, Finish Materials.
- Scripted check: no, agent judgment

## INT-14 Furnishing grouping and clearances

- Check: Group furniture by activity: conversation, dining, work, rest. Measure clear space at each group with chairs pulled out and doors open. Adjustable defaults: chair pull-out 0.75 m, walk behind a seated person 0.90 m, bed side 0.60 m, desk chair zone 0.90 m, storage front 0.90 m, gap between seats 0.45 m. Values are general knowledge; verify against local code.
- Failure signal: Chairs cannot pull out without hitting a wall or another chair. A route squeezes behind seated people. Storage doors open into furniture. Furniture scale fights the room: pieces block windows, doors, or each other.
- Applies: Test fit and furnishing layout; housing, office, cafe, and waiting areas.
- Source concept: Interior Design Illustrated, Furnishings.
- Scripted check: yes, scripts/review.py
