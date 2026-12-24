import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest
from issue_board_fixtures import FakeFormattedText, FakeRange, SAMPLE


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "read_mep.py"
sys.path.insert(0, str(SCRIPT.parent))


class ElementId:
    def __init__(self, value):
        self.Value = value


class Enum:
    OST_DuctCurves = -1
    OST_FlexDuctCurves = -2
    OST_DuctFitting = -3
    OST_DuctTerminal = -4
    OST_PipeCurves = -5
    OST_FlexPipeCurves = -6
    OST_PipeFitting = -7
    OST_MechanicalEquipment = -8
    OST_Conduit = -9
    OST_ConduitFitting = -10
    OST_CableTray = -11
    OST_CableTrayFitting = -12


class NativeList(list):
    def __class_getitem__(cls, _):
        return cls

    def Add(self, value):
        self.append(value)


def point(x, y, z):
    return NS(X=x, Y=y, Z=z)


def transform(offset):
    return NS(
        Origin=point(offset, 0, 0), BasisX=point(1, 0, 0),
        BasisY=point(0, 1, 0), BasisZ=point(0, 0, 1),
        OfPoint=lambda p: point(p.X + offset, p.Y, p.Z),
        OfVector=lambda p: point(p.X, p.Y, p.Z),
    )


def model(name, elements):
    return NS(
        IsFamilyDocument=False, ProjectInformation=NS(UniqueId=name),
        PathName="C:/Tests/" + name + ".rvt", Application=NS(VersionNumber="2026"),
        GetElement=lambda identifier: elements.get(identifier.Value),
        ids=sorted(elements, reverse=True),
    )


class Link:
    UniqueId = "linked-instance"

    def __init__(self, document, offset):
        self.document = document
        self.offset = offset

    def GetLinkDocument(self):
        return self.document

    def GetTotalTransform(self):
        return transform(self.offset)


class Duct:
    def __init__(self, connectors, flow=0):
        self.Category = NS(Id=ElementId(Enum.OST_DuctCurves))
        self.UniqueId = "duct-uid"
        self.ConnectorManager = NS(Connectors=connectors)
        self.flow = flow

    def get_Parameter(self, identifier):
        spec = "airflow" if identifier == -1013405 else "duct-size"
        value = self.flow if identifier == -1013405 else 1.5
        return NS(
            Id=ElementId(identifier), StorageType="double", HasValue=True, AsDouble=lambda: value,
            Definition=NS(GetDataType=lambda: NS(Equals=lambda actual: actual == spec)),
        )


class Logical:
    ConnectorType = "Logical"
    connection_reads = 0

    @property
    def IsConnected(self):
        self.connection_reads += 1
        raise AssertionError("Logical connectors have no physical connection state")


class Collector:
    def __init__(self, document):
        self.identifiers = iter(document.ids)
        self.current = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def WherePasses(self, categories):
        assert set(categories) == {value for name, value in vars(Enum).items() if name.startswith("OST_")}
        return self

    def WhereElementIsNotElementType(self):
        return self

    def GetElementIdIterator(self):
        return self

    def MoveNext(self):
        self.current = next(self.identifiers, None)
        return self.current is not None

    @property
    def Current(self):
        return ElementId(self.current)


@pytest.fixture
def runtime(monkeypatch):
    db = NS(
        BuiltInCategory=Enum, ElementId=ElementId, XYZ=point, ElementType=type("ElementType", (), {}),
        MEPCurve=Duct, RevitLinkInstance=Link, Transform=NS(Identity=transform(0)),
        FilteredElementCollector=Collector, ElementMulticategoryFilter=lambda values: values,
        BuiltInParameter=NS(RBS_CURVE_DIAMETER_PARAM=-1114103, RBS_DUCT_FLOW_PARAM=-1013405),
        SpecTypeId=NS(DuctSize="duct-size", AirFlow="airflow"), StorageType=NS(Double="double"),
    )
    modules = {
        "System": NS(Guid=str, Int64=int),
        "System.Collections.Generic": NS(List=NativeList),
        "System.Diagnostics": NS(Stopwatch=NS(StartNew=lambda: NS(ElapsedMilliseconds=0))),
        "pyrevit.api": NS(DB=db),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    return db


def execute(document, **request):
    return runpy.run_path(str(SCRIPT), init_globals={"doc": document, "inputs": request})["result"]


def test_repair_parameter_query_pins_instance_values_and_rejects_drift(runtime):
    guid = "62cba752-ce75-4604-93a8-f58f02909dc7"
    empty = NS(Id=ElementId(21), UniqueId="empty", Category=NS(Id=ElementId(Enum.OST_DuctCurves)),
               GroupId=ElementId(-1))
    filled = NS(Id=ElementId(22), UniqueId="filled", Category=empty.Category, GroupId=ElementId(-1))
    blank_parameter = NS(Element=empty, IsShared=True, GUID=guid, Id=ElementId(90),
                         StorageType="string", IsReadOnly=False, HasValue=True, AsString=lambda: "")
    value_parameter = NS(Element=filled, IsShared=True, GUID=guid, Id=ElementId(90),
                         StorageType="string", IsReadOnly=False, HasValue=True, AsString=lambda: "Review kept text")
    empty.get_Parameter = lambda key: blank_parameter if key == guid else None
    filled.get_Parameter = lambda key: value_parameter if key == guid else None
    runtime.StorageType.String = "string"
    runtime.InstanceBinding = type("InstanceBinding", (), {})
    binding = runtime.InstanceBinding()
    binding.Categories = NS(Contains=lambda category: category is empty.Category)
    definition = object()
    runtime.SharedParameterElement = NS(Lookup=lambda document, key: NS(GetDefinition=lambda: definition))
    document = model("repair", {21: empty, 22: filled})
    document.IsWorkshared = document.IsModelInCloud = document.IsLinked = document.IsReadOnly = False
    document.ParameterBindings = NS(Contains=lambda key: key is definition, get_Item=lambda key: binding)
    source = execute(document, describe=True)["source"]
    request = {"source": source, "repair_parameters": {"guid": guid, "elements": [
        {"id": "21", "uid": "empty"}, {"id": "22", "uid": "filled"},
    ]}}

    output = execute(document, **request)
    assert output["status"] == "ok", output
    rows = json.loads(output["repair_parameters_json"])["elements"]
    assert [(row["id"], row["state"], row["has_value"], row["value"]) for row in rows] == [
        ("21", "empty", True, ""), ("22", "already_filled", True, "Review kept text"),
    ]

    blank_parameter.HasValue = False
    blank_parameter.AsString = lambda: None
    rows = json.loads(execute(document, **request)["repair_parameters_json"])["elements"]
    assert rows[0]["state"] == "unset" and rows[0]["value"] is None

    changing = iter([None, "Changed during read"])
    blank_parameter.AsString = lambda: next(changing)
    stopped = execute(document, **request)
    assert stopped["status"] == "incomplete" and "changed while being read" in stopped["message"]
    assert "repair_parameters_json" not in stopped

    blank_parameter.AsString = lambda: None
    blank_parameter.Element = filled
    stopped = execute(document, **request)
    assert stopped["status"] == "incomplete" and "parameter owner" in stopped["message"]

    blank_parameter.Element = empty
    document.ParameterBindings.get_Item = lambda key: object()
    stopped = execute(document, **request)
    assert stopped["status"] == "incomplete" and "instance parameter binding" in stopped["message"]

    document.IsLinked = True
    stopped = execute(document, **request)
    assert stopped["status"] == "incomplete" and "standalone" in stopped["message"]


@pytest.mark.parametrize("discipline", ["duct", "pipe"])
def test_system_rename_query_reports_memberships_and_name_collisions(runtime, discipline):
    class FixtureSystem:
        def GetTypeId(self):
            return ElementId(30)

    runtime.MEPSystem = FixtureSystem
    runtime.Mechanical = NS(MechanicalSystem=FixtureSystem if discipline == "duct" else type("MechanicalSystem", (), {}))
    runtime.Plumbing = NS(PipingSystem=FixtureSystem if discipline == "pipe" else type("PipingSystem", (), {}))
    system, peer = FixtureSystem(), FixtureSystem()
    system.Id, system.UniqueId, system.GroupId, system.Name = ElementId(31), "supply-one", ElementId(-1), "Old"
    peer.Id, peer.UniqueId, peer.Name = ElementId(32), "supply-two", "Reserved"
    duct = Duct([NS(Id=1, ConnectorType="End", MEPSystem=system)])
    duct.Id, duct.GroupId = ElementId(41), ElementId(-1)
    terminal = NS(Id=ElementId(42), UniqueId="terminal", GroupId=ElementId(-1),
                  MEPModel=NS(ConnectorManager=NS(Connectors=[NS(Id=2, ConnectorType="End", MEPSystem=system)])))
    setattr(system, "DuctNetwork" if discipline == "duct" else "PipingNetwork", [duct])
    system.Elements, system.BaseEquipment = [terminal], None

    class Systems(Collector):
        def OfClass(self, cls):
            assert cls is FixtureSystem
            return self

        def __iter__(self):
            return iter((system, peer))

    runtime.FilteredElementCollector = Systems
    document = model("rename", {30: NS(Id=ElementId(30), UniqueId="type", SystemClassification="SupplyAir"),
                                31: system, 32: peer, 41: duct, 42: terminal})
    document.IsWorkshared = document.IsModelInCloud = document.IsLinked = document.IsReadOnly = False
    source = execute(document, describe=True)["source"]
    scope = {"id": "31", "uid": "supply-one", "name": "SUPPLY-01"}

    result = execute(document, source=source, repair_system_name=scope)
    assert result["status"] == "ok", result
    data = json.loads(result["repair_system_name_json"])
    assert data["system"]["name"] == "Old"
    assert data["system"]["roles"] == {"network": ["41"], "terminals": ["42"], "base_equipment": []}
    assert [row["assignments"] for row in data["system"]["members"]] == [
        [{"connector_id": 1, "system": {"id": "31", "uid": "supply-one"}}],
        [{"connector_id": 2, "system": {"id": "31", "uid": "supply-one"}}],
    ]
    assert data["name_conflicts"] == []

    peer.Name = "supply-01"
    result = execute(document, source=source, repair_system_name=scope)
    assert json.loads(result["repair_system_name_json"])["name_conflicts"] == [
        {"id": "32", "uid": "supply-two", "name": "supply-01"},
    ]

    duct.ConnectorManager.Connectors[0].MEPSystem = peer
    rejected = execute(document, source=source, repair_system_name=scope)
    assert rejected["status"] == "incomplete"
    assert "system assignment" in rejected["message"]


def connector(identifier, *, connected, system):
    return NS(Id=identifier, ConnectorType="End", Shape="Round", Domain="DomainHvac",
              IsConnected=connected, Origin=point(identifier, 2, 3), MEPSystem=system)


@pytest.mark.parametrize("scenario", [
    "host", "rotated_link", "connected", "duplicate", "wrong_uid", "invalid_frame", "moved_endpoint", "oval",
])
def test_read_reviewed_route_endpoints(runtime, scenario):
    first = connector(1, connected=scenario == "connected", system=None)
    second = connector(2, connected=False, system=None)
    for item in (first, second):
        item.CoordinateSystem = transform(0)
        item.CoordinateSystem.Origin = item.Origin
        item.Radius = 0.25
    second.Shape = "Oval" if scenario == "oval" else "Rectangular"
    second.Width, second.Height = 0.75, 0.5
    if scenario == "invalid_frame":
        second.CoordinateSystem.BasisY = point(1, 0, 0)
    source_doc = model("source", {42: Duct([first]), 43: Duct([second])})
    host, link_request = source_doc, {}
    if scenario == "rotated_link":
        link = Link(source_doc, 10)
        link.GetTotalTransform = lambda: NS(
            Origin=point(10, 20, 30), BasisX=point(0, 1, 0), BasisY=point(-1, 0, 0),
            BasisZ=point(0, 0, 1), OfVector=lambda value: point(-value.Y, value.X, value.Z),
            OfPoint=lambda value: point(10 - value.Y, 20 + value.X, 30 + value.Z),
        )
        host = model("host", {41: link})
        link_request = {"link_instance_id": "41", "link_instance_uid": link.UniqueId}
    endpoints = [
        {"element_id": "42", "element_uid": "duct-uid", "connector_id": 1},
        {"element_id": "43", "element_uid": "missing" if scenario == "wrong_uid" else "duct-uid",
         "connector_id": 2},
    ]
    if scenario == "duplicate":
        endpoints[1] = dict(endpoints[0])
    if scenario == "moved_endpoint":
        original = source_doc.GetElement
        reads = iter([2, 3])

        def moved(identifier):
            if identifier.Value == 43:
                second.Origin = point(next(reads), 2, 3)
                second.CoordinateSystem.Origin = second.Origin
            return original(identifier)

        source_doc.GetElement = moved
    identity = execute(host, describe=True, **link_request)["source"]
    observed = execute(host, source=identity, route_endpoints=endpoints, **link_request)
    failures = {
        "connected": "not a physical end", "duplicate": "two distinct",
        "wrong_uid": "missing or changed", "invalid_frame": "invalid coordinate frame",
        "moved_endpoint": "changed while being read",
    }
    if scenario in failures:
        assert observed["status"] == "incomplete" and failures[scenario] in observed["message"]
        assert "endpoints_json" not in observed
        return
    assert observed["status"] == "ok" and "snapshot_json" not in observed
    result = json.loads(observed["endpoints_json"])
    assert (result["kind"], result["version"], result["source"]) == ("mep-route-endpoints", 1, identity)
    a, b = result["endpoints"]
    assert a["dimensions_ft"] == [0.5] and a["domain"] == "DomainHvac"
    assert b["dimensions_ft"] == (None if scenario == "oval" else [0.75, 0.5])
    if scenario == "rotated_link":
        assert (a["origin_ft"], b["origin_ft"]) == ([8.0, 21.0, 33.0], [8.0, 22.0, 33.0])
        assert a["axes"] == [[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
    else:
        assert a["origin_ft"] == [1.0, 2.0, 3.0] and a["axes"][2] == [0.0, 0.0, 1.0]


@pytest.mark.parametrize("scenario", ["stable", "changed_system", "unpaired_neighbor", "same_owner"])
def test_trial_owner_baseline_binds_existing_neighbors_and_system(runtime, scenario):
    class MechanicalSystem:
        Id = ElementId(60)
        UniqueId = "system-instance"

        def GetTypeId(self):
            return ElementId(61)

        @property
        def DuctNetwork(self):
            self.reads += 1
            return [owner_a, neighbor] if self.reads == 1 or scenario != "changed_system" else [owner_a]

    runtime.Mechanical = NS(MechanicalSystem=MechanicalSystem)
    system = MechanicalSystem()
    system.reads = 0
    system.BaseEquipment = None
    system.Elements = []
    first = connector(1, connected=False, system=system)
    sibling = connector(2, connected=True, system=system)
    last = connector(3, connected=False, system=None)
    for item in (first, sibling, last):
        item.CoordinateSystem = transform(0)
        item.CoordinateSystem.Origin = item.Origin
        item.Radius = 0.25
        item.AllRefs = []

    owner_a, owner_b = Duct([first, sibling]), Duct([last])
    for identifier, owner in ((42, owner_a), (43, owner_b)):
        owner.Id, owner.UniqueId = ElementId(identifier), "owner-" + str(identifier)
        owner.GetTypeId = lambda: ElementId(50)
        owner.get_BoundingBox = lambda _: NS(Min=point(0, 0, 0), Max=point(1, 1, 1))
    neighbor = NS(Id=ElementId(70), UniqueId="neighbor")
    reference = NS(Id=8, Owner=neighbor, ConnectorType="End",
                   IsConnectedTo=lambda item: item is sibling and scenario != "unpaired_neighbor")
    sibling.IsConnectedTo = lambda item: item is reference
    sibling.AllRefs = [reference]
    source = model("host", {42: owner_a, 43: owner_b, 50: NS(Id=ElementId(50), UniqueId="curve-type"),
                           61: NS(Id=ElementId(61), UniqueId="system-type", SystemClassification="SupplyAir")})
    identity = execute(source, describe=True)["source"]
    endpoints = [
        {"element_id": "42", "element_uid": "owner-42", "connector_id": 1},
        {"element_id": "43", "element_uid": "owner-43", "connector_id": 3},
    ]
    if scenario == "same_owner":
        alternate = connector(4, connected=False, system=None)
        alternate.CoordinateSystem = transform(0)
        alternate.CoordinateSystem.Origin = alternate.Origin
        alternate.Radius = 0.25
        owner_a.ConnectorManager.Connectors.append(alternate)
        endpoints[1] = dict(endpoints[0], connector_id=4)
    result = execute(source, source=identity, route_trial_owners=endpoints)
    errors = {"changed_system": "connections or systems changed", "unpaired_neighbor": "unresolved physical",
              "same_owner": "distinct endpoint owners"}
    if scenario in errors:
        assert result["status"] == "incomplete" and errors[scenario] in result["message"]
        assert "trial_owners_json" not in result
        return

    report = json.loads(result["trial_owners_json"])
    assert (report["kind"], report["source"]) == ("mep-route-trial-owners", identity)
    snapshot = report["snapshot"]
    before = snapshot["owners"][0]
    assert before["element_type"] == {"id": "50", "uid": "curve-type"}
    assert before["connectors"][0]["references"] == []
    assert before["connectors"][1]["references"] == [{"id": "70", "uid": "neighbor", "connector_id": 8}]
    assert snapshot["systems"] == [{
        "id": "60", "uid": "system-instance", "system_type": {"id": "61", "uid": "system-type"},
        "classification": "SupplyAir", "members": [["42", "owner-42"], ["70", "neighbor"]],
        "base_equipment": None,
    }]


@pytest.mark.parametrize("scenario", [
    "duct", "pipe", "no_match", "changed", "wrong_type", "missing_symbol",
    "trial_types", "wrong_system_domain", "stale_level",
])
def test_route_elbow_uses_the_reviewed_type_and_both_end_sizes(runtime, scenario):
    class Resource:
        def __init__(self, **fields):
            self.__dict__.update(fields)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class DuctType:
        UniqueId = "curve-type"
        Shape = "Round"

    class PipeType:
        UniqueId = "curve-type"

    class FamilySymbol:
        UniqueId = "elbow-type"

    class MechanicalSystemType:
        UniqueId = "system-uid"
        SystemClassification = "SupplyAir"

    class PipingSystemType:
        UniqueId = "system-uid"
        SystemClassification = "DomesticColdWater"

    class Level:
        UniqueId = "level-uid"

    runtime.Mechanical = NS(DuctType=DuctType, MechanicalSystemType=MechanicalSystemType)
    runtime.Plumbing = NS(PipeType=PipeType, PipingSystemType=PipingSystemType)
    runtime.FamilySymbol = FamilySymbol
    runtime.Level = Level
    runtime.RoutingPreferenceErrorLevel = NS(**{"None": "none"})
    runtime.RoutingPreferenceRuleGroupType = NS(Elbows="elbows")
    runtime.ElementId.InvalidElementId = ElementId(-1)
    observed = []

    def conditions(error_level):
        assert error_level == "none"
        values = []
        return Resource(values=values, AppendCondition=lambda item: values.append(item.diameter))

    def get_part(group, conditions):
        assert group == "elbows" and conditions.values == [0.5, 0.5]
        observed.append(conditions.values)
        absent = scenario == "no_match" or (scenario == "changed" and len(observed) == 2)
        return ElementId(-1 if absent else 43)

    runtime.RoutingCondition = lambda diameter: Resource(diameter=diameter)
    runtime.RoutingConditions = conditions
    curve_type = PipeType() if scenario == "pipe" else DuctType()
    curve_type.RoutingPreferenceManager = Resource(OwnerId=ElementId(42), GetMEPPartId=get_part)
    if scenario == "wrong_type":
        curve_type.Shape = "Rectangular"
    system = PipingSystemType() if scenario == "wrong_system_domain" else MechanicalSystemType()
    host = model("host", {42: curve_type, 43: None if scenario == "missing_symbol" else FamilySymbol(),
                          44: system, 45: Level()})
    identity = execute(host, describe=True)["source"]
    reviewed = {"curve_type_id": "42", "curve_type_uid": "curve-type", "diameter_ft": 0.5}
    trial = scenario in ("trial_types", "wrong_system_domain", "stale_level")
    selection = {"elbow": reviewed, "system_type": {"id": "44", "uid": "system-uid"},
                 "level": {"id": "45", "uid": "stale" if scenario == "stale_level" else "level-uid"}}
    request = {"route_trial_types": selection} if trial else {"route_elbow": reviewed}
    result = execute(host, source=identity, **request)
    errors = {"changed": "changed while being read", "wrong_type": "round duct or pipe",
              "missing_symbol": "unresolved routing preference", "wrong_system_domain": "route system_type",
              "stale_level": "route level"}
    if scenario in errors:
        assert result["status"] == "incomplete" and errors[scenario] in result["message"]
        assert "elbow_json" not in result and "trial_types_json" not in result
        return
    assert observed == [[0.5, 0.5], [0.5, 0.5]]
    expected = None if scenario == "no_match" else {"id": "43", "uid": "elbow-type"}
    if trial:
        assert json.loads(result["trial_types_json"]) == {
            "kind": "mep-route-trial-types", "version": 1, "source": identity,
            "types": {"fitting": dict(reviewed, domain="DomainHvac", elbow=expected),
                      "system_type": {"id": "44", "uid": "system-uid", "classification": "SupplyAir"},
                      "level": {"id": "45", "uid": "level-uid"}},
        }
        return
    assert json.loads(result["elbow_json"]) == {
        "kind": "mep-route-elbow", "version": 1, "source": identity,
        "fitting": dict(reviewed, domain="DomainPiping" if scenario == "pipe" else "DomainHvac", elbow=expected),
    }


@pytest.mark.parametrize("scenario", ["host", "rotated_link", "wrong_uid", "missing_box", "moved"])
def test_read_reviewed_obstacle_boxes(runtime, scenario):
    low, high = point(1, 2, 3), point(4, 6, 8)
    observed_boxes = iter([NS(Min=low, Max=high), NS(Min=point(2, 2, 3), Max=high)])
    def bounds(view):
        assert view is None
        if scenario == "missing_box":
            return None
        if scenario == "moved":
            return next(observed_boxes)
        return NS(Min=low, Max=high)

    source_doc = model("obstacles", {42: NS(UniqueId="wall-uid", get_BoundingBox=bounds)})
    host, link_request = source_doc, {}
    if scenario == "rotated_link":
        link = Link(source_doc, 10)
        link.GetTotalTransform = lambda: NS(
            Origin=point(10, 20, 30), BasisX=point(0, 1, 0), BasisY=point(-1, 0, 0),
            BasisZ=point(0, 0, 1), OfPoint=lambda value: point(10 - value.Y, 20 + value.X, 30 + value.Z),
        )
        host = model("host", {41: link})
        link_request = {"link_instance_id": "41", "link_instance_uid": link.UniqueId}
    identity = execute(host, describe=True, **link_request)["source"]
    selected = {"element_id": "42", "element_uid": "stale" if scenario == "wrong_uid" else "wall-uid"}
    result = execute(host, source=identity, route_obstacles=[selected], **link_request)
    errors = {"wrong_uid": "changed identity", "missing_box": "no model bounding box",
              "moved": "changed while being read"}
    if scenario in errors:
        assert result["status"] == "incomplete" and errors[scenario] in result["message"]
        assert "obstacles_json" not in result
        return
    low, high = ([4, 21, 33], [8, 24, 38]) if scenario == "rotated_link" else ([1, 2, 3], [4, 6, 8])
    assert json.loads(result["obstacles_json"]) == {
        "kind": "mep-route-obstacles", "version": 1, "source": identity,
        "obstacles": [dict(selected, min_ft=low, max_ft=high)],
    }


def test_link_query_uses_source_ids_transforms_and_native_flow(runtime):
    system = NS(Id=ElementId(9), Name="SA-01", GetTypeId=lambda: ElementId(10))
    logical = Logical()
    duct = Duct([connector(2, connected=True, system=system), logical,
                 connector(1, connected=False, system=system)])
    link_document = model("linked", {
        42: duct, 10: NS(SystemClassification="SupplyAir", CalculationLevel="Flow"),
    })
    link = Link(link_document, 50)
    host = model("host", {41: link, 42: None})
    link_request = {"link_instance_id": "41", "link_instance_uid": link.UniqueId}
    source = execute(host, describe=True, **link_request)["source"]
    result = execute(host, source=source, element_ids=["42"], **link_request)
    payload = json.loads(result["snapshot_json"])
    assert set(payload) == {"kind", "version", "snapshot"}
    snapshot = payload["snapshot"]
    assert snapshot["source"]["host_identity"] != snapshot["source"]["document_identity"]
    assert snapshot["coverage"] == {"elements": 1, "connectors_visited": 3, "connectors_retained": 2}
    row, = snapshot["elements"]
    assert (row["id"], row["uid"]) == ("42", "duct-uid")
    assert row["sizes"] == {"Diameter": {"state": "observed", "value": 1.5}}
    assert row["airflow"] == {"state": "observed", "value": 0.0}
    assert row["systems"] == [{"id": "9", "name": "SA-01", "classification": "SupplyAir",
                               "calculation": "Flow"}]
    assert [(item["id"], item["isConnected"], item["origin"]["x"]) for item in row["connectors"]] == [
        (1, False, 51.0), (2, True, 52.0),
    ]
    assert logical.connection_reads == 0


@pytest.mark.parametrize("classification,mode,expected", [
    ("ReturnHydronic", "All", "not_applicable"),
    ("ReturnAir", "Performance", "not_applicable"),
    ("ReturnAir", "Flow", "observed"),
])
def test_flow_requires_exact_air_class_and_calculation(runtime, classification, mode, expected):
    system = NS(Id=ElementId(9), Name="RA-01", GetTypeId=lambda: ElementId(10))
    host = model("host", {10: NS(SystemClassification=classification, CalculationLevel=mode),
                          42: Duct([connector(1, connected=True, system=system)])})
    source = execute(host, describe=True)["source"]
    result = execute(host, source=source, element_ids=["42"])
    row, = json.loads(result["snapshot_json"])["snapshot"]["elements"]
    assert row["airflow"]["state"] == expected


def test_link_move_and_unresolved_ids_do_not_produce_a_snapshot(runtime):
    link = Link(model("linked", {}), 50)
    host = model("host", {41: link})
    link_request = {"link_instance_id": "41", "link_instance_uid": link.UniqueId}
    source = execute(host, describe=True, **link_request)["source"]
    missing = execute(host, source=source, element_ids=["42"], **link_request)
    assert missing["status"] == "incomplete" and "supported MEP instance" in missing["message"]
    link.offset = 51
    moved = execute(host, source=source, element_ids=["42"], **link_request)
    assert moved["status"] == "incomplete" and "differs from the reviewed" in moved["message"]
    assert "snapshot_json" not in missing and "snapshot_json" not in moved


def test_connector_limits_keep_an_incomplete_scope_out_of_the_audit(runtime):
    duct = Duct([connector(index, connected=True, system=None) for index in range(33)])
    host = model("host", {42: duct})
    result = execute(host, source=execute(host, describe=True)["source"], element_ids=["42"])
    assert result["status"] == "incomplete" and "connector limit" in result["message"]
    assert result["coverage"] == {"elements": 0, "connectors_visited": 33, "connectors_retained": 32}
    assert "snapshot_json" not in result


def test_category_discovery_is_bounded_and_distinguishes_complete_empty(runtime):
    host = model("host", {})
    source = execute(host, describe=True)["source"]
    empty = execute(host, source=source)
    snapshot = json.loads(empty["snapshot_json"])["snapshot"]
    assert snapshot["status"] == "complete" and snapshot["elements"] == []

    visits = []

    def many_ids():
        for index in range(1, 503):
            visits.append(index)
            yield index

    host.ids = many_ids()
    capped = execute(host, source=source)
    assert capped["status"] == "incomplete" and "exceeds 500 elements" in capped["message"]
    assert len(visits) == 501 and "snapshot_json" not in capped


@pytest.mark.parametrize("scenario,exit_code,status,rules", [
    ("clean", 0, "audited", []),
    ("seeded", 1, "audited", ["MEP-CON-01", "MEP-SYS-01", "MEP-FLOW-01"]),
    ("partial", 3, "incomplete_evaluation", ["MEP-CON-01", "MEP-SYS-01"]),
    ("empty", 0, "empty_scope", []),
    ("mixed", 2, None, []),
    ("wrong_count", 2, None, []),
    ("duplicate_uid", 2, None, []),
    ("incomplete_inventory", 2, None, []),
])
def test_native_snapshot_to_audit_cli(runtime, tmp_path, scenario, exit_code, status, rules):
    system = NS(Id=ElementId(9), Name="SA-01" if scenario == "clean" else "BAD-01",
                GetTypeId=lambda: ElementId(10))
    connectors = [connector(4, connected=scenario == "clean", system=system)]
    if scenario == "partial":
        connectors.append(NS(ConnectorType="EndSurface"))
    host = model("host", {
        10: NS(SystemClassification="SupplyAir", CalculationLevel="Flow"),
        42: Duct(connectors, flow=120 if scenario == "clean" else 0),
    })
    if scenario == "empty":
        host.ids = []
    source = execute(host, describe=True)["source"]
    request = {} if scenario == "empty" else {"element_ids": ["42"]}
    snapshot = json.loads(execute(host, source=source, **request)["snapshot_json"])
    if scenario == "mixed":
        snapshot["elements"] = snapshot["snapshot"]["elements"]
    elif scenario == "wrong_count":
        snapshot["snapshot"]["coverage"]["connectors_retained"] += 1
    elif scenario == "duplicate_uid":
        payload = snapshot["snapshot"]
        payload["elements"].append(dict(payload["elements"][0], id="43"))
        for key in payload["coverage"]:
            payload["coverage"][key] *= 2
    elif scenario == "incomplete_inventory":
        snapshot["snapshot"]["status"] = "incomplete"
    source_path, report_path = tmp_path / "snapshot.json", tmp_path / "report.json"
    source_path.write_text(json.dumps(snapshot))
    result = subprocess.run([sys.executable, str(SCRIPT.with_name("mep_qa.py")), str(source_path),
                             "--output", str(report_path)], capture_output=True, text=True)
    assert result.returncode == exit_code, result.stderr
    if exit_code == 2:
        assert not report_path.exists()
        return
    output = json.loads(report_path.read_text())
    assert set(output) == {"kind", "version", "report"} and output["kind"] == "mep-native-report"
    report = output["report"]
    assert (report["source"], report["status"]) == (source, status)
    assert [item["ruleId"] for item in report["findings"]] == rules
    assert report["targets"] == ({"42": snapshot["snapshot"]["elements"][0]} if rules else {})
    if scenario == "partial":
        assert report["diagnostics"] == [
            {"elementId": "42", "unavailable": ["system", "connectivity", "airflow"]},
        ]
        assert report["summary"] == {"errors": 1, "warnings": 1, "infos": 0}
    if scenario == "clean":
        assert all(report["coverage"][check]["evaluated"] == 1
                   for check in ("system", "connectivity", "size", "airflow"))


def test_large_native_audit_uses_complete_runtime_pages(runtime, tmp_path):
    system = NS(Id=ElementId(9), Name="SA-01", GetTypeId=lambda: ElementId(10))
    connected = [connector(index, connected=True, system=system) for index in range(4)]
    ducts = {identifier: Duct(connected, flow=120) for identifier in range(1000, 1500)}
    for identifier, duct in ducts.items():
        duct.UniqueId = f"duct-{identifier}"
    host = model("host", {10: NS(SystemClassification="SupplyAir", CalculationLevel="Flow"), **ducts})
    request = {"source": execute(host, describe=True)["source"], "element_ids": [str(item) for item in ducts]}
    result = execute(host, **request)
    assert result["status"] == "ok", result
    assert 200 * 1024 < len(result["snapshot_json"]) <= 512 * 1024
    encoded = json.dumps(result).encode("utf-16-le")
    units = len(encoded) // 2
    response = {"run_id": "a00000000001", "mode": "query", "decision": "rolled_back", "status": "ok",
                "exit_code": 0, "changes": {"added_count": 0, "modified_count": 0, "deleted_count": 0}}
    pages = []
    for start in range(0, units, 100 * 1024):
        end = min(start + 100 * 1024, units)
        pages.append({"response": dict(response, result_truncated=True, result=None, result_page={
            "offset": start, "length": end - start, "total_length": units,
            "text": encoded[2 * start:2 * end].decode("utf-16-le", "surrogatepass"),
        })})

    source, output = tmp_path / "runtime.json", tmp_path / "report.json"
    cli = [sys.executable, str(SCRIPT.with_name("mep_qa.py")), str(source), "--runtime-record",
           "--output", str(output)]
    for record in (list(reversed(pages)), dict(response, result_truncated=False, result=result)):
        source.write_text(json.dumps(record))
        invocation = subprocess.run(cli, capture_output=True, text=True)
        assert invocation.returncode == 0, invocation.stderr
        report = json.loads(output.read_text())["report"]
        assert report["status"] == "audited" and report["findings"] == []
        assert report["inventory"] == {"elements": 500, "connectors_visited": 2000, "connectors_retained": 2000}
        assert report["coverage"]["airflow"]["evaluated"] == 500
        output.unlink()

    foreign = dict(pages[1]["response"], run_id="b00000000002")
    dirty = dict(pages[0]["response"], changes={"modified_count": 1})
    for invalid in (pages[1:], [pages[0], foreign, *pages[2:]], [dirty, *pages[1:]], [*pages, pages[0]]):
        source.write_text(json.dumps(invalid))
        invocation = subprocess.run(cli, capture_output=True, text=True)
        assert invocation.returncode == 2 and "incomplete or its pages disagree" in invocation.stderr
        assert not output.exists()


@pytest.mark.parametrize("scenario", [
    "host", "linked", "moved_link", "changed_element", "changed_evidence", "changed_note",
    "wrong_board_project", "unguarded_inner", "missing_source_guard", "unexpected_element_link",
])
def test_native_mep_handoff_through_board_writer(runtime, monkeypatch, tmp_path, scenario):
    import issue_board as ib

    events = []

    class TextNote:
        Id = ElementId(40)
        UniqueId = "board-note"

        def __init__(self):
            self.text = FakeFormattedText(SAMPLE)

        def GetFormattedText(self):
            return self.text

        def SetFormattedText(self, text):
            self.text = text
            events.append("write")

    def transaction(*_):
        events.append("transaction")
        return NS(Start=lambda: events.append("start"), Commit=lambda: events.append("commit"),
                  RollBack=lambda: events.append("rollback"))

    runtime.TextNote = TextNote
    runtime.Transaction = transaction
    runtime.TextRange = FakeRange
    runtime.ListType = NS(**{"Bullet": "bullet", "None": "none"})
    monkeypatch.delitem(sys.modules, "read_mep", raising=False)
    note = TextNote()
    system = NS(Id=ElementId(9), Name=r"BAD-id987\u0069d678", GetTypeId=lambda: ElementId(10))
    duct = Duct([connector(4, connected=False, system=system)], flow=100)
    elements = {42: duct, 10: NS(SystemClassification="SupplyAir", CalculationLevel="Flow")}
    request = {}
    if scenario in ("linked", "moved_link", "unexpected_element_link"):
        link = Link(model("link", elements), 50)
        host = model("host", {40: note, 41: link, 42: Duct([])})
        request = {"link_instance_id": "41", "link_instance_uid": link.UniqueId}
    else:
        host = model("host", {40: note, **elements})
    source = execute(host, describe=True, **request)["source"]
    snapshot = execute(host, source=source, element_ids=["42"], **request)
    snapshot_path, report_path, note_path = [tmp_path / name for name in ("snapshot.json", "report.json", "note.json")]
    snapshot_path.write_text(snapshot["snapshot_json"])
    result = subprocess.run([sys.executable, str(SCRIPT.with_name("mep_qa.py")), str(snapshot_path),
                             "--output", str(report_path)], capture_output=True, text=True)
    assert result.returncode == 1, result.stderr
    report = json.loads(report_path.read_text())["report"]
    assert len(report["findings"]) == 2
    note_path.write_text(json.dumps({
        "host_identity": ib.saved_document_identity(model("other", {})) if scenario == "wrong_board_project"
        else source["host_identity"],
        "note": {"id": "40", "unique_id": note.UniqueId, "sha1": ib.text_sha1(SAMPLE), "text": SAMPLE},
    }))
    command = [sys.executable, str(SCRIPT.with_name("board_cli.py"))]
    legacy = subprocess.run([*command, "mep-ops", str(report_path), "MEP-0002"], capture_output=True, text=True)
    assert legacy.returncode == 2 and not legacy.stdout
    preview = subprocess.run([*command, "mep-native-preview", str(report_path), str(note_path), "MEP-0002"],
                             capture_output=True, text=True)
    if scenario == "wrong_board_project":
        assert preview.returncode == 2 and not preview.stdout
        return
    assert preview.returncode == 0, preview.stderr
    plan = json.loads(preview.stdout)
    assert plan["kind"] == "mep-native-board-plan" and "kind" not in plan["edit"]
    row = ib.parse_board(plan["edit"]["final_text"])["issues"][-1]
    assert row["element_ids"] == ([] if request else [42])
    if request:
        assert row["findings"][0] == "Linked element 42 in Revit link instance 41"
    if scenario == "moved_link":
        link.offset += 1
    elif scenario == "changed_element":
        duct.UniqueId = "replacement"
    elif scenario == "changed_evidence":
        duct.flow = 150
    elif scenario == "changed_note":
        note.UniqueId = "replacement-note"
    elif scenario == "unguarded_inner":
        plan = plan["edit"]
    elif scenario == "missing_source_guard":
        plan.pop("source_guard")
    elif scenario == "unexpected_element_link":
        plan["edit"]["final_text"] = plan["edit"]["final_text"].replace("Linked element 42", "Linked element id42")
    writer_globals = {
        "__revit__": NS(ActiveUIDocument=NS(Document=host)),
        "inputs": {"plan": plan, "note_id": "40"},
    }
    if scenario in ("host", "linked"):
        result = runpy.run_path(str(SCRIPT.with_name("apply_board.py")), init_globals=writer_globals)["result"]
        assert result["status"] == "ok"
        assert events == ["transaction", "start", "write", "commit"]
        assert note.text.GetPlainText() == plan["edit"]["final_text"]
    else:
        with pytest.raises(ValueError):
            runpy.run_path(str(SCRIPT.with_name("apply_board.py")), init_globals=writer_globals)
        assert not events and note.text.GetPlainText() == SAMPLE


BUILDING_CATEGORIES = ("OST_ElectricalEquipment", "OST_Walls", "OST_Columns", "OST_StructuralColumns",
                       "OST_StructuralFraming", "OST_Floors", "OST_Ceilings")


class Line:
    IsBound = True

    def __init__(self, start, end):
        self.ends = [point(*start), point(*end)]

    def GetEndPoint(self, index):
        return self.ends[index]


class BoxCollector(Collector):
    """Filter the fake model by category and by box intersection, as the native quick filters do."""

    def __init__(self, document):
        self.document, self.filters, self.current = document, [], None

    def WherePasses(self, rule):
        self.filters.append(rule)
        return self

    def GetElementIdIterator(self):
        def passes(element):
            for rule in self.filters:
                if isinstance(rule, list):
                    if element.Category.Id.Value not in rule:
                        return False
                else:
                    box = element.get_BoundingBox(None)
                    if any(getattr(box.Max, axis) < getattr(rule.low, axis)
                           or getattr(box.Min, axis) > getattr(rule.high, axis) for axis in "XYZ"):
                        return False
            return True
        self.identifiers = iter(sorted(key for key, element in self.document.boxed.items() if passes(element)))
        return self


def building_element(identifier, category, low, high, rating=None):
    parameter = NS(StorageType="string", AsString=lambda: rating)
    return NS(
        Id=ElementId(identifier), UniqueId=f"element-{identifier}",
        Category=NS(Id=ElementId(getattr(Enum, category)), Name=category.replace("OST_", "")),
        get_BoundingBox=lambda _: NS(Min=point(*low), Max=point(*high)),
        GetTypeId=lambda: ElementId(999),
        get_Parameter=lambda key: parameter if key == "fire-rating" and rating is not None else None,
    )


@pytest.fixture
def geometry_runtime(runtime, monkeypatch):
    for index, name in enumerate(BUILDING_CATEGORIES, 13):
        monkeypatch.setattr(Enum, name, -index, raising=False)
    runtime.FilteredElementCollector = BoxCollector
    runtime.Outline = lambda low, high: NS(low=low, high=high)
    runtime.BoundingBoxIntersectsFilter = lambda outline: outline
    runtime.Line = Line
    runtime.StorageType.String = "string"
    runtime.BuiltInParameter.FIRE_RATING = "fire-rating"
    runtime.StorageType.Integer = "integer"
    runtime.SpecTypeId.Boolean = NS(YesNo="yes-no")
    return runtime


def geometry_model(seeded):
    """Equipment on a floor with one connected duct. The seeded variant adds a near wall and a rated wall."""
    system = NS(Id=ElementId(9), Name="SA-01", GetTypeId=lambda: ElementId(10))
    floor = building_element(60, "OST_Floors", (-20, -20, -1), (30, 20, 0))
    equipment = building_element(50, "OST_MechanicalEquipment", (0, 0, 0), (4, 4, 5))
    end = connector(1, connected=True, system=system)
    reference = NS(ConnectorType="End", Owner=NS(Id=ElementId(42)))
    end.AllRefs = [reference]
    equipment.get_Parameter = lambda key: NS(
        StorageType="integer", HasValue=True, AsInteger=lambda: 1,
        Definition=NS(GetDataType=lambda: NS(Equals=lambda actual: actual == "yes-no")),
    )
    equipment.Host = floor
    equipment.MEPModel = NS(ConnectorManager=NS(Connectors=[end]))

    duct = Duct([connector(1, connected=True, system=system)], flow=100)
    duct.Id, duct.UniqueId = ElementId(42), "element-42"
    duct.Location = NS(Curve=Line((4, 2, 4), (20, 2, 4)))
    duct.get_BoundingBox = lambda _: NS(Min=point(4, 1, 3), Max=point(20, 3, 5))

    low, high = ((5, 0, 0), (6, 4, 8)) if seeded else ((8, -5, 0), (9, -3, 8))
    elements = {
        50: equipment, 42: duct, 60: floor,
        61: building_element(61, "OST_Walls", low, high),
        62: building_element(62, "OST_Walls", (12, 0, 0), (13, 4, 10), rating="2 HR" if seeded else ""),
        63: building_element(63, "OST_Walls", (15, 0, 0), (16, 4, 10)),
    }
    document = model("geometry", {**elements, 10: NS(SystemClassification="SupplyAir", CalculationLevel="Flow")})
    document.boxed = elements
    return document


MARGINS = {"side_ft": 2.5, "above_ft": 1.0}
ZONE = {"guid": "62cba752-ce75-4604-93a8-f58f02909dc7", "absent_value": 0}


@pytest.mark.parametrize("seeded", [True, False])
def test_native_boxes_reach_the_clearance_and_penetration_checks(geometry_runtime, tmp_path, seeded):
    from board_cli import native_mep_preview
    import issue_board as ib

    host = geometry_model(seeded)
    source = execute(host, describe=True)["source"]
    result = execute(host, source=source, element_ids=["42", "50"], geometry=MARGINS, clearance=ZONE)
    assert result["status"] == "ok", result
    snapshot = json.loads(result["snapshot_json"])
    geometry = snapshot["snapshot"]["geometry"]
    duct, equipment = snapshot["snapshot"]["elements"]
    assert duct["segment_ft"] == [[4.0, 2.0, 4.0], [20.0, 2.0, 4.0]]
    assert equipment["clearance_envelope"] == {"min_ft": [-2.5, -2.5, 0.01], "max_ft": [6.5, 6.5, 6.0]}
    assert equipment["clearance_exclude_ids"] == ["42", "60"]
    assert [row["id"] for row in geometry["obstacles"]] == (["61"] if seeded else [])
    assert [(row["id"], row["fire_rating"]) for row in geometry["hosts"]] == ([("62", "2 HR")] if seeded else [])

    path, output = tmp_path / "snapshot.json", tmp_path / "report.json"
    path.write_text(result["snapshot_json"])
    run = subprocess.run([sys.executable, str(SCRIPT.with_name("mep_qa.py")), str(path), "--output", str(output)],
                         capture_output=True, text=True)
    assert run.returncode == int(seeded), run.stderr
    data = json.loads(output.read_text())
    report = data["report"]
    assert report["status"] == "audited"
    assert report["coverage"]["envelope"]["evaluated"] == report["coverage"]["penetration"]["evaluated"] == 1
    assert [(row["ruleId"], row["severity"], row["elementId"], row.get("hostId") or row.get("obstacleId"))
            for row in report["findings"]] == ([("MEP-PEN-01", "error", "42", "62"),
                                                ("MEP-CLR-01", "error", "50", "61")] if seeded else [])
    if not seeded:
        return
    board = {"host_identity": source["host_identity"],
             "note": {"id": "40", "unique_id": "board-note", "sha1": ib.text_sha1(SAMPLE), "text": SAMPLE}}
    guard = native_mep_preview(data, board, ["MEP-0002"])["source_guard"]
    assert guard["geometry"] == dict(MARGINS, obstacles=geometry["obstacles"], hosts=[])
    again = execute(host, source=source, element_ids=["50"], geometry=MARGINS, clearance=ZONE)
    assert json.loads(again["snapshot_json"])["snapshot"]["elements"] == [guard["targets"]["50"]]


@pytest.mark.parametrize("scenario", ["no_equipment_box", "curved_run", "no_wall_box", "bad_margin"])
def test_missing_native_geometry_is_never_a_clean_result(geometry_runtime, tmp_path, scenario):
    host = geometry_model(True)
    margins = MARGINS
    if scenario == "no_equipment_box":
        host.boxed[50].get_BoundingBox = lambda _: None
    elif scenario == "curved_run":
        host.boxed[42].Location = NS(Curve=object())
    elif scenario == "no_wall_box":
        flat = NS(Min=point(5, 0, 1), Max=point(6, 4, 1))  # A degenerate model box: no height.
        host.boxed[61].get_BoundingBox = lambda _: flat
    else:
        margins = {"side_ft": 0, "above_ft": 1}
    source = execute(host, describe=True)["source"]
    result = execute(host, source=source, element_ids=["42", "50"], geometry=margins, clearance=ZONE)
    if scenario in ("no_wall_box", "bad_margin"):
        expected = "box inventory is incomplete" if scenario == "no_wall_box" else "clearance distance"
        assert result["status"] == "incomplete" and expected in result["message"], result
        assert "snapshot_json" not in result
        return
    path, output = tmp_path / "snapshot.json", tmp_path / "report.json"
    path.write_text(result["snapshot_json"])
    run = subprocess.run([sys.executable, str(SCRIPT.with_name("mep_qa.py")), str(path), "--output", str(output)],
                         capture_output=True, text=True)
    assert run.returncode == 3, run.stderr
    identifier, check = ("50", "envelope") if scenario == "no_equipment_box" else ("42", "penetration")
    assert json.loads(output.read_text())["report"]["diagnostics"] == [
        {"elementId": identifier, "unavailable": [check]},
    ]
