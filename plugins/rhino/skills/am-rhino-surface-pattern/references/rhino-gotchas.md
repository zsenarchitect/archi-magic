# Rhino gotchas (rhino-mcp tools and RhinoCommon scripts)

Read this page before you model or script in Rhino 8 through the rhino-mcp tools or the RhinoCode fallback. Each item cost a real session time. Issues: #289, #290, #292, #293, #306, #382, #383, #480.

Items marked "from the RhinoAI source; not tested live" come from reading McNeel's source code (`mcneel/RhinoAI`, router 0.4.0), not from a run in Rhino. Every `mcneel/RhinoAI#n` number is a McNeel issue or pull request. A bare `#n` is an archi-magic issue.

A **slot** is one Rhino window that the rhino-mcp router controls. `spawn_slot` starts one. `list_slots` lists them.

## Slots (#293)

- Run `list_slots` before the first Rhino call in a session. Run it again after every `spawn_slot`.
- Use the slot id that `list_slots` shows. Do not keep the name that `spawn_slot` returned. The router can rename a slot later (same pid, same port, new name).
- The error `rhino_not_installed: the default Rhino couldn't be auto-spawned` after the slot worked before usually means a stale slot name. Run `list_slots` and use the current id. Do not reinstall anything.
- Always pass `slot` on every call, from the first call. See "Default slot rule" below.
- Check the document before a change (see "Which document and slot" below). `get_context` does not give the document name, path, units or window title.
- The same stale name can also give `slot_not_found`. Do the same: run `list_slots`, find the slot by its process id (pid), and use its current id.
- Write down the pid of each slot that you start with `spawn_slot`. The pid is the stable key. The name is not.
- Right after `spawn_slot`, run `list_slots` and find the new slot. Record its pid and id in a file, not only in the conversation: in the job's progress file (see "After a timeout or a dropped call") or in a `slots.txt` file in the work folder. A long session can be summarized, and the pid is then lost.
- When a call fails with a stale name, never call `spawn_slot` again for the same work. First run `list_slots` and look for your pid. A second spawn starts a second Rhino.
- An empty `list_slots` in a second session is not an error. Each Claude Code session has its own router. The router of a later session can show no slots for a Rhino that another router adopted (mcneel/RhinoAI#201). The Rhino is still open. Do not call `spawn_slot` only because of an empty list. Ask the user.

### Which document and slot

`get_context` returns the selection, the viewport, and the object and layer counts. It returns no document name, path, units or window title. To identify a document, run this small read-only `run_python` with the `slot` that you use. Read the `pid` of that slot in `list_slots`.

```python
doc = __rhino_doc__
print("AM_RESULT " + repr({"path": doc.Path, "name": doc.Name,
    "units": str(doc.ModelUnitSystem), "objects": doc.Objects.Count}))
```

An empty `path` means that the document was never saved. Use `get_context` only for the counts and the selection.

### Default slot rule (from the RhinoAI source; not tested live)

A call without `slot` goes to the first of these:

1. the slot that this session used last,
2. the oldest adopted Rhino of any session (this can be the user's Rhino),
3. the oldest Rhino that this session started,
4. a new Rhino that the router starts.

`spawn_slot` does not set "the slot that this session used last". So the first call without `slot` after `spawn_slot` can reach the user's Rhino. Always pass `slot` explicitly.

### One Rhino slot, one agent session (#293)

When more than one agent session can use Rhino at the same time, follow these rules. They are the Rhino version of "one Revit, one agent session".

1. Each session runs `spawn_slot` and uses only the slot that it started.
2. Pass that slot on every call, including `get_context`. A call without a slot goes to the default slot (see "Default slot rule").
3. Never use the default auto-started slot. Two sessions that use it drive one Rhino. In a field session the shared document changed from empty to many objects in feet, and neither session had added them. The cause could not be found.
4. Never drive a slot that another session started.
5. Write the slot id and the pid in your report, so the user can see which Rhino each session used.
6. If `spawn_slot` times out, run `list_slots` and look for a new pid before you try again. Do not fall back to the default slot. Tell the user that the test did not run in Rhino.

This rule overrides the house-rules line "do independent parts in parallel with subagents" for Rhino calls. Use subagents for the reading and writing of files. Do not let two subagents call the same slot.

Template for a coordinator. Give each Rhino subagent this text, with its own slot name:

```text
You work in Rhino slot "<its own slot name>". Pass slot "<its own slot name>" on every call, also get_context.
Use only this slot. Never use another slot and never use the default slot.
Close only your own slot, when your work is done. If close_slot refuses, tell the coordinator and stop.
Write the slot id and the pid in your report.
```

(Pattern from `launch-rhinos.md` in `mcneel/RhinoAI`; from the RhinoAI source; not tested live.)

The "Default slot rule" explains the field session: the default can be an adopted Rhino that all sessions share (from the RhinoAI source; not tested live).

### A slot that you started shows `adopted: true` (#293)

After a rename, `list_slots` can show the slot that you started with `adopted: true`. Then `close_slot` refuses with `cannot_close_adopted` and tells you to ask the user to close the Rhino window. That message is wrong for this slot: the user did not open it.

1. Compare the pid in `list_slots` with the pid that you wrote down after `spawn_slot`.
2. Same pid: the slot is yours. Calls with the new id work. Continue the work with the new id, and write the new id next to the pid in your record. Only `close_slot` is blocked.
3. Different pid: the slot is a Rhino that the user started. Leave it open.
4. When the work is done, do not tell the user that they opened the window. Tell the user: "The Rhino window that I started is still open. The connection now calls it '<new id>' and does not let me close it. Please save if needed, then close that window." Give the pid and the document name from the check in "Which document and slot".
5. Never close the window yourself in another way (for example `Stop-Process`, `taskkill`, or `run_command` with `_Exit`). The house rule is: never close or kill Rhino. Only the user closes it.
6. Run `list_slots` again after the user closes the window. Check that the pid is gone.

Cause (mcneel/RhinoAI#226; from the RhinoAI source; not tested live): the Rhino that `spawn_slot` starts opens a listener by itself (auto-start). Then the `MCPSpawn` command opens a second one. The restart makes the router remove the slot. The next heartbeat of Rhino announces the same pid again, and `SlotStore.AdoptIfNew` stores it as an adopted slot with a new name. This agrees with the order seen in #293. The first call after `spawn_slot` is dropped. Make that call a read-only check, and expect it to fail once. A second call right after it can fail too. The spawned Rhino can then stay open, and `close_slot` cannot close it. The fix pull requests mcneel/RhinoAI#234 and mcneel/RhinoAI#235 are open. They are not in a release. Keep the pid rule above.

A change of the document in the slot has the same effect (see "open_doc: units, tolerance and leftovers").

### The user's own Rhino is not in `list_slots` (#293)

A Rhino that the user started can be missing from `list_slots`. Then you cannot edit the user's open file live. Cause (mcneel/RhinoAI#213; from the RhinoAI source; not tested live): the plugin starts its MCP server by itself only when `AutoLoadMCP` is on and Rhino detects an enabled AI client. Rhino logs nothing when it does not start. The report is from macOS. Windows is not confirmed.

- Do not guess which window is the user's. Ask the user.
- Ask the user to check that the rhino-mcp plugin is loaded in that Rhino (see `am-rhino-setup`). Then run `list_slots` again.
- If it is still missing, work in a slot that you start, and give the result as a file that the user brings in with `Import` (or `Insert`). Tell the user that the change is not in their open file until they import it.

## After a timeout or a dropped call (#293, #292)

The tool timeout is 300 seconds in router 0.4.0, the build the Yak package installs. It is the router's own HttpClient timeout. A `TaskCanceledException ... 300 seconds` error does not stop Rhino. The script can still run, finish, or fail later. The pinned plugin commit `15822fd` is on McNeel's `rhino-9.x` branch. That branch makes the default 600 seconds. You set it with `RHINO_MCP_TOOL_TIMEOUT` (mcneel/RhinoAI PR 233). A router built from that branch uses the new default. The Yak 0.4.0 router does not.

1. Do not send a second `run_python` to the same slot at once. A second call on a busy slot can crash it (`rhino_crashed`).
2. Read the job's own progress file from Claude's side (Read tool or PowerShell). Do not use a Rhino call for this check.
3. If the script wrote no progress file, wait. Then run the read-only check in "Which document and slot" to see if the slot answers.
4. Count the result with a read-only script before you run the change again.

The same applies to "permission stream closed": the call may or may not have run. Never run a change again before a read-only check shows that it did not run.

To prevent this:
- Keep each call under about 2 minutes. Split long work into batches.
- Let each script write a progress file: "started", one line per finished item, then "done" or "failed" with the traceback. `scripts/rhinocode_job.py` shows the pattern.
- Make batch scripts resumable: skip the items that the progress file lists as done.
- Copy large sets of files outside Rhino (PowerShell), not inside `run_python`.

## Commands that wait (mcneel/RhinoAI#91, mcneel/RhinoAI#72)

- A `run_python` call while a command waits at a dialog or a prompt does not run. It returns a false success with empty `stdout`. This is still true in router 0.4.0 (mcneel/RhinoAI#91). A text editor can also open for the temporary script file. Tell the user. Never close it for them.
- Rule: empty `stdout` with no `AM_RESULT` line means "did not run". Do not report success. Do not repeat a change.
- After a `run_command` that can open a dialog (`-_Open`, Import, `-_SaveAs`), ask the user to finish or cancel the dialog before the next `run_python`.
- A `run_command` stuck at a prompt: answer with `_Enter` or `_Cancel` in a new `run_command`. Router 0.3.0 and later accept it (mcneel/RhinoAI#72, fixed by mcneel/RhinoAI PR 115). If the call still hangs, ask the user to press Esc in Rhino.

## Python 3 output in Grasshopper (mcneel/RhinoAI#142)

After a `#! python3` script starts with `_-RunPythonScript`, the `print` output of Grasshopper Python 3 components without an `out` output can go to the Rhino command line for the rest of the session. Python 2 components are not affected. McNeel did not reproduce it. The reporter posted a repro in stock Rhino. A component that keeps its `out` output is not affected. Keep Python 3: the archi-magic scripts need it.

For the Grasshopper tools (`g1_*`, `g2_*`), see `grasshopper.md`.

## open_doc: units, tolerance and leftovers (#289, #290, #292)

- `open_doc` into a new slot keeps the units of the new document. A spawned Rhino starts from the user's template (mcneel/RhinoAI#231). A spawned Rhino 9 was in millimeters and a spawned Rhino 8 was in feet. Never assume a unit. Check it first. A file in feet in a document in millimeters comes in scaled by 304.8. The absolute tolerance can also differ from the source file.
- Before you trust any size, compare the document with the source file:

```python
import Rhino
doc = __rhino_doc__
src = Rhino.FileIO.File3dm.Read(r"<full path of the source .3dm>")
s = src.Settings
print("AM_RESULT " + repr({
    "source": [str(s.ModelUnitSystem), s.ModelAbsoluteTolerance, s.ModelAngleToleranceRadians],
    "document": [str(doc.ModelUnitSystem), doc.ModelAbsoluteTolerance, doc.ModelAngleToleranceRadians]}))
src.Dispose()
```

- If the units differ and the document held nothing but the imported file, scale it back: `doc.AdjustModelUnitSystem(<source unit>, True)`. Then set `doc.ModelAbsoluteTolerance` and `doc.ModelAngleToleranceRadians` to the source values. Compare one bounding box with the source again.
- If the document held other geometry before the import, do not scale. Ask the user.
- Not verified: setting the empty document to the source units first (`doc.AdjustModelUnitSystem(<unit>, False)`) and then importing avoids the scale step.
- To work on one existing file, you can open it instead of importing it. An open keeps the file's own units and tolerance, so there is no scale step. Run `run_command` with `-_Open "<full path of the .3dm>"` in a new slot, then do the unit check above. Not verified live with rhino-mcp: the command can show a dialog (for example "save changes?"), and the call then waits.
- Warning (mcneel/RhinoAI#228): a script that replaces the document of the slot (`RhinoDoc.Open`, `_-New`) makes the router lose the slot. The call fails with `rhino_closed`, the slot is removed, and the same Rhino comes back as an adopted slot with a new name. `close_slot` then refuses it. The default stays: import and check the units. Use `-_Open` only in a slot that you started with `spawn_slot`, with its pid written down.
- `Rhino.RhinoDoc.OpenHeadless(<path>)` also keeps the file's units, but the headless document is not the document in the window. Commands such as `-_SaveAs` act on the window document only, so the save rule in `texture-repath.md` (`-_SaveAs SaveTextures=No`) cannot save it. To save a headless document, call `doc.Write3dmFile(<path>, options)` with a `Rhino.FileIO.FileWriteOptions` (set `IncludeRenderMeshes = True` when a later export needs the meshes). Then open the file again and count what you wrote. Call `Dispose()` on it when you are done. Verified live (Rhino 8): a file in feet opened headless, 66 objects added, written with `Write3dmFile`, and read back with its units and every object. The full write-back steps are in the floor layout recipes (#320).
- `clearFirst` deletes objects only. Materials (and their textures) from the previous file stay in the document. It also (mcneel/RhinoAI#169): gives every object a new id, renames groups ("Group 01" becomes "Group01"), reports an `imported` count that is double the real count, and keeps locked and hidden objects. Do not use it when something tracks object ids. Count with a read-only script. Do not trust `imported`. Before an import, check `doc.Objects.Count` and `doc.Materials.Count`. Both must be 0 for a clean start.
- A new Rhino can open an old crash-recovery file ("Recovered model"). Then it is not empty. Ask the user to close that model and start a new empty one.
- After each save of a new file, read the saved file with `File3dm.Read` and check its units and absolute tolerance again. Report both files' values.

## Units between Revit and Rhino

Revit keeps geometry in decimal feet, whatever the project display units are. A Rhino file has its own unit. A scale error here is silent: the geometry looks right and has the wrong size.

- Hold the source units. Keep the numbers in the source unit until the write.
- Scale once, at the write. Do not scale again on the other side.
- Label the units of the target file. Report the unit and the size of one known object.
- Never guess an unknown unit (for example `None` or a custom unit). Ask the user.
- After the write, compare one bounding box with the source, in both directions. A ratio of 304.8, 12 or 0.3048 shows a unit error. So does the inverse ratio: 1/304.8 (0.00328), 1/12 (0.0833) or 1/0.3048 (3.28).

am-revit2rhino and am-rhino2revit follow these rules.

## Viewport pictures (#289, #306)

- Use Rendered mode for pictures. Never use Raytraced unless the user asks for it. Set the viewports to Shaded before every save. See "Raytraced hangs Rhino (#382)".

- A large `get_viewport_image` result goes over the tool-result limit (seen: 900 x 560 gave about 63,000 characters). The harness then saves it to a file. Keep inline captures small (for example 600 x 400 or less).
- For a larger or a repeatable picture, capture to a PNG file inside `run_python` (code below). Then open the PNG with the Read tool. This avoids the size limit.
- A capture right after a layer visibility change can come back almost blank. Call `doc.Views.Redraw()` before the capture. If the image is still almost empty, capture again once.
- `ViewCapture` after `SetCameraLocations(target, camera)` gave mirrored pictures (text read backwards) with "up" in the wrong direction. Set the camera in steps instead, and set `CameraUp` yourself.
- "Could not capture image" from `get_viewport_image`, or `None` from `Rhino.Display.ViewCapture.CaptureToBitmap(view)` or `view.CaptureToBitmap(size)`, was seen in Rendered mode (large block-heavy file, right after a layer render material change). The same call in Shaded mode gave a bitmap. Call `view.Redraw()` and `Rhino.RhinoApp.Wait()` before the capture. If the result is `None`, repeat this up to 3 times. This worked every time for the reporter. Not verified live. The cause is not known (material change, file size or GPU).
- A Rendered capture showed the layer display colors, not the render materials (seen once). Do not use a capture as a material preview. To check a material, ask the user to look in Rhino. Not verified live.
- Every picture goes to the AI provider. Use it only where the project allows it.
- `get_viewport_image` has its own options (from the RhinoAI source; not tested live): `width` (up to 1280) and `height` (up to 720), `view` (top, bottom, left, right, front, back, perspective), `displayMode`, `cameraLocation`, `target`, `boxMin` and `boxMax` (frame a box), and `zoom`. It returns a JPG and a JSON block with the camera, the display mode and the count of objects on screen. A count of 0 means that the view is not on the model. It changes the user's camera and display mode and does not restore them. Use the PNG recipe below for a larger picture or to keep the view.

Check by picture: save the view, set a fixed camera for each option, capture, then restore the view, the display mode and the layer visibility. The user's view does not change.

```python
import Rhino
import System.Drawing
G = Rhino.Geometry
doc = __rhino_doc__
view = doc.Views.ActiveView
vp = view.ActiveViewport
out_path = r"<full path>.png"
bbox = G.BoundingBox.Empty
for o in doc.Objects:          # or only the option's objects
    bbox.Union(o.Geometry.GetBoundingBox(True))
old_mode = vp.DisplayMode
vp.PushViewProjection()
try:
    direction = G.Vector3d(1, 1, -0.6)
    direction.Unitize()
    target = bbox.Center
    camera = target - direction * bbox.Diagonal.Length
    side = G.Vector3d.CrossProduct(direction, G.Vector3d.ZAxis)
    up = G.Vector3d.CrossProduct(side, direction)   # (direction x Z) x direction; use Y for a plan view
    vp.SetCameraLocation(camera, False)
    vp.SetCameraDirection(direction, False)
    vp.CameraUp = up
    vp.SetCameraTarget(target, False)
    vp.ZoomBoundingBox(bbox)
    doc.Views.Redraw()
    cap = Rhino.Display.ViewCapture()
    cap.Width, cap.Height = 1200, 800
    cap.DrawGrid = False
    cap.DrawAxes = False
    bmp = cap.CaptureToBitmap(view)
    bmp.Save(out_path, System.Drawing.Imaging.ImageFormat.Png)
finally:
    vp.DisplayMode = old_mode
    vp.PopViewProjection()
    doc.Views.Redraw()
print("AM_RESULT " + out_path)
```

Not verified: `DisplayModeDescription.FindByName("Shaded")` did not seem to change the mode. The picture used the viewport's own mode.

## Raytraced hangs Rhino (#382)

Use Rendered mode for every image. Use Raytraced only when the user asks for it. In one long session, a Raytraced Perspective view made Rhino stop responding on a large file (about 22 MB, about 12,000 block instances). No dialog was open.

The display mode is saved with the view. A file that is saved while a view is in Raytraced can hang every later Open, because Rhino starts the Raytraced view on open.

### Before every save

1. Set every viewport to Shaded.
2. Read each viewport mode back. Do not trust the set call (see the "Not verified" note in "Viewport pictures").
3. Save after that.

```python
import Rhino
doc = __rhino_doc__
shaded = Rhino.Display.DisplayModeDescription.FindByName("Shaded")
rows = []
for view in doc.Views:
    vp = view.ActiveViewport
    if shaded is not None:
        vp.DisplayMode = shaded
    rows.append([vp.Name, vp.DisplayMode.EnglishName])
doc.Views.Redraw()
print("AM_RESULT " + repr(rows))
```

If a mode is not "Shaded" in the result, ask the user to set it in Rhino. Not tested live.

### If a file hangs on Open

1. Do not open the file again in the same Rhino.
2. Start a fresh Rhino (or a new slot, see "Slots"). Write the pid of the new slot in a file.
3. Set the viewports to Shaded in the new, empty document.
4. Check the units of the new document and of the file (see "open_doc: units, tolerance and leftovers").
5. Bring the file in with `-_Import`, not Open. Import does not take the saved views, so no Raytraced view starts. Run `run_command` with `-_Import "<full path of the .3dm>"`. Then match the units and the tolerance, and count the objects.
6. Ask the user to finish or cancel any dialog before the next `run_python` (see "Commands that wait").
7. Save a new version in Shaded (see `design-iteration-method.md`). Do not overwrite the hung file.

For `-_Open` (it keeps the units but can hang on this file) and for the scale step after an import, see "open_doc: units, tolerance and leftovers" (#365).

### Before you stop a Rhino that does not respond

1. Ask the user to look for open dialog windows in Rhino. A dialog behind another window can look like a hang.
2. Confirm that the file is on disk: size, and time of the last write. Use PowerShell, not a Rhino call.
3. Ask the user for a yes. Name the Rhino window and the file that can lose changes.
4. Do not stop the user's own Rhino without a yes. Stop only a slot that you started, after the user says yes.

### Not verified (from the issue; no test)

- A smaller file can also hang in Raytraced. No one tested it.
- The Raytraced sample count that you set in the hung Rhino can stay as an application setting after a restart. No one confirmed it.
- The Shaded script above and the claim that `-_Import` does not bring in a saved Raytraced view are not tested live.

## File tools and router errors (from the RhinoAI source; not tested live)

- `save_doc` is "save a copy". The Rhino window keeps its old file path. It overwrites an existing file with no warning. It cannot write render meshes. Use `Write3dmFile` (see `write-back-working-file.md`) when you need them.
- `open_doc` zooms every view to the extents of the model.
- `close_doc` without a path writes a temporary file and drops the unsaved changes of the document.
- Router error codes: `startup_timeout` (after 120 seconds: a license, EULA or update dialog waits in the new Rhino; ask the user), `rhino_crashed` (the error carries the path of the crash report), `wrong_rhino_version`.
- McNeel's `rhino-*` agents in the pinned plugin get no Rhino tools (mcneel/RhinoAI#227). Do the Rhino work in the main session.

## Install problems

- `yak install` says "No compatible distribution": the Rhino build is older than 8.19 (mcneel/RhinoAI#76, mcneel/RhinoAI#102). Ask the user to update Rhino 8.
- Rhino 9: do not run `yak install`. The connector is built into Rhino 9. See "Rhino 9" in the am-rhino-setup skill.
- "ID already in use" when the plugin loads (mcneel/RhinoAI#247): McNeel has no answer yet. Ask the user to look in Rhino's `PluginManager` command for a duplicate. Never edit the registry for the user.
- The Yak package is not code-signed (mcneel/RhinoAI#244). A firm that allows only signed software cannot approve it.

## RhinoCommon gotchas

| Symptom | Cause | Fix |
|---|---|---|
| `for o in doc.Objects` skips objects | Objects on hidden layers are not listed. Old design options usually sit on hidden layers. | Use `ObjectEnumeratorSettings` with `HiddenObjects = True` (and `LockedObjects = True`). Add `LayerIndexFilter` for one layer. Pass it to `doc.Objects.GetObjectList(settings)`. |
| `Brep.CreateBooleanUnion` returns None | The solids share faces exactly, or touch only along a tangent. | Move or offset the new solid slightly into the host: seen 0.3 ft for a fill against walls, 0.1 mm for a torus on a letter. Check that the result is one solid. |
| Thin faces (5 to 30 sq ft) hang past a facade | Blocks were drawn from rounded coordinates. | Clip each new footprint to a contour section of the existing solid before you extrude it. Then run `rhino_massing_check.py` (am-rhino-model-health). |
| `Brep.CreateFilletEdges(..., BlendType.Chamfer, ...)` returns None or several pieces on some planar outlines | Not found. It worked only at a smaller distance. | For each loop, use `Brep.CreateFromTaperedExtrude(curve, d, ZAxis, start, +/-45 deg, ExtrudeCornerType.Sharp, tol, angleTol)`. For the outer loop, pick the sign whose top loop area is smaller. For a hole, pick the larger one. Add the wall extrusion and the planar top and bottom faces, then `Brep.JoinBreps`. |
| A ruled surface between a loop and its offset is twisted | The curve seams do not match. | Do not use `NurbsSurface.CreateRuledSurface` for facets. Use the tapered extrude above. Check by picture. |
| `ViewCapture` picture is mirrored, "up" points the wrong way | `SetCameraLocations(target, camera)` leaves `CameraUp` wrong. | Set location, direction, `CameraUp` = (direction x Z) x direction, target, then `ZoomBoundingBox` (code above). |
| `print()` output never arrives (RhinoCode fallback) | RhinoCode does not return script output. | Write the result and the traceback to files, then poll (`scripts/rhinocode_job.py`). |
| `open_doc` geometry is 304.8 times too large | The document kept its own units (the template's). | See "open_doc: units, tolerance and leftovers". |

Candidate pattern, seen to work once (#306): `Material.ToPhysicallyBased()`, then set `PhysicallyBased.Opacity`, `OpacityIOR`, `Metallic` and `Roughness`, then `RenderMaterial.CreateBasicMaterial(m, doc)`. Assign it through `ObjectAttributes.RenderMaterial` with `MaterialSource = MaterialFromObject`.

## Eto dialogs: IronPython 2.7 and CPython 3 (#480)

Toolbar scripts run under IronPython 2.7. The `run_python` tool of rhino-mcp runs CPython 3 (Python.NET). An Eto dialog that works in a toolbar script can fail in `run_python`. The report in #480 gives two failures. Both come from one agent session. Not re-checked here: the owner of #480 reported them in Rhino 8, and this page has not run them.

| Symptom | Cause | Fix |
|---|---|---|
| `NullReferenceException at Eto.Forms.Window.set_Title` when the dialog is built | The subclass of `Eto.Forms.Dialog[bool]` does not call the base constructor. IronPython calls it for you. Python.NET does not. | Call `super(MyDialog, self).__init__()` as the first line of `__init__`, before any property. |
| `TypeError: No overload for method 'Button..ctor{}' takes '0' arguments` | The code used `Eto.Forms.Button(Text="Continue")`. IronPython accepts property keywords in a constructor call. Python.NET does not. | Make the control with no argument, then set each property: `ok = Eto.Forms.Button()` and `ok.Text = "Continue"`. |

```python
class MyDialog(Eto.Forms.Dialog[bool]):
    def __init__(self):
        super(MyDialog, self).__init__()   # required under Python.NET
        self.Title = "..."
        ok = Eto.Forms.Button()            # no Text=... keyword
        ok.Text = "Continue"
```

- A script that you copy from an IronPython toolbar button needs both changes before it runs in `run_python`. The two changes are also valid in IronPython 2.7.12 (per #480).
- Check every other Eto control the same way. Only `Button` is known to fail. Other controls (`Label`, `CheckBox`, `TextBox`) may have the same keyword problem. Not verified. If you see the `TypeError`, make the control with no argument and set its properties.
- The dialog in #480 was built, not shown and not clicked. Show it once and click each control before you rely on it.

## Space morph and blocks (#422)

From one user script (a toolbar button that flows objects from a reference curve to a target curve with `FlowSpaceMorph`, and unwraps nested blocks in memory). The agent wrote RhinoCommon from memory. Each row is "not checked in live Rhino 8" unless it says otherwise.

| Symptom | Cause | Fix |
|---|---|---|
| `'InstanceDefinition' object has no attribute 'IsDisposed'` | The class has `IsDeleted`, not `IsDisposed`. Not checked in live Rhino 8. | Test `idef.IsDeleted`. |
| The script gives 0 objects and does not say why | It returned early, before it printed its skip counters. Not checked in live Rhino 8. | Print the counters before every early return: not morphable, morph failed, add failed, bad block, cyclic block, no geometry. |
| `Extrusion` objects are skipped, or `Morph` fails on them | `Extrusion` is not always morphable. Not checked in live Rhino 8. | If `IsMorphable` is false or `Morph` fails, use `ToBrep(False)`. Convert a fresh copy of the source, not the copy that the failed `Morph` may have changed (from a code read, not from a run). |
| Rhino closes with no Python traceback during a morph | A native crash. The cause is not confirmed. Suspects: `FlowSpaceMorph` on sharp or extreme curves, a `doc.Views.RedrawEnabled` toggle, and a manual `morph.Dispose()`. Not checked in live Rhino 8. | In a toolbar script, do not toggle `RedrawEnabled` and do not call `Dispose()` on morph objects. Call `doc.Views.Redraw()` once at the end. To find the object that crashes Rhino, write one log line per object to a file before `Morph`, and call `Rhino.RhinoApp.Wait()` so the line is on disk before the crash. |
| An error about `ObjectLayerSource` when the script copies attributes from a block to its child | The user did not keep the exact message. Cause not known. Not checked in live Rhino 8. | No tested fix. Start from `ObjectAttributes.Duplicate()` of the child, set the layer and its source yourself, and print the full error if it fails again. |
| A flowed block child has the wrong color or layer | The child takes its color from the parent block. Not checked in live Rhino 8. | Resolve `ColorFromParent` and `LayerFromParent` before the object leaves the block. |

Block unwrap recipe (not checked in live Rhino 8):

1. For each `InstanceObject`, read `idef = obj.InstanceDefinition` and skip it if `idef.IsDeleted`.
2. Keep a set of the definition ids that are open now. If `idef.Id` is in the set, count a "cyclic block" and skip it. Add the id before you go in, and remove it when you come out.
3. Compose the transform: `xform = parent_xform * obj.InstanceXform`.
4. For each object of `idef.GetObjects()`, duplicate the geometry, call `Transform(xform)`, then morph it. For a nested block, repeat from step 1 with `xform`.
5. Add all results under one `doc.BeginUndoRecord` and put them in one new group.

## One change, one Undo

Rhino has no Keep/Discard approval. Ask the user to save the file first. Put one change in each call, so one Undo in Rhino removes it. In a script, wrap the change in `doc.BeginUndoRecord("<name>")` and `doc.EndUndoRecord(<serial>)`. See `design-iteration-method.md` for the pattern and for a design change that uses many calls.
