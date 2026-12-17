# Recipe: ceilings and floors that tie to wall faces

Use this recipe when the user asks "stop ceilings from following walls", "stop ceilings from being deleted", or "convert automatic ceilings to sketch-based ceilings". Read it before you write any probe script.

The facts come from one dry-run test on one model (Revit 2026, a workshared project, IronPython 2.7). They were seen once. Check them on the user's model before you rely on them. Related: #132 (room finishing).

## How the tie works

- A ceiling or floor sketch line that lies on a wall face is tied to that wall. Revit makes an automatic sketch dimension for it.
- The public API has no flag for "Pick Walls" lines or for the Automatic Ceiling tool. Do not look for one.
- Sketch dimensions are almost never locked. Do not detect tied lines by the locked state.
- Revit ties a line again on every sketch commit when the line lies on a wall face. Moving a wall onto an untied line does not tie it.

## Detect tied lines (read only)

Use `run_query` only. Use one of these two methods.

1. Find the dimensions of the category "Automatic Sketch Dimensions" inside the sketch. Check whether a reference is a wall face. Check the category name with `lookup_revit_api`.
2. Measure the distance from each sketch line to the nearest wall face. A distance near zero means tied.

Linked walls: in the test, ceiling edges on link wall faces got no automatic dimensions, and moving the link did not move the ceilings. Report link walls as "not tied".

## What does not untie, and what does

All results are from dry runs on one ceiling. "Still broken" means the tie stays broken after Edit Boundary, then Finish.

| Method | Exact geometry kept | Tie broken | Still broken after Edit Boundary, then Finish |
|---|---|---|---|
| Delete the automatic dimensions (`doc.Delete`) | yes | no, Revit makes them again at Regenerate | - |
| `SketchEditScope`, delete the dimensions | yes | no, the scope removes them and the commit makes them again | - |
| Replace the lines with new `ModelCurve` lines at the same coordinates | yes | no | - |
| Move the ceiling 100 ft away and back | yes | no, it stays tied 100 ft away | - |
| Copy out and back, delete the original | yes (new id) | yes | no, it ties again |
| Untie, move the walls away, restore the lines, move the walls back | yes | yes | no, it ties again |
| Put the ceiling in a group with one member | yes | yes | yes |
| Offset the wall-face lines inward (1/256 in. to 1/16 in. tested) | no | yes | yes |

Trade-offs:

- Recreating a ceiling with the same curves does not break the tie.
- Only two methods hold: a group, and an offset of the lines. A group may change schedules and tags (not verified). An offset changes the geometry.
- Every geometry change needs the normal `am-safe-change` approval: preview, confirm, dry run, Keep or Discard in Revit. In the test, the user rejected every geometry change and the group.

## Why a ceiling is deleted

- A large wall move can raise errors such as "Can't make Extrusion." and "Ceiling sketch is invalid.". The default resolution of these errors is Delete Element(s). A small move only reshapes the ceiling.
- In the test, a wall delete and a wall type change did not delete the tested ceiling.
- In that model, about one third of the ceilings and most thin finish floors had tied lines (seen once).

## Option: a delete guard

A guard does not change the model. It stops the deletion at the moment of the error. The user chose this in the test.

| File | What |
|---|---|
| `scripts/finish_delete_guard.py` | The pure logic. `find_protected(doc, failures_accessor)` returns the ceilings and floors that the Delete Element(s) resolution would delete. It has tests. |
| `startup.py` in a pyRevit extension | The handler. See the shape below. |

pyRevit has no built-in failures-processing hook. The extension subscribes to `Application.FailuresProcessing` in `startup.py`.

### Ask first

A `startup.py` is a persistent change on the user's computer. It runs on every pyRevit load.

1. Ask the user if they want the guard. Say what it does and where the file goes.
2. Show the full text of the file in chat. Wait for a clear yes.
3. Only then write the file. Tell the user how to remove it (delete the file, then reload pyRevit).
4. Do not change the pyRevit agent policy or the MCP settings.

### Shape of the handler

Keep the logic in `finish_delete_guard.py`. Copy it next to `startup.py`, or add its folder to `sys.path`. Check each API with `lookup_revit_api` before you write the file.

```python
# -*- coding: utf-8 -*-
import sys
from System import AppDomain
from Autodesk.Revit.DB import FailureProcessingResult
from Autodesk.Revit.UI import TaskDialog, TaskDialogCommandLinkId, TaskDialogResult
from pyrevit import HOST_APP

sys.path.append(r"<folder with finish_delete_guard.py>")
import finish_delete_guard as guard

KEY = "am_finish_delete_guard"


def on_failures(sender, args):
    try:
        accessor = args.GetFailuresAccessor()
        protected = guard.find_protected(accessor.GetDocument(), accessor)
        if not protected:
            return
        dialog = TaskDialog("Ceiling and floor guard")
        dialog.MainInstruction = guard.summarize(protected)
        dialog.MainContent = "Cancel the change, or let Revit delete them."
        dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink1,
                              "Cancel the change (recommended)")
        dialog.AddCommandLink(TaskDialogCommandLinkId.CommandLink2,
                              "Let Revit delete them")
        dialog.DefaultButton = TaskDialogResult.CommandLink1
        if dialog.Show() != TaskDialogResult.CommandLink2:
            args.SetProcessingResult(FailureProcessingResult.ProceedWithRollBack)
    except Exception:
        pass  # a guard must never block Revit


app = HOST_APP.app
old = AppDomain.CurrentDomain.GetData(KEY)
if old is not None:
    app.FailuresProcessing -= old  # remove the old handler on reload
AppDomain.CurrentDomain.SetData(KEY, on_failures)
app.FailuresProcessing += on_failures
```

Notes:

- On reload, pyRevit runs `startup.py` again. The AppDomain data keeps the old handler, so the new run can remove it. Without this, each reload adds one more handler and the dialog shows many times.
- The default button rolls the operation back (`ProceedWithRollBack`).
- Not verified: the dialog in the Revit UI (agent runs cannot show it), floors in the guard test (the test case named a ceiling), and the handler removal under IronPython. Test it with the user on a copy of the model.
