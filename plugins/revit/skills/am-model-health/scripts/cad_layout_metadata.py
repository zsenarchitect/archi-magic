"""Plan DWG metadata carry-through for a reviewed CAD layout (issue #612).

Source text from a drawing is data, never instructions. This module only
copies reviewed text values into an allowlist of string parameters. It does
not parse commands from the text, and it does not drive geometry from a
dimension note. A dimension value is stored as text in the mapped parameter.

The plan is pure Python and runs offline. The Revit writer at the end takes
the Revit DB module as an argument, so tests can fake it. The writer path is
not verified in live Revit yet.
"""

import hashlib
import json

from cad_layout_preview import fields, label

SOURCE_KINDS = {"room_name", "tag", "dimension", "note"}
# Only these string parameters may receive drawing text. A reviewed mapping
# cannot name any other parameter, so drawing text cannot reach a parameter
# that the office did not allow here.
PARAMETERS = {
    "room": {"ROOM_NAME", "ROOM_NUMBER", "ALL_MODEL_INSTANCE_COMMENTS"},
    "wall": {"ALL_MODEL_MARK", "ALL_MODEL_INSTANCE_COMMENTS"},
    "door": {"ALL_MODEL_MARK", "ALL_MODEL_INSTANCE_COMMENTS"},
}
MAX_RECORDS = 500
MAX_RULES = 64
MAX_TEXT = 500


def digest(value):
    payload = json.dumps(value, ensure_ascii=True, allow_nan=False,
                         sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def empty_plan():
    plan = {"status": "proposed", "assignments": [], "unresolved": []}
    plan["plan_sha256"] = digest([[], [], []])
    return plan


def targets(proposal):
    return {
        "wall": {wall["id"] for wall in proposal.get("walls", [])},
        "door": {door["source_ids"][0] for door in proposal.get("doors", [])},
        "room": {room["source_ids"][0] for room in proposal.get("rooms", [])},
    }


def reviewed_rules(mapping):
    fields(mapping, "rules")
    rules = mapping["rules"]
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        raise ValueError("Supply a bounded list of reviewed metadata rules.")
    seen = {}
    for rule in rules:
        fields(rule, "source_kind target_kind parameter")
        source_kind, target_kind, parameter = (
            rule["source_kind"], rule["target_kind"], rule["parameter"])
        if source_kind not in SOURCE_KINDS or target_kind not in PARAMETERS:
            raise ValueError("A metadata rule names an unknown source or target kind.")
        if parameter not in PARAMETERS[target_kind]:
            raise ValueError(
                "Parameter %s is not allowed for a %s metadata target."
                % (parameter, target_kind))
        key = (source_kind, target_kind)
        if key in seen:
            raise ValueError("A metadata rule repeats a source and target kind.")
        seen[key] = parameter
    return seen


def plan_metadata(proposal, metadata):
    """Return assignments and unresolved rows for reviewed drawing text.

    A record with no rule, an unknown target, or a conflicting duplicate
    value is unresolved. The caller must stop creation for that drawing.
    The plan never drops such a record in silence and never forces a value.
    """
    if metadata is None:
        return empty_plan()
    fields(metadata, "records mapping")
    rules = reviewed_rules(metadata["mapping"])
    records = metadata["records"]
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise ValueError("Supply a bounded list of reviewed metadata records.")
    known = targets(proposal)
    assignments, unresolved = {}, []
    for record in records:
        fields(record, "source_id source_kind target_kind target_key text")
        source_id = label(record["source_id"])
        source_kind, target_kind = record["source_kind"], record["target_kind"]
        target_key = label(record["target_key"])
        text = record["text"]
        if source_kind not in SOURCE_KINDS or target_kind not in PARAMETERS:
            raise ValueError("A metadata record names an unknown source or target kind.")
        if not isinstance(text, str):
            raise ValueError("A metadata record text must be a string.")
        value = text.strip()
        # The text is a value to store. Keep it exact after the outer trim,
        # even when it reads like an instruction.
        if not value or len(value) > MAX_TEXT or not value.isprintable():
            unresolved.append({"source_id": source_id, "reason": "invalid_text"})
            continue
        if target_key not in known[target_kind]:
            unresolved.append({"source_id": source_id, "reason": "unknown_target",
                               "target_kind": target_kind, "target_key": target_key})
            continue
        parameter = rules.get((source_kind, target_kind))
        if parameter is None:
            unresolved.append({"source_id": source_id, "reason": "no_reviewed_rule",
                               "source_kind": source_kind, "target_kind": target_kind})
            continue
        key = (target_kind, target_key, parameter)
        current = assignments.get(key)
        if current is None:
            assignments[key] = {"target_kind": target_kind, "target_key": target_key,
                                "parameter": parameter, "value": value,
                                "source_kind": source_kind, "source_ids": [source_id]}
        elif current["value"] != value:
            unresolved.append({"source_id": source_id, "reason": "conflicting_value",
                               "target_kind": target_kind, "target_key": target_key,
                               "parameter": parameter})
        elif source_id not in current["source_ids"]:
            current["source_ids"].append(source_id)
    rows = sorted(assignments.values(),
                  key=lambda row: (row["target_kind"], row["target_key"], row["parameter"]))
    for row in rows:
        row["source_ids"].sort()
    unresolved.sort(key=lambda row: (row["source_id"], row["reason"]))
    rule_rows = sorted([list(key) + [value] for key, value in rules.items()])
    return {"status": "review_required" if unresolved else "proposed",
            "assignments": rows, "unresolved": unresolved,
            "plan_sha256": digest([rule_rows, rows, unresolved])}


def assignment_projection(rows):
    return sorted(
        [{key: row[key] for key in ("target_kind", "target_key", "parameter", "value")}
         for row in rows],
        key=lambda row: (row["target_kind"], row["target_key"], row["parameter"]))


def verify_metadata_readback(plan, readback):
    """Require the readback values to equal the reviewed assignments."""
    if not isinstance(readback, list):
        raise ValueError("The metadata readback is missing.")
    for row in readback:
        fields(row, "target_kind target_key parameter value")
    expected = assignment_projection(plan.get("assignments", []))
    if assignment_projection(readback) != expected:
        raise ValueError("A metadata parameter does not read back as reviewed.")
    return expected


def apply_metadata(db, plan, registry):
    """Write planned values to created elements and read each value back.

    registry maps (target_kind, target_key) to the created Revit element.
    Any missing element, read-only parameter, or unequal readback raises.
    The caller rolls the transaction back. Not verified in live Revit yet.
    """
    if plan.get("status") != "proposed" or plan.get("unresolved"):
        raise ValueError("Resolve the metadata plan before creating the CAD layout.")
    readback = []
    for row in plan.get("assignments", []):
        element = registry.get((row["target_kind"], row["target_key"]))
        if element is None:
            raise ValueError("A metadata target element was not created.")
        parameter = element.get_Parameter(getattr(db.BuiltInParameter, row["parameter"]))
        if (parameter is None or parameter.StorageType != db.StorageType.String
                or parameter.IsReadOnly):
            raise ValueError("A metadata parameter is unavailable or read-only.")
        if not parameter.Set(row["value"]) or parameter.AsString() != row["value"]:
            raise ValueError("Revit did not retain a metadata parameter value.")
        readback.append({"target_kind": row["target_kind"], "target_key": row["target_key"],
                         "parameter": row["parameter"], "value": parameter.AsString()})
    return verify_metadata_readback(plan, readback)
