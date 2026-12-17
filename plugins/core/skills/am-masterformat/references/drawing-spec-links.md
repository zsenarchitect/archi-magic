# How drawings and specs link

Drawings say where a thing is, how big it is, and how it joins.
Specs say what it is and how to install it. The MasterFormat number
is the link key between them. Keynotes, schedule codes, submittal
numbers, and cost codes all use the same numbers.

## The project manual (spec book)

- The manual follows MasterFormat order: Division 00 contract
  documents first, then Division 01, then divisions 02 to 49 in
  number order.
- Read the table of contents first. It is the division map of this
  project. It tells you which divisions the project uses, and where
  the specifier put each item. It governs over this skill.
- Each section has three parts: Part 1 General (scope, references,
  submittals, quality, warranty), Part 2 Products, and Part 3
  Execution (installation, field quality control, cleaning).
- Division 01 holds the rules that all sections share. A section
  Part 1 points to Division 01 instead of a copy of the rule.
- A submittal is logged by its section number. The first two digits
  are the division. A submittal log is strong project evidence.

## Keynotes on drawings

- A reference keynote uses the spec section number as its key, for
  example `09 21 16`. A suffix after a dot names a product variant
  in the same section, for example `07 42 13.A11`. The division is
  the first two digits. Confidence is high.
- A sheet keynote is a plain sequence number (1, 2, 3, or K1, K2).
  It is valid on that sheet only. It has no spec number in it. Read
  the legend text on the sheet, then classify the product name.
- In Revit, a keynote is a type parameter. Its value comes from an
  external tab-separated keynote text file: key, description, and
  parent key. The tag shows the number, the text, or both.
- A five-digit number, for example `08710`, is the old 16-division
  system. Map it first: `08710` reads as `08 71 00`. Old Divisions
  2, 15, and 16 split into several divisions, so they need a
  question, not a guess. `scripts/classify.py` does this mapping.

## Detail callouts

- A detail callout, for example `5/A-501`, points to a detail in
  the drawing set. It holds no MasterFormat information. Do not
  read it as a section number.
- The material notes and keynotes inside the detail link to the
  spec.
- One detail joins several divisions. A window sill detail holds
  the window (08), flashing and sealant (07), the interior sill
  board (06), and the finish (09). Classify each material alone.
  Do not give the whole detail one division.

## Schedules and divisions

| Schedule | Main division | Note |
|---|---|---|
| Door schedule | 08 | Hardware set numbers point to `08 71 00`. Door paint is 09. |
| Hardware schedule | 08 | Compare door schedule, hardware sets, and spec. Mismatches cause RFIs. |
| Window and curtain wall schedule | 08 | Glazing is 08. Perimeter sealant and flashing are 07. |
| Room finish schedule | 09 | Floor, wall, and ceiling codes come from Division 09. Casework can be 06 or 12. Signage is 10. |
| Partition types | 09 | Gypsum assemblies are 09. Structural studs are 05. Blocking is 06. Firestopping is 07. |
| Plumbing fixture schedule | 22 | Fixtures are 22. Accessories and compartments are 10. Countertops and casework are 06 or 12. |
| Lighting fixture schedule | 26 | Fixtures and lighting controls are 26. Ceiling openings need Division 09 coordination. |
| Panel schedule | 26 | Panelboards and circuits. |
| HVAC equipment schedule | 23 | Air handlers, fan coils, VAV boxes. Power is 26. Controls are 23 09 or 25. |
| Signage schedule | 10 | The sign is 10. Power to a lit sign is 26. |
| Planting schedule | 32 | Plants and irrigation are 32. Grading is 31. |

## Decision rules for a classifier

1. Text matches `DD LL SS`, with an optional dot suffix: division
   is DD, confidence high.
2. Text is a five-digit legacy number: map it, then read DD. Old
   2, 15, and 16 abstain with candidates and a question.
3. Text is a plain sequence number: do not guess a division. Read
   the legend text and classify the words.
4. A schedule name is context, not proof. "Elevator" in a partition
   schedule usually means the shaft wall (09), not the car (14).
