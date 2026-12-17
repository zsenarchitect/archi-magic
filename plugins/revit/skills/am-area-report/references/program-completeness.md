# Program completeness: required rooms from all owner documents

Read this recipe before the first layout, before the building
outline is fixed, and again before you report a model as
complete. The space schedule is not the full program. Required
service rooms often stand in other documents: design standards,
memos, a corrections log, room data sheets. In the field case
behind this recipe, about nine required service rooms had no
placed room when the outline was already fixed. The rooms then
had to go into a finished plan.

## Step 1: list all owner documents

List every owner document, not only the schedule:

- Space schedule.
- Design standards.
- Memos and a corrections log. A log can say that its rooms
  come in addition to the schedule.
- Room data sheets.

Record the date of each document. The date decides conflicts.

## Step 2: build one table of required rooms

One row for each required room:

- Room name and minimum size.
- Floor.
- Adjacency: what the room must sit near or far from.
- Door and plumbing rules. Examples: an outside door, stacked
  rooms on two floors, no plumbing above a network room, a
  minimum clear rectangle.
- Source document for the row.

Read the hard rules now, before the first layout drawing.
A stacked-room rule or a no-plumbing rule read after the first
drawing costs a redraw.

## Step 3: check the table against the model

Write the table and the model rooms as one JSON file. Run:

```text
python scripts/program_completeness.py program.json
```

The input shape and the exit codes stand in the script header.
The output gives one row per required room with a status:

- `placed`: a placed model room with an area above zero.
- `unplaced`: a room element with the name exists, but it is not
  placed or its area is zero. Old unplaced room elements make a
  model look more complete than it is. Unplaced is not present.
- `missing`: no model room carries the name.

A row that is not in the schedule says so: "not in the
schedule, required by" its source document. A placed room below
its minimum size is flagged with both numbers.

## Step 4: mark conflicts between documents

When two documents require the same room with different values,
the output lists a conflict with both sources and both dates.
The table keeps the newer document value. Show the conflict to
the user. Do not pick a value in silence.

One owner number can stand in many files. When the user changes
such a number, search workbooks, text files, and data sheets
for every copy. Report each copy you find.

## Step 5: report two counts

Report two counts, every time: required rooms, and placed
rooms. Then list the unplaced and missing rooms by name, with
the source document that requires each one. Never report a
model as complete while a required room is unplaced or missing.

## Not verified

The recipe was not tested on a second brief. The script tests
use a synthetic brief. Room name matching is exact after case
and space normalization; a renamed room reports missing until
the table uses the model name.
