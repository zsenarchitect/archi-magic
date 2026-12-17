# Model facts for a BIM execution plan

Read this file from [SKILL.md](../SKILL.md) when the user needs file name, paths, worksharing state, Revit build, workset counts or the link list, or wants to keep a BEP in step with the model, or to run the check on a schedule. The core rules in SKILL.md still apply to everything here.

## Model facts for a BIM execution plan

Use this opt-in query when the user needs the actual file name, current and central paths, worksharing state, Revit year and build, workset counts, and linked models. It returns raw model paths and names. Use it only where the project allows sending those details to the AI provider.

1. Call `get_context` for the selected Revit PID and confirm the active project. Then call `get_skill("revit-scripting")`. Use the same PID for every query.
2. Run the full `scripts/read_model_facts.py` as a read-only `run_query` with `expected_title` and the exact `expected_path`. If the path is unknown or empty, first run the same script with `identify: true` and `expected_title`. Check the returned identity against the selected model and pass its `path` and `project_uid` as `expected_path` and `expected_project_uid` in the facts query.
3. Parse the returned ASCII-safe JSON string once. If the response was truncated, retrieve the same run with `get_run` and verify the complete response before reporting the facts. A rejected or incomplete response cannot verify the whole model. Nulls and `issues` identify unavailable evidence. Keep the exact paths and names in the private working context.

The current file name comes from the current path. Central and cloud paths have separate fields. The build describes the running Revit application. Workset counts distinguish total and user worksets. On a model that is not workshared, `worksets` is `not_applicable`. That is a complete result, not missing evidence. The link list covers top-level link types and includes unloaded and unplaced types. Stored, resolved and provider paths are separate. A loaded document title is available only when a placed instance exposes its document.

To keep a BIM execution plan in step with the model (facts, drafting-view notes and a document check), follow [recipes/bep-sync.md](../recipes/bep-sync.md).

The build in that list is the running Revit build. To report the build each file and each link was saved in, and to flag builds that differ from the BEP build, follow [recipes/file-build-report.md](../recipes/file-build-report.md). It reads the file header and does not open the files.

To run a check on a schedule with headless `claude -p`, with the write tools denied, follow [recipes/scheduled-read-only-check.md](../recipes/scheduled-read-only-check.md).
