# Proportion and scale (PRO)

Proportion systems include the golden section, regulating lines, classical orders, Renaissance theories, Modulor, ken, and anthropometry, plus material, structural, and manufactured proportions. Scale splits into visual scale and human scale. Source concept: Architecture: Form, Space, and Order, chapter Proportion & Scale.

Thresholds in this file are adjustable defaults for review. They are heuristics set for checkability, not claims from the cited books. Record any change in the review input (see SKILL.md).

## PRO-01 Proportioning system declared

- Check: State the proportion basis: golden section, module grid, human measure, material module, or structural span. Give at least three measurable example dimensions. With no declaration, record the design as judged by eye.
- Failure signal: The claim has no matching dimension. Systems mix and contradict each other. Proportion lives in the analysis diagram, not in construction sizes.
- Applies: Concept and scheme; facades, plans.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: no, agent judgment

## PRO-02 Golden section check

- Check: Measure each claimed golden rectangle or division. The ratio target is phi, about 1.618; the larger part is about 61.8 percent of the whole. Adjustable defaults: within 3 percent passes, over 5 percent fails. Require a designer statement or drawing evidence; do not hunt for 1.6 after the fact.
- Failure signal: Deviation over the fail default still claims the golden section. One dimension fits and the rest do not.
- Applies: Scheme review; facade and plan divisions.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: yes, scripts/review.py

## PRO-03 Regulating lines

- Check: Draw diagonals and their parallels on the facade or plan. Main opening edges and division lines must fall on regulating lines. Parallel diagonals mark similar rectangles in one ratio family.
- Failure signal: Main edges miss the lines. Every window has a different ratio, with no family relation.
- Applies: Scheme stage; facade composition.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: no, agent judgment

## PRO-04 Classical orders module

- Check: With classical vocabulary, measure against the lower column diameter D. Common Vignola ratios: Tuscan 7D, Doric 8D, Ionic 9D, Corinthian and Composite 10D. Entablature is about one quarter of column height; pedestal about one third. State which system you use; Greek originals are stockier.
- Failure signal: Column height-to-diameter clearly misses the named order. Capital and entablature proportions disconnect from the shaft. Parts from different orders mix with no account.
- Applies: Scheme stage; classical and neoclassical facades, colonnades.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: yes, scripts/review.py

## PRO-05 Modulor series

- Check: With a Modulor claim, check key dimensions against the series. Red series anchors: 183 cm height, 113 cm navel height (27, 43, 70, 113, 183). Blue series anchor: 226 cm raised hand (53, 86, 140, 226). Check floor height, door height, counter, and seat height.
- Failure signal: Floor and door heights sit near no series value. The design borrows the concept but not the dimensions.
- Applies: Scheme stage; housing, furniture, interiors.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: yes, scripts/review.py

## PRO-06 Ken module

- Check: With a Japanese module claim, check column spacing and room sizes against ken (about 1.82 m, varies by region) and tatami (about 1.8 by 0.9 m). Sizes must be whole or half multiples.
- Failure signal: Spacing is arbitrary under a ken claim. Tatami layout needs many cut pieces.
- Applies: Scheme stage; Japanese housing, tea rooms, timber work.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: no, agent judgment

## PRO-07 Anthropometric floor

- Check: Check clearances against human measure: door clear height, corridor clear width, counter height, seat height, handrail height, ceiling height. Values are general knowledge; verify against local code. No proportion idea may break the use floor.
- Failure signal: A door is low or a corridor narrow for the sake of ratio. Ceiling height oppresses with no spatial reason. Furniture scale disconnects from the body.
- Applies: Scheme development; all building types.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: no, agent judgment

## PRO-08 Material, structural, and manufactured proportions

- Check: Check sizes against material stock (brick, board, curtain-wall unit), economical structural spans, and manufactured component modules. Count non-module cuts.
- Failure signal: Many non-standard cuts; every panel needs trimming. Spans jump with no pattern. Curtain-wall joints miss the column grid.
- Applies: Scheme development and construction documents; prefabrication, curtain walls.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: yes, scripts/review.py

## PRO-09 Visual scale and human scale

- Check: State the intended scale effect: monumental, human, or miniature. Check doors, windows, rails, and steps against the statement. Smaller human references make a building read larger; larger references make it read smaller.
- Failure signal: A claimed intimate building has a three-storey entry. A claimed monument uses house-size references and reads as fragments. References contradict each other on one facade.
- Applies: Concept and scheme; public and memorial buildings.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: no, agent judgment

## PRO-10 Scale references present

- Check: Every rendering, model photo, and elevation in a scale review must carry a readable reference: person, door, car, or tree, at true size. Exclude images with no reference from scale judgment.
- Failure signal: No person and no door; size is a guess. Figures are giants or dwarfs and mislead judgment.
- Applies: Scheme review; all presentations.
- Source concept: Architecture: Form, Space, and Order, Proportion & Scale.
- Scripted check: no, agent judgment
