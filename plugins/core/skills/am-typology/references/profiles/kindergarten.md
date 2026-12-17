# Kindergarten (幼儿园)

- Id: `kindergarten`
- Set: core (one of the core 30)
- Aliases: preschool, nursery school, early childhood center
- Occupancy tendency (IBC): E. Children above about 2.5 years are typically E. Younger infants and toddlers sit in the childcare appendix profile (I-4 tendency).
- Separation intensity: high
- Scale sensitivity: medium

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Youngest age group against the 2.5-year line?
- How many classes and children?
- Outdoor play area on site, and shaded?

## Must-have spaces

- classrooms by age group
- entry reception and pickup buffer
- child toilets near classrooms
- multipurpose and dining space
- kitchen or food service
- teacher office and rest space
- health and isolation room
- storage for teaching materials and strollers
- outdoor play by age group

## Circulation

- Streams: children between classroom, dining, and outdoors; parents at drop-off and pickup; teachers supervising; service: food, linen, refuse
- Entrance hierarchy: single controlled parent entrance with sign-in; staff entrance; service entrance

One controlled door works both ways: strangers stay out, children stay in. Classroom, toilets, and outdoor play sit close and visible. Pickup is a daily pulse; the reception buffer holds it so classrooms stay calm.

## Separation

- **security-boundary**: The boundary is a staffed buffer space, not one door.
- **loud-quiet**: Active play and music split from nap and quiet rooms.
- **age-groups**: Classes and outdoor areas split by age and size.
- **hazards**: Kitchen, cleaning chemicals, and hot water stay out of child reach.

## Scale variants

- **small**: One or two classes: rooms time-share dining and play. One adult can see the whole group.
- **medium**: Several classes share a hall, kitchen, and outdoor play. Age groups zone apart.
- **large**: Many classes form neighbourhoods of classrooms. Pickup traffic, car queues, and age-split outdoor area drive the plan.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 3.2 to 4 m (typical range)
- Grid: 6 to 9 m (typical range)
- Notes: Classroom clear height is typically 2.8 to 3.4 m. Ground floor is preferred for egress and direct outdoor access. Low window sills, child-height fixtures, and impact-safe, slip-resistant floors apply.
- Range strength: experience-default. Experience default by analogy with related types. No direct public source checked 2026-12-16.

## Code watch points

- E tendency above about age 2.5 years
- licensing rules for class area, toilets, and outdoor area
- egress for young children
- safeguarding and controlled entry
- playground safety and shade

## Checks (question, then failure signal)

- `kindergarten-pickup-boundary` (pattern: controlled-boundary-buffer)
  - Ask: Is pickup single-point controlled with a buffer space?
  - Fail signal: Several uncontrolled entrances exist.
- `kindergarten-classroom-outdoor` (pattern: public-private-gradient)
  - Ask: Does each classroom reach daylight and outdoor play directly or near-directly?
  - Fail signal: Classrooms are internal and dark.
- `kindergarten-sightlines` (pattern: public-private-gradient)
  - Ask: Are there teacher sight-line blind spots at toilets or storage?
  - Fail signal: Blind spots exist; security signal.
- `kindergarten-loud-quiet` (pattern: invisible-plans)
  - Ask: Do nap and quiet rooms touch play or kitchen noise?
  - Fail signal: Noise reaches resting children.
- `kindergarten-play-car-lane` (pattern: three-stream-separation)
  - Ask: Does outdoor play open straight onto a street or car lane?
  - Fail signal: Play meets traffic with no buffer.
- `kindergarten-chemical-reach` (pattern: clean-dirty)
  - Ask: Are kitchen and chemicals out of child reach?
  - Fail signal: Children can reach them.
