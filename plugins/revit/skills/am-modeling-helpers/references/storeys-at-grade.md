# Storeys at grade: outside doors and 3D, not level names

Read this before you plan an entrance, an accessible route, egress,
or a public-space rule. On a sloped site, two or more storeys can be
at grade. "At grade" means: a person walks in from the ground.
Level names and level numbers do not show this. The site model often
stops too low to show it. The outside doors show it, and the
architect confirms it.

Verified in Revit 2026.3 (pyRevit 7.1.0, IronPython and CPython) on a small test model with two storeys at grade and flat ground. Not verified: a real project, linked site models, curtain-wall doors. The unit tests use stand-ins for the Revit API.

## Step 1: read

Tell the user that room names, room numbers, door marks, element ids,
and site points near doors leave the machine. Then run
`scripts/read_storeys_at_grade.py` with `run_query` (loader in
SKILL.md). Pass `phase_id` when the model has several phases. The
default is the last phase. From Room and To Room depend on the phase.
Save the result as `storeys.json`.

## Step 2: report

```text
python scripts/storeys_report.py --read storeys.json
```

Show all tables and notes to the user.

An outside door is a door with a room on one side only, or a door in
an exterior wall type. The report counts them for each level. It gives
the evidence for each door:

| Evidence | Weight | What is not certain |
|---|---|---|
| exterior wall type, room on one side | entrance | a balcony or roof door looks the same |
| room on one side only, other wall type | weak | shaft, unplaced room, roof or balcony door |
| exterior wall type, no room | weak | rooms not placed, or not the outside face |
| exterior wall type, room on each side | weak | wrong wall type, or an outside space with a room |

A level with an entrance door is "at grade (from doors)". More than one
level can be at grade: say so. A level with weak doors only is
"possible at grade". Ask about it. Do not leave it out.

## Step 3: compare with the site model

The script reads Topography and Toposolid, also from loaded links. It
looks for ground near each outside door. When the ground does not reach
a level with outside doors, the report says "site model incomplete at
this level". Never call that level "above ground". The site model is
often not complete. The default tolerance is 0.5 m
(`--site-tolerance-m`). This is an example value, not a code value.

## Step 4: the architect confirms

Ask the architect to look at each listed level in a 3D view or a
section. Ask which doors are real entrances. Then run again:

```text
python scripts/storeys_report.py --read storeys.json --confirmed-level "Level 1" --confirmed-level "Level 3" --entrance <door ids> --not-entrance <door ids>
```

Exit code 1 means not confirmed. Do not use the result for a decision
about entrances, an accessible route, egress, or public space. Exit
code 0 means each level with a result is confirmed. Exit code 2 means
bad input.

## Step 5: classify spaces by their links

Do not classify a space by its room name. A lobby with any name is
entrance space when it opens to an outside entrance:

- directly, or
- through a vestibule. The script takes a room as a vestibule when it
  has an outside door, is small (25 m2 or less), and has doors to two
  other rooms at most. Change this with `--vestibule-max-area-m2` and
  `--vestibule-max-neighbours`.

A room next to a larger room that opens outside is listed as "confirm".

## Limits

- Doors and rooms of linked models are not read.
- Two rooms with no door between them (a room separation line) give no
  link.
- A shaft or a roof door can look like an outside door. The architect
  decides.
- This step does not check that ground is too high for a door. Use
  [ground-against-floor.md](ground-against-floor.md) for that.
