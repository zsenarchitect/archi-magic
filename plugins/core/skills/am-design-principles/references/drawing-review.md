# Drawing review (GRA)

Drawing systems (multiview, paraline, perspective), line types and weights, and presentation conventions. Source concepts: Architectural Graphics, chapters Architectural Drafting, Architectural Drawing Systems, Multiview Drawings, and Architectural Presentations. Line-weight values follow general drafting practice, not values copied from the book.

Thresholds in this file are adjustable defaults for review. They are heuristics set for checkability, not claims from the cited books. Record any change in the review input (see SKILL.md).

## GRA-01 Line-weight hierarchy

- Check: Plans, sections, and elevations need at least four readable line weights: cut outline heaviest, near visible edges next, far edges lighter, surface texture and annotation lightest. Check the printed or exported sheet.
- Failure signal: One weight serves the whole drawing. Cut walls match furniture lines. Texture outweighs outline and steals attention.
- Applies: Scheme and construction documents; all drawings.
- Source concept: Architectural Graphics, Architectural Drafting.
- Scripted check: yes, scripts/review.py

## GRA-02 Cut logic

- Check: Check the plan cut height (commonly about 1.2 m; general knowledge). It must pass through door and window openings. Cut elements read heaviest, with poche fill if used. Elements above the cut (beams, wall cabinets, roof overhang) read dashed.
- Failure signal: Walls read as plain outlines with no cut. Elements above the cut read solid and mix with elements below. Cut height jumps with no note.
- Applies: Plan review.
- Source concept: Architectural Graphics, Multiview Drawings.
- Scripted check: no, agent judgment

## GRA-03 Line-type semantics

- Check: Fix one meaning per line type across the set: solid for visible, dashed for hidden or above, chain for axes and centers, break line for omitted continuation. Provide a legend.
- Failure signal: One line type means different things on different sheets. Dashed means hidden, demolition, and future work at once. No legend exists.
- Applies: Full drawing sets.
- Source concept: Architectural Graphics, Architectural Drafting.
- Scripted check: yes, scripts/review.py

## GRA-04 Projection choice

- Check: Match the drawing system to the question: multiview (plan, elevation, section) for measure and construction, paraline (axonometric, oblique) for volume and construction relations, perspective for human experience.
- Failure signal: A perspective rendering answers a dimension question. A plan answers an experience question. An axonometric claims to show the interior with no cut.
- Applies: Scheme presentation.
- Source concept: Architectural Graphics, Architectural Drawing Systems.
- Scripted check: no, agent judgment

## GRA-05 Plan, section, and elevation registration

- Check: Spot-check correspondence across the three views: section cut marks, grid numbers, floor heights, opening positions. In sections, cut parts read heaviest, distant parts lightest, and the ground line anchors the sheet.
- Failure signal: Section openings miss plan openings. Elevation floor heights disagree with the section. The section mark points against the section view direction.
- Applies: Scheme and construction documents.
- Source concept: Architectural Graphics, Multiview Drawings.
- Scripted check: no, agent judgment

## GRA-06 Annotation completeness

- Check: Each sheet needs: title, scale, north point on plans and site plans, grid lines, level marks, dimension chains (overall, grid, opening), and material or detail references.
- Failure signal: No scale and no north point. Dimension chains miss a level; builders must calculate on site. The level datum is unclear.
- Applies: Full drawing sets.
- Source concept: Architectural Graphics, Architectural Presentations.
- Scripted check: yes, scripts/review.py

## GRA-07 Graphic symbols

- Check: Door and window swings, stair up and down arrows with break lines, sanitary fixtures, section marks, and detail references must follow common convention and stay consistent across the set.
- Failure signal: Invented symbols have no legend. A stair arrow contradicts the up and down relation. A door swing fights the plan layout.
- Applies: Plans and details.
- Source concept: Architectural Graphics, Architectural Presentations.
- Scripted check: no, agent judgment

## GRA-08 Sheet hierarchy

- Check: A sheet and a set need a reading order: whole before part, main drawing before support drawings. Title, sheet number, and scale sit in one system. White space and alignment form a system.
- Failure signal: Elements scatter at random. The main drawing does not stand out. Every sheet uses a different layout. Annotation covers the drawing.
- Applies: Scheme presentation and construction documents.
- Source concept: Architectural Graphics, Architectural Presentations.
- Scripted check: no, agent judgment

## GRA-09 Rendering consistency

- Check: Check renderings for one light direction, consistent shadows, true-size people, trees, and cars (PRO-10), and materials without excess gloss.
- Failure signal: Shadows from several suns contradict each other. Figure scale is false. The rendering hides design problems: trees cover the facade, night view hides the massing.
- Applies: Scheme review.
- Source concept: Architectural Graphics, Rendering Tonal Values.
- Scripted check: no, agent judgment

## GRA-10 Diagram and drawing consistency

- Check: Analysis diagrams (axis, circulation, organization, massing generation) must overlay the design drawings. Claimed order must measure true on the design drawing (ORD-01, ORG-01).
- Failure signal: Diagram arrows have no counterpart in the design. Diagram scale differs from drawing scale; the diagram stretches in secret.
- Applies: Scheme review; competitions.
- Source concept: Architectural Graphics, Freehand Drawing.
- Scripted check: no, agent judgment
