# Upstream issue draft: pyRevit agent runtime reports `other_document_modified` for a read-only open, because add-ins write on open

Status: DRAFT, NOT FILED. Recorded here per archi-magic issue #276. No pyRevit issue has been filed for this yet.

## Title

Agent runtime: a `run_query` that opens another model, only reads it and closes it with `Close(False)` ends with `status: error` (`other_document_modified`) when add-ins change the document on open

## Summary

A read-only `run_query` script opened a second model with `app.OpenDocumentFile(path, opts)`, read sheets, viewports and views with collectors, and closed it with `Close(False)` in a `finally` block. It started no transaction and set no parameter. The run still returned `status: error` with `error.type: other_document_modified`. The full `result` came back with the error.

The changes came from add-ins and updaters that run when Revit opens a document, not from the script. In an office whose add-ins write on document open, every background read of another model looks like a failed run.

## Evidence

- `changes.other_documents` for that file: 8 added, 43 modified, `rolled_back: false`, `discarded_on_close: true`, `opened_during_run: false`.
- The `transactions` list had three names, all from other add-ins: one structural (precast) updater, and two from a third-party content add-in (parameter binding and a view template update). None came from the script.
- Open options: `DetachAndPreserveWorksets`, a `WorksetConfiguration` that closes all worksets, `Audit = False`. The source file was a workshared model saved in an older Revit year, copied to a local folder.
- `opened_during_run` was `false`, but the script opened the file in this run. The entry used the file name, while the open document's title had a `_detached` suffix. This name difference is a possible cause.

## Minimal repro (not run as a minimal case)

1. Load an add-in that registers an updater or a `DocumentOpened` handler that writes to the document.
2. Run with `run_query`:

```python
from Autodesk.Revit import DB
app = doc.Application
opts = DB.OpenOptions()
opts.DetachFromCentralOption = DB.DetachFromCentralOption.DetachAndPreserveWorksets
opts.SetOpenWorksetsConfiguration(DB.WorksetConfiguration(DB.WorksetConfigurationOption.CloseAllWorksets))
mp = DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(inputs["path"])
other = app.OpenDocumentFile(mp, opts)
try:
    result = {"sheets": DB.FilteredElementCollector(other).OfClass(DB.ViewSheet).GetElementCount()}
finally:
    other.Close(False)
```

3. Expected: `status: ok`, with the add-in transactions listed as a warning. Actual: `status: error`, `other_document_modified`.

## Suggested fix (upstream)

- For a document that the run opened and that was discarded on close, report its changes as a warning, not an error. At least do this when the script itself started no transaction on that document.
- Set `opened_during_run: true` for a document that the script opened, also for a detached open (title with `_detached`). Match by the open document, not by the file name only.
- In the `revit-files` skill hint: say that add-ins and a version upgrade can change a document when it opens. When the error lists only add-in transaction names and `discarded_on_close` is true, the read result is valid and nothing was saved.

## Not verified

- Whether the upgrade from an older Revit year alone, with no add-ins, also counts as a change.
- Whether a model that is not workshared behaves the same.
- The cause of `opened_during_run: false`.
- The minimal repro above as a separate run. The evidence comes from one field session.

## Environment

- Windows 11, Revit 2026, pyRevit 7.0 agent runtime, engine `ironpython 2.7.12`, Claude Code desktop app.
- Session date: 2026-11-18 (archi-magic issue #276).

## What archi-magic changed instead (docs only)

- `plugins/revit/skills/am-revit-api-docs/references/read-another-model.md`, section "Read another model: add-ins change it on open": the three checks that make such a read valid, what to tell the user, and the detached open with `Close(False)` (PR #283).
