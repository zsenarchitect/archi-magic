# Ground against floor: site check before outside doors

Read this recipe before the first outside door, window, or
service room on an outside wall. A door in a wall where the
ground outside stands above the floor opens into earth.
Three site-data errors cause this. Each error has a check here.
To find which storeys are at grade at all, read
[storeys-at-grade.md](storeys-at-grade.md) first.

The script is `scripts/ground_against_floor.py`. It runs with
Python 3, standard library only. Exit code 0 means done. Exit
code 1 means the check failed: stop. Exit code 2 means bad input.

## Step 1: prove the survey frame

Do not read survey heights with model coordinates.
The site plan can be rotated against the survey. In the field
case behind this recipe, the frame error reached 840 mm.
After a fit, the error fell to 8 mm rms.

1. Take 3 to 5 points with a known position and height in both
   the survey and the model.
2. Write them as control points and run the fit:

   ```text
   python scripts/ground_against_floor.py fit control.json
   ```

   The input lists `control` points with `survey` and `model`
   `[x, y, z]` in meters, and a `limit_m` that the user sets.
3. Report the rotation, the shift, the rms error, and the worst
   control point. When the worst error is above the limit, stop.
   The survey frame is not proven. Do not read heights from it.
4. Transform every survey height with the fitted rotation,
   shift, and height offset before you use it.

## Step 2: take the floor height from the right level value

Use `Level.ProjectElevation` for the floor height.
Do not use `Level.Elevation`. The two values differ when the
project base point moves. See issue #428.

## Step 3: read the ground along the full wall

Read ground points along the full length of each outside wall,
at a fixed spacing, for example every 1.5 m.
Do not report a range from one point. In the field case, the
ground rose by more than 1 m from one end of a wall to the
other. One corner reading hid the rise.

Say which ground each number is:

- Natural ground: the survey ground, before grading.
- Graded ground: the ground in the model, after grading.

A survey shows natural ground only. A model can hold lowered
graded ground near an entry. Both sources are needed. Run the
wall table once per source, and label each table.

```text
python scripts/ground_against_floor.py wall walls.json
```

Each wall gives `length_m`, `floor_elevation_m`, `ground_kind`
(`natural` or `graded`), and `samples` with `at_m` and
`height_m` in the model frame. The output table gives, per wall:
ground above floor at the start, at the end, highest, and
lowest, and an outside-door verdict. One sample, a wide sample
gap, or samples that miss a wall end return "unknown: not
enough evidence". Unknown is not a pass.

## Step 4: show the table before you propose a door

Show the wall table to the user before the first outside door,
window, or service room on that wall. A wall whose ground is
above the floor by more than the door limit gets no outside
door at floor level. Options are a raised threshold with steps,
a light well, a door on another wall, or graded ground that the
design actually builds. Name the option; do not hide the bank.

An outside door also needs a step-free route. For the route
check, use `am-accessibility-plan`.

## Not verified

The fit was tested on one site only, in the field case behind
this recipe. The script tests use synthetic control points and
walls. Graded ground read along walls in a live model is not
verified in this repository.
