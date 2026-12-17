# Space organization (ORG)

Four spatial relationships (space within a space, interlocking, adjacent, linked by a common space) and five spatial organizations (centralized, linear, radial, clustered, grid). Note: the five form types in the Form chapter share names with the five organizations. Keep the levels apart: form.centralized is massing, org.centralized is space organization. Source concept: Architecture: Form, Space, and Order, chapter Organization.

Thresholds in this file are adjustable defaults for review. They are heuristics set for checkability, not claims from the cited books. Record any change in the review input (see SKILL.md).

## ORG-01 Organization naming

- Check: Name the spatial organization: centralized, linear, radial, clustered, grid, or a stated mix. Point to the evidence: the center, the arms, or the grid module.
- Failure signal: No name fits. The name contradicts the drawing. The mix touches every type and completes none.
- Applies: Concept and scheme; all building types.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-02 Centralized dominance

- Check: Measure the center space against the largest secondary space. Check that secondary spaces surround the center and face it. Adjustable default: a center under 1.5 times the largest secondary space needs height, light, or placement to carry the dominance.
- Failure signal: The center is leftover space. Secondary spaces turn their backs to it. Circulation cuts the center into a corridor.
- Applies: Scheme stage; museums, libraries, religious and memorial work.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-03 Linear sequence

- Check: List the spaces along the sequence in order. State the logic: public to private, dirty to clean, narrative, or process. Check the start and end treatment.
- Failure signal: The order is random. Any two spaces can swap with no effect. The ends look cut off.
- Applies: Scheme stage; exhibitions, schools, hospitals, housing.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-04 Radial arms

- Check: For each arm, name the reason for its direction: view, city axis, function zone, or orientation. Check that the center is a functional or symbolic core.
- Failure signal: Arms point only to make a radial drawing. Arm ends have no terminal space. The center is a traffic island.
- Applies: Concept and scheme; campuses, cultural complexes, transport hubs.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-05 Cluster rationale

- Check: For each cluster, state the grouping basis: function, shared court, common trait, or build phase. Check for a readable gap or link between clusters.
- Failure signal: Clusters exist only on the analysis diagram. All clusters match in size and shape, which is grid or linear, not clustered.
- Applies: Scheme stage; schools, housing groups, resorts, research parks.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-06 Grid module fit

- Check: State the grid module. Check it against the functional unit: desk, classroom, parking stall, ward, shelf. Check how hierarchy appears inside the neutral grid: voids, double height, density change.
- Failure signal: The module fights every room. Rooms need cut corners to fit. The whole building is uniform grid with no hierarchy event. Column grid, partitions, and facade module ignore each other.
- Applies: Scheme stage; offices, labs, parking, storage, libraries.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: yes, scripts/review.py

## ORG-07 Space within a space

- Check: When a large space holds a smaller space, check the ring between them. It must be a designed layer: gallery, light slot, or walkway. Check the inner space for its own enclosure and entry.
- Failure signal: The inner volume sticks to one side. The ring is wide on one side and absent on the other. The inner space needs light and air but has none.
- Applies: Scheme stage; atrium buildings, exhibition halls, housing.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-08 Interlocking spaces

- Check: Name the owner and use of each overlap zone: shared, transition, or contested. Test with furniture that the overlap does not break either space.
- Failure signal: The overlap is unclaimed residue. Furniture shows the overlap is a through-route for one room.
- Applies: Scheme stage; housing, offices, public space.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-09 Adjacent spaces interface

- Check: For each pair of adjacent spaces, check the interface against the relationship: solid wall, opening, or partial screen. Check opening positions against furniture and routes.
- Failure signal: Spaces that need acoustic separation stand open. An opening faces a bed head or a lectern. The interface contradicts the function.
- Applies: Scheme development; all building types.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-10 Linked by common space

- Check: Check that the common space works as a space: enclosure, light, a reason to stay. Check that linked spaces open toward it.
- Failure signal: The common space is enlarged corridor. It has an extreme length-to-width ratio and no place to stay. Entries face away from it.
- Applies: Scheme stage; schools, offices, cultural work.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment

## ORG-11 Organization and circulation congruence

- Check: Overlay the circulation diagram on the organization diagram. The structures must match: centralized with ring or radial routes, linear with sequence routes, grid with grid routes.
- Failure signal: The organization is centralized, but one corridor cuts through the center. The organization is grid, but one route serves all and half the spaces are dead ends.
- Applies: Scheme stage; all building types.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: yes, scripts/review.py

## ORG-12 Growth pattern

- Check: Ask where the building grows at plus 30 percent area. The answer must fit the organization type: linear extends, clustered adds a cluster, grid adds bays, radial adds an arm, centralized resists growth.
- Failure signal: Growth in any direction breaks the center, axis, or grid. Parking or plant occupies the growth land.
- Applies: Concept and scheme; schools, hospitals, campuses, industry.
- Source concept: Architecture: Form, Space, and Order, Organization.
- Scripted check: no, agent judgment
