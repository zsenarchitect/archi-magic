# Desktop acceptance (not run yet)

The Python layer has fixture tests. The Rhino layer is not verified
in live Rhino. Run these steps on Windows with Rhino 8 or 9 and the
rhino-mcp connector (am-rhino-setup), in a new empty document.

## Sample 1: Manhattan, measured heights

1. Run `city_context.py --lat 40.7580 --lon -73.9855 --radius 500`.
   Expect: most buildings `height_source` = `tag`, estimated share
   near 0, and the NYC hint in the spec.
2. Preview in Rhino. Counts match the spec report.
3. Apply. Expect solids on `context/buildings/height-tagged`, roads
   on `context/roads`, trees on `context/trees`. One Undo removes
   all. Click a building: user text shows `osm_id`, `height_source`,
   `height_m`, `height_range_m`.

## Sample 2: European city, estimated heights

1. Run with `--lat 48.8566 --lon 2.3522 --radius 500`.
   Expect: `levels` and `default` dominate, estimated share high.
2. Apply. Estimated buildings are pale and sit on
   `levels-estimated` or `default-estimated` layers. A courtyard
   building keeps its hole. A building with parts shows the parts,
   not the parent outline.

## Sample 3: lidar height file

1. Make a small `--lidar` JSON for a few OSM ids from the spec.
2. Re-run to a new output file. Those buildings move to
   `height_source` = `lidar` and the `height-tagged` layer.

## Record

Write the Rhino version, the three reports and PASS/FAIL per sample
in the pull request or issue. Do not mark the skill verified before
this record exists.
