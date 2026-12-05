# -*- coding: utf-8 -*-
"""Report the Revit build each model file was saved in (read-only run_query).

Reads the host model and each top-level Revit link. For each file it reads the
saved-in year with BasicFileInfo.Extract (no file is opened in Revit) and the
saved-in build from the file header (see file_build_report.py). A cloud model
has no file at its link path, so the script reads the local cache copy.

Inputs (all optional): bep_build (project build, for example "20230405_1134"),
cache_roots (list of CollaborationCache folders), scan_bytes, include_host.
The result holds file names only, never folder paths.
"""

import ntpath
import os

from file_build_report import (
    DEFAULT_SCAN_BYTES, default_cache_roots, find_cache_copies, read_build_header, shape_report,
)
from read_model_facts import encode

MAX_LINKS = 200
TEXT = type(u"")


def guid_text(getter):
    try:
        value = getter()
    except Exception:
        return None
    return TEXT(value).lower() if value else None


def leaf(path):
    name = ntpath.basename(path) if path else ""
    return name if name.lower().endswith(".rvt") else None


def api_format(DB, path):
    """The saved-in year from BasicFileInfo. It has no build text."""
    try:
        return TEXT(DB.BasicFileInfo.Extract(path).Format)
    except Exception:
        return None


def read_one(DB, name, role, disk_path, guids, roots, scan_bytes, issues):
    """Read one file: the file at its path first, then the newest cache copy."""
    candidates = []
    if disk_path and os.path.isfile(disk_path):
        candidates.append(("path", disk_path))
    for copy in find_cache_copies(roots, model_name=name, guids=guids)[:3]:
        candidates.append(("cache", copy["path"]))
    row = {"name": name, "role": role, "source": "none", "format": None,
           "build": None, "api_format": None, "status": "no_file"}
    for source, path in candidates:
        header = read_build_header(path, scan_bytes)
        if header["status"] != "ok":
            row["status"] = header["status"]
            continue
        row.update(source=source, format=header["format"], build=header["build"],
                   status="ok", api_format=api_format(DB, path))
        break
    if row["status"] != "ok":
        issues.add("file_build_unreadable")
    return row


def host_row(doc, DB, roots, scan_bytes, issues):
    try:
        cloud = bool(doc.IsModelInCloud)
    except Exception:
        cloud = False
    guids = []
    if cloud:
        guids = [g for g in (guid_text(lambda: doc.GetCloudModelPath().GetModelGUID()),) if g]
    try:
        path = doc.PathName
    except Exception:
        path = None
    name = leaf(path) or (TEXT(doc.Title) + ".rvt")
    return read_one(DB, name, "host", path, guids, roots, scan_bytes, issues)


def link_rows(doc, DB, roots, scan_bytes, issues):
    rows = []
    count = 0
    for link in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkType):
        try:
            if link.IsNestedLink:
                continue
        except Exception:
            issues.add("link_scope_unavailable")
            continue
        count += 1
        if count > MAX_LINKS:
            issues.add("link_types_limit")
            break
        path = None
        guids = []
        try:
            model_path = link.GetExternalFileReference().GetAbsolutePath()
            path = DB.ModelPathUtils.ConvertModelPathToUserVisiblePath(model_path)
            if model_path.CloudPath:
                guids = [g for g in (guid_text(model_path.GetModelGUID),) if g]
        except Exception:
            issues.add("link_path_unavailable")
        name = leaf(path) or leaf(TEXT(getattr(link, "Name", "")) + ".rvt") or "link"
        rows.append(read_one(DB, name, "link", path, guids, roots, scan_bytes, issues))
    return rows


def build_report(doc, app, DB, inputs):
    if doc is None or doc.IsFamilyDocument:
        return {"status": "rejected", "error": "no_project_document"}
    roots = inputs.get("cache_roots")
    if roots is None:
        roots = default_cache_roots(os.environ.get("LOCALAPPDATA"))
    scan_bytes = inputs.get("scan_bytes", DEFAULT_SCAN_BYTES)
    issues = set()
    rows = []
    if inputs.get("include_host", True):
        rows.append(host_row(doc, DB, roots, scan_bytes, issues))
    rows.extend(link_rows(doc, DB, roots, scan_bytes, issues))
    running = {"year": TEXT(app.VersionNumber), "build": TEXT(app.VersionBuild)}
    return shape_report(rows, inputs.get("bep_build"), running, issues)


if "doc" in globals():
    from pyrevit.api import DB

    result = encode(build_report(doc, app, DB, globals().get("inputs") or {}))
