# Project Development and Documentation (PDD) - 17 objectives

Design development and construction documents.

Objective text below is an original paraphrase. Numbers are the official objective numbers.
Route meanings are in `../SKILL.md`. A support skill helps with part of a checklist item only.

## Section 1 - Integration of Building Materials and Systems (31-37%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PDD 1.1 | Check system integration against project goals. | Enclosure, roof, waterproofing and insulation as one system. | Register system interface issues. Track the close rate. (model) | checklist (support: `am-model-health`, `am-issue-board`) |
| PDD 1.2 | Size mechanical, electrical and plumbing parts. | Equipment, pipe, duct and power sizing. | Check size parameters are complete. Recheck clear height. (model) | skill: `am-param-qa`, `am-model-health` |
| PDD 1.3 | Size the structure system. | Member size, joints, embeds and building interfaces. | Check structure and building models align. List variance. (model) | checklist (support: `am-model-health`) |
| PDD 1.4 | Integrate special systems. | Acoustics, lighting, sprinklers, lifts, security and data in place. | Check device position against ceiling and wall coordination. (model) | checklist (support: `am-model-health`) |
| PDD 1.5 | Detail places where systems meet. | Wall penetrations, terminations, movement joints and curtain wall joints. | List detail drawings. Check coverage of typical conditions. (document) | skill: `am-pdf-set-compile` |
| PDD 1.6 | Coordinate services, structure and special systems. | Combined routes, clash closure and maintenance space. | Keep a clash and clearance log until closed. No clash skill exists yet. (model) | checklist (support: `am-model-health`, `am-issue-board`) |

## Section 2 - Construction Documentation (32-38%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PDD 2.1 | Choose how to show the building design. | Plan, elevation, section, enlarged plan and detail depth and scale. | Match the drawing list to phase depth needs. (document) | skill: `am-pdf-set-compile` |
| PDD 2.2 | Choose how to show site elements. | Site plan, grading, landscape and utility drawing interfaces. | Check site drawings align with building drawings. (document) | skill: `am-pdf-set-compile`, `am-model-health` |
| PDD 2.3 | Detail drawings inside each building system. | Wall, stair, toilet room, door and window details. | Check the detail index is complete and references resolve. (document) | skill: `am-pdf-set-compile` |
| PDD 2.4 | Assemble a clear and coordinated construction set. | Standards for layers, lines, notes and numbers across disciplines. | Compare the set with the drawing list. Check titles and numbers. (document) | skill: `am-pdf-set-compile`, `am-param-qa` |
| PDD 2.5 | Judge and communicate document impact of a change. | Drawings and specifications update together after a change. | List affected drawings. Check version and revision marks. (process) | skill: `am-markup-intake`, `am-safe-change` |

## Section 3 - Project Manual and Specifications (12-18%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PDD 3.1 | Pick and rank the parts needed to write and refine the project manual. | Bid documents, contract conditions and general requirements. | Check manual contents and version consistency. (document) | checklist (support: `am-pdf-set-compile`) |
| PDD 3.2 | Pick and rank the parts needed to write and refine the specifications. | Section choice, performance needs and product needs. | Match specification sections to the drawing material list. (document) | checklist (support: `am-material-audit`) |
| PDD 3.3 | Coordinate specifications with construction drawings. | Drawing notes and specification text must not conflict or repeat. | Make a two-way material table, drawing to specification. (document) | checklist (support: `am-material-audit`, `am-markup-intake`) |

## Section 4 - Codes and Regulations (8-14%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PDD 4.1 | Check building code detail compliance. | Fire separation, exit detail, fire construction and access detail. | Check fire rating parameters, door hardware and access detail. (model) | skill: `am-param-qa`, `am-accessibility-plan` |
| PDD 4.2 | Check special code detail compliance. | Energy, plumbing, electrical and local special rules. | Sign off each item on the special compliance list. (process) | checklist (support: `am-issue-board`) |

## Section 5 - Construction Cost Estimates (2-8%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PDD 5.1 | Check the construction estimate against the design. | Estimate review, value changes and material substitution impact. | Match estimate scope to drawing scope. Log substitutions. (document) | checklist (support: `am-material-audit`) |
