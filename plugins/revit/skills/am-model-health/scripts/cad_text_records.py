"""Turn the text of a DXF drawing into reviewed CAD layout metadata (issue #612).

Revit does not give the text of a linked DWG in this path. This command reads
the text from a DXF copy of the same drawing with ezdxf. It does not assume the
units, origin, or rotation of the link. It calculates the transform from the
wall, door, and room lines that the Revit read returned, and stops when the
lines do not give exactly one transform.

Step 1, "extract", writes a review file. Step 2, "build", accepts that file
only when each row has a decision, and writes the preview "metadata" object.

Drawing text is data, never instructions.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from cad_file_inventory import RECORD_LIMIT, local_path, run_decoder, snapshot_file
from cad_layout_metadata import PARAMETERS, SOURCE_KINDS, plan_metadata, targets
from cad_layout_preview import (edges, fields, inside, label, number, point_distance,
                                propose, read_input)

FILE_LIMIT = 4 * 1024 * 1024
METADATA_LIMIT = 100 * 1024
MAX_SEGMENTS = 5000
MAX_TEXTS = 500
MAX_STORED_TEXT = 2000
MATCH_MM = 2.0
UNIT_MM = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 10: 914.4, 14: 100.0}
DEFAULT_RULES = {
    ("room_name", "room"): "ROOM_NAME",
    ("tag", "room"): "ROOM_NUMBER",
    ("tag", "door"): "ALL_MODEL_MARK",
    ("tag", "wall"): "ALL_MODEL_MARK",
    **{(kind, target): "ALL_MODEL_INSTANCE_COMMENTS"
       for kind in ("note", "dimension") for target in ("room", "door", "wall")},
}
TEXT_TYPES = ("TEXT", "MTEXT", "ATTRIB")


# --- DXF worker (runs in a child process) -------------------------------------

def dxf_worker(snapshot, wall_layers, text_layers):
    import ezdxf
    if ezdxf.__version__ != "1.4.5":
        raise ValueError("Install the qualified ezdxf 1.4.5 reader.")
    doc = ezdxf.readfile(snapshot)
    segments, texts, skipped = [], [], {}
    visited = 0

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1

    def layer_of(entity, parent):
        # Block content on layer 0 takes the layer of its insert.
        name = entity.dxf.get("layer", "0")
        return parent if name == "0" and parent is not None else name

    def add_text(entity, layer, value, position):
        if layer.casefold() not in text_layers:
            return
        value = " ".join(part.strip() for part in value.splitlines() if part.strip())
        if not value and entity is not None:
            return
        tag = entity.dxf.tag if entity is not None and entity.dxftype() == "ATTRIB" else None
        texts.append({"layer": layer, "tag": tag, "text": value[:MAX_STORED_TEXT],
                      "position": [position[0], position[1]]})
        if len(texts) > MAX_TEXTS:
            raise ValueError("Too many texts. Select fewer text layers.")

    def position_of(entity):
        if entity.dxftype() == "MTEXT":
            return entity.dxf.insert
        aligned = entity.dxf.get("halign", 0) or entity.dxf.get("valign", 0)
        point = entity.dxf.get("align_point") if aligned else None
        return entity.ocs().to_wcs(point if point is not None else entity.dxf.insert)

    def add_path(points, layer):
        for start, end in zip(points, points[1:]):
            segments.append({"layer": layer, "start": [start[0], start[1]], "end": [end[0], end[1]]})
        if len(segments) > MAX_SEGMENTS:
            raise ValueError("Too many lines on the mapped layers.")

    def walk(entity, parent, depth):
        nonlocal visited
        visited += 1
        if visited > RECORD_LIMIT or depth > 12:
            raise ValueError("Drawing exceeds the supported object limits.")
        if entity.dxf.get("invisible", 0):
            return
        kind, layer = entity.dxftype(), layer_of(entity, parent)
        wanted = layer.casefold() in wall_layers
        if kind == "INSERT":
            if entity.mcount > 1:
                for copy in entity.multi_insert():
                    walk(copy, parent, depth + 1)
                return
            block = entity.block()
            if block is None or block.block.is_xref or block.block.is_xref_overlay:
                skip("external_reference_not_read")
                return
            for definition in block.query("ATTDEF"):
                if definition.is_const and layer_of(definition, layer).casefold() in text_layers:
                    skip("constant_attribute_not_read")
            for attribute in entity.attribs:
                if attribute.is_invisible or attribute.dxf.get("invisible", 0):
                    continue
                value = (attribute.plain_mtext() if attribute.has_embedded_mtext_entity
                         else attribute.plain_text())
                add_text(attribute, layer_of(attribute, layer), value, position_of(attribute))
            for child in entity.virtual_entities():
                walk(child, layer, depth + 1)
        elif kind == "DIMENSION":
            if layer.casefold() not in text_layers:
                return
            # The dimension block holds the text as the authoring CAD drew it.
            drawn = []
            if entity.get_geometry_block() is not None:
                drawn = [child for child in entity.virtual_entities() if child.dxftype() in ("TEXT", "MTEXT")]
            if len(drawn) == 1:
                add_text(None, layer, drawn[0].plain_text(), position_of(drawn[0]))
            else:
                middle = entity.dxf.get("text_midpoint")
                if middle is None:
                    skip("dimension_not_read")
                else:
                    add_text(None, layer, "", entity.ocs().to_wcs(middle))
        elif kind in ("TEXT", "MTEXT"):
            add_text(entity, layer, entity.plain_text(), position_of(entity))
        elif kind == "LINE" and wanted:
            add_path([entity.dxf.start, entity.dxf.end], layer)
        elif kind in ("LWPOLYLINE", "POLYLINE") and wanted:
            if kind == "POLYLINE" and not entity.is_2d_polyline and not entity.is_3d_polyline:
                return
            for part in entity.virtual_entities():
                if part.dxftype() == "LINE":
                    add_path([part.dxf.start, part.dxf.end], layer)
        elif layer.casefold() in text_layers and kind in ("MULTILEADER", "MLEADER", "ACAD_TABLE", "ARC_TEXT"):
            skip(kind.lower() + "_not_read")

    for entity in doc.modelspace():
        walk(entity, None, 0)
    return {"segments": segments, "texts": texts, "skipped": skipped,
            "insunits": doc.header.get("$INSUNITS", 0)}


def read_drawing(path, wall_layers, text_layers):
    source = local_path(path)
    source = source.parent.resolve(strict=True) / source.name
    if source.suffix.lower() != ".dxf":
        raise ValueError("Give a DXF file. Save a DXF copy of the linked DWG first.")
    with TemporaryDirectory(prefix="archi-cad-text-") as temporary:
        snapshot = Path(temporary) / "drawing.dxf"
        digest = snapshot_file(source, snapshot)
        raw, _ = run_decoder([sys.executable, str(Path(__file__).resolve()), "_dxf_worker", str(snapshot),
                              json.dumps([sorted(wall_layers), sorted(text_layers)])], snapshot.parent)
    return json.loads(raw), digest


# --- Transform from drawing coordinates to the Revit frame --------------------

def place(transform, point):
    scale, cos, sin, mirror, tx, ty = transform
    x, y = point[0], point[1] * mirror
    return (scale * (cos * x - sin * y) + tx, scale * (sin * x + cos * y) + ty)


def fit_transform(drawing, model, tolerance=MATCH_MM):
    """Return the one similarity transform that maps the drawing lines onto the model lines.

    Both arguments are lists of (layer, start, end). Each drawing line must land
    on a model line of the same layer, and each model line must receive one.
    """
    if not model or not drawing:
        raise ValueError("The Revit read and the drawing need lines on the mapped layers.")
    cell = max(10.0, 4 * tolerance)
    grid = {}
    for index, (layer, start, end) in enumerate(model):
        middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
        key = (layer, math.floor(middle[0] / cell), math.floor(middle[1] / cell))
        grid.setdefault(key, []).append(index)

    def matches(transform):
        hit = set()
        for layer, start, end in drawing:
            a, b = place(transform, start), place(transform, end)
            x, y = math.floor((a[0] + b[0]) / 2 / cell), math.floor((a[1] + b[1]) / 2 / cell)
            found = False
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for index in grid.get((layer, x + dx, y + dy), ()):
                        _, c, d = model[index]
                        if (max(math.dist(a, c), math.dist(b, d)) <= tolerance
                                or max(math.dist(a, d), math.dist(b, c)) <= tolerance):
                            hit.add(index)
                            found = True
            if not found:
                return False
        return len(hit) == len(model)

    anchor_layer, p, q = max(model, key=lambda row: math.dist(row[1], row[2]))
    peers = [row for row in drawing if row[0] == anchor_layer]
    if not peers:
        raise ValueError("The drawing has no lines on a layer that the Revit read returned.")
    longest = max(math.dist(row[1], row[2]) for row in peers)
    scale = math.dist(p, q) / longest
    candidates = [row for row in peers if (longest - math.dist(row[1], row[2])) * scale <= 2 * tolerance]
    if len(candidates) > 200:
        raise ValueError("Too many equal lines give the transform no unique anchor.")
    points = [point for row in drawing for point in row[1:]]
    origin = (min(x for x, _ in points), min(y for _, y in points))
    extent = max(max(x for x, _ in points) - origin[0], max(y for _, y in points) - origin[1])
    probes = [origin, (origin[0] + extent, origin[1]), (origin[0], origin[1] + extent)]
    solutions = []
    for _, start, end in candidates:
        for first, second in ((start, end), (end, start)):
            for mirror in (1, -1):
                angle = (math.atan2(q[1] - p[1], q[0] - p[0])
                         - math.atan2((second[1] - first[1]) * mirror, second[0] - first[0]))
                turn = (scale, math.cos(angle), math.sin(angle), mirror, 0.0, 0.0)
                moved = place(turn, first)
                transform = turn[:4] + (p[0] - moved[0], p[1] - moved[1])
                if not matches(transform):
                    continue
                if any(all(math.dist(place(transform, probe), place(other, probe)) <= 10 * tolerance
                           for probe in probes) for other in solutions):
                    continue
                solutions.append(transform)
                if len(solutions) > 1:
                    raise ValueError(
                        "More than one transform fits the lines. The layout is symmetric. Add one line "
                        "that breaks the symmetry to a mapped layer, reload the link, and read it again.")
    if not solutions:
        raise ValueError(
            "The drawing lines do not fit the Revit read. Use a DXF of the exact linked DWG, with the "
            "same layers. No position was assumed.")
    return solutions[0]


# --- Revit read, roles, and assignment ----------------------------------------

def load_read(path):
    record, _ = read_input(path, FILE_LIMIT)
    if isinstance(record, dict) and isinstance(record.get("result"), dict):
        record = record["result"]
    if (not isinstance(record, dict) or record.get("status") != "ok"
            or not isinstance(record.get("snapshot_json"), str)
            or not isinstance(record.get("verified_mapping_json"), str)):
        raise ValueError("Give the saved linked DWG read with status ok, snapshot_json and "
                         "verified_mapping_json.")
    snapshot, mapping = (json.loads(record[key]) for key in ("snapshot_json", "verified_mapping_json"))
    proposal = propose(snapshot, mapping)
    payload = record["snapshot_json"] + "\n" + record["verified_mapping_json"]
    return snapshot, proposal, hashlib.sha256(payload.encode("utf-8")).hexdigest()


def read_roles(path):
    roles, _ = read_input(path)
    if not isinstance(roles, dict) or "layers" not in roles or set(roles) - {"layers", "max_distance_mm"}:
        raise ValueError("Supply a roles file with layers and an optional max_distance_mm.")
    distance = number(roles.get("max_distance_mm", 1000), 1, 1e5)
    layers = roles["layers"]
    if not isinstance(layers, dict) or not 1 <= len(layers) <= 64:
        raise ValueError("Name one to 64 text layers.")
    result = {}
    for key, entry in layers.items():
        fields(entry, "source_kind target_kind")
        source_kind, target_kind = entry["source_kind"], entry["target_kind"]
        layer, _, tag = label(key).partition("#")
        folded = (layer.casefold(), tag.casefold())
        if (source_kind not in SOURCE_KINDS or target_kind not in PARAMETERS
                or (source_kind, target_kind) not in DEFAULT_RULES or folded in result):
            raise ValueError(f"The role for {key} is not supported or is repeated.")
        result[folded] = (source_kind, target_kind)
    return result, distance


def assign(target_kind, position, proposal, distance):
    """Return the target IDs that the position selects, and the reason when it selects none."""
    if target_kind == "room":
        found, edge = [], False
        for room in proposal["rooms"]:
            sides = edges(room["boundary"])
            near = min(point_distance(position, side) for side in sides) <= proposal["tolerance_mm"]
            edge = edge or near
            if near or inside(position, sides):
                found.append(room["source_ids"][0])
        reason = ("on_a_room_edge" if edge else "in_more_than_one_room" if len(found) > 1
                  else None if found else "outside_every_room")
    else:
        if target_kind == "door":
            rows = [(door["source_ids"][0], door["marker"]) for door in proposal["doors"]]
        else:
            rows = [(wall["id"], wall["axis"]) for wall in proposal["walls"]]
        found = [key for key, line in rows if point_distance(position, line) <= distance]
        reason = ("more_than_one_target_near" if len(found) > 1
                  else None if found else "no_target_near")
    return found, reason


def review_targets(proposal):
    return {
        "room": {room["source_ids"][0]: [round(value) for value in room["interior_point"]]
                 for room in proposal["rooms"]},
        "door": {door["source_ids"][0]: [round(value) for value in door["location"]]
                 for door in proposal["doors"]},
        "wall": {wall["id"]: [[round(value) for value in end] for end in wall["axis"]]
                 for wall in proposal["walls"]},
    }


def extract(drawing_path, read_path, roles_path):
    snapshot, proposal, read_sha = load_read(read_path)
    roles, distance = read_roles(roles_path)
    model = [(item["layer"].casefold(), item["start"][:2], item["end"][:2])
             for item in snapshot["segments"]]
    for loop in snapshot["room_loops"]:
        model += [(loop["layer"].casefold(), a[:2], b[:2]) for a, b in edges(loop["vertices"])]
    model = [row for row in model if math.dist(row[1], row[2]) > MATCH_MM]
    drawing, drawing_sha = read_drawing(drawing_path, {row[0] for row in model}, {key[0] for key in roles})
    lines = [(item["layer"].casefold(), item["start"], item["end"]) for item in drawing["segments"]
             if item["start"] != item["end"]]
    transform = fit_transform(lines, model)
    scale, cos, sin, mirror, tx, ty = transform

    records, ignored = [], 0
    for item in drawing["texts"]:
        layer, tag = item["layer"].casefold(), (item["tag"] or "").casefold()
        role = roles.get((layer, tag)) or roles.get((layer, ""))
        if role is None:
            ignored += 1
            continue
        source_kind, target_kind = role
        position = place(transform, item["position"])
        found, reason = assign(target_kind, position, proposal, distance)
        text = item["text"]
        if not text:
            reason = "dimension_without_text"
        elif len(text) > 500 or not text.isprintable():
            reason = "invalid_text"
        elif reason is None and source_kind == "dimension":
            reason = "confirm_dimension_target"
        records.append({"source_kind": source_kind, "target_kind": target_kind,
                        "target_key": found[0] if len(found) == 1 else None, "candidates": found,
                        "text": text, "layer": item["layer"], "position_mm": [round(v, 1) for v in position],
                        "state": "review_required" if reason else "matched", "reason": reason,
                        "decision": ""})
    records.sort(key=lambda row: (row["layer"], -row["position_mm"][1], row["position_mm"][0], row["text"]))
    counts = {}
    for row in records:
        key = (row["source_kind"], row["target_kind"], row["target_key"])
        counts[key] = counts.get(key, 0) + 1
    for index, row in enumerate(records, 1):
        row["id"] = f"text-{index:03d}"
        key = (row["source_kind"], row["target_kind"], row["target_key"])
        if row["target_key"] is not None and counts[key] > 1 and row["state"] == "matched":
            row.update(state="review_required", reason="several_texts_for_one_target")

    notes = [f"{reason}: {count}" for reason, count in sorted(drawing["skipped"].items())]
    if ignored:
        notes.append(f"Texts on a selected layer with no role for their attribute tag: {ignored}")
    declared = UNIT_MM.get(drawing["insunits"])
    if declared is None:
        notes.append("The drawing declares no supported unit. The scale comes from the lines.")
    elif not math.isclose(declared, scale, rel_tol=1e-3):
        notes.append("The link scale differs from the declared drawing unit. Check the link import units.")
    if mirror < 0:
        notes.append("The link is mirrored compared with the drawing.")
    used = sorted({(row["source_kind"], row["target_kind"]) for row in records})
    return {
        "kind": "cad-text-review", "drawing_sha256": drawing_sha, "read_sha256": read_sha,
        "transform": {"scale_mm_per_unit": round(scale, 6),
                      "rotation_deg": round(math.degrees(math.atan2(sin, cos)), 3),
                      "mirrored": mirror < 0, "offset_mm": [round(tx, 1), round(ty, 1)]},
        "rules": [{"source_kind": a, "target_kind": b, "parameter": DEFAULT_RULES[a, b]} for a, b in used],
        "targets": review_targets(proposal), "notes": notes, "records": records,
    }


def build(review_path, read_path):
    _, proposal, read_sha = load_read(read_path)
    review, _ = read_input(review_path, FILE_LIMIT)
    if not isinstance(review, dict) or review.get("kind") != "cad-text-review":
        raise ValueError("Give a review file that the extract step wrote.")
    if review.get("read_sha256") != read_sha:
        raise ValueError("The Revit read changed after the extraction. Run extract again.")
    rows = review.get("records")
    if not isinstance(rows, list) or len(rows) > MAX_TEXTS:
        raise ValueError("The review file has no bounded record list.")
    open_rows = [str(row.get("id")) for row in rows if row.get("decision") not in ("accept", "skip")]
    if open_rows:
        raise ValueError("Set decision to accept or skip for each row: " + ", ".join(open_rows[:20]))
    known, records = targets(proposal), []
    for row in rows:
        if row["decision"] == "skip":
            continue
        source_id = label(row.get("id"))
        text = row.get("text")
        if (row.get("target_kind") not in known or row.get("target_key") not in known[row["target_kind"]]
                or not isinstance(text, str) or not text.strip()):
            raise ValueError(f"Row {source_id} needs a known target_key and a text, or decision skip.")
        records.append({"source_id": source_id, "source_kind": row.get("source_kind"),
                        "target_kind": row["target_kind"], "target_key": row["target_key"], "text": text})
    if not records:
        raise ValueError("No row was accepted. Run the preview without metadata.")
    used = {(row["source_kind"], row["target_kind"]) for row in records}
    metadata = {"records": records, "mapping": {"rules": [
        rule for rule in review.get("rules", []) if (rule.get("source_kind"), rule.get("target_kind")) in used]}}
    plan = plan_metadata(proposal, metadata)
    if plan["status"] != "proposed":
        raise ValueError("The accepted rows are not ready: " + json.dumps(plan["unresolved"][:20]))
    if len(json.dumps(metadata, ensure_ascii=True)) > METADATA_LIMIT:
        raise ValueError("The metadata is too large for one preview request. Skip some rows.")
    return metadata


def write_new(path, value):
    with local_path(path).open("x", encoding="ascii") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=True, allow_nan=False)
        stream.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("extract", help="Read the DXF text and write a review file")
    one.add_argument("drawing")
    one.add_argument("--read", required=True, help="Saved linked DWG read record")
    one.add_argument("--roles", required=True, help="JSON file that gives each text layer a role")
    one.add_argument("--out", required=True)
    two = commands.add_parser("build", help="Make the metadata object from the reviewed file")
    two.add_argument("review")
    two.add_argument("--read", required=True)
    two.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            metadata = build(args.review, args.read)
            write_new(args.out, metadata)
            print(f"Wrote {len(metadata['records'])} records.")
            return 0
        review = extract(args.drawing, args.read, args.roles)
        write_new(args.out, review)
        open_rows = sum(row["state"] != "matched" for row in review["records"])
        print(f"Wrote {len(review['records'])} rows. {open_rows} need review. Each row needs a decision.")
        return 1 if open_rows else 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as error:
        print(f"CAD text read failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if sys.argv[1:2] == ["_dxf_worker"] and len(sys.argv) == 4:
        try:
            wall, text = (set(names) for names in json.loads(sys.argv[3]))
            print(json.dumps(dxf_worker(sys.argv[2], wall, text), ensure_ascii=True, allow_nan=False))
        except Exception as error:  # the parent reports one safe message
            print(f"ERROR {type(error).__name__}", file=sys.stderr)
            sys.exit(2)
        sys.exit(0)
    sys.exit(main())
