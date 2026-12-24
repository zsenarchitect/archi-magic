# Live Rhino test harness (opt-in, issue #381)

This harness runs a few checks in a real Rhino 8 or 9. It uses no AI. CI does not run it. A person runs it by hand.

## Run

```
python plugins/rhino/skills/am-rhino-setup/tests/live/run_live.py --run
```

You can set `AM_RHINO_LIVE=1` in place of `--run`. Set `RHINO_EXE` to use a Rhino.exe in another place.

## What it does

- It starts its own Rhino process with an empty new document (`/notemplate`). It never uses a Rhino that you opened. It never opens or saves a file of yours.
- It runs the checks with the RhinoCode fallback route of am-rhino-setup: the Rhino command `_-RunPythonScript` and the file contract of `scripts/rhinocode_job.py`.
- Order in that one Rhino: the probe and the template job on the empty document, then `fixture.py` builds known geometry, then `skill_runner.py` runs each read-only skill script and captures its `AM_RESULT` line.
- The fixture, in meters: layers `AMLive`, `AMLive::Areas`, `AMLive::Empty`, `AMLive::Dup-A`, `AMLive::Dup_A` (current layer `AMLive::Areas`); a closed 10 x 5 rectangle curve and a planar 4 x 3 surface on `AMLive::Areas`; one point on `Default`. It first removes the empty start layers of a new document (`Layer 01` to `Layer 05`).
- `finish.py` runs last. It marks the document as unchanged, so that Rhino exits and does not ask to save.
- The skill scripts are `am-rhino-model-health` (`rhino_health.py`), `am-rhino-area-report` (`rhino_area_report.py`) and `am-rhino-layer-cleanup` (`rhino_layer_plan.py`, the read-only plan step). The harness checks their results against the fixture: object count and layers, the empty-layer and Default-layer findings, the total area (62 m2), the empty-layer plan, the duplicate names and the Default objects.
- It prints PASS, FAIL or WARN for each check. Exit code 0 means no failure, or skipped. Exit code 1 means a failure.
- When all scripts are done, Rhino gets 20 seconds to close itself. Then the harness ends only its own process and prints WARN. The limit for the full run is 300 seconds.

## am-revit2rhino and am-rhino2revit

These cases have not run in a real Rhino. `transfer_cases.py` holds the synthetic input and the expected values. They run after the read-only scripts. They change only the harness document and files in the work folder. The DWG cases run last, because a DWG import can stop at a Rhino dialog.

| Script | Cases and expected values |
|---|---|
| `rhino_build_meshes.py` | A batch of 2 meshes is added. A second run skips both. A batch in millimeters is refused. A new `.3dm` target gets 2 meshes. A locked target is refused. |
| `rhino_read_for_revit.py` | No selection gives `nothing_selected`. Layer `From Revit` gives 2 objects, 3 triangles, area 10 m2 and both element ids. Layer `AMLive::Areas` gives the surface (area 12 m2) and skips 1 curve. |
| `rhino_tag_revit_ids.py` | 2 objects get the tag, 1 unknown id is reported as missing, and a read-back finds the tags. |
| `rhino_import_dwg.py` | The harness writes a DWG with 2 lines. A wrong unit is refused. The import adds 2 objects with a box diagonal of 13 m. A new `.3dm` target reads back 2 objects. A locked target is refused. |

The harness does not check the Undo records of these scripts. It does not run the Revit side.

The revit plugin holds these four scripts. When a script is missing, the harness prints one `SKIP` line for these cases and runs the other checks.

## Skip

It exits 0 with one line that starts with `skipped:` when you did not opt in, when Rhino 8 or 9 is not found, or when the system is not Windows.

## Not done yet

- A clean exit. In the live runs on Rhino 8.30.26103.11001 (2026-12-22), all skill-script checks passed after the start layers were removed. Rhino closed its windows, but its process stayed. This also happened with an empty document and only `_-Exit`, so the document is not the cause. A third-party plug-in is possible, not confirmed. The harness prints WARN and ends its own process.
- The MCP route (router, `spawn_slot`, `run_python`) is not covered. It needs Node.js and the pinned plugin.
- The Rhino side of `am-revit2rhino` and `am-rhino2revit` passed on Rhino 8.30 (2026-12-23), except `dwg_import`. The runner lost its output. The fix is not verified live.
- CI wiring needs the repo owner.

Offline tests for the skip paths, the `AM_RESULT` parser and the expected-value checks: `python -m pytest plugins/rhino/skills/am-rhino-setup/tests`.
