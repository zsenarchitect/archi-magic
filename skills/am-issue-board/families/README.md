# Audit action tag family

`AuditActionTag.rfa` is a small annotation family for an audit board in a Revit model.
Each placed tag is one issue. A schedule lists all tags, so the team can sort and filter the issues.

It is the family form of the text-note board in `am-issue-board`. Use the text-note board when you want one note to read and edit. Use this family when you want one element per issue, a schedule, and sorting by owner.

- Category: Generic Annotations
- Revit version: saved in Revit 2026. Revit 2025 and earlier cannot open it.
- One type: `Standard`. All values in the family are empty.

## Parameters

All parameters are family parameters (not shared), instance, in the Text group.

| Parameter | Type | Use |
|---|---|---|
| `ANNO_IssueNo` | Integer | Fixed issue number. Never renumber. |
| `ANNO_Status` | Text | For example `OPEN`, `IN PROGRESS`, `DONE`. |
| `ANNO_Owner` | Text | The person who owns the issue. |
| `ANNO_Action` | Text | What to do. |
| `ANNO_Finding` | Text | What the audit found. |
| `ANNO_Target` | Text | The element, view or sheet that the issue is about. |
| `ANNO_LastUpdate` | Text | Date of the last change, for example `2026-01-05`. |

The tag shows an `AUDIT` heading and three labels:

- `Issue#`, `Owner`, `Status`
- `Action`, `Find`, `Target`
- `LastUpdatedTime`

Long `Target` or `Finding` text can run past the tag box. Keep these values short, or make the label wider in the family.

## Place the tags

1. Load `AuditActionTag.rfa` into the project (Insert > Load Family).
2. Make a drafting view for the board, for example `Audit Board`.
3. Place one tag for each issue (Annotate > Symbol).
4. Fill in the parameters in the Properties palette.

To close an issue, set `ANNO_Status` to `DONE` and update `ANNO_LastUpdate`. Do not delete the tag, so the history stays in the model.

## Schedule

Make a Generic Annotations schedule. Filter it to this family if the project has other generic annotations.

- Fields: `ANNO_Owner` (hidden), `ANNO_IssueNo`, `ANNO_Status`, `ANNO_Action`, `ANNO_Target`, `ANNO_Finding`, `ANNO_LastUpdate`.
- Sort and group: `ANNO_Owner` ascending with a header, then `ANNO_IssueNo` ascending.
- Itemize every instance. No grand totals.

This gives one block of issues for each owner.

## Reuse in a new project

- Load the family and make the schedule as above.
- Rename the parameters only before you place tags. A rename after that breaks the schedule fields.
- To read or change the tags with an agent, query Generic Annotation instances of this family and read the `ANNO_*` parameters. Change them only through a dry run and Keep/Discard in Revit (see `am-safe-change`).
