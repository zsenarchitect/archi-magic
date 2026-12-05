# Recipe: write analysis results back into the working file (#320)

Use this recipe when the user asks to write results (a study, a simulation result, labels) back into their Rhino working `.3dm`. Read `rhino-gotchas.md` first. Write only when the user asked for it and the file is closed.

## 1. Check for a lock

- Look for `<file>.3dm.rhl` next to the `.3dm`. Rhino writes this lock file while the file is open.
- If the lock file exists, stop. Tell the user that the file is open. Offer a separate `.3dm` on the study's own layer paths instead (Import merges it into the existing layers).
- Check again just before the write.

## 2. Back up first

- Copy the file with PowerShell `Copy-Item` to `<file>-backup-<yyyy-mm-dd-hhmm>.3dm` in the same folder. Never overwrite a file.
- Compare the SHA-256 of the copy and the original (`Get-FileHash`). Stop if they differ.
- Before the write, count the objects of the original with `File3dm.Read`, per layer. Keep this count for step 6.

## 3. Open the file in place

- Open it with `Rhino.RhinoDoc.OpenHeadless(path)` in a background Rhino. A headless document has no window.
- Do not import the file into a new document. Import goes through the template and can change the units (see "open_doc" in `rhino-gotchas.md`, #289). `OpenHeadless` keeps the file's units, tolerances, layers and materials.
- Compare the units and the absolute tolerance with the values of `File3dm.Read`. Stop if they differ.

## 4. Add the results

- Put all results under one parent layer of their own: `<results group>`, with one sublayer per result set.
- Make the write re-runnable: delete the objects of `<results group>` before you add them again. Never touch objects outside it.
- Give each point that a later step must read back a user text key, for example `<key>`. A later run then finds it by the key, not by its position.
- Use TextDots for labels. They stay readable at every zoom.

## 5. Save with render meshes

- A headless document never draws a shaded view. So new breps and extrusions get no render mesh unless you make one, and a mesh-only export drops them. Make render meshes for the new objects (`RhinoObject.CreateMeshes(MeshType.Render, doc.GetMeshingParameters(doc.MeshingParameterStyle), False)`).
- `save_doc` cannot write render meshes. It also saves a copy and overwrites with no warning (see "File tools" in `rhino-gotchas.md`). Write with `FileWriteOptions` and `IncludeRenderMeshes = True`:

```python
import Rhino
opts = Rhino.FileIO.FileWriteOptions()
opts.IncludeRenderMeshes = True
opts.SuppressDialogBoxes = True
ok = doc.Write3dmFile(path, opts)
doc.Dispose()
```

- Dispose the headless document after the write. Report `ok`.

## 6. Read back and count

- Read the saved file again with `File3dm.Read`.
- Every object outside `<results group>` must have the same count per layer as in step 2.
- The objects in `<results group>` must equal the number you added.
- The units and the absolute tolerance must equal the values of step 3.
- Run am-rhino-model-health on the file before the next export.
- Report the counts before and after, the units, and the backup path.

## What cost time

- Import instead of open changed the units (#289). Use `OpenHeadless`.
- A save without render meshes made objects disappear in the next mesh-only export.

## Not verified

- The `CreateMeshes` call in step 5 was not run in this recipe's session. The API names come from the RhinoCommon reference for Rhino 8.
- A write while a cloud sync client holds the file.
