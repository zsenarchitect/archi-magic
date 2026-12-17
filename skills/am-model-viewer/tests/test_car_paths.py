"""Car Paths layers in the Rhino exporter (issue #318).

Curves and points on "...::Car Paths::<kind>" layers export as paths with
kind and points. A public export names the layer "Car Path - <kind>". An
unknown kind stops the export and lists the valid names. No Rhino runtime
is needed; the document is faked.
"""
import json

import pytest

from test_export_rhino_json import (
    FakeDoc, FakeLayer, FakePoint, FakeRhinoObject, exporter, unit_box_mesh,
)


class FakeCurve(object):
    """A Rhino curve stub: ToPolyline gives the drawn polyline."""

    def __init__(self, points):
        self._points = [FakePoint(*p) for p in points]

    def ToPolyline(self):
        return self._points


class FakePointObject(object):
    def __init__(self, point):
        self.Location = FakePoint(*point)


def site_doc():
    layers = [
        FakeLayer(0, "Option A::Walls"),
        FakeLayer(1, "Site::Car Paths::City Road"),
        FakeLayer(2, "Site::Car Paths::Drop-off"),
        FakeLayer(3, "Site::Car Paths::Helipad"),
    ]
    objects = [
        FakeRhinoObject(unit_box_mesh(2.0), layer_index=0, name="Wall A"),
        FakeRhinoObject(FakeCurve([(-100, 0, 0), (100, 0, 0)]),
                        layer_index=1, name="Main road", object_type="Curve"),
        FakeRhinoObject(FakeCurve([(-40, 0, 0), (-40, 60, 0), (40, 60, 0)]),
                        layer_index=2, object_type="Curve"),
        FakeRhinoObject(FakePointObject((0, 63, 0)), layer_index=2,
                        object_type="Point"),
        FakeRhinoObject(FakePointObject((-220, 120, 0)), layer_index=3,
                        object_type="Point"),
    ]
    return FakeDoc(layers, objects)


def test_car_paths_export_as_paths_never_as_elements():
    data, summary, _ = exporter.build_rhino_export(site_doc(), privacy="private")
    assert [el["category"] for el in data["elements"]] == ["Walls"]
    assert summary["car_paths"] == 4 and summary["paths"] == 4
    by_kind = {}
    for path in data["paths"]:
        by_kind.setdefault(path["kind"], []).append(path)
    assert by_kind["City Road"][0]["points"] == [[-100.0, 0.0, 0.0], [100.0, 0.0, 0.0]]
    assert by_kind["City Road"][0]["layer"] == "Site::Car Paths::City Road"
    assert len(by_kind["Drop-off"]) == 2  # the lane curve and the stop point
    assert by_kind["Helipad"][0]["points"] == [[-220.0, 120.0, 0.0]]


def test_public_car_paths_keep_the_public_layer_name(tmp_path):
    out = tmp_path / "public.json"
    exporter.export_rhino_doc(site_doc(), out_path=str(out),
                              privacy="public", title="Model")
    text = out.read_text(encoding="utf-8")
    data = json.loads(text)
    assert sorted(p["layer"] for p in data["paths"]) == [
        "Car Path - City Road", "Car Path - Drop-off",
        "Car Path - Drop-off", "Car Path - Helipad",
    ]
    assert "Main road" not in text and "Site::" not in text


def test_unknown_car_path_kind_stops_the_export_with_valid_names():
    doc = site_doc()
    doc.Layers.append(FakeLayer(4, "Site::Car Paths::Golf Cart"))
    with pytest.raises(exporter.UnknownCarPathKindError) as caught:
        exporter.build_rhino_export(doc, privacy="private")
    message = str(caught.value)
    assert "Golf Cart" in message
    for kind in exporter.CAR_PATH_KINDS:
        assert kind in message


def test_parse_car_path_layer_and_stall_companion_shape():
    assert exporter.parse_car_path_layer("A::B::Car Paths::Parked Truck") == "Parked Truck"
    assert exporter.parse_car_path_layer("A::Walls") is None
    stalls = [{"center": [10, 20, 0], "heading": 90,
               "corners": [[5, 11, 0], [15, 11, 0], [15, 29, 0], [5, 29, 0]]}]
    paths = exporter.stall_companion_paths(stalls, "Site::Car Paths::Parked")
    assert paths[0]["kind"] == "Parked"
    assert paths[0]["layer"] == "Site::Car Paths::Parked"
    assert paths[0]["points"] == [[10, 20, 0]]
    assert paths[0]["heading"] == 90 and len(paths[0]["stall"]) == 4
    with pytest.raises(ValueError):
        exporter.stall_companion_paths(stalls, "Site::Car Paths::Loading")


def test_car_path_points_convert_units_and_skip_hidden():
    doc = site_doc()
    doc.ModelUnitSystem = "Millimeters"
    doc.Objects[1].Geometry = FakeCurve([(0, 0, 0), (30480, 0, 0)])
    doc.Objects[4].IsHidden = True
    data, summary, _ = exporter.build_rhino_export(doc, privacy="private")
    city = [p for p in data["paths"] if p["kind"] == "City Road"][0]
    assert city["points"][1] == [100.0, 0.0, 0.0]
    assert summary["car_paths"] == 3  # the hidden helipad point stays out
