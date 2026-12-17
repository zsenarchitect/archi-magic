# Exchange: SketchUp to the other tools (reference for am-sketchup-scripting)

NOT VERIFIED ON A LIVE SKETCHUP. Each route below is a plan to check, not a tested result.

## Unit traps

- SketchUp stores every length in **inches**, whatever the display unit. Ruby lengths, `bounds` and `to_a` give inches. Multiply by 0.0254 for meters.
- The display unit is `UnitsOptions/LengthUnit` in the inventory. It does not change the stored numbers.
- Each exporter writes its own unit. Unverified: IFC and DAE units. Verified from the docs only: OBJ takes `units` (the helper `-Units`, default `m`); DWG has no unit option in the docs.
- After every export, compare one known length (for example one wall or one bounding box edge from the inventory) with the same length in the target tool. A factor of 25.4, 39.37 or 1000 means a unit mismatch.

## SketchUp to IFC to am-ifc-check, or to Revit

1. Run the helper with `-Export ifc` (SketchUp Pro). Use a new output folder.
2. Run `am-ifc-check` on the new `.ifc` file. It reads the schema, counts by type and storey, and reports problems. SketchUp objects without an IFC type can export as generic proxy elements (unverified), and a model with no storeys gives `not_in_storey` warnings.
3. For Revit: the user links or opens the `.ifc` in Revit by hand. This skill does not call Revit. Any change in the Revit model after that goes through `am-safe-change`.
4. Tell the user: IFC from SketchUp is geometry with little data. Component names are the only data unless the model has IFC classifications (unverified).

## SketchUp to DWG or OBJ to Rhino

1. Run the helper with `-Export dwg` (3D DWG, SketchUp Pro) or `-Export obj -Units m`.
2. In Rhino, import the file with the right unit (`am-rhino-setup` explains the Rhino tools and the unit check on open). Compare one known length.
3. OBJ has meshes, not solids. DWG from SketchUp also holds faces and edges, not Rhino solids (unverified).
4. `swap_yz` is an OBJ option. SketchUp uses Z up, like Rhino. Do not swap unless the result is turned.

## SketchUp to Revit massing

Use IFC (above), or DWG import as a link in Revit by hand. For DirectShape from Rhino geometry, see `am-rhino2revit`. This skill never writes to Revit.

## Pictures

`-Export png` writes one PNG for each scene (or one for the current view). Size is 1920 x 1080 in the script. Edit `PNG_WIDTH` and `PNG_HEIGHT` in `export.rb` for other sizes, after the user approves.
