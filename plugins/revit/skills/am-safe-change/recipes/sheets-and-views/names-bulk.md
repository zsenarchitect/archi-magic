# Rename many sheets or views from a table

Example requests: "Translate all sheet names into Spanish." "Rename the detail views on sheet A401 to `<fixed text> @ <place>`."

This recipe changes names only. A sheet number is not a name. To change sheet numbers, use [sheet-renumber.md](sheet-renumber.md).

Files (paths relative to the am-safe-change skill folder):

| Step | File | Where it runs |
|---|---|---|
| 3 Read | `scripts/read_names.py` | Revit, `run_query` |
| 4 Compute, 7 and 8 Compare | `scripts/names_preview.py` | Terminal, CPython 3 |
| 7 Execute | `scripts/apply_names.py` | Revit, `run_modify` (dry run, then real) |

## Step 2: questions to ask

Ask only the questions that the request leaves open. Use AskUserQuestion, one decision per question:

1. **Sheets or views?**
2. **Which scope?** All sheets, the sheets the user names, the views on one sheet, or one view type (for example Detail).
3. **Where do the new names come from?**
   - A table that Claude fills (Recommended for a translation). Claude writes the new names. The user reviews them in the preview.
   - A pattern with fields, such as `<fixed text> @ {place}`. Claude reads each field value from the model or from the user.
   - A table the user supplies.

Say the scope back in one sentence, for example: "I will rename the 12 detail views on sheet A401 to `<fixed text> @ <place>`."

## Step 3: read

Run `scripts/read_names.py` with `run_query`. Use `inputs` such as `{"kind": "views", "sheet_id": <id>}` or `{"kind": "sheets"}`. The other inputs are `ids`, `view_types` and `name_contains`. Save the result as `read.json`. Each item has the id, the name, the sheet number, the view type and the owner status. For views, the result also lists the names of the views outside the scope, because Revit needs a unique view name.

## Step 4: compute

Write the table as `names.csv`. It has two columns: `id,new_name`. Put a name that has a comma in double quotes. Leave out a row to keep its name.

```powershell
python "<skill dir>\scripts\names_preview.py" compute --read read.json --table names.csv --out names.preview.json
```

With a pattern, give the fields for each id in `fields.json`, for example `{"123": {"place": "Level 1"}}`. The fields `{name}` and `{number}` come from the model.

```powershell
python "<skill dir>\scripts\names_preview.py" compute --read read.json --pattern "<fixed text> @ {place}" --fields fields.json --out names.preview.json
```

The command prints the chat table and the counts. Exit code 1 means the preview is BLOCKED.

Blocking warnings (Apply is not allowed):

- A new name is empty.
- A new name has a character that Revit does not accept. These are the backslash, colon, braces, square brackets, vertical bar, semicolon, angle brackets, question mark, grave accent and tilde. A line break is also not accepted.
- A view name is used twice in the table, or another view already has it. Case does not matter.
- An id is not in the read, or is in the table twice.
- Another user owns the element. Use `--skip-owned` to leave those elements out, after the user agrees.
- A pattern field has no value.

Not blocking:

- Revit allows two sheets with the same name. A repeated sheet name gives a warning.
- A row where the new name equals the old name counts as unchanged. It has no step.

Swap: the table can swap two names, or move a ring of names. Revit does not allow two views with one name, even for a moment. The steps then give one element a temporary name (for example `__tmp_123`) and set its final name last. The preview says how many elements use a temporary name. Every name is final after the last step.

## Step 4b: ownership

Do step 4 of the skill. The preview lists the edited ids in `ownership_ids`.

## Step 7: execute

1. `run_modify` with `dry_run: true`, the loader for `scripts/apply_names.py` (\"Script loader\" in SKILL.md) and `inputs: {"preview_path": "<full path to names.preview.json>"}`. Save the whole run record as `dryrun.json`.
2. Compare: `python "<skill dir>\scripts\names_preview.py" compare --preview names.preview.json --actual dryrun.json`. It must print `MATCHES PREVIEW`.
3. Show the side-effect counts: `python "<skill dir>\scripts\names_preview.py" side-effects --preview names.preview.json --dryrun dryrun.json`. A rename of a view also changes the viewport titles that show it.
4. Do sections 1 to 3 of [check-and-verify.md](../check-and-verify.md). Then run the same script without dry run. The user clicks Keep or Discard.

The script checks that every element still has the name in the preview. It stops with no change if one differs. It replays the steps in order, in one transaction.

## Step 8: verify

Run `read_names.py` again with the same inputs. Save it as `verify.json`. Run `names_preview.py compare --preview names.preview.json --actual verify.json`. It must print `MATCHES PREVIEW`. Then do the "Sync to Central hand-off" of the skill.

## Translation

Claude writes the translated names into the table. Claude does not decide that a translation is right. The user reads every row in the preview and changes the table before the dry run. Keep fixed terms (for example drawing codes) as the user says.

## Tests

`python -m pytest "<skill dir>\tests\test_names_preview.py" -q`
