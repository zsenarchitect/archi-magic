"""Fixture tests for am-city-context. No network, no Rhino."""
import json
import math
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import city_context as cc  # noqa: E402


def box(lat, lon, d=0.0002):
    return [{"lat": lat, "lon": lon}, {"lat": lat, "lon": lon + d},
            {"lat": lat + d, "lon": lon + d}, {"lat": lat + d, "lon": lon},
            {"lat": lat, "lon": lon}]


def way(i, tags, geom):
    return {"type": "way", "id": i, "tags": tags, "geometry": geom}


MANHATTAN = {"elements": [
    way(1, {"building": "office", "height": "120"}, box(40.7580, -73.9855)),
    way(2, {"building": "apartments", "height": "45.5 m"},
        box(40.7585, -73.9850)),
    way(3, {"building": "yes", "height": "98 ft"}, box(40.7575, -73.9860)),
    way(4, {"highway": "primary", "name": "Example Ave"},
        [{"lat": 40.757, "lon": -73.986}, {"lat": 40.759, "lon": -73.985}]),
    {"type": "node", "id": 5, "lat": 40.7582, "lon": -73.9852,
     "tags": {"natural": "tree"}},
]}

EUROPE = {"elements": [
    way(11, {"building": "apartments", "building:levels": "6"},
        box(48.8566, 2.3522)),
    way(12, {"building": "house"}, box(48.8570, 2.3528)),
    way(13, {"building": "office"}, box(48.8562, 2.3516)),
    way(14, {"leisure": "park"}, box(48.8574, 2.3512, 0.0006)),
    way(15, {"natural": "water"}, box(48.8558, 2.3530, 0.0004)),
]}


def test_query_shape():
    q = cc.build_query(40.758, -73.9855, 500)
    assert "around:600" in q and "out geom" in q
    assert 'way["building"]' in q and 'node["natural"="tree"]' in q


def test_manhattan_height_tags_and_nyc_hint():
    spec = cc.build_spec(MANHATTAN, 40.7580, -73.9855, 500)
    m = spec["meta"]
    assert m["counts"] == {"buildings": 3, "roads": 1, "water": 0,
                           "green": 0, "trees": 1}
    assert m["height_sources"] == {"tag": 3}
    assert m["estimated_share"] == 0.0
    assert "3D Building Model" in m["hint"] and "PLUTO" in m["hint"]
    heights = sorted(b["height_m"] for b in spec["buildings"])
    assert heights[0] == round(98 * 0.3048, 2)
    assert all(b["layer"] == "context/buildings/height-tagged"
               for b in spec["buildings"])
    assert "OpenStreetMap" in m["attribution"]


def test_europe_estimated_share():
    spec = cc.build_spec(EUROPE, 48.8566, 2.3522, 500)
    m = spec["meta"]
    assert m["height_sources"] == {"levels": 1, "default": 2}
    assert m["estimated_share"] == 1.0
    assert "hint" not in m
    apt = [b for b in spec["buildings"] if b["id"] == "way/11"][0]
    assert apt["height_m"] == 18.0 and apt["floors"] == 6
    assert apt["height_low_m"] < 18.0 < apt["height_high_m"]
    assert m["counts"]["green"] == 1 and m["counts"]["water"] == 1


def test_height_ladder_precedence():
    tags = {"building": "office", "building:levels": "10"}
    assert cc.resolve_height(tags, "way/1", {"way/1": 50}, {"way/1": 40},
                             {"way/1": 12}) == (50.0, "lidar", 10.0)
    assert cc.resolve_height(tags, "way/1", {}, {"way/1": 40},
                             {"way/1": 12})[1] == "ms_prior"
    h, src, floors = cc.resolve_height(tags, "way/1", {}, {}, {"way/1": 12})
    assert src == "vlm_floors" and floors == 12 and h == 12 * 3.6
    assert cc.resolve_height(tags, "way/1", {}, {}, {})[1] == "levels"
    tagged = dict(tags, height="33")
    assert cc.resolve_height(tagged, "way/1", {"way/1": 50}, {}, {}) == \
        (33.0, "tag", 10.0)
    assert cc.resolve_height({"building": "house"}, "way/2", {}, {}, {}) == \
        (6.0, "default", None)


def test_multipolygon_hole_and_part_rule():
    outer = box(48.8566, 2.3522, 0.0006)
    inner = box(48.8568, 2.3524, 0.0002)
    rel = {"type": "relation", "id": 21, "tags": {"building": "apartments",
                                                  "building:levels": "5"},
           "members": [
               {"type": "way", "ref": 1, "role": "outer", "geometry": outer},
               {"type": "way", "ref": 2, "role": "inner", "geometry": inner}]}
    parent = way(22, {"building": "office", "height": "30"},
                 box(48.8572, 2.3522, 0.0006))
    part = way(23, {"building:part": "office", "height": "12"},
               box(48.8573, 2.3523, 0.0002))
    spec = cc.build_spec({"elements": [rel, parent, part]},
                         48.8566, 2.3522, 500)
    ids = [b["id"] for b in spec["buildings"]]
    assert "relation/21" in ids and "way/23" in ids
    assert "way/22" not in ids  # parts replace the parent outline
    assert spec["meta"]["skipped"]["parent_with_parts"] == 1
    court = [b for b in spec["buildings"] if b["id"] == "relation/21"][0]
    assert len(court["holes"]) == 1
    part_b = [b for b in spec["buildings"] if b["id"] == "way/23"][0]
    assert part_b["layer"] == "context/buildings/parts"


def test_radius_clip_and_projection():
    far = way(31, {"building": "house", "height": "6"},
              box(48.8766, 2.3522))  # about 2.2 km north
    spec = cc.build_spec({"elements": [far]}, 48.8566, 2.3522, 500)
    assert spec["meta"]["counts"]["buildings"] == 0
    assert spec["meta"]["skipped"]["outside_radius"] == 1
    x, y = cc.project(48.8576, 2.3522, 48.8566, 2.3522)
    assert abs(x) < 0.01 and 110 < y < 112  # 0.001 deg lat ~ 111 m


def test_fetch_cache_and_backoff(tmp_path):
    calls = []

    def opener(req):
        calls.append(req)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 429, "slow", {}, None)
        return json.dumps({"elements": []}).encode()

    data = cc.fetch_overpass("q", cache_dir=str(tmp_path), opener=opener,
                             sleep=lambda s: None)
    assert data == {"elements": []} and len(calls) == 2
    again = cc.fetch_overpass("q", cache_dir=str(tmp_path), opener=opener,
                              sleep=lambda s: None)
    assert again == data and len(calls) == 2  # cache hit, no new call


def test_cli_offline_and_no_overwrite(tmp_path):
    src = tmp_path / "osm.json"
    src.write_text(json.dumps(EUROPE), encoding="utf-8")
    out = tmp_path / "context.json"
    rc = cc.main(["--lat", "48.8566", "--lon", "2.3522",
                  "--from-file", str(src), "--out", str(out)])
    assert rc == 0
    spec = json.loads(out.read_text(encoding="utf-8"))
    assert spec["meta"]["kind"] == "am-city-context"
    assert cc.main(["--lat", "48.8566", "--lon", "2.3522",
                    "--from-file", str(src), "--out", str(out)]) == 2
    assert cc.main(["--lat", "48.8566", "--lon", "2.3522", "--radius",
                    "5000", "--from-file", str(src),
                    "--out", str(tmp_path / "x.json")]) == 2


def test_rhino_script_syntax_and_preview(tmp_path):
    import rhino_city_context as rc
    spec = cc.build_spec(MANHATTAN, 40.7580, -73.9855, 500)
    p = tmp_path / "context.json"
    p.write_text(json.dumps(spec), encoding="utf-8")
    loaded = rc.load_spec(str(p))
    prev = rc.preview(loaded)
    assert prev["counts"]["buildings"] == 3
    assert rc.run({"mode": "preview", "spec_path": str(p)})["status"] == \
        "stopped"  # outside Rhino it must say so, not fake a build
    assert math.isclose(spec["buildings"][0]["height_low_m"],
                        spec["buildings"][0]["height_m"] * 0.95, abs_tol=0.01)
