import json
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "parameter_copy_preview.py"


def test_copy_combine_and_type_mismatch_through_cli(tmp_path):
    snapshot = tmp_path / "snapshot.json"
    artifact = tmp_path / "artifact.json"
    eid = "9007199254740993"

    def field(pid, storage, spec, value, **extra):
        return {
            "identity": {"id": pid, "guid": None},
            "storage": storage,
            "spec": spec,
            "value": value,
            "has_value": True,
            "read_only": False,
            "global_controlled": False,
            **extra,
        }

    row = {"id": eid, "uid": "instance-one", "scheme": "primary", "grouped": False,
           "fields": {
               "Source": field("10", "String", "text", "Door"),
               "Target": field("11", "String", "text", ""),
               "Number": field("12", "Integer", "integer", 3, display="03"),
               "Level": field("-101", "ElementId", "", {"id": "1", "uid": "level-one", "label": "Level 1"},
                              display="Level 1"),
           }}
    request = {"category_id": "-2000014", "element_ids": [eid], "destination": "Target"}

    def preview(operation):
        basis = {"request": {**request, **operation}, "rows": [row]}
        snapshot.write_text(json.dumps({"response": {"status": "ok", "result": {
            "status": "ok", "snapshot_json": json.dumps(basis),
        }}}))
        subprocess.run([sys.executable, SCRIPT, "compute", snapshot, artifact], check=True, capture_output=True)
        return json.loads(artifact.read_text())

    copy = preview({"source": "Source"})
    assert copy["preview"]["before"] == [[eid, "(empty text)"]]
    assert copy["preview"]["after"] == [[eid, '"Door"']]
    assert copy["preview"]["ownership_ids"] == [eid]
    assert copy["preview"]["steps"] == []
    assert copy["plan"]["steps"] == [
        {"id": eid, "uid": "instance-one", "identity": {"id": "11", "guid": None},
         "storage": "String", "value": "Door"}
    ]

    combined = preview({"parts": [{"parameter": "Level"}, {"literal": " / "}, {"parameter": "Number"}]})
    assert combined["preview"]["after"] == [[eid, '"Level 1 / 03"']]
    assert combined["plan"]["steps"][0]["value"] == "Level 1 / 03"
    good = [sys.executable, SCRIPT, "baseline", artifact, snapshot]
    subprocess.run(good, check=True, capture_output=True)

    row["fields"]["Source"]["value"] = "(empty text)"
    literal = preview({"source": "Source"})
    assert literal["preview"]["before"] == [[eid, "(empty text)"]]
    assert literal["preview"]["after"] == [[eid, '"(empty text)"']]
    row["fields"]["Source"]["value"] = "Door"

    request["destination"] = "Number"
    blocked = preview({"source": "Source"})
    assert blocked["preview"]["warnings"] == [
        {"row": eid, "blocking": True, "text": "Source and destination have different storage types or Revit data types."}
    ]
    assert blocked["preview"]["blocked"] is True
    assert blocked["preview"]["ownership_ids"] == []
    assert blocked["plan"]["steps"] == []
    row["fields"]["Source"]["value"] = "Changed since review"
    basis = {"request": {**request, "source": "Source"}, "rows": [row]}
    snapshot.write_text(json.dumps({"status": "ok", "snapshot_json": json.dumps(basis)}))
    assert subprocess.run(good, capture_output=True).returncode == 2


def test_native_entry_preflight_and_rollback(monkeypatch):
    import runpy
    from types import SimpleNamespace as NS

    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    from parameter_copy_preview import compare_kept, compute, verify_dry_run

    class Id:
        def __init__(self, value):
            self.Value = int(value)

        def __eq__(self, other):
            return isinstance(other, Id) and self.Value == other.Value

    Id.InvalidElementId = Id(-1)
    category = NS(Id=Id(-2000014), Name="Doors")
    events = []

    class Parameter:
        def __init__(self, pid, value, fails=False):
            self.Id, self.value, self.fails = Id(pid), value, fails
            self.StorageType = NS(ToString=lambda: "String")
            self.Definition = NS(GetDataType=lambda: NS(TypeId="text"))
            self.IsShared = self.IsReadOnly = False
            self.HasValue = True

        def GetAssociatedGlobalParameter(self):
            return Id.InvalidElementId

        def AsString(self):
            return self.value

        def Set(self, value):
            events.append(("set", value))
            if self.fails:
                return False
            self.value = value
            return True

    def element(eid, target):
        fields = {"Source": Parameter(10, "New"), "Target": target}
        return NS(Id=Id(eid), UniqueId="id-" + str(eid), Category=category,
                  GroupId=Id.InvalidElementId, DesignOption=None,
                  GetParameters=lambda name: [fields[name]] if name in fields else [])

    first, second = Parameter(11, "Old one"), Parameter(11, "Old two", fails=True)
    elements = {1: element(1, first), 2: element(2, second)}
    status = NS(Started="Started", Committed="Committed", RolledBack="RolledBack")

    class Transaction:
        def __init__(self, _doc, _name):
            self.old = first.value, second.value

        def Start(self):
            events.append("start")
            return status.Started

        def GetStatus(self):
            return status.Started

        def RollBack(self):
            first.value, second.value = self.old
            events.append("rollback")
            return status.RolledBack

        def Commit(self):
            events.append("commit")
            return status.Committed

    db = NS(ElementId=Id, ElementType=type("ElementType", (), {}), Transaction=Transaction,
            TransactionStatus=status)
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    monkeypatch.setitem(sys.modules, "System", NS(Int32=int, Int64=int, Double=float))
    doc = NS(IsFamilyDocument=False, IsReadOnly=False, IsWorkshared=False, PathName="/example/project.rvt",
             ProjectInformation=NS(UniqueId="project-one"), GetElement=lambda eid: elements.get(eid.Value),
             Regenerate=lambda: events.append("regenerate"))

    def run(args):
        return runpy.run_path(str(SCRIPT.with_name("parameter_copy.py")), init_globals={"doc": doc, "inputs": args})["result"]

    request = {"category_id": "-2000014", "element_ids": ["1", "2"], "source": "Source", "destination": "Target"}
    read = run({"mode": "read", "request": request})
    artifact = compute(json.loads(read["snapshot_json"]))
    assert not events
    proposed = {"mode": "apply", **artifact}
    blocked = {"mode": "apply", **artifact, "preview": dict(artifact["preview"], blocked=True)}
    assert run(blocked)["status"] == "stopped"
    assert not events
    result = run(proposed)
    assert result["status"] == "stopped"
    assert events == ["start", ("set", "New"), ("set", "New"), "rollback"]
    assert (first.value, second.value) == ("Old one", "Old two")

    events.clear()
    second.fails = False
    kept = run(proposed)
    assert kept["status"] == "ok"
    assert events[-2:] == ["regenerate", "commit"]
    assert (first.value, second.value) == ("New", "New")
    events.clear()
    assert run(proposed)["status"] == "stopped"
    assert not events

    compare_kept(artifact["plan"], json.loads(run({"mode": "read", "request": request})["snapshot_json"]))
    dry = {"mode": "dry_run", "status": "ok", "decision": "rolled_back", "run_id": "dry-copy",
           "exit_code": 0, "result_truncated": False,
           "result": kept, "changes": {"added_count": 0, "deleted_count": 0,
           "modified_count": 2, "modified": [{"id": 1}, {"id": 2}], "by_category": {"Doors": 2}}}
    for invalid in (dict(dry, mode="modify", decision="committed", approval="user"),
                    dict(dry, status="error"), dict(dry, result_truncated=True),
                    dict(dry, run_id=""), dict(dry, exit_code=1)):
        with pytest.raises(ValueError, match="successful rolled-back dry run"):
            verify_dry_run(artifact["plan"], invalid)
    verify_dry_run(artifact["plan"], {"response": dry})
    dry["changes"].update(modified_count=3, modified=[{"id": 1}, {"id": 2}, {"id": 3}],
                          by_category={"Doors": 3})
    with pytest.raises(ValueError, match="additional modified elements: 3"):
        verify_dry_run(artifact["plan"], dry)


# ---- set mode (numeric value in project units) -------------------------------------------------

sys.path.insert(0, str(SCRIPT.parent))
import parameter_copy_preview as pcp  # noqa: E402

QUARTER = "0' 1/4\""
FEET_INCH = {"spec": pcp.LENGTH_SPEC, "text": QUARTER, "style": "feet-inches",
             "revit_value": 1.0 / 48.0, "revit_display": QUARTER, "message": None}


def length_field(value, display, **extra):
    field = {"identity": {"id": "20", "guid": None}, "storage": "Double", "spec": pcp.LENGTH_SPEC,
             "value": value, "has_value": True, "read_only": False, "global_controlled": False,
             "display": display}
    field.update(extra)
    return field


def set_snapshot(fields, text, check, ids=("101", "102")):
    rows = [{"id": eid, "uid": "u" + eid, "scheme": "primary", "grouped": False, "category": "Floors",
             "fields": {"Height Offset": fields[i]}} for i, eid in enumerate(ids)]
    request = {"category_id": "-2000032", "element_ids": list(ids), "destination": "Height Offset",
               "value": text}
    snapshot = {"request": request, "project": {"uid": "p", "path_sha256": "x"}, "rows": rows}
    if check is not None:
        snapshot["units_check"] = check
    return snapshot


@pytest.mark.parametrize("text,feet", [
    (QUARTER, 1.0 / 48.0), ("1' 6\"", 1.5), ("1'-6 1/2\"", 1.5 + 0.5 / 12.0), ("3 1/2\"", 3.5 / 12.0),
    ("2'", 2.0), ("1.5 ft", 1.5), ("6 in", 0.5), ("6 mm", 6 / 304.8), ("2.5 cm", 25 / 304.8),
    ("0.3 m", 300 / 304.8), ("-0' 1/2\"", -1.0 / 24.0), ("0' 0\"", 0.0)])
def test_parse_length_feet_inch_and_metric(text, feet):
    assert pcp.parse_length(text) == pytest.approx(feet, abs=1e-12)


def test_parse_length_bare_number_needs_a_unit_or_default():
    with pytest.raises(ValueError):
        pcp.parse_length("6")
    assert pcp.parse_length("6", "mm") == pytest.approx(6 / 304.8)
    for bad in ["", "abc", "1' 2", "1/0\"", "6 furlong"]:
        with pytest.raises(ValueError):
            pcp.parse_length(bad)


@pytest.mark.parametrize("feet,style,text", [
    (1.0 / 48.0, "feet-inches", QUARTER), (1.5, "feet-inches", "1' 6\""),
    (0.0, "feet-inches", "0' 0\""), (-1.0 / 24.0, "feet-inches", "-0' 1/2\""),
    (6 / 304.8, "mm", "6 mm"), (0.3 / 0.3048, "m", "0.3 m")])
def test_format_length_round_trips(feet, style, text):
    assert pcp.format_length(feet, style) == text
    assert pcp.parse_length(text) == pytest.approx(feet, abs=1e-9)


def test_set_preview_shows_units_and_no_change():
    snapshot = set_snapshot([length_field(0.0, "0' 0\""), length_field(1.0 / 48.0, QUARTER)], QUARTER, FEET_INCH)
    result = pcp.compute(snapshot)
    preview, plan = result["preview"], result["plan"]
    assert not preview["blocked"]
    assert preview["before"] == [["101", "0' 0\""], ["102", QUARTER]]
    assert preview["after"] == [["101", QUARTER], ["102", QUARTER + " (no change)"]]
    assert [step["id"] for step in plan["steps"]] == ["101"]
    assert plan["steps"][0]["value"] == pytest.approx(1.0 / 48.0)
    assert preview["ownership_ids"] == ["101"]
    assert "1 of 2" in " ".join(preview["notes"])


def test_set_metric_value_with_and_without_the_revit_check():
    snapshot = set_snapshot([length_field(0.0, "0 mm"), length_field(0.0, "0 mm")], "6 mm", None)
    result = pcp.compute(snapshot)
    assert result["preview"]["after"][0][1] == pcp.format_length(6 / 304.8, "feet-inches")
    check = {"spec": pcp.LENGTH_SPEC, "text": "6 mm", "style": "mm", "revit_value": 6 / 304.8,
             "revit_display": "6 mm", "message": None}
    snapshot = set_snapshot([length_field(0.0, "0 mm"), length_field(0.0, "0 mm")], "6 mm", check)
    assert pcp.compute(snapshot)["preview"]["after"][0][1] == "6 mm"


def test_set_blocks_text_parameter_read_only_and_bad_value():
    text_field = {"identity": {"id": "21", "guid": None}, "storage": "String", "spec": "text", "value": "x",
                  "has_value": True, "read_only": False, "global_controlled": False}
    result = pcp.compute(set_snapshot([text_field, text_field], QUARTER, FEET_INCH))
    assert result["preview"]["blocked"] and result["plan"]["steps"] == []
    assert "not a number" in result["preview"]["warnings"][0]["text"]
    read_only = length_field(0.0, "0' 0\"", read_only=True)
    assert pcp.compute(set_snapshot([read_only, read_only], QUARTER, FEET_INCH))["preview"]["blocked"]
    bad = pcp.compute(set_snapshot([length_field(0.0, "x")] * 2, "quarter inch", None))
    assert bad["preview"]["blocked"]
    failed = dict(FEET_INCH, revit_value=None, revit_display=None, message="Cannot parse")
    assert pcp.compute(set_snapshot([length_field(0.0, "x")] * 2, QUARTER, failed))["preview"]["blocked"]


def test_set_blocks_when_revit_and_recipe_disagree():
    wrong = dict(FEET_INCH, revit_value=0.5)
    result = pcp.compute(set_snapshot([length_field(0.0, "x")] * 2, QUARTER, wrong))
    assert result["preview"]["blocked"]
    assert "differently" in result["preview"]["warnings"][0]["text"]


def test_set_integer_parameter():
    field = {"identity": {"id": "22", "guid": None}, "storage": "Integer", "spec": "autodesk.spec:spec.int-1.0.0",
             "value": 2, "has_value": True, "read_only": False, "global_controlled": False}
    result = pcp.compute(set_snapshot([field, field], "3", None))
    assert result["plan"]["steps"][0]["value"] == 3
    assert pcp.compute(set_snapshot([field, field], "2.5", None))["preview"]["blocked"]


def test_set_request_rules():
    base = {"category_id": "-2000032", "parameter": "Height Offset", "value": "6 mm"}
    assert pcp.normalize_request(base)["destination"] == "Height Offset"
    for extra in ({"source": "A"}, {"parts": [{"parameter": "A"}]}, {"destination": "B"}):
        with pytest.raises(ValueError):
            pcp.normalize_request(dict(base, **extra))
    with pytest.raises(ValueError):
        pcp.normalize_request(dict(base, value=" "))
    with pytest.raises(ValueError):
        pcp.normalize_request({"category_id": "-2000032", "parameter": "A"})


def test_compare_kept_uses_a_small_tolerance_for_set_values():
    result = pcp.compute(set_snapshot([length_field(0.0, "0' 0\"")] * 2, QUARTER, FEET_INCH))
    plan = result["plan"]
    kept = set_snapshot([length_field(1.0 / 48.0 + 1e-12, QUARTER), length_field(1.0 / 48.0, QUARTER)],
                        QUARTER, FEET_INCH)
    pcp.compare_kept(plan, kept)
    kept["rows"][0]["fields"]["Height Offset"]["value"] = 0.5
    with pytest.raises(ValueError):
        pcp.compare_kept(plan, kept)


def test_request_command_reads_ids_file(tmp_path):
    ids = tmp_path / "touched.json"
    ids.write_text(json.dumps({"ownership_ids": ["201", "202"]}))
    out = tmp_path / "request.json"
    subprocess.run([sys.executable, SCRIPT, "request", "--category-id", "-2000032", "--parameter", "Height Offset",
                    "--value", QUARTER, "--ids-file", str(ids), "--ids", "203", "--out", str(out)], check=True,
                   capture_output=True)
    request = json.loads(out.read_text())["request"]
    assert request["element_ids"] == ["201", "202", "203"] and request["destination"] == "Height Offset"
    lines = tmp_path / "ids.txt"
    lines.write_text("# touched\n301\n302\n301\n")
    assert pcp.load_ids_file(str(lines)) == ["301", "302"]
    lines.write_text("[]")
    with pytest.raises(ValueError):
        pcp.load_ids_file(str(lines))


def test_set_mode_through_cli(tmp_path):
    snapshot = tmp_path / "snapshot.json"
    artifact = tmp_path / "artifact.json"
    basis = set_snapshot([length_field(0.0, "0' 0\""), length_field(0.0, "0' 0\"")], QUARTER, FEET_INCH)
    snapshot.write_text(json.dumps({"response": {"status": "ok", "result": {
        "status": "ok", "snapshot_json": json.dumps(basis)}}}))
    done = subprocess.run([sys.executable, SCRIPT, "compute", snapshot, artifact], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert json.loads(artifact.read_text())["plan"]["request"]["value"] == QUARTER
    subprocess.run([sys.executable, SCRIPT, "baseline", artifact, snapshot], check=True, capture_output=True)
