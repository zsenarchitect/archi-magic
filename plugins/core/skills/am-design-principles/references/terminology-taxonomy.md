# Terminology taxonomy (TAX)

Terms group by aspect of architecture in concept chapters, not by alphabet; an alphabetical index closes the book. This file merges the concept chapters into eight routing classes. The merge is this skill's own work. Source concept: A Visual Dictionary of Architecture, concept chapters. Definitions are not copied; check the book or use the rule text in this skill.

Thresholds in this file are adjustable defaults for review. They are heuristics set for checkability, not claims from the cited books. Record any change in the review input (see SKILL.md).

## TAX-01 Form and space concepts

- Check: Route concept words to this class first: architecture, design, geometry, room, order, ornament, color, light, vision. Check that the team uses one word for one concept.
- Failure signal: One word means different things in different files. Example: order means both ordering principle and classical order, with no distinction.
- Applies: Design discussion and documents.
- Source concept: A Visual Dictionary of Architecture, concept chapters: Architecture, Design, Geometry, Room, Order, Ornament, Color, Light, Vision.
- Scripted check: no, agent judgment

## TAX-02 Structure and force terms

- Check: Route structure topics to CON rules. Class chapters include structure, frame, beam, column, arch, dome, vault, shell, truss, plate, membrane, cable structure, force, load, foundation, soil. Check term accuracy: beam, girder, and truss are not interchangeable.
- Failure signal: Category errors enter formal documents: a truss called a beam, a shell called a roof slab.
- Applies: Structure discussion and documents.
- Source concept: A Visual Dictionary of Architecture, concept chapters: Structure, Frame, Beam, Column, Arch, Dome, Vault, Shell, Truss, Force, Load.
- Scripted check: no, agent judgment

## TAX-03 Construction and material terms

- Check: Route material topics to CON-08 and related rules. Class chapters include construction, material, brick, masonry, concrete, reinforced concrete, stone, wood, metal, glass, ceramic, plastic, plaster, paint, joinery, fastening, hardware. Check that material names pair with construction method names.
- Failure signal: A document names a material with no method: stone with no fixing system and no joint layout.
- Applies: Material and detail discussion.
- Source concept: A Visual Dictionary of Architecture, concept chapters: Construction, Material, Brick, Masonry, Concrete, Stone, Wood, Metal, Glass.
- Scripted check: no, agent judgment

## TAX-04 Building parts and systems terms

- Check: Use this class as a parts checklist with CON-01. Class chapters include building, house, wall, floor, ceiling, roof, door, window, stair, elevator, fireplace, plumbing, electricity, heat, sound, moisture protection, fire safety. Each part system needs an owner and a decided scheme.
- Failure signal: A part appears in drawings with no owner for its system: a stair with flights but no handrail or balustrade design.
- Applies: Scheme review checklists.
- Source concept: A Visual Dictionary of Architecture, concept chapters: Building, Wall, Floor, Ceiling, Roof, Door, Window, Stair, Elevator.
- Scripted check: no, agent judgment

## TAX-05 History and type terms

- Check: Class chapters include history, church, temple, theater, fortification. A historical or type reference must state its period and type traits.
- Failure signal: Elements from different periods and cultures mix under one style claim.
- Applies: Precedent and style discussion.
- Source concept: A Visual Dictionary of Architecture, concept chapters: History, Church, Temple, Theater, Fortification.
- Scripted check: no, agent judgment

## TAX-06 Site and measure terms

- Check: Class chapters include sitework, survey, measure, sustainability. Check units and module declarations (PRO-01, PRO-05, PRO-06).
- Failure signal: Units mix with no labels: mm, m, and ft on one set. A module claim disconnects from real dimensions.
- Applies: Site and dimension documents.
- Source concept: A Visual Dictionary of Architecture, concept chapters: Sitework, Survey, Measure, Sustainability.
- Scripted check: no, agent judgment

## TAX-07 Drawing and tool terms

- Check: Class chapters include drawing and computer graphics. Route drawing topics to GRA rules.
- Failure signal: Rendering vocabulary argues a construction-document question. The category is wrong for the decision.
- Applies: Drawing review discussion.
- Source concept: A Visual Dictionary of Architecture, concept chapters: Drawing, Computer Graphics.
- Scripted check: no, agent judgment

## TAX-08 Terminology governance

- Check: Register each term as: class, concept, checkable rule IDs, source book and chapter. Classify a new term before it enters the list. Merge synonyms. Split homonyms, such as the two senses of order.
- Failure signal: The term list sorts by alphabet with no class and no rule links. You can find the word but cannot use it.
- Applies: Skill maintenance and project glossaries.
- Source concept: A Visual Dictionary of Architecture, whole-book method: concept chapters with an alphabetical index.
- Scripted check: yes, scripts/review.py
