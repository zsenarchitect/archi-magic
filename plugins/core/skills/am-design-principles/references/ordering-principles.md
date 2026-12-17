# Ordering principles (ORD)

Ordering principles organize form and space: axis, symmetry, hierarchy, datum, rhythm and repetition, and transformation. Source concept: Architecture: Form, Space, and Order, chapter Principles.

Thresholds in this file are adjustable defaults for review. They are heuristics set for checkability, not claims from the cited books. Record any change in the review input (see SKILL.md).

## ORD-01 Axis legibility

- Check: Draw each claimed main axis. Name the two end points that define it. Ask a third person to point to the axis in 10 seconds, with no explanation.
- Failure signal: The axis exists only in the design text. An end has no termination. An unrelated volume cuts the axis with no account.
- Applies: Concept and scheme stage; memorial, campus, cultural work, site plans.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: no, agent judgment

## ORD-02 Axis hierarchy

- Check: List all axes. Rank them as main, secondary, or local. Check each crossing for a node: more space, light, or height.
- Failure signal: Axes of equal strength compete. A crossing is a plain corridor junction. A secondary axis is longer or wider than the main axis.
- Applies: Scheme stage; large complexes, campuses.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: no, agent judgment

## ORD-03 Symmetry type

- Check: State the symmetry type: bilateral (mirror about an axis) or radial (about a center). List the matched elements on both sides. Check that the axis or center and the symmetry agree.
- Failure signal: The design claims symmetry, but bays or openings do not align. Local symmetry fights the whole with no transition.
- Applies: Scheme stage; facade and plan composition.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: yes, scripts/review.py

## ORD-04 Intentional asymmetry

- Check: For each asymmetric element in a symmetric whole, name its reason: function, entry, or view. Check that a hierarchy device marks it (see ORD-05).
- Failure signal: The break has no reason and no emphasis. It reads as a drawing error. Too many breaks dissolve the order.
- Applies: Scheme development.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: no, agent judgment

## ORD-05 Hierarchy by size, shape, or placement

- Check: For each important element (main entry, main space, core), check at least one device: unusual size, unique shape, or key placement. Check that minor elements do not take these devices.
- Failure signal: Main and minor entries match in width, height, and material. All spaces have equal size and height. Importance exists only as a label.
- Applies: Concept to scheme; all building types.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: no, agent judgment

## ORD-06 Hierarchy and function match

- Check: Rank spaces by functional importance. Rank them again by formal hierarchy. Compare the two orders. Give a reason for each mismatch.
- Failure signal: The most important function sits in the worst place. Service space takes the axis end or the center.
- Applies: Scheme stage; hospitals, schools, theaters.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: no, agent judgment

## ORD-07 Datum continuity

- Check: Name the datum: a line, a plane, or a volume. Check that it stays continuous. Check that the elements it orders align to it, touch it, or measure from it.
- Failure signal: The datum breaks or changes level with no account. Half the elements ignore it. Two datums contradict each other.
- Applies: Scheme stage; facades, sections, site plans, additions.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: no, agent judgment

## ORD-08 Rhythm countability

- Check: Measure the spacing sequence of repeated units: columns, bays, windows, fins. The sequence must be equal, or a pattern you can state in one sentence.
- Failure signal: The spacing has no pattern. Unit sizes drift at random. The rhythm has no end treatment at corners.
- Applies: Scheme stage; facades, colonnades, standard floors.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: yes, scripts/review.py

## ORD-09 Repetition with accent

- Check: In a long repeated sequence, look for an accent: a larger entry, a corner treatment, an end stop. The accent needs a reason: midpoint, end, or entry alignment. Adjustable default: flag more than 7 identical units in a row with no accent.
- Failure signal: The repetition has no start and no end. Accents appear at random, with no link to function.
- Applies: Scheme stage; long facades, housing, offices, storage.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: no, agent judgment

## ORD-10 Transformation traceability

- Check: Ask for the prototype. Ask for 3 to 5 discrete operations from prototype to scheme. Each operation must answer a named condition: site, orientation, function, or code.
- Failure signal: No one can name the prototype. Operations answer no condition. The prototype identity is gone, but the story still claims it.
- Applies: Concept and scheme review; competitions, type-based design.
- Source concept: Architecture: Form, Space, and Order, Principles.
- Scripted check: no, agent judgment
