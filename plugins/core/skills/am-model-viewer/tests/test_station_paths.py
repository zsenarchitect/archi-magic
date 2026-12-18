"""Station points read back from the model (issue #324).

Point objects on "...::Stations" or "...::Stations::<team>" layers
export as paths with kind "station". The object name is the label.
A public export keeps the point and drops the words. No Rhino
runtime is needed; the document is faked.
"""
from test_car_paths import FakePointObject
from test_export_rhino_json import FakeDoc, FakeLayer, FakeRhinoObject, exporter, unit_box_mesh


def station_doc():
    layers = [
        FakeLayer(0, "Option A::Walls"),
        FakeLayer(1, "Plan::Stations::Team West"),
        FakeLayer(2, "Plan::Stations"),
    ]
    objects = [
        FakeRhinoObject(unit_box_mesh(2.0), layer_index=0, name="Wall A"),
        FakeRhinoObject(FakePointObject((20, 40, 0)), layer_index=1,
                        name="West station", object_type="Point"),
        FakeRhinoObject(FakePointObject((140, 40, 0)), layer_index=2,
                        name="East station", object_type="Point"),
    ]
    return FakeDoc(layers, objects)


def test_station_points_export_as_paths_never_as_elements():
    data, summary, _ = exporter.build_rhino_export(station_doc(), privacy="private")
    assert [el["category"] for el in data["elements"]] == ["Walls"]
    assert summary["station_paths"] == 2
    stations = [p for p in data["paths"] if p["kind"] == "station"]
    assert len(stations) == 2
    west, east = stations
    assert west["points"] == [[20.0, 40.0, 0.0]]
    assert west["name"] == "West station"
    assert west["team"] == "Team West"
    assert east["points"] == [[140.0, 40.0, 0.0]]
    assert "team" not in east


def test_moved_station_point_exports_at_the_new_place():
    doc = station_doc()
    doc.Objects[1].Geometry.Location = FakePointObject((60, 40, 0)).Location
    data, _, _ = exporter.build_rhino_export(doc, privacy="private")
    west = [p for p in data["paths"] if p.get("name") == "West station"][0]
    assert west["points"] == [[60.0, 40.0, 0.0]]


def test_public_export_keeps_the_point_and_drops_the_words():
    data, summary, _ = exporter.build_rhino_export(station_doc(), privacy="public")
    stations = [p for p in data["paths"] if p["kind"] == "station"]
    assert len(stations) == 2
    for station in stations:
        assert station["layer"] == "Stations"
        assert "name" not in station
        assert "team" not in station
        assert len(station["points"]) == 1


def test_parse_station_layer_shapes():
    parse = exporter.parse_station_layer
    assert parse("Plan::Stations") == ""
    assert parse("Plan::Stations::Team West") == "Team West"
    assert parse("Plan::Station Points") == ""
    assert parse("Plan::Walls") is None
    assert parse("") is None
