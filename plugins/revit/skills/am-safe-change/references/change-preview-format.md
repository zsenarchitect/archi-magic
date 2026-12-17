# Change-preview format (shared with am-schedule-view)

This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail.

```json
{
  "kind": "change-preview",
  "title": "Shift sheet numbers from A301 by +1",
  "keyColumn": "ElementId",
  "columns": ["ElementId", "Sheet Number", "Sheet Name"],
  "changedColumns": ["Sheet Number"],
  "before": [[2123626, "A301", "Building Sections"]],
  "after":  [[2123626, "A302", "Building Sections"]],
  "notes": ["7 of 55 sheets change."],
  "warnings": [{"row": "2123626", "text": "...", "blocking": false}]
}
```

- `before` and `after` have the same rows in the same order. Row N of `after` is row N of `before` after the change.
- `warnings[].row` is the key column value, as text.
- `errors` is the structured form of the problems behind the warnings (see `scripts/lib/recipe_errors.py`): one dict per problem with a stable `code`, a `severity` (`error` or `warning`), a `message`, a `where` (the element id or name, or null), and a `fix` (the next step, or null). The renderer ignores this key. `warnings` stays the text it shows. A recipe that cannot fix a problem still names the code and the fix when it knows one, so the agent can act without a docs lookup.
- `deletions` lists elements the transaction will delete. Use one object per element with `id`, `category`, and `name`. Keep edits in the before and after rows. Include all deletion IDs in ownership scope.
- This skill adds extra keys. The renderer ignores them: `blocked` (true when a blocking warning exists), `params` (the chosen scope), `steps` (the exact ordered list of assignments that the apply script replays), and `expected_dependent_categories` (categories Revit may regenerate as a side effect of this change, for example the categories that use a changed material). The `side-effects` command warns when the dry run lists a category that is neither edited nor expected. `ownership` (written by `ownership.py check`: the number of checked targets, the elements owned by others with their owners, and the elements updated in central). `ownership_ids` (optional: the ids the apply script edits, when the steps do not name them).
- A real example is in [assets/fixtures/snowdon-sheet-shift.preview.json](../assets/fixtures/snowdon-sheet-shift.preview.json).
