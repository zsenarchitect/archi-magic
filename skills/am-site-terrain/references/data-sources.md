# Terrain data sources and licences

Read this before you help a user get elevation data. Tool licences and
data licences are different things. This skill reads local files only.
It downloads nothing and holds no API key.

## Where elevation grids come from

- **SRTM `.hgt` tiles** (NASA/USGS). One tile covers 1 x 1 degree.
  The 1 arc-second tile is 3601 x 3601 points, about 30 m spacing.
  The 3 arc-second tile is 1201 x 1201, about 90 m spacing.
  Coverage is about 60N to 56S. Heights are metres. The void value
  is -32768. SRTM data is in the public domain; credit NASA/USGS.
  Download tiles from USGS EarthExplorer or the AWS terrain tiles
  bucket (`elevation-tiles-prod`, skadi `.hgt` files).
- **NASADEM** is a reprocessed SRTM. It ships as GeoTIFF, not `.hgt`.
  Convert it to an ASCII grid first (see below).
- **Municipal and state DEMs** are often finer (1 m lidar grids).
  Many portals export ESRI ASCII grid (`.asc`) directly. Check the
  portal licence before you share a derived model; terms differ.
- **OpenTopography** serves SRTM and other DEMs through an API.
  It needs a free personal API key, with a daily request limit.
  Its terms forbid embedding a key in an app given to third parties.
  So the user downloads with their own key. This skill never holds
  or asks for a key.

## Formats this skill does not read

- **GeoTIFF** (`.tif`): open it in QGIS (free) and export an ESRI
  ASCII grid. In QGIS: Raster > Conversion > Translate, format
  "AAIGrid". Project to a metre CRS first when the source is in
  degrees (Raster > Projections > Warp, target CRS a local UTM).
- **Shapefile contours**: rasterize in QGIS to a grid, then export
  the ASCII grid as above.

## Coordinate limits, in plain words

- The terrain spec is a local metre grid. It has no map projection.
- An `.hgt` tile is spaced in degrees. East-west spacing shrinks
  with latitude (times the cosine of latitude). The script uses the
  nominal 30 m or 90 m and warns. For a small site this is context
  grade, not survey grade. Give `--cell-size` for an exact spacing,
  or project the tile in QGIS and export `.asc` for true metres.
- Aligning terrain to a building model is the user's call: set
  `--origin` and `--z-offset` so the site datum matches the model.
  The script cannot know where the building sits on the tile.

## OpenStreetMap context (hand-off, not built in)

Buildings, roads and water from OpenStreetMap are a separate layer.
This skill does not fetch or bundle them.

- OSM data is ODbL: credit "© OpenStreetMap contributors", and a
  derived database must stay share-alike. A rendered image needs
  the credit; a redistributed dataset needs the licence too.
- Hand-off path today: export footprints from QGIS or an OSM extract,
  turn each footprint into `box` or `massing` objects in the
  am-blender-model spec by hand or with a small user script.
- BlenderGIS (GPL-3.0) can import OSM and DEMs inside Blender by
  hand. It is an external tool the user installs; archi-magic does
  not bundle, copy or depend on it.
