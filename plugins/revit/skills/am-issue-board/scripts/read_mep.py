# -*- coding: utf-8 -*-
"""Extract bounded MEP evidence using pyRevit run_query."""

from contextlib import contextmanager
from itertools import product
import json
import math
import re

from System import Guid, Int64
from System.Collections.Generic import List
from System.Diagnostics import Stopwatch
from pyrevit.api import DB

import issue_board as ib


ELEMENT_LIMIT = 500
CONNECTOR_LIMIT = 2000
CONNECTOR_VISIT_LIMIT = 4000
ELEMENT_CONNECTOR_LIMIT = 32
SNAPSHOT_LIMIT = 512 * 1024
ENVELOPE_LIMIT = 1024 * 1024
TEXT = (str, type(u""))
CATEGORIES = (
    ("OST_DuctCurves", "Ducts"), ("OST_FlexDuctCurves", "Flex Ducts"),
    ("OST_DuctFitting", "Duct Fittings"), ("OST_DuctTerminal", "Air Terminals"),
    ("OST_PipeCurves", "Pipes"), ("OST_FlexPipeCurves", "Flex Pipes"),
    ("OST_PipeFitting", "Pipe Fittings"), ("OST_MechanicalEquipment", "Mechanical Equipment"),
    ("OST_Conduit", "Conduits"), ("OST_ConduitFitting", "Conduit Fittings"),
    ("OST_CableTray", "Cable Trays"), ("OST_CableTrayFitting", "Cable Tray Fittings"),
)
DUCT_DIAMETER = {"Diameter": ("RBS_CURVE_DIAMETER_PARAM", -1114103, "DuctSize")}
DUCT_WIDTH_HEIGHT = {
    "Width": ("RBS_CURVE_WIDTH_PARAM", -1114101, "DuctSize"),
    "Height": ("RBS_CURVE_HEIGHT_PARAM", -1114102, "DuctSize"),
}
DIMENSIONS = {
    "Pipes": {"Diameter": ("RBS_PIPE_DIAMETER_PARAM", -1140225, "PipeSize")},
    "Conduits": {"Diameter": ("RBS_CONDUIT_DIAMETER_PARAM", -1140123, "ConduitSize")},
    "Cable Trays": {
        "Width": ("RBS_CABLETRAY_WIDTH_PARAM", -1140122, "CableTraySize"),
        "Height": ("RBS_CABLETRAY_HEIGHT_PARAM", -1140121, "CableTraySize"),
    },
}
AIR_CLASSES = ("SupplyAir", "ReturnAir", "ExhaustAir")
ELECTRICAL = ("OST_ElectricalEquipment", "Electrical Equipment")
EQUIPMENT = ("Mechanical Equipment", "Electrical Equipment")
STRAIGHT_RUNS = ("Ducts", "Pipes", "Conduits", "Cable Trays")
BUILDING_OBSTACLES = ("OST_Walls", "OST_Columns", "OST_StructuralColumns", "OST_StructuralFraming",
                      "OST_Floors", "OST_Ceilings")
PENETRATION_HOSTS = (("OST_Walls", "Walls"), ("OST_Floors", "Floors"))
BOX_LIMIT = 500
BOX_VISIT_LIMIT = 4000
FLOOR_GAP_FT = 0.01


class ReadError(ValueError):
    pass


@contextmanager
def disposing(resource):
    """Dispose a Revit object at the end of a with block. CPython has no with support for .NET objects."""
    try:
        yield resource
    finally:
        resource.Dispose()


def read_value(getter):
    try:
        return getter()
    except Exception:
        return None


def check_time(clock):
    if clock.ElapsedMilliseconds >= 10000:
        raise ReadError("The MEP query exceeded its ten-second budget.")


def element_id(value):
    if (not isinstance(value, TEXT) or not re.match(r"^[1-9][0-9]{0,18}\Z", value)
            or int(value) > 2**63 - 1):
        raise ReadError("Use positive decimal-string Revit element IDs.")
    return DB.ElementId(Int64(int(value)))


def xyz(point):
    coordinates = [float(point.X), float(point.Y), float(point.Z)]
    if any(math.isinf(value) or math.isnan(value) for value in coordinates):
        raise ReadError("A coordinate could not be read as a finite value.")
    return coordinates


def resolve_source(host, link_id, link_uid):
    if host is None or host.IsFamilyDocument or host.ProjectInformation is None:
        raise ReadError("Open a saved Revit project.")
    host_identity = ib.saved_document_identity(host)
    source = host
    transform = DB.Transform.Identity
    if link_id is not None or link_uid is not None:
        link = host.GetElement(element_id(link_id))
        if not isinstance(link, DB.RevitLinkInstance) or not link_uid or str(link.UniqueId) != link_uid:
            raise ReadError("The reviewed link instance is missing or changed identity.")
        source = link.GetLinkDocument()
        if source is None or source.IsFamilyDocument or source.ProjectInformation is None:
            raise ReadError("The reviewed link is unloaded or is not a project.")
        transform = link.GetTotalTransform()
    identity = {
        "host_identity": host_identity, "document_identity": ib.saved_document_identity(source),
        "link_instance_id": link_id, "link_instance_uid": link_uid,
        "transform": [value for point in (transform.Origin, transform.BasisX, transform.BasisY, transform.BasisZ)
                      for value in xyz(point)],
    }
    return source, transform, identity


def collect_ids(source, requested, categories, clock):
    if requested is not None:
        if not isinstance(requested, list) or not 1 <= len(requested) <= ELEMENT_LIMIT:
            raise ReadError("Supply one to 500 reviewed element IDs.")
        ids = [element_id(value) for value in requested]
        if len(set(requested)) != len(requested):
            raise ReadError("The reviewed element IDs must be distinct.")
        return sorted(ids, key=lambda item: item.Value)
    native_categories = List[DB.BuiltInCategory]()
    for category in categories:
        native_categories.Add(category)
    with disposing(DB.FilteredElementCollector(source)) as collector:
        iterator = collector.WherePasses(DB.ElementMulticategoryFilter(
            native_categories)).WhereElementIsNotElementType().GetElementIdIterator()
        ids = []
        while iterator.MoveNext():
            check_time(clock)
            if len(ids) == ELEMENT_LIMIT:
                raise ReadError("The category scope exceeds 500 elements. Supply reviewed element IDs.")
            ids.append(iterator.Current)
    check_time(clock)
    return sorted(ids, key=lambda item: item.Value)


def system_record(source, system):
    system_type = read_value(lambda: source.GetElement(system.GetTypeId()))
    name = read_value(lambda: system.Name)
    return {
        "id": str(system.Id.Value),
        "name": name if name and len(name) <= 160 else None,
        "classification": read_value(lambda: str(system_type.SystemClassification)),
        "calculation": read_value(lambda: str(system_type.CalculationLevel)),
    }


def connector_collection(element):
    if isinstance(element, DB.MEPCurve):
        return element.ConnectorManager.Connectors
    return element.MEPModel.ConnectorManager.Connectors


def read_connectors(source, element, transform, clock, coverage):
    rows, systems = [], {}
    unsupported, unknown_assignments = 0, 0
    connectors = read_value(lambda: connector_collection(element))
    if connectors is None:
        return rows, [], {"inventory": "unavailable", "unsupported": 0, "assignments_unknown": 0}

    for connector in connectors:
        check_time(clock)
        coverage["connectors_visited"] += 1
        if coverage["connectors_visited"] > CONNECTOR_VISIT_LIMIT:
            raise ReadError("The MEP connector visit limit was reached.")
        kind = read_value(lambda: str(connector.ConnectorType))
        if kind in ("Logical", "Reference"):
            continue
        if kind not in ("End", "Curve", "Physical"):
            unsupported += 1
            continue
        if len(rows) == ELEMENT_CONNECTOR_LIMIT or coverage["connectors_retained"] == CONNECTOR_LIMIT:
            raise ReadError("The physical MEP connector limit was reached.")
        rows.append({
            "id": int(connector.Id), "type": kind,
            "shape": read_value(lambda: str(connector.Shape)),
            "domain": read_value(lambda: str(connector.Domain)),
            "isConnected": read_value(lambda: bool(connector.IsConnected)),
            "origin": read_value(lambda: dict(zip("xyz", xyz(transform.OfPoint(connector.Origin))))),
        })
        coverage["connectors_retained"] += 1
        try:
            system = connector.MEPSystem
        except Exception:
            unknown_assignments += 1
            continue
        if system is not None and system.Id.Value not in systems:
            systems[system.Id.Value] = system_record(source, system)

    rows.sort(key=lambda row: row["id"])
    if len({row["id"] for row in rows}) != len(rows):
        raise ReadError("An element has duplicate physical connector identifiers.")
    return rows, [systems[key] for key in sorted(systems)], {
        "inventory": "complete", "unsupported": unsupported, "assignments_unknown": unknown_assignments,
    }


def numeric_evidence(element, rule):
    name, identifier, spec = rule
    parameter = element.get_Parameter(getattr(DB.BuiltInParameter, name))
    if (parameter is None or parameter.Id.Value != identifier or parameter.StorageType != DB.StorageType.Double
            or not parameter.Definition.GetDataType().Equals(getattr(DB.SpecTypeId, spec))):
        return {"state": "unavailable"}
    if not parameter.HasValue:
        return {"state": "absent"}
    value = float(parameter.AsDouble())
    if math.isnan(value) or math.isinf(value):
        return {"state": "unavailable"}
    return {"state": "observed", "value": value}


def dimension_rules(category, connectors):
    if category in ("Ducts", "Flex Ducts"):
        shapes = {row["shape"] for row in connectors}
        if shapes == {"Round"}:
            return DUCT_DIAMETER
        if shapes in ({"Rectangular"}, {"Oval"}):
            return DUCT_WIDTH_HEIGHT
        return None
    return DIMENSIONS.get("Pipes" if category == "Flex Pipes" else category, {})


def read_clearance(element, config):
    if config is None:
        return "unavailable"
    parameter = element.get_Parameter(config[0])
    if (parameter is None or parameter.StorageType != DB.StorageType.Integer
            or not parameter.Definition.GetDataType().Equals(DB.SpecTypeId.Boolean.YesNo)
            or not parameter.HasValue):
        return "unavailable"
    value = parameter.AsInteger()
    if value not in (0, 1):
        return "unavailable"
    return "absent" if value == config[1] else "documented"


def read_element(source, identifier, categories, transform, clearance, clock, coverage):
    element = source.GetElement(identifier)
    if element is None or isinstance(element, DB.ElementType) or element.Category is None or not element.UniqueId:
        raise ReadError("A selected ID does not identify a supported MEP instance.")
    category = categories.get(element.Category.Id.Value)
    if category is None:
        raise ReadError("A selected element has an unsupported MEP category.")
    connectors, systems, evidence = read_connectors(source, element, transform, clock, coverage)
    rules = dimension_rules(category, connectors)
    sizes = None
    if rules is not None:
        sizes = {}
        for key, rule in rules.items():
            sizes[key] = read_value(lambda: numeric_evidence(element, rule)) or {"state": "unavailable"}
    airflow = None
    if category in ("Ducts", "Flex Ducts"):
        airflow = {"state": "unavailable"}
        if systems and evidence["inventory"] == "complete" and not (
            evidence["unsupported"] or evidence["assignments_unknown"]
        ):
            if all(row["classification"] and row["calculation"] for row in systems):
                airflow = {"state": "not_applicable"}
                if any(row["classification"] in AIR_CLASSES and row["calculation"] in ("All", "Flow")
                       for row in systems):
                    airflow = read_value(lambda: numeric_evidence(
                        element, ("RBS_DUCT_FLOW_PARAM", -1013405, "AirFlow"))) or {"state": "unavailable"}
    return {
        "id": str(identifier.Value), "uid": str(element.UniqueId), "category": category,
        "connectors": connectors, "connector_evidence": evidence, "systems": systems,
        "sizes": sizes, "airflow": airflow,
        "clearance": (read_value(lambda: read_clearance(element, clearance)) or "unavailable")
        if category == "Mechanical Equipment" else None,
    }


def route_connector_geometry(connector, transform):
    frame = connector.CoordinateSystem
    axes = [xyz(transform.OfVector(axis)) for axis in (frame.BasisX, frame.BasisY, frame.BasisZ)]
    if any(abs(sum(a * b for a, b in zip(first, second)) - (1 if i == j else 0)) > 1e-6
           for i, first in enumerate(axes) for j, second in enumerate(axes)):
        raise ReadError("A reviewed physical connector has an invalid coordinate frame.")
    origin = xyz(transform.OfPoint(connector.Origin))
    if any(abs(a - b) > 1e-6 for a, b in zip(origin, xyz(transform.OfPoint(frame.Origin)))):
        raise ReadError("A reviewed physical connector origin disagrees with its coordinate frame.")
    shape = str(connector.Shape)
    if shape == "Round":
        dimensions = [float(connector.Radius) * 2]
    elif shape == "Rectangular":
        dimensions = [float(connector.Width), float(connector.Height)]
    else:
        dimensions = None
    if dimensions and any(value <= 0 or math.isnan(value) or math.isinf(value) for value in dimensions):
        raise ReadError("A reviewed physical connector has invalid dimensions.")
    return {"domain": str(connector.Domain), "shape": shape, "origin_ft": origin,
            "axes": axes, "dimensions_ft": dimensions}


def read_route_endpoints(source, transform, requested, clock, coverage, require_open=True):
    if not isinstance(requested, list) or len(requested) != 2:
        raise ReadError("Supply exactly two reviewed connector endpoints.")
    rows = []
    for selected in requested:
        if set(selected) != {"element_id", "element_uid", "connector_id"}:
            raise ReadError("Each endpoint needs an element ID, element UID and connector ID.")
        owner = source.GetElement(element_id(selected["element_id"]))
        connector_id = selected["connector_id"]
        if (owner is None or isinstance(owner, DB.ElementType) or owner.Category is None
                or not isinstance(selected["element_uid"], TEXT) or not 1 <= len(selected["element_uid"]) <= 160
                or str(owner.UniqueId) != selected["element_uid"]
                or type(connector_id) is not int or not 0 <= connector_id <= 2**31 - 1):
            raise ReadError("A reviewed connector owner or connector ID is missing or changed.")
        matches = []
        for candidate in connector_collection(owner):
            check_time(clock)
            coverage["connectors_visited"] += 1
            if coverage["connectors_visited"] > CONNECTOR_VISIT_LIMIT:
                raise ReadError("The MEP connector visit limit was reached.")
            if int(candidate.Id) == connector_id:
                matches.append(candidate)
        if len(matches) != 1:
            raise ReadError("A reviewed connector is missing or ambiguous.")
        connector = matches[0]
        if str(connector.ConnectorType) != "End" or (require_open and connector.IsConnected):
            raise ReadError("A reviewed connector is connected or is not a physical end.")
        rows.append(dict(selected, category_id=str(owner.Category.Id.Value),
                         **route_connector_geometry(connector, transform)))
    if ((rows[0]["element_id"], rows[0]["connector_id"])
            == (rows[1]["element_id"], rows[1]["connector_id"])):
        raise ReadError("Select two distinct connector endpoints.")
    return rows


def read_route_obstacles(source, transform, requested, clock):
    if not isinstance(requested, list) or not 1 <= len(requested) <= 32:
        raise ReadError("Supply one to 32 reviewed obstacle elements.")
    rows, seen = [], set()
    for selected in requested:
        check_time(clock)
        if set(selected) != {"element_id", "element_uid"}:
            raise ReadError("Each obstacle needs an element ID and UID.")
        raw_id = selected["element_id"]
        element = source.GetElement(element_id(raw_id))
        uid = selected["element_uid"]
        if (raw_id in seen or element is None or isinstance(element, (DB.ElementType, DB.RevitLinkInstance))
                or not isinstance(uid, TEXT) or not 1 <= len(uid) <= 160 or str(element.UniqueId) != uid):
            raise ReadError("A reviewed obstacle is repeated, missing or changed identity.")
        seen.add(raw_id)
        box = element.get_BoundingBox(None)
        if box is None:
            raise ReadError("A reviewed obstacle has no model bounding box.")
        minimum, maximum = xyz(box.Min), xyz(box.Max)
        if any(low >= high for low, high in zip(minimum, maximum)):
            raise ReadError("A reviewed obstacle has degenerate model bounds.")
        # Element model boxes already align to the source model axes.
        low, high = host_box(transform, minimum, maximum)
        rows.append(dict(selected, min_ft=low, max_ft=high))
    return rows


def read_route_elbow(source, request):
    if set(request) != {"curve_type_id", "curve_type_uid", "diameter_ft"}:
        raise ReadError("Supply the reviewed curve type ID, UID and diameter.")
    raw_id = request["curve_type_id"]
    curve_type = source.GetElement(element_id(raw_id))
    uid, diameter = request["curve_type_uid"], request["diameter_ft"]
    if (not isinstance(uid, TEXT) or not 1 <= len(uid) <= 160
            or curve_type is None or str(curve_type.UniqueId) != uid
            or type(diameter) not in (int, float) or not 0 < diameter <= 1000):
        raise ReadError("The reviewed curve type or diameter is missing or invalid.")
    if isinstance(curve_type, DB.Mechanical.DuctType) and str(curve_type.Shape) == "Round":
        domain = "DomainHvac"
    elif isinstance(curve_type, DB.Plumbing.PipeType):
        domain = "DomainPiping"
    else:
        raise ReadError("Elbow lookup requires a reviewed round duct or pipe type.")
    with disposing(curve_type.RoutingPreferenceManager) as manager:
        if manager.OwnerId.Value != int(raw_id):
            raise ReadError("Revit returned routing preferences for a different curve type.")
        with disposing(DB.RoutingConditions(getattr(DB.RoutingPreferenceErrorLevel, "None"))) as conditions:
            with disposing(DB.RoutingCondition(float(diameter))) as primary, \
                    disposing(DB.RoutingCondition(float(diameter))) as secondary:
                conditions.AppendCondition(primary)
                conditions.AppendCondition(secondary)
                part_id = manager.GetMEPPartId(DB.RoutingPreferenceRuleGroupType.Elbows, conditions)
    part = None
    if part_id.Value != DB.ElementId.InvalidElementId.Value:
        symbol = source.GetElement(part_id)
        if not isinstance(symbol, DB.FamilySymbol) or not symbol.UniqueId:
            raise ReadError("Revit returned an unresolved routing preference fitting.")
        part = {"id": str(part_id.Value), "uid": str(symbol.UniqueId)}
    return dict(request, diameter_ft=float(diameter), domain=domain, elbow=part)


def read_route_trial_types(source, request):
    if set(request) != {"elbow", "system_type", "level"}:
        raise ReadError("Supply reviewed elbow, system type and level selections.")
    fitting = read_route_elbow(source, request["elbow"])
    system_class = (DB.Mechanical.MechanicalSystemType if fitting["domain"] == "DomainHvac"
                    else DB.Plumbing.PipingSystemType)
    selections = {}
    for role, expected_class in (("system_type", system_class), ("level", DB.Level)):
        reviewed = request[role]
        if set(reviewed) != {"id", "uid"}:
            raise ReadError("A reviewed system type or level needs its ID and UID.")
        item = source.GetElement(element_id(reviewed["id"]))
        uid = reviewed["uid"]
        if (not isinstance(item, expected_class) or not isinstance(uid, TEXT)
                or not 1 <= len(uid) <= 160 or str(item.UniqueId) != uid):
            raise ReadError("The reviewed route " + role + " is missing, changed or incompatible.")
        selections[role] = dict(reviewed)
        if role == "system_type":
            selections[role]["classification"] = str(item.SystemClassification)
    return dict(selections, fitting=fitting)


def route_element_identity(element):
    if element is None or not element.UniqueId or len(str(element.UniqueId)) > 160:
        raise ReadError("A reviewed route element has no verifiable identity.")
    return {"id": str(element.Id.Value), "uid": str(element.UniqueId)}


def route_visit(clock, coverage):
    check_time(clock)
    coverage["connectors_visited"] += 1
    if coverage["connectors_visited"] > CONNECTOR_VISIT_LIMIT:
        raise ReadError("The route connector and system membership visit limit was reached.")


def system_network(system):
    if isinstance(system, DB.Mechanical.MechanicalSystem):
        return system.DuctNetwork
    if isinstance(system, DB.Plumbing.PipingSystem):
        return system.PipingNetwork
    raise ReadError("A reviewed owner belongs to an unsupported MEP system.")


def route_system_snapshot(source, system, clock, coverage):
    identity = route_element_identity(system)
    network = system_network(system)
    system_type = source.GetElement(system.GetTypeId())
    members = {}
    for collection in (network, system.Elements):
        for element in collection:
            route_visit(clock, coverage)
            row = route_element_identity(element)
            if row["id"] in members and members[row["id"]] != row["uid"]:
                raise ReadError("A reviewed MEP system has ambiguous member identities.")
            members[row["id"]] = row["uid"]
    base = system.BaseEquipment
    return dict(identity, system_type=route_element_identity(system_type),
                classification=str(system_type.SystemClassification),
                members=[[key, members[key]] for key in sorted(members, key=int)],
                base_equipment=route_element_identity(base) if base is not None else None)


def read_route_trial_owners(source, transform, requested, clock, coverage, require_open=True):
    endpoints = read_route_endpoints(source, transform, requested, clock, coverage, require_open=require_open)
    selected = [{"element_id": row["element_id"], "element_uid": row["element_uid"]} for row in endpoints]
    if selected[0]["element_id"] == selected[1]["element_id"]:
        raise ReadError("The route trial requires two distinct endpoint owners.")
    boxes = read_route_obstacles(source, transform, selected, clock)
    owners, systems = [], {}
    for reviewed, box in zip(endpoints, boxes):
        owner = source.GetElement(element_id(reviewed["element_id"]))
        if route_element_identity(owner)["uid"] != reviewed["element_uid"]:
            raise ReadError("A selected endpoint owner changed while being read.")
        owner_type = source.GetElement(owner.GetTypeId())
        connectors = {}
        for connector in connector_collection(owner):
            route_visit(clock, coverage)
            kind = str(connector.ConnectorType)
            if kind in ("Logical", "Reference"):
                continue
            connector_id = int(connector.Id)
            if (kind not in ("End", "Curve", "Physical") or connector_id in connectors
                    or len(connectors) >= ELEMENT_CONNECTOR_LIMIT):
                raise ReadError("An endpoint owner has unsupported or ambiguous physical connectors.")
            refs = {}
            for reference in connector.AllRefs:
                route_visit(clock, coverage)
                if str(reference.ConnectorType) in ("Logical", "Reference"):
                    continue
                target = route_element_identity(reference.Owner)
                if target["id"] == reviewed["element_id"]:
                    continue
                if (str(reference.ConnectorType) not in ("End", "Curve", "Physical")
                        or not connector.IsConnectedTo(reference) or not reference.IsConnectedTo(connector)):
                    raise ReadError("An endpoint owner has an unresolved physical connection.")
                key = (int(target["id"]), int(reference.Id))
                if key in refs:
                    raise ReadError("An endpoint owner has repeated physical connection evidence.")
                refs[key] = dict(target, connector_id=int(reference.Id))
            if bool(connector.IsConnected) != bool(refs):
                raise ReadError("An endpoint owner's physical connection evidence is incomplete.")
            system = connector.MEPSystem
            system_id = str(system.Id.Value) if system is not None else None
            if system_id is not None and system_id not in systems:
                systems[system_id] = route_system_snapshot(source, system, clock, coverage)
            connectors[connector_id] = dict(route_connector_geometry(connector, transform), id=connector_id,
                                            kind=kind, system_id=system_id,
                                            references=[refs[key] for key in sorted(refs)])
        endpoint = connectors.get(reviewed["connector_id"])
        geometry = ("domain", "shape", "origin_ft", "axes", "dimensions_ft")
        if (endpoint is None or endpoint["kind"] != "End" or (require_open and endpoint["references"])
                or any(endpoint[field] != reviewed[field] for field in geometry)):
            raise ReadError("A selected endpoint owner no longer has the reviewed open end.")
        owners.append(dict(box, element_type=route_element_identity(owner_type),
                           connectors=[connectors[key] for key in sorted(connectors)]))
    return {"endpoints": endpoints, "owners": owners,
            "systems": [systems[key] for key in sorted(systems, key=int)]}


def require_repair_project(source):
    if source.IsWorkshared or source.IsModelInCloud or source.IsLinked or source.IsReadOnly:
        raise ReadError("Use a saved, editable standalone Revit project for MEP repair.")


def read_repair_parameters(source, request, clock):
    require_repair_project(source)
    if not isinstance(request, dict) or set(request) != {"guid", "elements"}:
        raise ReadError("Supply one shared parameter GUID and the reviewed instance IDs and UIDs.")
    guid_text = request["guid"]
    if (not isinstance(guid_text, TEXT)
            or not re.match(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\Z", guid_text)
            or guid_text == "00000000-0000-0000-0000-000000000000"):
        raise ReadError("Use a nonzero shared parameter GUID.")
    guid = Guid(guid_text.lower())
    targets = request["elements"]
    if not isinstance(targets, list) or not 1 <= len(targets) <= 50:
        raise ReadError("Supply one to 50 reviewed MEP instances.")

    shared = DB.SharedParameterElement.Lookup(source, guid)
    binding = None
    if shared is not None:
        definition = shared.GetDefinition()
        bindings = source.ParameterBindings
        if bindings.Contains(definition):
            binding = bindings.get_Item(definition)
            if not isinstance(binding, DB.InstanceBinding):
                raise ReadError("Use a shared instance parameter binding.")

    categories = {int(getattr(DB.BuiltInCategory, name)) for name, _ in CATEGORIES}
    rows, seen_ids, seen_uids = [], set(), set()
    for target in targets:
        check_time(clock)
        if not isinstance(target, dict) or set(target) != {"id", "uid"}:
            raise ReadError("Each repair target needs an exact ID and UID.")
        element = source.GetElement(element_id(target["id"]))
        actual = route_element_identity(element)
        if (actual != target or actual["id"] in seen_ids or actual["uid"] in seen_uids
                or isinstance(element, DB.ElementType) or element.GroupId.Value > 0
                or element.Category is None or element.Category.Id.Value not in categories):
            raise ReadError("Use distinct, exact and ungrouped MEP instances in the reviewed host.")
        seen_ids.add(actual["id"])
        seen_uids.add(actual["uid"])
        row = dict(actual, category_id=str(element.Category.Id.Value), state="missing_parameter")
        parameter = element.get_Parameter(guid)
        if parameter is not None:
            if (not parameter.IsShared or str(parameter.GUID).lower() != str(guid).lower()
                    or route_element_identity(parameter.Element) != actual
                    or (binding is not None and not binding.Categories.Contains(element.Category))):
                raise ReadError("The shared parameter owner, GUID or instance binding differs from the review.")
            is_text = parameter.StorageType == DB.StorageType.String
            value = parameter.AsString() if is_text else None
            has_value = bool(parameter.HasValue)
            read_only = bool(parameter.IsReadOnly)
            if value is not None and (not isinstance(value, TEXT) or len(value) > 4096):
                raise ReadError("A text parameter exceeds the repair evidence limit.")
            if not is_text:
                state = "unsupported_storage"
            elif read_only:
                state = "read_only"
            elif value and value.strip():
                state = "already_filled"
            else:
                state = "empty" if has_value else "unset"
            row.update(parameter_id=str(parameter.Id.Value), storage=str(parameter.StorageType),
                       state=state, read_only=read_only, has_value=has_value, value=value)
        rows.append(row)
    return {"guid": str(guid).lower(), "elements": rows}


def read_system_name_repair(source, request, clock):
    require_repair_project(source)
    if not isinstance(request, dict) or set(request) != {"id", "uid", "name"}:
        raise ReadError("Supply a reviewed MEP system ID and UID and the proposed name.")
    name = request["name"]
    if (not isinstance(name, TEXT) or not 1 <= len(name) <= 160 or name != name.strip()
            or any(ord(char) < 32 or ord(char) == 127 for char in name)):
        raise ReadError("Use a nonblank proposed system name with at most 160 characters.")
    system = source.GetElement(element_id(request["id"]))
    identity = route_element_identity(system)
    if identity != {"id": request["id"], "uid": request["uid"]} or system.GroupId.Value > 0:
        raise ReadError("Use the exact reviewed ungrouped MEP system.")
    network = system_network(system)
    original_name = system.Name
    if not isinstance(original_name, TEXT) or not original_name or len(original_name) > 160:
        raise ReadError("The original MEP system name is unavailable.")

    roles, members = {}, {}
    base = system.BaseEquipment
    visits = 0
    for role, elements in (("network", network), ("terminals", system.Elements),
                           ("base_equipment", [] if base is None else [base])):
        role_ids = set()
        for element in elements:
            check_time(clock)
            visits += 1
            item = route_element_identity(element)
            key = item["id"]
            if visits > 500 or key in role_ids or element.GroupId.Value > 0:
                raise ReadError("The system membership exceeds its limit or contains grouped or repeated members.")
            if key in members and route_element_identity(members[key]) != item:
                raise ReadError("The system has inconsistent member identities.")
            role_ids.add(key)
            members[key] = element
        roles[role] = sorted(role_ids, key=int)

    member_rows = []
    coverage = {"connectors_visited": 0}
    for key in sorted(members, key=int):
        element = members[key]
        assignments = {}
        for connector in connector_collection(element):
            route_visit(clock, coverage)
            kind = str(connector.ConnectorType)
            if kind in ("Logical", "Reference"):
                continue
            connector_id = int(connector.Id)
            if (kind not in ("End", "Curve", "Physical") or connector_id in assignments
                    or len(assignments) >= ELEMENT_CONNECTOR_LIMIT):
                raise ReadError("A system member has unsupported or ambiguous connectors.")
            current = connector.MEPSystem
            assignments[connector_id] = route_element_identity(current) if current is not None else None
        if identity not in assignments.values():
            raise ReadError("A reviewed member has no matching physical system assignment.")
        member_rows.append(dict(route_element_identity(element), assignments=[
            {"connector_id": key, "system": assignments[key]} for key in sorted(assignments)
        ]))

    collisions = []
    collision_clock = Stopwatch.StartNew()
    with disposing(DB.FilteredElementCollector(source)) as collector:
        systems = collector.OfClass(DB.MEPSystem).WhereElementIsNotElementType()
        for index, candidate in enumerate(systems, 1):
            check_time(clock)
            if index > 5000 or collision_clock.ElapsedMilliseconds >= 5000:
                raise ReadError("The system name collision scan exceeded its limit.")
            other = route_element_identity(candidate)
            other_name = candidate.Name
            if not isinstance(other_name, TEXT) or len(other_name) > 160:
                raise ReadError("A system name could not be read for collision checking.")
            if other != identity and other_name.upper() == name.upper():
                collisions.append(dict(other, name=other_name))
    if collision_clock.ElapsedMilliseconds >= 5000:
        raise ReadError("The system name collision scan exceeded its limit.")
    system_type = source.GetElement(system.GetTypeId())
    return {
        "system": dict(identity, name=original_name, system_type=route_element_identity(system_type),
                       classification=str(system_type.SystemClassification), roles=roles, members=member_rows),
        "proposed_name": name, "name_conflicts": sorted(collisions, key=lambda row: int(row["id"])),
    }


def host_box(transform, low, high):
    corners = [xyz(transform.OfPoint(DB.XYZ(*corner))) for corner in product(*zip(low, high))]
    axes = list(zip(*corners))
    return [min(axis) for axis in axes], [max(axis) for axis in axes]


def model_box(element):
    box = element.get_BoundingBox(None)
    if box is None:
        return None
    low, high = xyz(box.Min), xyz(box.Max)
    if any(first >= second for first, second in zip(low, high)):
        return None
    return low, high


def geometry_margins(config):
    if not isinstance(config, dict) or set(config) != {"side_ft", "above_ft"}:
        raise ReadError("Supply the reviewed side_ft and above_ft clearance distances.")
    if any(type(value) not in (int, float) or not 0 < value <= 20 for value in config.values()):
        raise ReadError("Each clearance distance must be more than 0 ft and at most 20 ft.")
    return dict((key, float(value)) for key, value in config.items())


def nearby(source, names, low, high, clock, visits):
    """Yield the instances of the categories whose model boxes intersect the box."""
    categories = List[DB.BuiltInCategory]()
    for name in names:
        categories.Add(getattr(DB.BuiltInCategory, name))
    outline = DB.Outline(DB.XYZ(*low), DB.XYZ(*high))
    with disposing(DB.FilteredElementCollector(source)) as collector:
        iterator = collector.WherePasses(DB.ElementMulticategoryFilter(categories)).WherePasses(
            DB.BoundingBoxIntersectsFilter(outline)).WhereElementIsNotElementType().GetElementIdIterator()
        while iterator.MoveNext():
            check_time(clock)
            visits[0] += 1
            if visits[0] > BOX_VISIT_LIMIT:
                raise ReadError("The clearance and host box scan exceeded its limit. Supply fewer element IDs.")
            yield source.GetElement(iterator.Current)


def attached_ids(element):
    """IDs of the family host and of the directly connected neighbours. They are not clearance obstacles."""
    found = set()
    family_host = getattr(element, "Host", None)
    if family_host is not None:
        found.add(family_host.Id.Value)
    manager = element.MEPModel.ConnectorManager  # None for a family without connectors.
    for connector in () if manager is None else manager.Connectors:
        if str(connector.ConnectorType) in ("Logical", "Reference") or not connector.IsConnected:
            continue
        for reference in connector.AllRefs:
            if str(reference.ConnectorType) not in ("Logical", "Reference"):
                found.add(reference.Owner.Id.Value)
    found.discard(element.Id.Value)
    return [str(key) for key in sorted(found)]


def add_box(boxes, element, transform, label, **extra):
    key = str(element.Id.Value)
    if key in boxes:
        return
    if len(boxes) == BOX_LIMIT:
        raise ReadError("The scope has more than 500 obstacle or host boxes. Supply fewer element IDs.")
    bounds = model_box(element)
    if bounds is None:
        raise ReadError("The box inventory is incomplete. A nearby element has no usable model box.")
    low, high = host_box(transform, *bounds)
    boxes[key] = dict(extra, id=key, category=label, min_ft=low, max_ft=high)


def read_geometry(source, rows, transform, margins, clock):
    """Add envelope boxes and centerlines to the rows. Return the obstacle and fire-rated host boxes.

    A row value of None means that Revit did not supply the geometry. The audit reports that check as
    unavailable, so it never reads as a clean result.
    """
    obstacle_names = [name for name, _ in CATEGORIES] + [ELECTRICAL[0]] + list(BUILDING_OBSTACLES)
    labels = dict((int(getattr(DB.BuiltInCategory, name)), label)
                  for name, label in CATEGORIES + (ELECTRICAL,))
    obstacles, hosts, visits = {}, {}, [0]
    for row in rows:
        check_time(clock)
        if row["category"] not in EQUIPMENT and row["category"] not in STRAIGHT_RUNS:
            continue
        element = source.GetElement(element_id(row["id"]))
        if row["category"] in EQUIPMENT:
            row["clearance_envelope"], row["clearance_exclude_ids"] = None, []
            bounds = read_value(lambda: model_box(element))
            attached = read_value(lambda: attached_ids(element))
            if bounds is None or attached is None:
                continue
            side, above = margins["side_ft"], margins["above_ft"]
            low = [bounds[0][0] - side, bounds[0][1] - side, bounds[0][2] + FLOOR_GAP_FT]
            high = [bounds[1][0] + side, bounds[1][1] + side, bounds[1][2] + above]
            if low[2] >= high[2]:
                continue
            envelope_low, envelope_high = host_box(transform, low, high)
            row["clearance_envelope"] = {"min_ft": envelope_low, "max_ft": envelope_high}
            row["clearance_exclude_ids"] = attached
            for other in nearby(source, obstacle_names, low, high, clock, visits):
                key = other.Id.Value
                if str(key) == row["id"] or str(key) in attached:
                    continue
                add_box(obstacles, other, transform,
                        labels.get(other.Category.Id.Value, str(other.Category.Name)[:80]))
        else:
            row["segment_ft"] = None
            curve = read_value(lambda: element.Location.Curve)
            if not isinstance(curve, DB.Line) or not curve.IsBound:
                continue
            ends = [curve.GetEndPoint(index) for index in (0, 1)]
            points = [xyz(point) for point in ends]
            row["segment_ft"] = [xyz(transform.OfPoint(point)) for point in ends]
            low = [min(axis) - FLOOR_GAP_FT for axis in zip(*points)]
            high = [max(axis) + FLOOR_GAP_FT for axis in zip(*points)]
            for name, label in PENETRATION_HOSTS:
                for other in nearby(source, [name], low, high, clock, visits):
                    # An unreadable rating stops the query. It must not read as unrated.
                    rating = fire_rating(source, other)
                    if rating:
                        add_box(hosts, other, transform, label, fire_rating=rating)
    return dict(margins, obstacles=[obstacles[key] for key in sorted(obstacles, key=int)],
                hosts=[hosts[key] for key in sorted(hosts, key=int)])


def fire_rating(source, element):
    for owner in (element, source.GetElement(element.GetTypeId())):
        if owner is None:
            continue
        parameter = owner.get_Parameter(DB.BuiltInParameter.FIRE_RATING)
        if parameter is not None and parameter.StorageType == DB.StorageType.String:
            value = parameter.AsString()
            if value and value.strip():
                return value.strip()[:80]
    return None


def run_query(host, request):
    clock = Stopwatch.StartNew()
    coverage = {"elements": 0, "connectors_visited": 0, "connectors_retained": 0}
    try:
        link_id, link_uid = request.get("link_instance_id"), request.get("link_instance_uid")
        source, transform, identity = resolve_source(host, link_id, link_uid)
        if request.get("describe") is True:
            return {"status": "ok", "source": identity}
        if request.get("source") != identity:
            raise ReadError("The source differs from the reviewed project or link.")
        if "repair_parameters" in request or "repair_system_name" in request:
            if "repair_parameters" in request:
                field, kind, read_repair = "repair_parameters", "mep-parameter-repair-evidence", read_repair_parameters
            else:
                field, kind, read_repair = "repair_system_name", "mep-system-name-repair-evidence", read_system_name_repair
            if set(request) != {"source", field}:
                raise ReadError("Use a separate host-project query for MEP repair.")
            repair_request = request[field]
            repair = read_repair(source, repair_request, clock)
            current_source, _, current_identity = resolve_source(host, None, None)
            if current_identity != identity or read_repair(current_source, repair_request, clock) != repair:
                raise ReadError("The repair scope or values changed while being read.")
            check_time(clock)
            payload = dict(repair, kind=kind, version=1, source=identity)
            encoded = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
            result = {"status": "ok", field + "_json": encoded}
            if len(encoded) > SNAPSHOT_LIMIT or len(json.dumps(result, ensure_ascii=True)) > ENVELOPE_LIMIT:
                raise ReadError("The repair evidence exceeded its encoded result limit.")
            return result
        if "route_trial_owners" in request:
            if link_id is not None or set(request) != {"source", "route_trial_owners"}:
                raise ReadError("Use a separate host-project query for route trial owners.")
            snapshot = read_route_trial_owners(source, transform, request["route_trial_owners"], clock, coverage)
            current_source, current_transform, current_identity = resolve_source(host, link_id, link_uid)
            if (current_identity != identity or read_route_trial_owners(
                    current_source, current_transform, request["route_trial_owners"], clock, coverage) != snapshot):
                raise ReadError("The route owner connections or systems changed while being read.")
            check_time(clock)
            payload = {"kind": "mep-route-trial-owners", "version": 1, "source": identity, "snapshot": snapshot}
            encoded = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
            result = {"status": "ok", "trial_owners_json": encoded}
            if len(encoded) > SNAPSHOT_LIMIT or len(json.dumps(result, ensure_ascii=True)) > ENVELOPE_LIMIT:
                raise ReadError("The route trial owner snapshot exceeded its size limit.")
            return result
        if "route_trial_types" in request:
            if link_id is not None or any(field in request for field in (
                    "route_elbow", "route_endpoints", "route_obstacles", "element_ids", "clearance")):
                raise ReadError("Use a separate host-project query for route trial types.")
            types = read_route_trial_types(source, request["route_trial_types"])
            current_source, _, current_identity = resolve_source(host, link_id, link_uid)
            if (current_identity != identity
                    or read_route_trial_types(current_source, request["route_trial_types"]) != types):
                raise ReadError("The route trial types changed while being read.")
            check_time(clock)
            payload = {"kind": "mep-route-trial-types", "version": 1, "source": identity, "types": types}
            return {"status": "ok", "trial_types_json": json.dumps(payload, ensure_ascii=True, allow_nan=False)}
        if "route_elbow" in request:
            if link_id is not None or any(field in request for field in (
                    "route_endpoints", "route_obstacles", "element_ids", "clearance")):
                raise ReadError("Use a separate host-project query for the route elbow preference.")
            fitting = read_route_elbow(source, request["route_elbow"])
            current_source, _, current_identity = resolve_source(host, link_id, link_uid)
            if current_identity != identity or read_route_elbow(current_source, request["route_elbow"]) != fitting:
                raise ReadError("The route fitting preference changed while being read.")
            check_time(clock)
            payload = {"kind": "mep-route-elbow", "version": 1, "source": identity, "fitting": fitting}
            return {"status": "ok", "elbow_json": json.dumps(payload, ensure_ascii=True, allow_nan=False)}
        if "route_endpoints" in request:
            if any(field in request for field in ("route_obstacles", "element_ids", "clearance")):
                raise ReadError("Use a separate query for route obstacles, endpoints and audit scope.")
            endpoints = read_route_endpoints(source, transform, request["route_endpoints"], clock, coverage)
            current_source, current_transform, current_identity = resolve_source(host, link_id, link_uid)
            if (current_identity != identity or read_route_endpoints(
                    current_source, current_transform, request["route_endpoints"], clock, coverage) != endpoints):
                raise ReadError("The source or connector endpoints changed while being read.")
            check_time(clock)
            payload = {"kind": "mep-route-endpoints", "version": 1, "source": identity, "endpoints": endpoints}
            return {"status": "ok", "endpoints_json": json.dumps(payload, ensure_ascii=True, allow_nan=False)}
        if "route_obstacles" in request:
            if "element_ids" in request or "clearance" in request:
                raise ReadError("Use a separate query for route obstacles, endpoints and audit scope.")
            obstacles = read_route_obstacles(source, transform, request["route_obstacles"], clock)
            current_source, current_transform, current_identity = resolve_source(host, link_id, link_uid)
            if (current_identity != identity or read_route_obstacles(
                    current_source, current_transform, request["route_obstacles"], clock) != obstacles):
                raise ReadError("The source or route obstacles changed while being read.")
            check_time(clock)
            payload = {"kind": "mep-route-obstacles", "version": 1, "source": identity, "obstacles": obstacles}
            return {"status": "ok", "obstacles_json": json.dumps(payload, ensure_ascii=True, allow_nan=False)}
        clearance = None
        if request.get("clearance") is not None:
            config = request["clearance"]
            absence = config["absent_value"]
            if type(absence) is not int or absence not in (0, 1):
                raise ReadError("A clearance check needs an explicit Yes/No absence value.")
            clearance = (Guid(config["guid"]), absence)
        margins, scope = None, CATEGORIES
        if request.get("geometry") is not None:
            margins, scope = geometry_margins(request["geometry"]), CATEGORIES + (ELECTRICAL,)
        categories = {getattr(DB.BuiltInCategory, name): label for name, label in scope}
        ids = collect_ids(source, request.get("element_ids"), categories, clock)
        names = {int(key): label for key, label in categories.items()}
        elements = []
        for identifier in ids:
            check_time(clock)
            elements.append(read_element(source, identifier, names, transform, clearance, clock, coverage))
            coverage["elements"] += 1
        geometry = None
        if margins is not None:
            geometry = read_geometry(source, elements, transform, margins, clock)
        if resolve_source(host, link_id, link_uid)[2] != identity:
            raise ReadError("The project, link instance or placement changed during the MEP query.")
        payload = {"kind": "mep-native-snapshot", "version": 1, "snapshot": {
            "status": "complete", "source": identity, "coverage": coverage,
            "revit_year": str(host.Application.VersionNumber), "elements": elements,
            "clearance": {"guid": str(clearance[0]), "absent_value": clearance[1]} if clearance else None,
        }}
        if geometry is not None:
            payload["snapshot"]["geometry"] = geometry
        encoded = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        result = {"status": "ok", "snapshot_json": encoded}
        if len(encoded) > SNAPSHOT_LIMIT or len(json.dumps(result, ensure_ascii=True)) > ENVELOPE_LIMIT:
            raise ReadError("The MEP snapshot exceeded its encoded result limit.")
        check_time(clock)
        return result
    except ReadError as error:
        return {"status": "incomplete", "message": str(error), "coverage": coverage}
    except Exception:
        return {"status": "incomplete", "message": "Revit could not read the MEP scope.", "coverage": coverage}


if "doc" in globals() and "inputs" in globals():
    result = run_query(doc, inputs)  # noqa: F821
