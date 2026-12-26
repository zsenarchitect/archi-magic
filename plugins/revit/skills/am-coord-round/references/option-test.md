# Test a small plan change before the change order

An optional step before a round (issue #686). Use it when somebody asks: "Can this wall move, so that the item fits in this room?"
The step only reads models. It ends with a page of options and the questions for the engineers. It approves nothing.

## Inputs

- The open architecture model, and the structural and MEP models.
- The reason for the change.
- The size of the item that must fit.
- The clearance rule **and its source**. Without a source, write "rule not confirmed". To find it, follow "Look up one code value" in am-research, and keep the status of the value.

## Steps

1. **Show the room.** Select the room, its neighbours and its doors in Revit. The user and the agent then see the same thing.
2. **Test "no change" first.** Read what stands in the room now, in all models. Check if the new item fits with no wall moved. If it fits, tell the user before you do more work.
3. **Compute the fit.** Use the real position, size and clearance of each item. The room area alone proves nothing.
4. **Read the strip that the wall would take.** List the beams, columns, ducts, pipes and doors in it. Read the wall types too. The thickness alone does not show which wall is structural.
   For models that are not open, use `read_model_areas.py` of am-revit-api-docs. One run reads all of them and saves the result.
5. **Check every floor that has the room**, before you draw or recommend an option. Do not stop at the floors with the same plan. For each floor, record:
   - the smallest move that works;
   - what is behind the wall: use, doors, equipment;
   - what that space loses: area and clear width that is left.
6. **Draw the options** on one page, to one scale: today, the smallest move, the largest move. Then draw the same small plan for each floor on one page.
   - Draw structural walls and columns in one colour and partition walls in another colour. Take this from the wall type or the structural model, not from the thickness.
   - Draw the items that stand in the room but exist only in another discipline model. Name that model in the legend.
   - Add a legend.
7. **Sort the results** into two lists:
   - **Musts:** yes or no, for example a clearance.
   - **Concerns:** facts to weigh, for example a wall that no longer lines up with its neighbour.
8. **Show all floors, then ask.** The user sees the page with every floor before you ask for a choice of an option. "No change to the building" is always one of the options.
9. **Write the questions for the engineers.** See the next section. The user sends them.

## Questions for the engineers

1. Give each open question one owner: the architect, or the engineer of one discipline. Step 3 of `review-comment-response.md` in am-markup-intake has the same rule.
2. Ask the architect only about their own part: the use of the rooms, the layout, what may change, and if the message goes out. Never ask the architect to approve an engineering value, for example an item size or a clearance.
3. Write one message for each engineer. The engineer must understand it without the model and without a call:
   - the situation in 3 to 5 sentences, with the sizes;
   - at most six questions, each with "yes", "no" or "it depends on ..." as an answer;
   - each assumption as a question: "I assumed `<value>` from `<source>`. Is that right here?";
   - one open line at the end: "If you would solve it in another way, please tell me how."
4. After each decision of the architect, read the drafts again. Remove the questions that the decision made useless.
5. When the architect cannot judge a draft, offer the check in [ai-reviewers.md](ai-reviewers.md). It is optional.

## Result format

Give each must and each concern a measured value and the model that it came from.

| Floor | Option | Item | Kind | Needed | Measured | Model | Result |
|---|---|---|---|---|---|---|---|
| 1 | No change | Clear depth in front of the item | must | 1000 mm | 1040 mm | architecture | yes |
| 1 | Smallest move (150 mm) | Beam under the wall | concern | - | 300 mm wide, in the strip | structural | ask the structural engineer |
| 1 | Smallest move (150 mm) | Duct in the strip | must | 0 mm overlap | 80 mm overlap | MEP | no |
| 2 | Smallest move (150 mm) | Clear width left behind the wall | must | 1200 mm (from memory, not confirmed) | 1080 mm | architecture | no |

The values above are an example, not a rule.

- Give the clear width that is left behind the wall on every floor.
- Write "not confirmed" next to each value that waits for an engineer, and next to a rule that is `from memory` or `placeholder`.
- Write "not read" when a model was not available. Never write "yes" for it.
- A general sentence such as "beams are normally under walls" is not a result. Read the model.
- Do not say that a wall can be removed or moved. That is the decision of the structural engineer.

## Prompt template

> Check whether `<item>` fits in `<room>` with `<clearance rule and source>`. First test the room as it is. Then test moving `<wall>` by up to `<distance>`. Read the architecture, structural and MEP models, on every floor that has this room. Report musts and concerns separately. Change nothing in the model.

## When the answer is "no change to the building"

Write a note to the consultant who asked for the space. The user sends it.

> The item `<name and size>` does not fit in `<room>` on `<floors>`. It needs `<clearance and source>`. The room has `<measured value>`.
> A move of the wall would `<harm, with the measured value and the floor>`. So the wall stays.
> Please solve it inside the room. Tell us: can the item be smaller, turned, or placed in another room? What do you need from us?

## After the test

When the user chooses an option, write it as one change in the change order. Put the open questions for the engineers in the first round of their discipline. Then start at step 1 of the SKILL.md.

Used once, by one team. No engineer has confirmed that result yet. The floor check and the question rules come from later events in the same work (issues #693 and #697).
