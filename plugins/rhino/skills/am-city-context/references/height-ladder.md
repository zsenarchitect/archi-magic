# Height ladder, sources and licences

Research date: 2026-12-22. Terms can change. Check before a
commercial release. This page is not legal advice.

## Why the ladder exists

OSM `height` coverage is often under 10 percent of buildings.
`building:levels` covers more, still not all. Manhattan is an
exception: the city import gives near-full height coverage. So most
context heights are estimates. The ladder marks each one.

## The ladder in detail

| Source | Input | Range half-width | Notes |
|---|---|---|---|
| `tag` | OSM `height` tag | 5% | Parses `12`, `12.5 m`, `40 ft` |
| `lidar` | `--lidar` JSON `{osm_id: height_m}` | 8% | Best estimate. USGS 3DEP lidar is public domain. Use the nDSM value inside the footprint, for example the 90th percentile |
| `ms_prior` | `--ms-prior` JSON | 35% | Microsoft Global ML Building Footprints height subset, CDLA Permissive 2.0. Uncalibrated; keep the wide range |
| `vlm_floors` | `--vlm-floors` JSON `{osm_id: floors}` | 18% | Floor count from the user's photos or Mapillary. Counted floors are about 94-98% within one floor in studies. Extract the count only; do not copy CC BY-SA street imagery into a closed deliverable |
| `levels` | OSM `building:levels` | 15% | Times the floor height for the type (3.0 m homes, 3.6 m offices) |
| `default` | Building type table | 50% | Last resort. Pale color, wide range |

`building:part` elements replace the parent outline (Simple 3D
Buildings rule). A parent with parts inside it is not extruded.
Multipolygon relations keep their holes (courtyards).

## Legal inputs, and the Google red line

Forbidden as model input: Google Earth, Google Maps, Street View
and Photorealistic 3D Tiles captures. Google Geo Guidelines forbid
use of Earth output to reconstruct 3D models. Maps Platform terms
3.2.3 forbid content based on Google Maps Content, tracing building
outlines, 3D building models from imagery, and ML use. Tile policy
forbids machine interpretation and geodata extraction. The terms
cover work "by hand or machine" and people who act for you, so an
agent does not change the answer. Looking at Google imagery to form
a judgment is fine. Recording it building by building into a model
is not. Google 3D Tiles may stream as a visual background with
Google attribution shown; never extract geometry from the stream.

Legal inputs for the same pipeline:

- OSM data, ODbL, attribution "(c) OpenStreetMap contributors".
- USGS 3DEP lidar and NAIP aerial photos, public domain.
- City open data. New York City: 3D Building Model (.3dm) and
  PLUTO, NYC Open Data. The 3D model is from 2014 aerial data;
  PLUTO updates quarterly and gives floor counts.
- Microsoft Global ML Building Footprints, CDLA Permissive 2.0.
- The user's own photos and drone pictures. For hired drone work,
  the contract must give the rights for photogrammetry, AI use,
  derived models and redistribution.
- Mapillary and KartaView street imagery, CC BY-SA 4.0. Use derived
  facts such as floor counts. Texture reuse in a closed deliverable
  has share-alike risk.

## Overpass use

The public Overpass instance serves the community. This skill keeps
a 24-hour cache, a 2000 m radius cap, a clear User-Agent and
backoff on 429/504. Set `AM_OVERPASS_ENDPOINT` or `--endpoint` for a
self-hosted or commercial instance. Heavy volume must move off the
public instance.
