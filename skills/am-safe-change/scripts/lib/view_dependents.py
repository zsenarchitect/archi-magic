# -*- coding: utf-8 -*-
"""Pure planning for "delete a detail view without losing its marker use".

Deleting a section or detail view also deletes every marker that points to it.
The markers sit in other views (plans, sections). This module reads a
detail_read_references.py result (run it with inputs {"dependents_of": [<view id>]})
and does three jobs:

1. summarize_dependents(): the markers, viewports and callouts that depend on a view.
2. propose(): per marker, the two choices: point it to another view first, or
   delete the marker with the view.
3. plan_retarget_delete(): one change preview that points the markers to the
   target view first and deletes the view last. The plan is BLOCKED when the
   target view has no viewport on a sheet, because a marker that points to such
   a view shows -/--- and a plan filter can hide it.

The change preview comes from detail_marker_logic.plan_changes(), so the same
apply script (detail_apply_markers.py), compare step and delete approval apply.

Pure computation. Runs under CPython 3 and IronPython 2.7: no f-strings, no
type annotations. No Revit imports.
"""
import detail_marker_logic as dm

CALLOUT_CATEGORY = "Callouts"


def _int(value):
    return int(value) if value is not None else None


def summarize_dependents(read, view_id):
    """What depends on a view: markers, viewports, callouts and other dependents.

    Returns {"state", "view", "markers", "callouts", "viewports", "other"}.
    markers  : reference sections and elevations that point to the view
               ({"id", "kind", "host_view_id", "host_name"}).
    callouts : reference callouts that point to the view (same keys).
    viewports: the placed viewport and the hidden helper viewports
               ({"id", "placed", "sheet_number", "detail_number"}).
    other    : other elements that Revit deletes with the view (from "dependents").
    """
    view_id = int(view_id)
    views = dm.views_by_id(read)
    state = dm.removal_state(read, view_id)
    markers, callouts = [], []
    for ref in state["references"]:
        host = views.get(int(ref["host_view_id"]))
        row = {"id": int(ref["id"]), "kind": ref.get("kind"), "host_view_id": int(ref["host_view_id"]),
               "host_name": host.get("name") if host else str(ref["host_view_id"])}
        (callouts if ref.get("kind") == "callout" else markers).append(row)
    viewports = []
    view = state["view"]
    if view is not None:
        sheet = view.get("sheet")
        if sheet:
            viewports.append({"id": _int(sheet.get("viewport_id")), "placed": True,
                              "sheet_number": sheet.get("sheet_number"),
                              "detail_number": sheet.get("detail_number")})
        for vid in view.get("hidden_viewport_ids") or []:
            viewports.append({"id": int(vid), "placed": False, "sheet_number": None, "detail_number": None})
    known = set([view_id] + [m["id"] for m in markers + callouts] + [v["id"] for v in viewports])
    other = []
    for dep in (read.get("dependents") or {}).get(str(view_id)) or []:
        if int(dep["id"]) not in known:
            other.append({"id": int(dep["id"]), "category": dep.get("category") or dm.NO_CATEGORY,
                          "name": dep.get("name") or ""})
    return {"state": state["state"], "view": view, "markers": markers, "callouts": callouts,
            "viewports": viewports, "other": other,
            "has_dependents": (read.get("dependents") or {}).get(str(view_id)) is not None}


def candidate_targets(read, view_id):
    """Views a marker may point to: a section, detail or drafting view with a viewport on a sheet."""
    view_id = int(view_id)
    rows = []
    for view in read.get("views") or []:
        if int(view["id"]) == view_id or view.get("view_type") not in dm.SECTION_TARGETS or not view.get("sheet"):
            continue
        rows.append({"view_id": int(view["id"]), "name": view.get("name"),
                     "placement": dm.placement_text(view)})
    return rows


def propose(read, view_id):
    """The choices for each marker of a view that the user wants to delete.

    Returns {"summary", "candidates", "choices"}. Each choice is
    {"marker_id", "host_name", "options": ["retarget", "delete_marker"]}.
    A marker with no candidate view can only be deleted with the view, or the
    user places another view on a sheet first.
    """
    summary = summarize_dependents(read, view_id)
    candidates = candidate_targets(read, view_id)
    choices = []
    for marker in summary["markers"] + summary["callouts"]:
        options = (["retarget"] if candidates else []) + ["delete_marker"]
        choices.append({"marker_id": marker["id"], "host_name": marker["host_name"], "options": options})
    return {"summary": summary, "candidates": candidates, "choices": choices}


def plan_retarget_delete(read, view_id, target_id=None, delete_markers=None, title=None):
    """One change preview: point the markers to target_id, then delete the view.

    Every marker that points to the view and is not in delete_markers is pointed to
    target_id. The plan is BLOCKED when:
    - a marker needs a target and target_id is missing, or the target is the view itself;
    - the target view has no viewport on a sheet (the marker would show -/---);
    - detail_marker_logic.plan_changes() blocks it (for example the read has no dependents).
    With no marker to point, target_id is not needed.
    """
    view_id = int(view_id)
    delete_markers = [int(m) for m in delete_markers or []]
    summary = summarize_dependents(read, view_id)
    to_point = [m["id"] for m in summary["markers"] + summary["callouts"] if m["id"] not in delete_markers]
    extra = []
    if to_point and target_id is None:
        extra.append("%d marker(s) need a target view: %s. Give the view that shows the same detail, or "
                     "choose to delete them." % (len(to_point), ", ".join(str(m) for m in to_point)))
    target = dm.views_by_id(read).get(int(target_id)) if target_id is not None else None
    if to_point and target_id is not None:
        if int(target_id) == view_id:
            extra.append("The target view is the view that this change deletes.")
        elif target is None:
            extra.append("Target view %s is not in the read." % target_id)
        elif not target.get("sheet"):
            extra.append("%s has no viewport on a sheet. A marker that points to it shows -/---. Place the "
                         "view on a sheet first, or choose another target." % dm.view_label(target))
    retargets = [(m, int(target_id)) for m in to_point] if target_id is not None else []
    preview = dm.plan_changes(read, retargets, [], view_id, delete_markers,
                              title or "Point markers to another detail, then delete the view")
    for text in extra:
        preview["warnings"].append({"row": str(view_id), "text": text, "blocking": True})
    preview["blocked"] = any(w["blocking"] for w in preview["warnings"])
    return preview


def summary_text(summary, candidates=None):
    view = summary["view"]
    lines = ["View %s: %s (%s)." % (view.get("id") if view else "?", summary["state"], dm.placement_text(view))]
    if not summary["has_dependents"]:
        lines.append("The read has no dependents for this view. Read again with dependents_of.")
    for kind, rows in (("Marker", summary["markers"]), ("Callout", summary["callouts"])):
        for m in rows:
            lines.append("- %s %s in %s points to it." % (kind, m["id"], m["host_name"]))
    for v in summary["viewports"]:
        if v["placed"]:
            lines.append("- Viewport %s: Detail %s on sheet %s." % (v["id"], v["detail_number"] or "?",
                                                                    v["sheet_number"] or "?"))
        else:
            lines.append("- Hidden viewport %s on no sheet (Revit helper)." % v["id"])
    if summary["other"]:
        lines.append("- %d other element(s) go with the view." % len(summary["other"]))
    if candidates is not None:
        if candidates:
            lines.append("Views with a viewport on a sheet that a marker can point to:")
            for c in candidates:
                lines.append("  %s (%s), %s" % (c["name"], c["view_id"], c["placement"]))
        else:
            lines.append("No other detail has a viewport on a sheet. Place one first, or delete the markers.")
    return "\n".join(lines)
