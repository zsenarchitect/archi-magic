"""EXECUTE step for room interior elevations and sections (issue #160).

Run it with the CPython bridge, like probe_room_views.py. It keeps the views; the probe rolls them back.

inputs: {"room_views": {...}, "room_view_preflight": {...}, "approved_proposal_sha256": "<64 hex>",
         "settings": {"scale": 48, "far_clip_mode": 1}}
    room_views, room_view_preflight = the same objects that room_views_preview.py and
        read_room_finish_boundaries.py use (snapshot_json, proposal_json, proposal_sha256).
    approved_proposal_sha256 = the proposal digest the user approved.
    settings = view scale (1 to 24000) and far clip mode (1 or 2) for all new views.

Steps:
    1. Read the rooms again (read_room_finish_boundaries.native_preflight). The room, its UniqueId, host
       plan, level, phase, view types, view templates and every used view name must be as in the preview.
       A name now used by any view stops the run with no change.
    2. In ONE transaction (inside a transaction group), for each reviewed view: make the elevation marker and
       elevation (or the section), set the view template, the name, the crop box (the room side plus the
       padding of the preview), the far clip, the scale and the phase.
    3. After the commit, measure each view: name, type, template, direction, crop, far clip, marker slot.
       Revit must report the new views and markers as added (it may add its own helper elements), nothing modified, nothing deleted.
    4. Any difference: the group rolls back and the script raises. No difference: one undo step.

result = {"status": "applied", "views": [{"name", "view": {"id", "uid"}, "kind", "room_id", ...}], "added_ids": [...]}
"""
import json

from pyrevit.api import DB

import apply_guard as guard
import probe_room_views as probe
import read_room_finish_boundaries as reader
import view_side_elements as side

TRANSACTION = "Agent: Room interior views"
KEYS = {"room_views", "room_view_preflight", "approved_proposal_sha256", "settings"}


def check_inputs(document, args):
    if not isinstance(args, dict) or set(args) != KEYS:
        raise ValueError("inputs needs room_views, room_view_preflight, approved_proposal_sha256 and settings.")
    if document is None or document.IsFamilyDocument or document.IsReadOnly:
        raise ValueError("Open a writable project.")
    preflight = args["room_view_preflight"]
    if not isinstance(preflight, dict) or args["approved_proposal_sha256"] != preflight.get("proposal_sha256"):
        raise ValueError("Approve the exact room view proposal digest before the change.")
    settings = args["settings"]
    scale = settings.get("scale") if isinstance(settings, dict) else None
    clip = settings.get("far_clip_mode") if isinstance(settings, dict) else None
    if type(scale) is not int or not 1 <= scale <= 24000 or type(clip) is not int or clip not in (1, 2):
        raise ValueError("settings needs an integer scale (1 to 24000) and far_clip_mode 1 or 2.")
    return scale, clip


def apply_change(document, args):
    scale, clip_mode = check_inputs(document, args)
    preflight = args["room_view_preflight"]
    held = {}

    def recheck():
        try:
            reader.native_preflight(document, args["room_views"], preflight)
            held["snapshot"] = json.loads(preflight["snapshot_json"])
            held["views"] = json.loads(preflight["proposal_json"])["views"]
        except (ValueError, KeyError, TypeError) as error:
            return ["The rooms, views or names no longer match the reviewed preview: %s" % error]
        return []

    def apply():
        rooms = dict((item["id"], item) for item in held["snapshot"]["rooms"])
        additions = set()
        created = []
        for spec in held["views"]:
            source = rooms[spec["room_id"]]
            host, room, phase = [probe.resolve(document, item) for item in
                                 (source["host_plan"], source, source["phase"])]
            template = probe.resolve(document, spec["template"])
            view, marker, slot = probe.create_view(document, spec, host, room, scale, additions)
            probe.configure_view(document, view, spec, template, scale, phase, clip_mode)
            created.append((view, marker, slot, spec, room, template, scale, phase, clip_mode, host))
        held["additions"] = additions
        held["created"] = created
        return created

    def verify(created):
        problems = []
        measured = []
        for item in created:
            try:
                measured.append(probe.verify_view(*item))
            except ValueError as error:
                problems.append("%s: %s" % (item[3]["name"], error))
        held["measured"] = measured
        return problems

    def effects():
        # Revit adds helper elements for each elevation. Seen live on Revit 2026 for one elevation: 8 extra
        # (no category x2, Views, Sun Path x2, Viewports, Work Plane Grid, and one more no-category element).
        # The new views and markers must be in the added ids. Each extra must pass the shared
        # allow-list in view_side_elements.py (#593), with its per-view bound. Nothing may be
        # modified or deleted.
        view_ids = set(str(int(getattr(item[0], "Id", item[0]).Value)) for item in held["created"])

        def describe(item):
            from System import Int64
            element = document.GetElement(DB.ElementId(Int64(int(item))))
            if element is None:
                return None
            category = element.Category
            owner = element.OwnerViewId
            fact = {"class": element.GetType().FullName,
                    "category_id": None if category is None else str(int(category.Id.Value)),
                    "owner_id": "-1" if owner is None else str(int(owner.Value))}
            if isinstance(element, DB.Viewport):
                fact["sheet_id"] = str(int(element.SheetId.Value))
            return fact

        def category_ids():
            ids = {}
            for row in side.CATEGORIES:
                for name in row["built_in"]:
                    if hasattr(DB.BuiltInCategory, name):
                        ids[row["name"]] = str(int(getattr(DB.BuiltInCategory, name)))
                        break
            return ids

        return {"added_includes": held["additions"], "modified": set(), "deleted": set(),
                "added_extra_check": lambda extras: (side.problems(
                    extras, describe, view_ids, allow_categories=("Views",),
                    category_ids=category_ids()) if extras else [])}

    outcome = guard.run_group(document, DB, TRANSACTION, recheck, apply, verify, effects,
                              exact=("modified", "deleted"))
    guard.raise_unless_applied(outcome)
    return {"status": "applied", "views": held["measured"], "added_ids": sorted(held["additions"], key=int)}


if "doc" in globals() and "inputs" in globals():
    result = apply_change(doc, inputs)  # noqa: F821
