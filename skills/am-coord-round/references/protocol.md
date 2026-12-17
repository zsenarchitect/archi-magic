# Coordination round protocol

Detail for am-coord-round. The SKILL.md holds the rule and the steps.
This file holds the formats and one worked example.

## Change order format

One JSON object. The script validates it at `init`.

```json
{
  "id": "CO-100",
  "title": "Two-storey house, ground floor changes",
  "changes": [
    {"id": "C1", "text": "Remove wall W-1. Keep one flat ceiling, no soffits."},
    {"id": "C2", "text": "Add an 8 ft island with a prep sink."},
    {"id": "C3", "text": "Move the laundry room upstairs."}
  ],
  "disciplines": ["structural", "hvac", "electrical", "plumbing"],
  "elements": [
    {"id": "E1", "name": "flush beam on two posts", "status": "NEW"},
    {"id": "E3", "name": "wall W-1", "status": "DEMOLISHED"},
    {"id": "E4", "name": "stair and roof", "status": "UNCHANGED"}
  ]
}
```

Rules the script checks:

- `id` and `title` are non-empty text.
- At least one change. Change ids are unique. Each change has text.
- At least one discipline. Discipline names are unique.
- Element status is NEW, DEMOLISHED or UNCHANGED. Element ids are
  unique. The `elements` list is optional.

Write changes as the client stated them. One change per line item.
Do not mix two client decisions in one change.

## The two counters

| Counter | Counts | Source |
|---|---|---|
| CLASHES | Geometry collisions only | A machine check, for example a clash report read by am-issue-board |
| CODE ISSUES | Code and clearance items | The job code and clearance list, cleared one by one |
| COST | Running extra-cost estimate, whole dollars | The trades' estimates, summed as rounds land |

Clearance space is not a collision. A duct that fits but breaks a
clearance rule is one CODE ISSUE and zero CLASHES. A pipe through a
beam is one CLASH and maybe one CODE ISSUE. Never merge the two
counters. The acceptance claim is 0/0, two zeros, each provable in
its own way: CLASHES by re-running the machine check, CODE ISSUES by
the cleared list.

Counters may rise in a round. A structural fix can push a duct into
a pipe. The rise is information, not failure. Record the true count
after each round.

## Round format

One round is one discipline answering the change order:

- WHY: what the change breaks for this discipline. Name the element
  and the conflict. "The new laundry room sits on the hvac shaft."
- FIX: what the discipline does about it. Name the move, the size,
  or the new route. "Move the shaft to the hall. Re-route the ducts."
- Counters after the round: CLASHES, CODE ISSUES, COST.
- Log entries made in the round, if any.

A discipline may run more than one round. A plan-review reject often
starts a second round for the same discipline. Every discipline in
the change order runs at least one round before acceptance.

## Coordination log verbs

Four verbs. No others.

- HOLDS: a constraint the discipline will not move. Put the number
  in. "HOLDS beam holes at 1-1/4 in, not 2 in."
- MOVES: the discipline moves its own work. "MOVES the chase to the
  hall wall."
- PROPOSES: an offer to the other disciplines. "PROPOSES reserved
  cable lanes above the island."
- AGREES: acceptance of another discipline's proposal or constraint.
  "AGREES to keep drains out of the reserved cable lanes."

Each entry gets an id (CO-01, CO-02, ...) and the discipline name.
The log is the shared constraint record. When a later round breaks
an earlier HOLDS entry, say so in the round WHY and log the change.

## Reserved zones

A reserved zone is space one discipline has cleared for its own runs.
Other disciplines stay out. Reserve a zone when a discipline clears
lanes, a chase, or a shaft section that others could take by
accident. The zone record holds an id (RZ-01, ...), the owner, and
a plain description of the space.

Reserved zones prevent clashes. They are not clash results. A zone
with no owner or no description is not a zone; the script refuses it.

## Plan-review gate

Plan review is the outside check: the plans examiner, the reviewer,
or the lead who reads the set before issue. Record each comment.
Mark the ones that block issue as rejects (`--reject`).

- An open comment blocks the report the same way a reject does.
  Clear it or fix it; do not leave it open.
- A fix records what changed, in one line. "Drain rerouted outside
  the footing load zone."
- A fixed item cannot be fixed again. A new problem is a new item.

## Acceptance gate

The report prints only when all of these hold:

1. CLASHES is 0.
2. CODE ISSUES is 0.
3. Every plan-review item is fixed.
4. Every discipline in the change order has at least one round.

The report carries REV, the client changes, start and final
counters, every round with WHY and FIX, the coordination log, the
reserved zones, the plan-review items with fixes, and the element
lists under NEW, DEMOLISHED and UNCHANGED. After acceptance the
state is closed: no more rounds, zones, or review items. A new
client change is a new change order and a new REV.

## Worked example

Generic two-storey house. Three client changes: remove a wall and
keep a flat ceiling, add an island with a prep sink, move the
laundry upstairs. Four disciplines. Start counters from the first
check: CLASHES 3, CODE ISSUES 40, COST $0.

| Round | Discipline | WHY in short | FIX in short | CLASHES | CODE | COST |
|---|---|---|---|---|---|---|
| 1 | structural | The wall holds up floor two | Flush beam on two posts | 3 | 17 | $1,987 |
| 2 | hvac | Laundry sits on the shaft | Shaft to the hall, ducts re-routed | 16 | 0 | $7,736 |
| 3 | electrical | Outlets gone, island needs power | New circuits under the slab | 8 | 0 | $7,750 |
| 4 | plumbing | Island and laundry need drains | First route crosses a footing | 0 | 1 | $9,110 |
| 5 | plumbing | Plan review rejected the route | Reroute outside the load zone | 0 | 0 | $9,560 |

Plan review rejected four items in this example. All four were fixed
before round 5 closed the counters. The report ends: CLASHES 0 /
CODE ISSUES 0, extra cost estimate $9,560, REV 1 coordinated.

The test fixture `tests/fixtures/two-storey-house.json` replays this
example through the script.

## What this skill does not do

- It does not find collisions. am-issue-board reads clash reports;
  this skill records the count.
- It does not change the model. A FIX that edits the model goes
  through am-safe-change and its Keep/Discard gate.
- It does not design. WHY and FIX come from the disciplines, human
  or agent. The skill checks the bookkeeping, not the engineering.
- It does not rule on code. CODE ISSUES counts items on the job
  list. The authority decides what the code requires.
