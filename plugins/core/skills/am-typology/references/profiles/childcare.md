# Childcare (托育)

- Id: `childcare`
- Set: appendix (outside the core 30; lookup and check work the same)
- Aliases: daycare
- Occupancy tendency (IBC): E, I-4. E above about age 2.5 years; I-4 at or below 2.5 years or for day care of that group.
- Separation intensity: high
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Youngest age group against the 2.5-year line?
- How many classes and children?
- Outdoor play area on site?

## Must-have spaces

- classrooms by age group
- sleep area for infants and toddlers
- child toilets and diaper changing
- kitchen or food service
- teacher office and rest space
- parent reception and pickup area
- outdoor play by age group
- storage for strollers and teaching materials
- isolation and health room

## Circulation

- Streams: children; parents at pickup; teachers; service
- Entrance hierarchy: single controlled parent entrance with sign-in; staff entrance; service entrance

Parent pickup is single-point controlled with access control and sign-in; parents stop at a reception buffer or stay out of classrooms. Child routes between classroom, outdoors, and dining are short and visible. Service (food, linen, refuse) avoids child areas. Teacher sight lines across classrooms and outdoors are part of the circulation design.

## Separation

- **age-groups**: Infant, toddler, and preschool classes and outdoor areas split by age.
- **security**: Boundary works both ways: strangers out, children in.
- **noise-safety**: Sleep splits from activity noise. Kitchen and cleaning chemicals stay out of child reach. Sick children isolate.

## Scale variants

- **small**: Home daycare inside a house: zoned rooms, small headcount.
- **medium**: Centre with several classes and shared dining or multi-use space.
- **large**: Multi-class centre with outdoor play as a system. Pickup peak (car queues and walking safety) and age-split outdoor area drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: varies; see notes
- Grid: varies; see notes
- Notes: Classroom clear height is typically 2.8 to 3.4 m. Ground floor is preferred for egress and direct outdoor access; upper infant rooms need evacuation-crib egress. Slip-resistant, impact-safe floors and low window sight lines apply.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- E against I-4 at about age 2.5 years
- class area per child, toilet ratios, and outdoor area often come from licensing rules, not building code
- accessibility
- pickup traffic safety

## Checks (question, then failure signal)

- `childcare-pickup-boundary` (pattern: controlled-boundary-buffer)
  - Ask: Is pickup single-point controlled?
  - Fail signal: Several uncontrolled entrances exist.
- `childcare-infant-egress` (pattern: peak-not-average)
  - Ask: Can infant rooms evacuate by crib or stroller to an exit?
  - Fail signal: Staff must carry infants down stairs.
- `childcare-play-area-exit` (pattern: three-stream-separation)
  - Ask: Does outdoor play stay clear of streets and car lanes?
  - Fail signal: Play opens straight onto a car lane.
- `childcare-sleep-noise` (pattern: invisible-plans)
  - Ask: Does the sleep area touch activity or kitchen noise sources?
  - Fail signal: It touches.
- `childcare-teacher-sightlines` (pattern: public-private-gradient)
  - Ask: Are there teacher sight-line blind spots at toilets or storage?
  - Fail signal: Blind spots exist; security signal.
- `childcare-chemical-reach` (pattern: clean-dirty)
  - Ask: Are kitchen and chemicals out of child reach?
  - Fail signal: Children can reach them.
