# Test a small plan change before the change order

An optional step before a round (issue #686). Use it when somebody asks: "Can this wall move, so that the item fits in this room?"
The step only reads models. It ends with a page of options and the questions for the engineers. It approves nothing.

## Inputs

- The open architecture model, and the structural and MEP models.
- The reason for the change.
- The size of the item that must fit.
- The clearance rule **and its source**. Without a source, write "rule not confirmed".

## Steps

1. **Show the room.** Select the room, its neighbours and its doors in Revit. The user and the agent then see the same thing.
2. **Test "no change" first.** Read what stands in the room now, in all models. Check if the new item fits with no wall moved. If it fits, tell the user before you do more work.
3. **Compute the fit.** Use the real position, size and clearance of each item. The room area alone proves nothing.
4. **Read the strip that the wall would take.** List the beams, columns, ducts, pipes and doors in it. Read the wall types too. The thickness alone does not show which wall is structural.
   For models that are not open, use `read_model_areas.py` of am-revit-api-docs. One run reads all of them and saves the result.
5. **Draw the options** on one page, to one scale: today, the smallest move, the largest move.
6. **Sort the results** into two lists:
   - **Musts:** yes or no, for example a clearance.
   - **Concerns:** facts to weigh, for example a wall that no longer lines up with its neighbour.
7. **Check the other floors.** Find out if the same room repeats, and if the answer is the same there.
8. **List the questions for the engineers.** Write a draft for each one. The user sends them.

## Result format

Give each must and each concern a measured value and the model that it came from.

| Option | Item | Kind | Needed | Measured | Model | Result |
|---|---|---|---|---|---|---|
| No change | Clear depth in front of the item | must | 1000 mm | 1040 mm | architecture | yes |
| Smallest move (150 mm) | Beam under the wall | concern | - | 300 mm wide, in the strip | structural | ask the structural engineer |
| Smallest move (150 mm) | Duct in the strip | must | 0 mm overlap | 80 mm overlap | MEP | no |

The values above are an example, not a rule.

- Write "not read" when a model was not available. Never write "yes" for it.
- A general sentence such as "beams are normally under walls" is not a result. Read the model.
- Do not say that a wall can be removed or moved. That is the decision of the structural engineer.

## Prompt template

> Check whether `<item>` fits in `<room>` with `<clearance rule and source>`. First test the room as it is. Then test moving `<wall>` by up to `<distance>`. Read the architecture, structural and MEP models. Report musts and concerns separately. Change nothing in the model.

## After the test

When the user chooses an option, write it as one change in the change order. Put the open questions for the engineers in the first round of their discipline. Then start at step 1 of the SKILL.md.

Used once, by one team. No engineer has confirmed that result yet.
