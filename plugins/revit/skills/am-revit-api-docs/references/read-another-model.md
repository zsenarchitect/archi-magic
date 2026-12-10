## Read another model: add-ins change it on open (issue #276)

A read-only `run_query` script can open another model with `app.OpenDocumentFile(path, opts)`, read it, and close it with `Close(False)`. The run can still end with `status: error` and `error.type: other_document_modified`. The script did not change the model.

Cause: add-ins and updaters run when Revit opens a document. They can add and modify elements in it, for example a structural updater or a content add-in that binds parameters or updates a view template. The pyRevit agent runtime counts those changes as a change by the run. An upgrade from an older Revit year can also change the document. This is pyRevit runtime behavior, not a script error.

Check the error before you trust the read. The read is valid only when all of these are true:

- The script started no transaction on that document and set no parameter.
- `changes.other_documents` for that file has `discarded_on_close: true`.
- Each name in its `transactions` list comes from an add-in or an updater, not from the script.

Then use the `result`. It is complete. Tell the user: "The run reported an error because add-ins changed the other model when it opened. The script only read it. Nothing was saved: the model closed without saving." If one of the three checks fails, do not use the result. Report the error.

Workaround to lower the noise:

- Close the file with `Close(False)` in a `finally` block, so it never stays open.
- Open a detached copy with `DetachAndPreserveWorksets` and `CloseAllWorksets` (an `OpenOptions` with a `WorksetConfiguration` that closes all worksets). This loads less of the model. It does not stop add-in changes: the field run in issue #276 used these options and still had 8 added and 43 modified elements from add-ins.
- After the run, call `get_context` once. Check that the other model is not in the open documents.
- Do not disable add-ins for the user. Do not save the other model.

Field note: `opened_during_run` showed `false` for a file the script opened. That run used a detached open, and the document title had a `_detached` suffix. Do not rely on `opened_during_run` to decide whether the script opened the file.

Not verified: whether the version upgrade alone, with no add-ins, counts as a change, and whether a model that is not workshared behaves the same. Upstream request (pyRevit agent runtime): report changes to a document that the run opened and discarded on close as a warning, not an error, when the script started no transaction on it; and set `opened_during_run` for detached opens. The draft for that request is `docs/upstream/2026-12-01-pyrevit-agent-other-document-modified-on-open.md` in the archi-magic repo (not filed yet).
