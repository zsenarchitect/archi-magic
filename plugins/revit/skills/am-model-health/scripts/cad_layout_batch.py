"""Batch plan and report for CAD layout conversion (issue #612).

A batch is a sequence of single-drawing runs. Each drawing keeps its own
preview, clean scan, rollback probe, and Keep/Discard decision in Revit.
This module never creates elements. It classifies each preview, decides
the next action for each drawing, and records the per-drawing result.

A dirty or ambiguous drawing creates nothing. It blocks the clean drawings
only when the user did not choose to continue. No action here forces
creation, and no batch action weakens a single-drawing gate.

The command line form prints the plan only. It creates nothing:

    python scripts/cad_layout_batch.py batch.json

The batch file holds continue_on_dirty and drawings. Each drawing holds
drawing_id, the preview object from preview_json, and a decision of keep,
discard, or pending. Keep means the drawing may run the single-drawing
Keep/Discard step. It does not mean the user kept the result.
"""

import argparse
import json
import re
import sys

from cad_layout_metadata import digest
from cad_layout_preview import fields, label, read_input

CLEAN_SCAN = {
    "provenance": "no_tags",
    "existing_model_scan": "none_found",
    "wall_collision_scan": "none_measured",
    "existing_room_boundaries": "none_found",
}
DECISIONS = {"keep", "discard", "pending"}
MAX_DRAWINGS = 32
TAG_KINDS = {"wall", "door", "room", "separator"}
LAYER_ROLES = {"walls", "doors", "room_layers"}


def is_digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def build_tag_payload(manifest, piece_key, element_uid, observed_sha256=None):
    """Build one ArchiMagicCadLayoutV1 provenance tag payload.

    observed_sha256 binds the created element to the reviewed piece. The
    geometry readback itself is the measurements check in the probe and
    Keep runs. The tag records which element that check covered.
    """
    piece = manifest["pieces"].get(piece_key)
    if piece is None:
        raise ValueError("The provenance piece is not in the placement manifest.")
    label(element_uid)
    if observed_sha256 is None:
        observed_sha256 = digest([piece_key, element_uid, piece["expected_sha256"]])
    tag = {"scope": manifest["scope"], "lineage_sha256": manifest["lineage_sha256"],
           "plan_sha256": manifest["plan_sha256"], "piece_key": piece_key,
           "kind": piece["kind"], "element_uid": element_uid,
           "expected_sha256": piece["expected_sha256"],
           "observed_sha256": observed_sha256}
    payload = json.dumps(tag, ensure_ascii=True, allow_nan=False,
                         sort_keys=True, separators=(",", ":"))
    parse_tag_payload(payload)
    return payload


def parse_tag_payload(payload):
    def unique(pairs):
        record = dict(pairs)
        if len(record) != len(pairs):
            raise ValueError("duplicate_provenance_field")
        return record

    tag = json.loads(payload, object_pairs_hook=unique)
    fields(tag, "scope lineage_sha256 plan_sha256 piece_key kind element_uid "
                "expected_sha256 observed_sha256")
    scope = fields(tag["scope"], "project_uid link_uid level_uid layers")
    for key in ("project_uid", "link_uid", "level_uid"):
        label(scope[key])
    label(tag["element_uid"])
    layers = scope["layers"]
    if (not isinstance(layers, dict) or not 1 <= len(layers) <= 128
            or any(not is_digest(key) or role not in LAYER_ROLES
                   for key, role in layers.items())
            or tag["kind"] not in TAG_KINDS
            or any(not is_digest(tag[key]) for key in (
                "lineage_sha256", "plan_sha256", "piece_key",
                "expected_sha256", "observed_sha256"))
            or tag["lineage_sha256"] != digest(scope)):
        raise ValueError("invalid_provenance_tag")
    return tag


def _own_only(preview, own_ids):
    """True when every scan hit is one of the tagged own elements."""
    scan = preview.get("existing_model_scan") or {}
    if scan.get("unavailable"):
        return False
    if any(row.get("id") not in own_ids for row in scan.get("candidates", [])):
        return False
    collision = preview.get("wall_collision_scan") or {}
    for name in ("measured", "unresolved"):
        if any(row.get("id") not in own_ids for row in collision.get(name, [])):
            return False
    boundaries = preview.get("existing_room_boundaries") or {}
    if boundaries.get("unresolved"):
        return False
    for room in boundaries.get("rooms", []):
        if room.get("id") not in own_ids:
            return False
        for source in room.get("boundary_sources", []):
            # A linked boundary source has a linked element id. It is not
            # an own element, even when the host link id matches a tag.
            if not source or source[0] not in own_ids or (len(source) > 2 and source[2]):
                return False
    return True


def classify_preview(preview):
    """Classify one preview as ready, dirty, or already_created.

    already_created means the provenance tags match every planned piece
    and every scan hit is a tagged own element. Geometry and metadata
    readback of those elements is still owed, so the state name in a
    report must not claim more than recognition.
    """
    if not isinstance(preview, dict):
        return {"state": "dirty", "reasons": ["preview_missing"], "own_element_ids": []}
    reasons = []
    if preview.get("status") != "proposed":
        reasons.append("preview_status:%s" % preview.get("status"))
    proposal = preview.get("proposal") or {}
    if proposal.get("unresolved"):
        reasons.append("proposal_unresolved")
    metadata = preview.get("metadata") or {}
    if metadata.get("status") not in (None, "proposed") or metadata.get("unresolved"):
        reasons.append("metadata_review_required")
    provenance = preview.get("provenance") or {}
    manifest = preview.get("placement_manifest") or {}
    pieces = manifest.get("pieces") or {}
    matches = provenance.get("matches") or {}
    own_ids = sorted({row.get("id") for row in matches.values() if row.get("id")})
    if (not reasons and provenance.get("status") == "matching_tags_pending_readback"
            and pieces and set(matches) == set(pieces)
            and len(own_ids) == len(matches)
            and not provenance.get("conflicts")
            and not provenance.get("missing_piece_keys")
            and _own_only(preview, set(own_ids))):
        return {"state": "already_created", "reasons": [], "own_element_ids": own_ids}
    for key, clean in CLEAN_SCAN.items():
        status = (preview.get(key) or {}).get("status")
        if status != clean:
            reasons.append("%s:%s" % (key, status))
    if reasons:
        return {"state": "dirty", "reasons": reasons, "own_element_ids": own_ids}
    return {"state": "ready", "reasons": [], "own_element_ids": []}


def plan_batch(batch):
    """Validate a batch and return the per-drawing action plan."""
    fields(batch, "continue_on_dirty drawings")
    if type(batch["continue_on_dirty"]) is not bool:
        raise ValueError("Choose whether a dirty drawing blocks the batch.")
    drawings = batch["drawings"]
    if not isinstance(drawings, list) or not 1 <= len(drawings) <= MAX_DRAWINGS:
        raise ValueError("Supply between 1 and %d drawings in one batch." % MAX_DRAWINGS)
    seen_ids, seen_previews, seen_plans = set(), set(), set()
    rows = []
    for drawing in drawings:
        fields(drawing, "drawing_id preview decision")
        drawing_id = label(drawing["drawing_id"])
        if drawing_id in seen_ids:
            raise ValueError("A drawing appears more than once in the batch.")
        seen_ids.add(drawing_id)
        if drawing["decision"] not in DECISIONS:
            raise ValueError("Each drawing needs a keep, discard, or pending decision.")
        preview = drawing["preview"]
        preview_digest = digest(preview)
        if preview_digest in seen_previews:
            raise ValueError("The same preview appears more than once in the batch.")
        seen_previews.add(preview_digest)
        manifest = (preview or {}).get("placement_manifest") or {}
        plan_key = (manifest.get("lineage_sha256"), manifest.get("plan_sha256"))
        if all(plan_key):
            if plan_key in seen_plans:
                raise ValueError("The same placement plan appears more than once in the batch.")
            seen_plans.add(plan_key)
        rows.append({"drawing_id": drawing_id, "preview_digest": preview_digest,
                     "decision": drawing["decision"], **classify_preview(preview)})
    stopped = False
    for row in rows:
        if stopped:
            row["action"] = "not_attempted"
            continue
        if row["state"] == "already_created":
            row["action"] = "already_created"
        elif row["state"] == "dirty":
            if batch["continue_on_dirty"]:
                row["action"] = "skip_dirty"
            else:
                row["action"] = "stop_dirty"
                stopped = True
        elif row["decision"] == "keep":
            row["action"] = "create"
        elif row["decision"] == "discard":
            row["action"] = "discard"
        else:
            row["action"] = "awaiting_decision"
            stopped = True
    return {"continue_on_dirty": batch["continue_on_dirty"], "drawings": rows}


def run_batch(batch, apply_one):
    """Run create actions in order through the single-drawing step.

    apply_one(drawing) runs one drawing only. It returns a dict with a
    status of kept, discarded, or awaiting_bridge_decision. A kept result
    holds created_element_ids. This function never calls apply_one for a
    dirty, discarded, pending, or already created drawing. An awaiting
    bridge decision stops the sequence, because Revit holds one prompt.
    """
    plan = plan_batch(batch)
    by_id = {drawing["drawing_id"]: drawing for drawing in batch["drawings"]}
    stopped = False
    for row in plan["drawings"]:
        row["outcome"] = None
        row["created_element_ids"] = []
        if stopped:
            if row["action"] != "not_attempted":
                row["action"] = "not_attempted"
            row["outcome"] = "not_attempted"
            continue
        action = row["action"]
        if action in ("skip_dirty", "stop_dirty", "discard", "already_created",
                      "awaiting_decision", "not_attempted"):
            row["outcome"] = action
            if action in ("stop_dirty", "awaiting_decision"):
                stopped = True
            continue
        try:
            result = apply_one(by_id[row["drawing_id"]])
        except Exception as error:
            row["outcome"] = "failed"
            row["error_type"] = type(error).__name__
            if type(error) is ValueError:
                row["error"] = str(error)
            if not plan["continue_on_dirty"]:
                stopped = True
            continue
        status = (result or {}).get("status")
        if status == "awaiting_bridge_decision":
            row["outcome"] = "awaiting_keep_discard"
            row["created_element_ids"] = list(result.get("created_element_ids") or [])
            stopped = True
        elif status == "kept":
            row["outcome"] = "kept"
            row["created_element_ids"] = list(result.get("created_element_ids") or [])
            if not row["created_element_ids"]:
                row["outcome"] = "failed"
                row["error"] = "A kept result must name the created elements."
                if not plan["continue_on_dirty"]:
                    stopped = True
        elif status == "discarded":
            row["outcome"] = "discarded"
        else:
            row["outcome"] = "failed"
            row["error"] = "The single-drawing step returned an unknown status."
            if not plan["continue_on_dirty"]:
                stopped = True
    outcomes = [row["outcome"] for row in plan["drawings"]]
    summary = {name: outcomes.count(name) for name in sorted(set(outcomes))}
    if any(name in outcomes for name in ("awaiting_keep_discard", "awaiting_decision")):
        status = "awaiting_decision"
    elif any(name in outcomes for name in ("stop_dirty", "not_attempted")):
        status = "stopped"
    elif any(name in outcomes for name in ("skip_dirty", "failed")):
        status = "partial"
    else:
        status = "complete"
    return {"status": status, "continue_on_dirty": plan["continue_on_dirty"],
            "drawings": plan["drawings"], "summary": summary}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Print a CAD batch plan. Creates nothing.")
    parser.add_argument("batch")
    args = parser.parse_args(argv)
    try:
        batch, _ = read_input(args.batch)
        plan = plan_batch(batch)
        sys.stdout.write(json.dumps(plan, indent=2, ensure_ascii=True) + "\n")
        blocked = {"skip_dirty", "stop_dirty", "awaiting_decision", "not_attempted"}
        return 1 if any(row["action"] in blocked for row in plan["drawings"]) else 0
    except (OSError, ValueError, TypeError, OverflowError, RecursionError) as exc:
        print("CAD batch plan failed: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
