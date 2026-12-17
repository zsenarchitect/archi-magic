# Cross-typology patterns (12)

These patterns generalize the 37 profiles (core 30 + appendix 7). Run pattern-level checks
first, then the typology-specific checks in each profile.

## 1. Front / back of house (FOH/BOH)

- Id: `front-back-of-house`
- Applies to: hotel, theater, museum, restaurant, retail, convention center, supermarket, cafe, cinema, gym

Guest or public space and service space form two systems. The boundary is continuous. Crossings are few and controlled. Back of house is not leftover space; its share grows with the service level.

## 2. Clean / dirty one-way flow

- Id: `clean-dirty`
- Applies to: hospital, clinic, fire station, laboratory, restaurant, hotel laundry and kitchen, supermarket, nursing home, cafe

Clean goods and soiled goods do not cross. If they must cross, use time separation, an airlock, or a sealed container, and mark the downgrade on the plan. Air pressure follows the same gradient: clean side positive, soiled side negative. Cleanrooms and biosafety labs reverse the direction; do not copy the sign blindly.

## 3. Public-to-private gradient

- Id: `public-private-gradient`
- Applies to: single-family house, apartment, school, library, church, office, townhouse, nursing home

Access tightens step by step from the entrance to the most private room. Each step has a door, a sight line, or an acoustic threshold. An inverted gradient (quiet room at the entrance) or a skipped step (public reaches the private zone) is the failure signal.

## 4. Three-stream separation

- Id: `three-stream-separation`
- Applies to: courthouse, police station, airport terminal, transit station, data center, childcare, kindergarten

Public, restricted, and secure streams do not meet in daily use. Draw all three on one plan and one section. Count the uncontrolled intersections. More than zero is a failure. Egress may merge in an emergency; mark that merge as emergency only.

## 5. Controlled boundary with a buffer space

- Id: `controlled-boundary-buffer`
- Applies to: airport terminal, school, data center, laboratory, fire station, museum, kindergarten, nursing home

A security line, airlock, decontamination room, quarantine room, or fare gate is a space with area, not a line. It holds the queue, the change of clothes, and the check. A boundary drawn as one door usually blocks egress or gets bypassed.

## 6. Service spine

- Id: `service-spine`
- Applies to: shopping mall, hospital, hotel, convention center, warehouse, supermarket

Each served space has a back interface: a rear door, a pantry, or a service room. The service route does not pass through front of house. Examples are the mall service corridor, the hospital logistics level, and the warehouse dock face.

## 7. Noise, smell, and fire compartments are invisible plans

- Id: `invisible-plans`
- Applies to: library, school, hotel, senior living, restaurant, mixed-use, hospital, gym, cinema, townhouse

The noise gradient, the exhaust path, and the smoke compartments do not show on a floor plan. State them as explicit fields in the profile, or no check can find them.

## 8. The peak minute sizes the space, not the average

- Id: `peak-not-average`
- Applies to: airport terminal, stadium, church, school, convention center, transit station, office, cinema, cafe, gym

Security queues, stadium exit, Sunday parking, school drop-off, and elevator peaks size the key spaces. Check the peak scene, not the daily average.

## 9. Scale changes the logic, not only the area

- Id: `scale-is-logic`
- Applies to: all typologies

A small clinic separates by one door; a large one separates by streams. A branch library stacks functions; a central library zones them. Ask the scale band before you apply a profile. A large logic on a small project wastes money. A small logic on a large project fails.

## 10. A threshold flips the occupancy group

- Id: `threshold-flips-occupancy`
- Applies to: restaurant, childcare, senior living, laboratory, parking garage, church, cafe, kindergarten, nursing home

Assembly near 50 people, daycare near age 2.5 years, assisted living by headcount and self-evacuation, chemical control areas, and open versus enclosed parking can each flip the code group. Ask the threshold question first. Do not use a default. See references/occupancy-thresholds.md.

## 11. The large-object route

- Id: `large-object-route`
- Applies to: museum, theater, data center, hospital, warehouse, convention center, gym equipment, cinema seats

Trace the largest object from the dock to its place: crate, scenery, server, bed, trailer, exhibit. Check the smallest door, turn, load, and clear height on the route. One bottleneck fails the route. People routes are often right while object routes are wrong.

## 12. After-hours zoning (lock off part of the building)

- Id: `after-hours-zoning`
- Applies to: school, library, church, shopping mall, university building, mixed-use, gym

When part of the building stays open, the rest locks off as one zone. The open part keeps its own egress and toilets. Test the night scene and the weekend scene, not only the full-open scene.
