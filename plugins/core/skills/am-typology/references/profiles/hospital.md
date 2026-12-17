# Hospital (综合医院)

- Id: `hospital`
- Set: core (one of the core 30)
- Aliases: medical center, inpatient hospital, general hospital
- Occupancy tendency (IBC): I-2. Inpatient care is I-2. Outpatient departments are often B.
- Separation intensity: extreme
- Scale sensitivity: extreme

Numbers in this profile are typical ranges for order-of-magnitude
judgement. They are not code values and not design values. Confirm
occupancy and dimensions with the local code and the authority.

## Threshold questions (ask first)

- Does the project include inpatient beds?
- Does it include surgery or anesthesia?
- Is it a trauma or emergency center?

## Must-have spaces

- emergency department (ED)
- outpatient clinics
- imaging
- laboratory
- operating rooms (OR) with PACU recovery
- intensive care (ICU)
- inpatient nursing units
- pharmacy
- central sterile supply (CSSD)
- kitchen and laundry
- morgue
- loading dock and ambulance bay

## Circulation

- Streams: public and visitors; patients on beds; clinical staff; clean logistics; soiled logistics
- Entrance hierarchy: main (outpatient and visitors); emergency (ambulance apart from walk-in); service dock; staff

Use at least four streams. Separate public lifts, bed lifts, and soiled or service lifts. A large hospital uses a horizontal hospital street with towers off it.

## Separation

- **clean-dirty**: Sterile goods, clean linen, drugs, and food use clean routes. Used instruments, medical waste, soiled linen, and the deceased use soiled routes. The routes do not cross.
- **controlled zones**: The operating suite has three zones: unrestricted, semi-restricted, restricted. The restricted zone opens only from the semi-restricted zone.
- **fire**: Smoke compartments with defend-in-place: move patients horizontally first, not down.

## Scale variants

- **small**: Community or specialty hospital in one block. Streams separate by time and door control. Missing links go to referral or outsourcing.
- **medium**: Hospital street plus a nursing tower. Clean and soiled lifts separate.
- **large**: Medical center with several towers, a logistics level, and teaching or research parts. The problem becomes city-scale flow and phasing.

## Structure, floor height, grid (typical ranges)

- Floor to floor: 4.3 to 4.9 m (typical range)
- Grid: 7 to 9 m (typical range)
- Notes: Operating and imaging floors run higher. Align the grid with the ward module and the OR clear space. Imaging and microscope floors need load and vibration control. Services in the ceiling drive the floor height.
- Range strength: spot-checked. Hospital floor-to-floor 14-16 ft in public floor-height guides; grid 7.2-8.4 m in a structural-grid table. Interstitial hospitals run higher.

## Code watch points

- I-2 egress strategy for people who cannot self-evacuate
- medical gas and graded emergency power
- infection control and pressure gradients
- accessible rooms in a set share of beds
- egress width sized for bed movement, not only headcount

## Checks (question, then failure signal)

- `hospital-clean-dirty-crossing` (pattern: clean-dirty)
  - Ask: Do clean and soiled routes cross anywhere on the plan?
  - Fail signal: Any crossing with no time control or airlock.
- `hospital-ed-to-critical-care` (pattern: three-stream-separation)
  - Ask: Does the ED reach imaging, OR, and ICU on one level or by a dedicated bed lift?
  - Fail signal: The route passes through the public lobby.
- `hospital-or-restricted-door` (pattern: controlled-boundary-buffer)
  - Ask: Does the restricted OR zone have a door straight to a public area?
  - Fail signal: Such a door exists.
- `hospital-smoke-compartment` (pattern: invisible-plans)
  - Ask: Does each nursing unit have a smoke compartment and a horizontal refuge?
  - Fail signal: Patients can only evacuate downward.
- `hospital-dock-vs-ambulance` (pattern: three-stream-separation)
  - Ask: Do the service dock and the ambulance bay share a lane or entrance?
  - Fail signal: They share a lane or entrance.
- `hospital-visitor-lift-control` (pattern: public-private-gradient)
  - Ask: Can visitors ride a lift straight to a nursing floor with no control?
  - Fail signal: They can.
