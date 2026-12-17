# Rename a shared parameter by migration

Revit cannot rename a shared parameter in place. A rename is a migration:
make a new parameter, copy the values, repoint every reader, then delete
the old parameter. This recipe is the field-verified order (issue #190).
The check and inventory modes of `am-param-qa` stay read-only. Every write
step below is a separate task with a dry run first and Keep/Discard
approval in Revit.

## Before you start

- **Check the parameter kind first.** A brief can call every parameter
  "shared" and still contain a project parameter. A project parameter can
  be renamed in place. It needs no migration.
- **Do the fast usage checks first.** A binding check plus
  `GetDependentElements` takes under a second. A `LookupParameter` scan of
  every element and type can take minutes on a large model. Run the fast
  checks first, then decide if the slow scan is needed. Note that
  `GetDependentElements` does not prove usage or non-usage: bound
  parameters used in 30+ schedules showed only 1 dependent.
- **List the manual steps before step 1.** The API cannot repoint a tag
  label, and it cannot copy conditional formatting on a schedule field.
  Tell the user what they must do by hand.
- **Ask for a freeze window before the value copy.** Elements that changed
  after the snapshot, or that another user owns, stop the copy. The copy
  needs a quiet model and the other users to relinquish.

## Step 0: read-only snapshot

Save a JSON snapshot: the value of each old parameter on each element,
every schedule definition, the color scheme entries, and element
ownership. Take the snapshot again right before the copy. An old snapshot
is a drift risk, not a record.

## Step 1: new names in the shared parameter file

Add the new names with fixed GUIDs. Follow the shared parameter file
recipe in `SKILL.md` (backup, hash, single-writer check, diff review).

## Step 2: create and bind the new parameters

Bind each new parameter to the same categories, the same group, and the
same instance-or-type setting as the old one. Allow "vary between
groups" where the old parameter had it. Run a dry run, read back, run for
real, read back. After the dry run, the read-back must show no new GUID
in the model. A new GUID after a dry run means the dry run leaked.

## Step 3: copy the values in one transaction

- Compare the live elements with the snapshot first. Stop if an element
  changed after the snapshot or another user owns it.
- Break one value on purpose as a self-test. The check must detect it.
  Then copy.
- Copy in one transaction. Report the compared cell count and the
  self-test result.

## Step 4: repoint schedules and filters

- **Combined parameter fields are not normal fields.** A "combined
  parameters" column joins two or more parameters in one cell. Its
  `ParameterId` is invalid. A scan that looks only at `ParameterId`
  misses every combined field. Repoint each combined field with the full
  flow: `GetCombinedParameters()`, build a new
  `TableCellCombinedParameterData` (copy prefix, suffix, separator, and
  sample value; swap `ParamId`), check `IsValidCombinedParameters`, then
  `SetCombinedParameters`. The column heading does not change.
- **Normal fields, in this order:** `InsertField` at the same index, copy
  the settings, point the filters and sort/group fields at the new field
  id (`SetFilters`, `SetSortGroupFields`), then `RemoveField` the old
  field. Nobody verified whether `RemoveField` cascades to filters.
  Moving them first avoids the question.
- **Setters throw on the same value.** Setting `DisplayType` or
  `TotalByAssemblyType` on a text field throws, even when the value
  equals the current one. Copy a property only when old != new.
- **Conditional formatting has no API** on `ScheduleField` in Revit 2026.
  It cannot be copied or checked by script. List it as a manual check.
- **Schedules can share one definition.** Per-sheet copies of a schedule
  change together with the main schedule. The change set can show many
  schedules for a one-schedule run. Verify all of them, not only the
  target.
- **Verify cell by cell.** Compare the schedule body text (`GetCellText`)
  with the step 0 snapshot, plus headings, hidden flags, and filter and
  sort counts. Keep a "reverse" mode in the repoint script. If a schedule
  later looks wrong, point it back at the old parameters in a dry run.
  If it stays wrong, the migration was not the cause.
- **Headings keep the old names.** A repoint does not change heading
  text, and combined columns keep the old parameter names as headings.
  Sheets show these headings. List every column whose heading still
  contains an old name, and ask the user for the new text before the
  sheets are issued. A short plain heading can be better than the full
  new name, which can double the heading length and wrap it.

## Step 5: rebuild color schemes

Setting `ParameterDefinition` removes all entries of a color scheme.
Read the entries live right before the switch, then rebuild with
`SetEntries`: value, caption, color, fill pattern, visible, order.

- An empty caption cannot be set: `Caption = ""` throws. Leave the
  caption unset when the original is empty. A read-back then returns "".
- Rebuild from raw strings. Escaped text made for JSON output breaks
  non-ASCII values when it goes into `SetStringValue`.
- Self-test the compare: change one color on purpose and confirm the
  entry-by-entry compare catches it.

## Step 6: tag labels by hand

The API cannot repoint a tag label. The user changes the label in Edit
Label. Then scan every editable annotation family by GUID, through
`FamilyManager.Parameters` and `SharedParameterElement`. The scan must
confirm that no family still uses an old GUID.

## Step 7: find readers outside the model

Model scans find uses inside the model only. Two outside kinds exist,
and no model scan can find them:

- **Tools that read the parameter by name from a config file.** Such a
  tool reads empty values after the old parameter is deleted. Change the
  config in its own branch, merge it, pull it into the checkout that
  Revit loads, and reload the tool. Only then plan the delete. The merge
  is a gate before the delete, not a follow-up.
- **Tools with a built-in default name.** An office tool can hold one old
  name as a default in its code. A run after the delete can fail, or can
  add the parameter again. Ask about built-in defaults, not only
  configs. Also search the office tools and their config files for the
  parameter name: a rename in one model can break a tool that other
  projects still use with the old name.
- A tool can also write into a parameter that is not bound in this
  model. That feature never worked here, and the rename is when it
  shows. If the user keeps the feature, add the parameter back to the
  shared parameter file with the same GUID and bind it.

Before the delete, list each outside reader with its owner and its test.
The delete stays blocked until each reader is marked "changed and
loaded" or "not used". A recipe cannot prove a tool works. It can only
list the tool for a manual check.

## Step 8: mark the old values as dead (soft-delete window)

Do not delete at once. Put a `DO NOT USE - ` prefix on every value of
each old parameter. The team sees that the old fields are dead, and
nothing is lost. The gate for this step is: old = prefix + new, on every
element. Read the values back yourself. Do not trust only the run
report.

- Elements another user owns block the prefix. Skip them, report the
  count, and remember them. They never got the prefix, so the final
  compare needs a "not marked yet, owned by another user" class. Without
  that class, the compare blocks the delete forever or loses a value.
- The window length is a user decision, and it can change. Record the
  decision date and the earliest delete date in the plan file. Show both
  in the table that lists the parameters.

## Step 9: final compare, then delete

Run the final compare read-only first. Run it again inside the delete
transaction, and roll back if anything would be lost. The user rule is:
no value lost.

- **Cover every element of the category**, not only the elements in the
  step 0 snapshot. New elements made after the copy can hold values in
  the old parameters only. A delete would lose those values. Copy them
  to the new parameters, add the prefix, and compare again.
- Sort each difference into a class:
  - `LOST_RISK`: old value typed, new empty. Copy it to the new
    parameter.
  - `CONFLICT`: both changed, with different values. The user decides.
  - `OLD_ONLY`: new value cleared, old value present. The user decides.
  - `SAME_NO_PREFIX`: same value, no prefix. Harmless.
  - `NEW_EDIT` / `NEW_ONLY`: the new value wins.
  - Not marked yet, owned by another user (see step 8).
- Never overwrite a `CONFLICT` or `OLD_ONLY` value automatically. Show
  them to the user as a table.
- A fixed "after hours" window, after the team stops work, is a good
  freeze for the compare and the delete.

Delete the old parameters only after a clean compare:

- **Deleting a bound parameter also deletes exactly one internal
  element: its binding.** Every bound parameter has one. A "roll back on
  any extra delete" guard must allow that one element, and no more.
- Collect every value you report before the delete. Never read a deleted
  element after `doc.Delete`. That read throws and stops the run.
- After Keep or Discard, read back. Confirm the parameters are gone, or
  still there. Dry runs have leaked before, and a Discard needs the same
  proof as a Keep.

## Acceptance checks

- The repoint finds combined parameter fields, not only normal fields.
- The copy stops when an element changed after the snapshot.
- The copy reports the compared cell count and the self-test result.
- Color scheme entries are equal before and after: value, caption,
  color, pattern, visible, order.
- Conditional formatting is listed as a manual check.
- The final compare covers every element of the category, including
  elements created after the snapshot.
- `CONFLICT` and `OLD_ONLY` go to the user as a table. The script never
  resolves them.
- The outside-reader list blocks the delete until each reader is marked
  "changed and loaded" or "not used".
- After Keep or Discard, a read-back confirms the old parameters are
  gone or still there.

Not verified: that no other outside reader exists. Only readers found by
reading configs and tool code can be listed.
