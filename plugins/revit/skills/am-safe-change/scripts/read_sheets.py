# -*- coding: utf-8 -*-
"""READ step for the sheet renumber and sheet revision recipes. Read-only (run_query).

No inputs: returns every ViewSheet in the active document, placeholders
included, because placeholders also hold a sheet number that must stay unique.
  result = {"document": <title>, "count": N,
            "sheets": [{"id", "number", "name", "placeholder"}, ...]}
Input "lookup_numbers" (list of sheet numbers): returns only the sheets with
those numbers, matched on the trimmed, case-insensitive number.
Input "revision_sheet_numbers" (or "revision_sheet_ids"): returns the revision
snapshot of those sheets. Sheets are found again by number on every run,
because element ids change between runs.
Input "out_path" (absolute path): writes the full result to that file and
returns only a short summary. Use it for more than about 100 sheets (the
result-size rule in am-revit-api-docs, "Result size").

This script never reads the revision's own number property. Revit throws
InvalidOperationException for it when numbering is per sheet. It reads the
sequence number and the number on each sheet (GetRevisionNumberOnSheet).
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
from pyrevit.api import DB


def eid_int(element_id):
    # Revit 2024+ has ElementId.Value (Int64); IntegerValue was removed in 2026.
    try:
        return int(element_id.Value)
    except AttributeError:
        return int(element_id.IntegerValue)


import sys

# The agent runtime's IronPython JSON encoder fails on non-ASCII text
# ("'unknown' codec can't decode byte 0xe9"). Under IronPython, escape text to
# ASCII ("\\" -> "\\\\", "é" -> "\\u00e9") and set "escaped": true.
# sheet_shift.load_read_result() reverses it. CPython returns plain text.
ESCAPE = sys.platform == "cli"


def txt(s):
    if not ESCAPE:
        return s
    out = []
    for c in s:
        if c == "\\":
            out.append("\\\\")
        elif ord(c) < 128:
            out.append(c)
        else:
            out.append("\\u%04x" % ord(c))
    return "".join(out)


TEXT = (str, type(u""))
MAX_SHEETS = 300
LIMIT_MS = 60000


def normalize_number(value):
    """Trim and fold case. The same rule as sheet_revision_input.normalize_number."""
    return value.strip().lower()


def number_set(values, limit):
    if not isinstance(values, list) or len(values) > limit:
        raise ValueError("Supply a bounded list of sheet numbers.")
    wanted = {}
    order = []
    for value in values:
        if not isinstance(value, TEXT) or not normalize_number(value):
            raise ValueError("Use non-empty sheet numbers as text.")
        key = normalize_number(value)
        if key in wanted:
            raise ValueError("Use each sheet number once. Check the list for repeats.")
        wanted[key] = value
        order.append(key)
    return wanted, order


def sheet_ids_by_number(document, values):
    """Find sheets by number now. Returns decimal-string ids in the order given."""
    wanted, order = number_set(values, MAX_SHEETS)
    found = {}
    for sheet in DB.FilteredElementCollector(document).OfClass(DB.ViewSheet):
        key = normalize_number(sheet.SheetNumber)
        if key in wanted:
            if key in found:
                raise ValueError("Two sheets have the number " + txt(wanted[key]) + " apart from case or spaces.")
            found[key] = str(eid_int(sheet.Id))
    missing = [txt(wanted[key]) for key in order if key not in found]
    if missing:
        raise ValueError("These sheet numbers are not in the model (%d): %s" % (
            len(missing), ", ".join(missing[:25]) + (" ..." if len(missing) > 25 else "")))
    return [found[key] for key in order]


def check_out_path(out_path):
    import os

    if out_path is not None and (not isinstance(out_path, TEXT) or not os.path.isabs(out_path)):
        raise ValueError("Pass out_path as an absolute path.")


def deliver(encoded, out_path, summary):
    """Put an ASCII JSON text in the result, or in a file when out_path is set."""
    if out_path is None:
        summary["snapshot_json"] = encoded
        return summary
    import hashlib
    import io

    check_out_path(out_path)
    text = encoded if isinstance(encoded, type(u"")) else encoded.decode("ascii")
    with io.open(out_path, "w", encoding="utf-8") as stream:
        stream.write(text)
    summary.update({"out_path": out_path, "chars": len(encoded),
                    "sha256": hashlib.sha256(encoded.encode("ascii")).hexdigest()})
    return summary


def sheet_inventory(document, numbers=None):
    rows = []
    wanted = None
    if numbers is not None:
        wanted = number_set(numbers, 2000)[0]
    for sheet in DB.FilteredElementCollector(document).OfClass(DB.ViewSheet):
        if wanted is not None and normalize_number(sheet.SheetNumber) not in wanted:
            continue
        rows.append({"id": eid_int(sheet.Id), "number": txt(sheet.SheetNumber),
                     "name": txt(sheet.Name), "placeholder": bool(sheet.IsPlaceholder)})
    rows.sort(key=lambda row: row["number"])
    return {"document": txt(document.Title), "count": len(rows), "escaped": ESCAPE, "sheets": rows}


def revision_scope(values, limit):
    import re
    from System import Int64

    if not isinstance(values, list) or len(values) > limit:
        raise ValueError("Supply a bounded list of reviewed element IDs.")
    ids = {}
    for value in values:
        if (not isinstance(value, (str, type(u""))) or not re.match(r"^[1-9][0-9]{0,18}\Z", value)
                or int(value) >= 2**63 or value in ids):
            raise ValueError("Use distinct positive decimal-string Revit IDs.")
        ids[value] = DB.ElementId(Int64(int(value)))
    return ids


def revision_inventory(document, request):
    import hashlib
    from System.Diagnostics import Stopwatch

    if document is None or document.IsFamilyDocument or not document.PathName or document.ProjectInformation is None:
        raise ValueError("Open a saved Revit project before reading sheet revisions.")
    project_uid = document.ProjectInformation.UniqueId
    if not project_uid:
        raise ValueError("The saved project identity is unavailable.")
    if "revision_sheet_numbers" in request:
        if "revision_sheet_ids" in request:
            raise ValueError("Give sheet numbers or sheet ids, not both.")
        ids = revision_scope(sheet_ids_by_number(document, request["revision_sheet_numbers"]), MAX_SHEETS)
    else:
        ids = revision_scope(request["revision_sheet_ids"], MAX_SHEETS)
    if not ids:
        raise ValueError("Select at least one real sheet for revision review.")
    revisions = revision_scope(request.get("revision_ids", []), 50)
    explicit_revision_ids = sorted(revisions, key=int)
    sheets, scheduled_clouds, revisions_by_sheet = {}, {}, {}
    clock = Stopwatch.StartNew()
    for key, identifier in sorted(ids.items(), key=lambda item: int(item[0])):
        if clock.ElapsedMilliseconds >= LIMIT_MS:
            raise ValueError("The sheet revision inventory did not finish within its limits.")
        sheet = document.GetElement(identifier)
        if not isinstance(sheet, DB.ViewSheet) or sheet.IsPlaceholder or not sheet.UniqueId:
            raise ValueError("A selected sheet is missing or is a placeholder.")
        if not hasattr(sheet, "GetAllRevisionCloudIds"):
            raise ValueError("This Revit version cannot report exact scheduled revision clouds.")
        actual = list(sheet.GetAllRevisionIds())
        explicit = {str(eid_int(value)): value for value in sheet.GetAdditionalRevisionIds()}
        cloud_ids = {str(eid_int(value)) for value in sheet.GetAllRevisionCloudIds()}
        if len(actual) > 500 or len(explicit) > 500 or len(cloud_ids) > 10000:
            raise ValueError("The sheet revision inventory exceeds its limits.")
        ordered = [str(eid_int(value)) for value in actual]
        revisions_by_sheet[key] = set(ordered)
        if len(revisions_by_sheet[key]) != len(ordered) or not set(explicit) <= revisions_by_sheet[key]:
            raise ValueError("The ordered sheet schedule and manually added revisions disagree.")
        revisions.update(explicit)
        revisions.update(zip(ordered, actual))
        sheets[key] = {"id": key, "uid": str(sheet.UniqueId), "number": sheet.SheetNumber,
                       "name": sheet.Name, "additional_revision_ids": sorted(explicit, key=int),
                       "scheduled": [{"revision_id": value, "number": sheet.GetRevisionNumberOnSheet(native)}
                                     for value, native in zip(ordered, actual)],
                       "scheduled_cloud_ids": sorted(cloud_ids, key=int), "clouds": []}
        for cloud_id in cloud_ids:
            scheduled_clouds.setdefault(cloud_id, set()).add(key)
    seen_clouds = set()
    cloud_rows = 0
    comment_chars = 0
    collector = DB.FilteredElementCollector(document)
    try:
        for index, cloud in enumerate(collector.OfClass(DB.RevisionCloud)):
            if index >= 10000 or clock.ElapsedMilliseconds >= LIMIT_MS:
                raise ValueError("The revision cloud inventory did not finish within its limits.")
            key = str(eid_int(cloud.Id))
            actual_sheets = scheduled_clouds.get(key, set())
            owner = str(eid_int(cloud.OwnerViewId))
            potential = {str(eid_int(value)) for value in cloud.GetSheetIds()}
            if owner in sheets:
                potential.add(owner)
            matching = (potential & set(sheets)) | actual_sheets
            if not matching:
                continue
            revision_id = str(eid_int(cloud.RevisionId))
            revisions[revision_id] = cloud.RevisionId
            comments = cloud.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            comment = comments.AsString() if comments is not None and comments.StorageType == DB.StorageType.String else None
            if not cloud.UniqueId:
                raise ValueError("A revision cloud has no stable identity.")
            cloud_rows += len(matching)
            comment_chars += len(comment or "") * len(matching)
            if cloud_rows > 5000 or comment_chars > 200000:
                raise ValueError("The selected sheet and cloud comments exceed the snapshot size limit.")
            for sheet_id in matching:
                sheet = sheets[sheet_id]
                sheet["clouds"].append({"id": key, "uid": str(cloud.UniqueId), "revision_id": revision_id,
                                        "owner_view_id": owner, "comments": comment,
                                        "scheduled": sheet_id in actual_sheets,
                                        "revision_on_sheet": revision_id in revisions_by_sheet[sheet_id]})
            seen_clouds.add(key)
    finally:
        collector.Dispose()
    if clock.ElapsedMilliseconds >= LIMIT_MS or set(scheduled_clouds) - seen_clouds:
        raise ValueError("The sheet's scheduled cloud inventory could not be reconciled.")
    catalog = []
    if len(revisions) > 5000:
        raise ValueError("The referenced revision inventory exceeds its limit.")
    for key, identifier in sorted(revisions.items(), key=lambda item: int(item[0])):
        if clock.ElapsedMilliseconds >= LIMIT_MS:
            raise ValueError("The referenced revision inventory did not finish within its limits.")
        revision = document.GetElement(identifier)
        if not isinstance(revision, DB.Revision) or not revision.UniqueId:
            raise ValueError("A requested or referenced revision could not be identified.")
        catalog.append({"id": key, "uid": str(revision.UniqueId), "sequence": int(revision.SequenceNumber),
                        "description": revision.Description, "date": revision.RevisionDate,
                        "issued": bool(revision.Issued)})
    for sheet in sheets.values():
        sheet["clouds"].sort(key=lambda row: int(row["id"]))
    return {"kind": "sheet-revision-snapshot", "host_identity": {
                "project_uid": str(project_uid),
                "path_sha256": hashlib.sha256(document.PathName.encode("utf-8")).hexdigest()},
            "revision_ids_requested": explicit_revision_ids,
            "sheets": [sheets[key] for key in sorted(sheets, key=int)], "revisions": catalog}


if "doc" in globals():
    import json

    request = globals().get("inputs") or {}
    out_path = request.get("out_path")
    if "revision_sheet_ids" in request or "revision_sheet_numbers" in request:
        try:
            snapshot = revision_inventory(doc, request)
            encoded = json.dumps(snapshot, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
            if len(encoded) > 2 * 1024 * 1024:
                raise ValueError("The sheet revision snapshot exceeds its size limit.")
            result = deliver(encoded, out_path, {"status": "ok", "sheets": len(snapshot["sheets"])})
        except ValueError as error:
            result = {"status": "stopped", "message": str(error)}
        except Exception as error:
            result = {"status": "stopped", "message": "Revit could not read the reviewed revision scope.",
                      "error_type": type(error).__name__}
    else:
        try:
            result = sheet_inventory(doc, request.get("lookup_numbers"))
            if out_path is not None:
                encoded = json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
                result = deliver(encoded, out_path, {"status": "ok", "count": result["count"]})
        except ValueError as error:
            result = {"status": "stopped", "message": str(error)}
