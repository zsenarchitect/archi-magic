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

## Many questions about the same closed models (issue #683)

Each open of a closed model blocks Revit. Do not open the same file again for each new question. Read a wide area once, save it, and answer from the file.

1. Ask the user which disciplines and which floors matter.
2. Set an area that is wider than the first question needs. Include the floors above and below when they can matter.
3. Run `scripts/read_model_areas.py` once with `run_query`, for all closed models. The inputs are at the top of the script. It saves the category, type name, id, level and plan extents of each element in the area to a new `.json` file.
4. Answer the next questions from that file. Open a model again only for a fact that is not in the file, for example a wall layer or a parameter.
5. Compare `file_date` in the saved file with the date of the model file. If the model file is newer, tell the user, and read it again.

What the script does:

- **Coordinates.** All values are in feet, in the plan axes of the open project. The script measures the turn and the shift of each model from its shared coordinates. So no script needs its own conversion for a rotated project.
- **Filter first.** `BoundingBoxIntersectsFilter` finds the candidates. The script then checks each box in the axes of the open project.
- **Safe closing.** It opens a workshared model detached. It closes each model with `Close(False)` in a `finally` block, also after an error. It skips a model that is already open.
- **Status.** `incomplete` means that a model failed, was skipped, or reached the row limit. Read `reason`. Do not report "nothing there" for such a model.

Limits:

- The extents are boxes, not exact shapes. A box is larger than its element when the element or the plan is turned. For a clearance, read the exact geometry of that one element.
- The models must use the same shared coordinates. The script cannot see a wrong setup. Check one known column or grid before you trust the positions.
- The run can still end with `other_document_modified`. Use the three checks at the top of this file.
- Not verified in a live Revit yet.
