#!/usr/bin/env python3
"""Build a city-context spec from OpenStreetMap for one coordinate.

Pure Python 3 standard library. The script asks the Overpass API for
buildings, roads, water, green areas and trees near a coordinate, then
writes one JSON spec in local meters (origin at the coordinate). The
Rhino script in this skill reads the spec and builds the context.

Height ladder, best first. Each building keeps its source and a range:
  tag        OSM `height` tag
  lidar      caller-supplied lidar nDSM height per OSM id (JSON file)
  ms_prior   caller-supplied ML footprint height prior per OSM id
  vlm_floors caller-supplied floor count from photos (JSON file)
  levels     OSM `building:levels` times the floor height for the type
  default    type default height

Data: (c) OpenStreetMap contributors, ODbL. The spec carries the
attribution and the query date. Never feed Google Earth, Google Maps
or Street View captures into this pipeline; see SKILL.md.

    py -3 city_context.py --lat 40.7580 --lon -73.9855 --radius 500 \
        --out context.json
    py -3 city_context.py --lat 48.8566 --lon 2.3522 --from-file osm.json \
        --out context.json        # offline: parse a saved Overpass reply
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

EARTH_R = 6371008.8
DEFAULT_RADIUS = 500
MAX_RADIUS = 2000
QUERY_FACTOR = 1.2
MIN_AREA_M2 = 4.0
ATTRIBUTION = "(c) OpenStreetMap contributors (ODbL)"
USER_AGENT = "archi-magic am-city-context (desktop tool; cached, low rate)"
DEFAULT_ENDPOINT = "https://overpass-api.de/api/interpreter"
CACHE_TTL_S = 24 * 3600

# Floor height and default total height by OSM building type, meters.
# Experience defaults for context massing, not measured values.
TYPE_HEIGHTS = {
    "house": (3.0, 6.0), "detached": (3.0, 6.0), "semidetached_house": (3.0, 6.0),
    "terrace": (3.0, 9.0), "residential": (3.0, 12.0), "apartments": (3.0, 15.0),
    "dormitory": (3.0, 12.0), "hotel": (3.2, 24.0), "office": (3.6, 24.0),
    "commercial": (3.6, 12.0), "retail": (4.0, 8.0), "industrial": (5.0, 10.0),
    "warehouse": (6.0, 10.0), "school": (3.6, 12.0), "university": (3.6, 15.0),
    "hospital": (3.8, 18.0), "church": (6.0, 18.0), "cathedral": (8.0, 30.0),
    "garage": (2.6, 3.0), "garages": (2.6, 3.0), "shed": (2.4, 2.6),
    "roof": (3.0, 4.0), "construction": (3.2, 12.0), "yes": (3.2, 10.0),
}
DEFAULT_TYPE = (3.2, 10.0)

# Confidence half-width as a fraction of the height, by source.
SOURCE_SPREAD = {
    "tag": 0.05, "lidar": 0.08, "ms_prior": 0.35,
    "vlm_floors": 0.18, "levels": 0.15, "default": 0.50,
}
ROAD_WIDTHS = {
    "motorway": 16.0, "trunk": 14.0, "primary": 12.0, "secondary": 10.0,
    "tertiary": 8.0, "residential": 7.0, "unclassified": 7.0,
    "living_street": 6.0, "service": 4.0, "pedestrian": 5.0,
    "footway": 2.0, "path": 1.5, "cycleway": 2.0, "steps": 1.5,
}
NYC_BBOX = (40.49, -74.27, 40.92, -73.68)  # lat_min, lon_min, lat_max, lon_max


def build_query(lat, lon, radius):
    """One Overpass union query. Radius grows by QUERY_FACTOR so the
    local clip by centroid distance keeps whole buildings at the edge."""
    r = int(round(radius * QUERY_FACTOR))
    around = "(around:%d,%.6f,%.6f)" % (r, lat, lon)
    parts = [
        'way["building"]%s;' % around,
        'relation["building"]%s;' % around,
        'way["building:part"]%s;' % around,
        'relation["building:part"]%s;' % around,
        'way["highway"]%s;' % around,
        'way["natural"="water"]%s;' % around,
        'relation["natural"="water"]%s;' % around,
        'way["waterway"~"river|canal|stream"]%s;' % around,
        'way["leisure"~"park|garden|pitch"]%s;' % around,
        'relation["leisure"~"park|garden|pitch"]%s;' % around,
        'way["landuse"~"grass|forest|meadow|cemetery"]%s;' % around,
        'relation["landuse"~"grass|forest|meadow|cemetery"]%s;' % around,
        'node["natural"="tree"]%s;' % around,
    ]
    return "[out:json][timeout:60];(%s);out geom;" % "".join(parts)


def project(lat, lon, lat0, lon0):
    """Local tangent plane in meters. Centimeter error inside 2 km."""
    x = math.radians(lon - lon0) * EARTH_R * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * EARTH_R
    return (round(x, 3), round(y, 3))


def parse_height_tag(value):
    """Parse an OSM height tag: '12', '12.5 m', '40 ft', \"40'\"."""
    if value is None:
        return None
    s = str(value).strip().lower().replace(",", ".")
    try:
        if s.endswith("ft") or s.endswith("'"):
            return float(s.rstrip("ft' ").strip()) * 0.3048
        return float(s.rstrip("m ").strip())
    except ValueError:
        return None


def parse_levels(value):
    try:
        n = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def ring_area(ring):
    total = 0.0
    for i in range(len(ring) - 1):
        x1, y1 = ring[i]
        x2, y2 = ring[i + 1]
        total += x1 * y2 - x2 * y1
    return total / 2.0


def centroid(ring):
    pts = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def point_in_ring(pt, ring):
    x, y = pt
    inside = False
    for i in range(len(ring) - 1):
        x1, y1 = ring[i]
        x2, y2 = ring[i + 1]
        if (y1 > y) != (y2 > y):
            if x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside


def close_ring(pts):
    if len(pts) < 3:
        return None
    ring = list(pts)
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    if len(ring) < 4 or abs(ring_area(ring)) < MIN_AREA_M2:
        return None
    return ring


def join_member_ways(ways):
    """Join relation member way geometries (lat/lon lists) into rings."""
    segs = [list(w) for w in ways if len(w) >= 2]
    rings = []
    while segs:
        ring = segs.pop(0)
        changed = True
        while changed and ring[0] != ring[-1]:
            changed = False
            for i, seg in enumerate(segs):
                if seg[0] == ring[-1]:
                    ring.extend(seg[1:])
                elif seg[-1] == ring[-1]:
                    ring.extend(reversed(seg[:-1]))
                elif seg[-1] == ring[0]:
                    ring = seg[:-1] + ring
                elif seg[0] == ring[0]:
                    ring = list(reversed(seg[1:])) + ring
                else:
                    continue
                segs.pop(i)
                changed = True
                break
        rings.append(ring)
    return rings


def element_rings(element, lat0, lon0):
    """Return (outer_rings, inner_rings) in local meters for one element."""
    if element.get("type") == "way":
        pts = [project(g["lat"], g["lon"], lat0, lon0)
               for g in element.get("geometry", [])]
        ring = close_ring(pts)
        return ([ring] if ring else []), []
    if element.get("type") == "relation":
        outer_ll, inner_ll = [], []
        for m in element.get("members", []):
            geom = [(g["lat"], g["lon"]) for g in m.get("geometry", [])]
            if len(geom) < 2:
                continue
            (inner_ll if m.get("role") == "inner" else outer_ll).append(geom)
        outer, inner = [], []
        for ll_ring in join_member_ways(outer_ll):
            ring = close_ring([project(a, b, lat0, lon0) for a, b in ll_ring])
            if ring:
                outer.append(ring)
        for ll_ring in join_member_ways(inner_ll):
            ring = close_ring([project(a, b, lat0, lon0) for a, b in ll_ring])
            if ring:
                inner.append(ring)
        return outer, inner
    return [], []


def resolve_height(tags, osm_key, lidar, ms_prior, vlm_floors):
    """The height ladder. Returns (height, source, floors_or_None)."""
    btype = tags.get("building") or tags.get("building:part") or "yes"
    floor_h, default_h = TYPE_HEIGHTS.get(btype, DEFAULT_TYPE)
    h = parse_height_tag(tags.get("height"))
    if h and h > 0:
        return h, "tag", parse_levels(tags.get("building:levels"))
    for table, source in ((lidar, "lidar"), (ms_prior, "ms_prior")):
        v = table.get(osm_key)
        if isinstance(v, (int, float)) and v > 0:
            return float(v), source, parse_levels(tags.get("building:levels"))
    floors = vlm_floors.get(osm_key)
    if isinstance(floors, (int, float)) and floors > 0:
        return float(floors) * floor_h, "vlm_floors", float(floors)
    levels = parse_levels(tags.get("building:levels"))
    if levels:
        return levels * floor_h, "levels", levels
    return default_h, "default", None


def layer_for(source, is_part):
    if is_part:
        return "context/buildings/parts"
    if source in ("tag", "lidar"):
        return "context/buildings/height-tagged"
    if source in ("levels", "vlm_floors"):
        return "context/buildings/levels-estimated"
    return "context/buildings/default-estimated"


def in_nyc(lat, lon):
    return NYC_BBOX[0] <= lat <= NYC_BBOX[2] and NYC_BBOX[1] <= lon <= NYC_BBOX[3]


def build_spec(data, lat, lon, radius, lidar=None, ms_prior=None,
               vlm_floors=None, query_date=None):
    lidar = lidar or {}
    ms_prior = ms_prior or {}
    vlm_floors = vlm_floors or {}
    buildings, roads, water, green, trees = [], [], [], [], []
    skipped = {"outside_radius": 0, "too_small": 0, "parent_with_parts": 0}
    parents, parts = [], []

    for el in data.get("elements", []):
        tags = el.get("tags", {}) or {}
        osm_key = "%s/%s" % (el.get("type"), el.get("id"))
        if el.get("type") == "node":
            if tags.get("natural") == "tree":
                x, y = project(el["lat"], el["lon"], lat, lon)
                if math.hypot(x, y) <= radius:
                    trees.append({"id": osm_key, "point": [x, y]})
            continue
        is_part = "building:part" in tags
        is_building = "building" in tags or is_part
        outer, inner = element_rings(el, lat, lon)
        if is_building:
            if not outer:
                skipped["too_small"] += 1
                continue
            cx, cy = centroid(outer[0])
            if math.hypot(cx, cy) > radius:
                skipped["outside_radius"] += 1
                continue
            height, source, floors = resolve_height(
                tags, osm_key, lidar, ms_prior, vlm_floors)
            spread = SOURCE_SPREAD[source]
            min_h = parse_height_tag(tags.get("min_height")) or 0.0
            item = {
                "id": osm_key,
                "type": tags.get("building") or tags.get("building:part"),
                "name": tags.get("name"),
                "rings": [[[x, y] for x, y in r] for r in outer],
                "holes": [[[x, y] for x, y in r] for r in inner],
                "base_m": round(min_h, 2),
                "height_m": round(height, 2),
                "height_source": source,
                "height_low_m": round(height * (1 - spread), 2),
                "height_high_m": round(height * (1 + spread), 2),
                "floors": floors,
                "is_part": is_part,
                "layer": layer_for(source, is_part),
            }
            (parts if is_part else parents).append(item)
        elif "highway" in tags:
            pts = [project(g["lat"], g["lon"], lat, lon)
                   for g in el.get("geometry", [])]
            if len(pts) < 2:
                continue
            cx, cy = centroid(pts + [pts[0]])
            if math.hypot(cx, cy) > radius * QUERY_FACTOR:
                skipped["outside_radius"] += 1
                continue
            roads.append({
                "id": osm_key, "class": tags["highway"],
                "name": tags.get("name"),
                "width_m": ROAD_WIDTHS.get(tags["highway"], 5.0),
                "points": [[x, y] for x, y in pts],
                "layer": "context/roads",
            })
        elif tags.get("natural") == "water" or "waterway" in tags:
            for ring in outer:
                water.append({"id": osm_key, "ring": [[x, y] for x, y in ring],
                              "layer": "context/water"})
            if not outer and el.get("geometry"):
                pts = [project(g["lat"], g["lon"], lat, lon)
                       for g in el["geometry"]]
                water.append({"id": osm_key, "points": [[x, y] for x, y in pts],
                              "layer": "context/water"})
        elif tags.get("leisure") in ("park", "garden", "pitch") or \
                tags.get("landuse") in ("grass", "forest", "meadow", "cemetery"):
            for ring in outer:
                green.append({"id": osm_key, "ring": [[x, y] for x, y in ring],
                              "layer": "context/green"})

    # Simple 3D Buildings rule: parts replace the parent outline.
    part_centroids = [centroid([tuple(p) for p in b["rings"][0]])
                      for b in parts]
    for parent in parents:
        ring = [tuple(p) for p in parent["rings"][0]]
        if any(point_in_ring(c, ring) for c in part_centroids):
            skipped["parent_with_parts"] += 1
            continue
        buildings.append(parent)
    buildings.extend(parts)

    by_source = {}
    for b in buildings:
        by_source[b["height_source"]] = by_source.get(b["height_source"], 0) + 1
    estimated = sum(n for s, n in by_source.items()
                    if s not in ("tag", "lidar"))
    meta = {
        "kind": "am-city-context",
        "version": 1,
        "origin": {"lat": lat, "lon": lon},
        "radius_m": radius,
        "units": "m",
        "attribution": ATTRIBUTION,
        "query_date": query_date or datetime.now(timezone.utc).date().isoformat(),
        "counts": {
            "buildings": len(buildings), "roads": len(roads),
            "water": len(water), "green": len(green), "trees": len(trees),
        },
        "height_sources": by_source,
        "estimated_share": round(estimated / len(buildings), 3)
        if buildings else 0.0,
        "skipped": skipped,
        "layers": [
            "context/buildings/height-tagged",
            "context/buildings/levels-estimated",
            "context/buildings/default-estimated",
            "context/buildings/parts",
            "context/roads", "context/water", "context/green",
            "context/trees", "context/terrain", "context/_meta",
        ],
    }
    if in_nyc(lat, lon):
        meta["hint"] = (
            "NYC: the city 3D Building Model (.3dm, NYC Open Data) and "
            "PLUTO give authoritative massing and floor counts. OSM "
            "heights here are near-complete from the city import, but "
            "check the city model for design decisions.")
    return {"meta": meta, "buildings": buildings, "roads": roads,
            "water": water, "green": green, "trees": trees}


def fetch_overpass(query, endpoint=DEFAULT_ENDPOINT, cache_dir=None,
                   opener=None, sleep=time.sleep, max_tries=4):
    """POST the query with cache, backoff on 429/504. Returns dict."""
    cache_path = None
    if cache_dir:
        key = hashlib.sha256((endpoint + query).encode()).hexdigest()[:24]
        cache_path = Path(cache_dir) / ("overpass-%s.json" % key)
        if cache_path.exists() and \
                time.time() - cache_path.stat().st_mtime < CACHE_TTL_S:
            return json.loads(cache_path.read_text(encoding="utf-8"))
    body = urllib.parse.urlencode({"data": query}).encode()
    delay = 2.0
    last = None
    for attempt in range(max_tries):
        req = urllib.request.Request(
            endpoint, data=body,
            headers={"User-Agent": USER_AGENT,
                     "Content-Type": "application/x-www-form-urlencoded"})
        try:
            if opener is not None:
                raw = opener(req)
            else:
                with urllib.request.urlopen(req, timeout=90) as resp:
                    raw = resp.read()
            data = json.loads(raw.decode("utf-8"))
            if cache_path:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(data), encoding="utf-8")
            return data
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 504) or attempt == max_tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
            if attempt == max_tries - 1:
                raise
        sleep(delay)
        delay *= 2
    raise last  # pragma: no cover


def load_table(path):
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("%s must hold a JSON object {osm_id: value}" % path)
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--radius", type=float, default=DEFAULT_RADIUS)
    ap.add_argument("--out", required=True)
    ap.add_argument("--from-file", help="saved Overpass JSON; no network")
    ap.add_argument("--endpoint", default=os.environ.get(
        "AM_OVERPASS_ENDPOINT", DEFAULT_ENDPOINT))
    ap.add_argument("--cache-dir", default=str(
        Path.home() / ".cache" / "archi-magic" / "city-context"))
    ap.add_argument("--lidar", help="JSON {osm_id: height_m} from lidar nDSM")
    ap.add_argument("--ms-prior", help="JSON {osm_id: height_m} ML prior")
    ap.add_argument("--vlm-floors", help="JSON {osm_id: floors} from photos")
    args = ap.parse_args(argv)

    if not -90 <= args.lat <= 90 or not -180 <= args.lon <= 180:
        print("error: lat/lon out of range", file=sys.stderr)
        return 2
    if args.radius <= 0 or args.radius > MAX_RADIUS:
        print("error: radius must be 1..%d m" % MAX_RADIUS, file=sys.stderr)
        return 2
    out = Path(args.out)
    if out.exists():
        print("error: %s exists; the script never overwrites" % out,
              file=sys.stderr)
        return 2
    if args.from_file:
        data = json.loads(Path(args.from_file).read_text(encoding="utf-8"))
    else:
        data = fetch_overpass(build_query(args.lat, args.lon, args.radius),
                              endpoint=args.endpoint,
                              cache_dir=args.cache_dir)
    spec = build_spec(data, args.lat, args.lon, args.radius,
                      lidar=load_table(args.lidar),
                      ms_prior=load_table(args.ms_prior),
                      vlm_floors=load_table(args.vlm_floors))
    out.write_text(json.dumps(spec, indent=1), encoding="utf-8")
    m = spec["meta"]
    print(json.dumps({"out": str(out), "counts": m["counts"],
                      "height_sources": m["height_sources"],
                      "estimated_share": m["estimated_share"],
                      "attribution": m["attribution"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
