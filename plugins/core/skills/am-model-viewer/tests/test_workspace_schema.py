"""workspace_model.validate_model: schema versions, Revit int IDs, Rhino GUID IDs, reserved fields."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import workspace_model  # noqa: E402

MODEL = {
    "units": "ft",
    "source": {"title": "Project A", "view": "3D View"},
    "elements": [{
        "id": 1, "category": "Walls", "name": "Wall A",
        "mesh": {"vertices": [0, 0, 0, 1, 0, 0, 0, 1, 0], "indices": [0, 1, 2]},
    }],
}

RHINO_GUID_1 = "12345678-1234-4123-8123-1234567890ab"
RHINO_GUID_2 = "abcdef01-2345-4678-9abc-def012345678"

RHINO_MODEL = {
    "schema": "am-model-viewer/1",
    "units": "ft",
    "source": {"title": "Rhino Massing", "view": "Perspective", "generator": "export_rhino_json.py", "app": "rhino"},
    "elements": [{
        "id": RHINO_GUID_1,
        "category": "Walls",
        "name": "",
        "mesh": {"vertices": [0, 0, 0, 10, 0, 0, 0, 10, 0], "indices": [0, 1, 2]},
    }],
}


def model(schema):
    data = copy.deepcopy(MODEL)
    data["schema"] = schema
    return data


def test_new_schema_validates():
    workspace_model.validate_model(model("am-model-viewer/1"))


def test_old_schema_file_still_validates(tmp_path):
    # An export made before the rename, read back from a file as the workspace does.
    path = tmp_path / "old-export.json"
    path.write_text(json.dumps(model("am-bim-viewer/1")), encoding="utf-8")
    workspace_model.validate_model(json.loads(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("schema", [None, "", "am-model-viewer/2", "am-bim-viewer/2", "other/1"])
def test_unknown_schema_is_refused(schema):
    with pytest.raises(ValueError):
        workspace_model.validate_model(model(schema))


def test_rhino_model_accepts_guid_string_ids():
    data = copy.deepcopy(RHINO_MODEL)
    data["elements"].append({
        "id": RHINO_GUID_2.upper(),
        "category": "Floors",
        "name": "",
        "mesh": {"vertices": [0, 0, 0, 5, 0, 0, 0, 5, 0], "indices": [0, 1, 2]},
    })
    workspace_model.validate_model(data)


@pytest.mark.parametrize("bad_id", [12345, "", "not-a-guid", "12345678-1234-4123-8123-1234567890zz", None])
def test_rhino_model_rejects_non_guid_ids(bad_id):
    data = copy.deepcopy(RHINO_MODEL)
    data["elements"][0]["id"] = bad_id
    with pytest.raises(ValueError):
        workspace_model.validate_model(data)


def test_rhino_model_rejects_duplicate_guids_case_insensitive():
    data = copy.deepcopy(RHINO_MODEL)
    data["elements"].append(copy.deepcopy(data["elements"][0]))
    data["elements"][1]["id"] = RHINO_GUID_1.upper()
    with pytest.raises(ValueError):
        workspace_model.validate_model(data)


@pytest.mark.parametrize("app_value", [None, "revit"])
def test_revit_and_default_models_reject_guid_string_ids(app_value):
    data = model("am-model-viewer/1")
    if app_value is not None:
        data["source"]["app"] = app_value
    data["elements"][0]["id"] = RHINO_GUID_1
    with pytest.raises(ValueError):
        workspace_model.validate_model(data)


def test_source_app_must_be_string_when_present():
    data = model("am-model-viewer/1")
    data["source"]["app"] = 123
    with pytest.raises(ValueError):
        workspace_model.validate_model(data)


def test_optional_layers_and_rooms_and_truncated_validate():
    data = copy.deepcopy(RHINO_MODEL)
    data["layers"] = [{"name": "Walls"}, {"name": "Floors"}]
    data["rooms"] = [{"name": "Lobby", "area_sq_ft": 420.0}]
    data["truncated"] = True
    workspace_model.validate_model(data)


@pytest.mark.parametrize("field,bad_value", [
    ("layers", "not-a-list"),
    ("layers", ["Walls"]),
    ("rooms", {"name": "Lobby"}),
    ("rooms", [123]),
    ("truncated", "yes"),
])
def test_invalid_reserved_fields_are_rejected(field, bad_value):
    data = copy.deepcopy(RHINO_MODEL)
    data[field] = bad_value
    with pytest.raises(ValueError):
        workspace_model.validate_model(data)


def test_obstacles_scene_fixture_validates():
    fixture = Path(__file__).resolve().parent / "scenes" / "obstacles.json"
    data = json.loads(fixture.read_text(encoding="utf-8"))
    workspace_model.validate_model(data)
    categories = {el["category"] for el in data["elements"]}
    assert {"Floors", "Walls", "Columns"}.issubset(categories)
