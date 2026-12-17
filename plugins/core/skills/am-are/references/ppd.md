# Project Planning and Design (PPD) - 17 objectives

Schematic design. It covers site, code, systems, integration and cost.

Objective text below is an original paraphrase. Numbers are the official objective numbers.
Route meanings are in `../SKILL.md`. A support skill helps with part of a checklist item only.

## Section 1 - Environmental Conditions and Context (10-16%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PPD 1.1 | Place the building and site elements from site analysis. | Site plan position, orientation, access and outdoor space. | Check position against setback, sun and flow limits. (model) | checklist (support: `am-model-health`) |
| PPD 1.2 | Set sustainable design principles for the project. | Passive strategy, energy and water goals, material strategy. | Give each goal a measure and an owner. (process) | checklist (support: `am-material-audit`, `am-bep-docs`) |
| PPD 1.3 | Judge how local context should shape design. | Street scale, neighbours and historic character. | Record the context study. Answer each review comment. (judgement) | checklist |

## Section 2 - Codes and Regulations (16-22%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PPD 2.1 | Apply zoning and environment rules to site and building. | Setback, height, coverage, storm water and landscape rules. | Recalculate height, area and setback in the model. (model) | checklist (support: `am-param-qa`, `am-area-report`) |
| PPD 2.2 | Apply building code rules to the design. | Use, construction type, area, height, exit and access rules. | Check exit and access routes. Code values come from the user. (model) | skill: `am-accessibility-plan`, `am-param-qa` |
| PPD 2.3 | Integrate several codes in one design. | Building, fire, access and energy rules can conflict. | Register each code conflict and the reason for the choice. (process) | checklist (support: `am-issue-board`) |

## Section 3 - Building Systems, Materials and Assemblies (19-25%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PPD 3.1 | Set the mechanical, electrical and plumbing concept. | Plant choice and space for shafts, rooms and ceiling zones. | Check plant rooms, shafts and ceiling space are in the model. (model) | checklist (support: `am-model-health`) |
| PPD 3.2 | Set the structure system concept. | Grid, floor system and lateral system with the plan. | Check grid against function, parking and ceiling height. (model) | checklist (support: `am-model-health`) |
| PPD 3.3 | Set special system concepts. | Acoustics, lighting, sprinklers, lifts, security and data. | List special systems. Reserve space and interfaces. (process) | checklist (support: `am-issue-board`) |
| PPD 3.4 | Pick materials and assemblies for program, budget and rules. | Enclosure, roof and interior material choice at concept stage. | Match the material list to performance, budget and code needs. (document) | checklist (support: `am-material-audit`) |

## Section 4 - Project Integration of Program and Systems (32-38%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PPD 4.1 | Set building form and organization. | Mass, plan order, core position and section relations. | Recalculate area, efficiency and core ratio. (model) | skill: `am-area-report`, `am-schedule-view` |
| PPD 4.2 | Integrate building systems in the design. | Structure, services and enclosure coordination at concept depth. | Register main clash and clearance issues. No clash skill exists yet. (model) | checklist (support: `am-model-health`) |
| PPD 4.3 | Integrate program needs in the design. | Function position, area delivery and flow in the plan. | Make a room area variance table against the program. (model) | skill: `am-area-report`, `am-schedule-view` |
| PPD 4.4 | Integrate environment and context conditions. | Orientation, shade, landscape and street edge in drawings. | Match each strategy to one drawing location. (document) | checklist (support: `am-pdf-set-compile`) |

## Section 5 - Project Costs and Budgeting (8-14%)

| ID | Objective (own words) | Daily scene | Check | Route |
|---|---|---|---|---|
| PPD 5.1 | Assess design options against the program. | Compare options for function, experience and risk. | Complete the option matrix. Record the approved choice. (judgement) | checklist (support: `am-issue-board`) |
| PPD 5.2 | Review a cost estimate from others. | Check estimate scope against design scope and find omissions. | Match estimate items to design scope. List omissions. (document) | checklist (support: `am-markup-intake`) |
| PPD 5.3 | Assess design with cost in view, including later upkeep. | First cost against life-cycle cost and replacement cost. | Add a life-cycle cost column to the option table. (judgement) | checklist (support: `am-material-audit`) |
