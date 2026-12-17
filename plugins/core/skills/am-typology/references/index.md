# Typology index (core 30 + appendix 7)

Pick the type, then the scale band (small, medium, large), then ask
the threshold questions in the profile. Occupancy is an IBC
tendency, not a ruling. Separation intensity: low, medium,
medium-high, high, extreme (separation itself is the safety rule).
Range strength sits in each profile: `spot-checked` ranges name a
public source checked 2026-12-16; `experience-default` ranges have
no direct source and must be quoted as experience defaults.

## Core 30

| Id | Type | Occupancy tendency | Separation | Scale sensitivity | Aliases |
|---|---|---|---|---|---|
| `hospital` | Hospital | I-2 | extreme | extreme | medical center, inpatient hospital, general hospital |
| `airport-terminal` | Airport Terminal | A-3, B, M | extreme | extreme | terminal, airport, concourse |
| `museum` | Museum | A-3 | high | high | art museum, gallery, exhibition hall building |
| `office` | Office | B | medium | medium | office building, workplace, headquarters |
| `apartment-multifamily` | Apartment / Multifamily | R-2 | medium | high | multifamily, apartment building, residential tower, condominium |
| `hotel` | Hotel | R-1 | high | high | resort, motel, lodging |
| `school-k12` | School (K-12) | E | high | high | school, elementary school, high school, primary school |
| `university-building` | University Building | B | medium-high | high | college building, faculty building, campus building, lecture hall building |
| `library` | Library | A-3 | medium | high | public library, branch library, central library |
| `shopping-mall` | Shopping Mall | M | high | high | mall, shopping centre, shopping center, strip center, retail mall |
| `supermarket` | Supermarket | M | medium-high | high | grocery store, grocery, food store, hypermarket |
| `restaurant` | Restaurant | A-2 | medium-high | medium | dining, food service, bar |
| `cafe` | Cafe | A-2, B | medium | medium | coffee shop, coffeehouse, espresso bar |
| `warehouse-logistics` | Warehouse / Logistics | S-1, S-2 | medium-high | high | warehouse, distribution center, logistics center, fulfillment center |
| `factory-industrial` | Factory / Industrial | F-1, F-2 | high | high | factory, industrial building, plant, manufacturing |
| `laboratory` | Laboratory | B | high | high | lab, research laboratory, wet lab |
| `clinic` | Clinic | B | medium-high | high | outpatient clinic, medical office building, MOB, ambulatory care, surgery center, ASC |
| `nursing-home` | Nursing Home | I-2 | high | high | skilled nursing facility, SNF, nursing facility, care home |
| `kindergarten` | Kindergarten | E | high | medium | preschool, nursery school, early childhood center |
| `gym` | Gym | A-3 | medium-high | high | fitness center, fitness centre, health club, workout gym |
| `theater-performing-arts` | Theater / Performing Arts | A-1 | high | high | theatre, theater, concert hall, opera house, performing arts center |
| `cinema` | Cinema | A-1 | high | high | movie theater, movie theatre, multiplex, picture house |
| `church-worship` | Church / Worship | A-3 | medium | medium-high | church, worship, chapel, mosque, synagogue, temple |
| `parking-garage` | Parking Garage | S-2 | medium | medium | parking structure, car park, garage |
| `transit-station` | Transit Station | A-3 | high | high | station, metro station, subway station, rail station, bus station |
| `data-center` | Data Center | B, S | high | high | datacenter, server farm, colo, colocation |
| `fire-station` | Fire Station | B, S-2 | high | medium | firehouse, fire hall |
| `courthouse` | Courthouse | A-3, B | extreme | high | court building, court |
| `single-family-house` | Single-Family House | R-3 | low | medium | house, detached house, villa, residence |
| `townhouse` | Townhouse | R-3 | medium | medium | rowhouse, row house, terraced house, townhome |

## Appendix (7 more profiles, outside the core 30)

Appendix profiles work the same in lookup and check. They are not
counted in the core 30. Two pairs need care: `nursing-home` (core,
skilled nursing) against `senior-living` (appendix, the wider care
continuum), and `kindergarten` (core, above about age 2.5 years)
against `childcare` (appendix, infants and toddlers included).

| Id | Type | Occupancy tendency | Separation | Scale sensitivity | Aliases |
|---|---|---|---|---|---|
| `police-station` | Police Station | B | extreme | high | police headquarters, substation, precinct |
| `retail-store` | Retail / Store | M | medium | medium | shop, store, retail |
| `stadium-arena` | Stadium / Arena | A-5, A-4 | high | high | stadium, arena, ballpark, sports venue |
| `senior-living` | Senior Living | R-4, I-1, I-2 | medium-high | high | assisted living, CCRC, memory care, retirement community |
| `childcare` | Childcare | E, I-4 | high | medium | daycare |
| `convention-center` | Convention Center | A-3, A-2 | high | high | exhibition center, conference center, expo center |
| `mixed-use` | Mixed-Use | multiple | high | extreme | mixed use, TOD, urban complex, podium tower |

Profile files live in `references/profiles/<id>.md`.
Machine-readable source: `data/typologies.json`.
