"""Sort DWG layer names into model roles with an editable AIA/NCS layer map (issue #166)."""

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

DEFAULT_MAP = Path(__file__).resolve().parents[1] / "assets" / "aia_ncs_layer_map.json"
LIMIT = 1024 * 1024
ROLE = re.compile(r"[a-z][a-z_]{1,31}\Z")
PREVIEW = {"wall": "walls", "door": "doors", "room": "room_layers"}


def read_json(path):
    path = Path(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
        raise ValueError("Use a regular JSON file up to 1 MiB.")
    with path.open("rb") as stream:
        return json.loads(stream.read().decode("utf-8-sig"))


def load_map(path=None):
    """Read and check a layer map. Use the bundled AIA/NCS map when path is None."""
    data = read_json(path or DEFAULT_MAP)
    rules, skip = data.get("rules"), data.get("skip_minor", [])
    if not isinstance(rules, list) or not 1 <= len(rules) <= 512 or not isinstance(skip, list):
        raise ValueError("The layer map needs a rules list (1 to 512) and a skip_minor list.")
    seen = set()
    for rule in rules:
        if (not isinstance(rule, dict) or not {"pattern", "role"} <= set(rule)
                or not isinstance(rule["pattern"], str) or not rule["pattern"].strip()
                or not isinstance(rule["role"], str) or not ROLE.match(rule["role"])):
            raise ValueError("Each rule needs a text pattern and a role in lower case.")
        key = rule["pattern"].upper()
        if key in seen:
            raise ValueError("Duplicate pattern: " + rule["pattern"])
        seen.add(key)
    if not all(isinstance(item, str) and item for item in skip):
        raise ValueError("skip_minor holds layer groups as text.")
    return data


def bare_name(layer):
    """Drop an xref prefix: 'REF|A-WALL' and 'REF$0$A-WALL' both give 'A-WALL'."""
    name = layer.strip()
    name = name.rsplit("|", 1)[-1]
    name = name.rsplit("$0$", 1)[-1]
    return name.strip().upper()


def classify(layer, layer_map):
    """Return (role, pattern) for one layer name, or (None, None) when no rule matches."""
    name = bare_name(layer)
    skip = {item.upper() for item in layer_map.get("skip_minor", [])}
    # Longest pattern first, so A-FLOR-STRS wins over A-FLOR.
    for rule in sorted(layer_map["rules"], key=lambda item: -len(item["pattern"])):
        pattern = rule["pattern"].upper()
        if name == pattern or name.startswith(pattern + "-"):
            rest = name[len(pattern):].lstrip("-")
            minors = rest.split("-") if rest else []
            if minors and minors[0] in skip:
                return "annotation", rule["pattern"]
            return rule["role"], rule["pattern"]
    return None, None


def sort_layers(layers, layer_map):
    result = {"roles": {}, "unmapped": []}
    for layer in sorted({item for item in layers}, key=str.casefold):
        role, _ = classify(layer, layer_map)
        if role is None:
            result["unmapped"].append(layer)
        else:
            result["roles"].setdefault(role, []).append(layer)
    return result


def layers_from(data):
    """Layer names from a list, a DWG audit report, or a cad_layout_preview snapshot."""
    if isinstance(data, list):
        names = data
    elif isinstance(data, dict) and isinstance(data.get("layers"), list):
        names = [row["name"] if isinstance(row, dict) else row for row in data["layers"]]
    elif isinstance(data, dict) and ("segments" in data or "room_loops" in data):
        names = [row["layer"] for key in ("segments", "room_loops") for row in data.get(key, [])]
    else:
        raise ValueError("Use a layer list, a DWG audit report, or a geometry snapshot.")
    if not all(isinstance(name, str) and name for name in names) or len(names) > 100000:
        raise ValueError("Layer names must be non-empty text.")
    return names


def build_mapping(sorted_layers, wall_type, door_type, tolerance_mm=5, minimum_overlap_mm=300, door_setback_mm=50):
    """Make the mapping that cad_layout_preview.py reads. A type is TYPE_ID:WIDTH_MM."""
    def entry(value):
        type_id, _, width = value.rpartition(":")
        if not type_id or not width:
            raise ValueError("Give a type as TYPE_ID:WIDTH_MM.")
        return {"type_id": type_id, "width_mm": float(width)}

    roles = sorted_layers["roles"]
    mapping = {"tolerance_mm": tolerance_mm, "minimum_overlap_mm": minimum_overlap_mm,
               "door_setback_mm": door_setback_mm, "walls": {}, "doors": {},
               "room_layers": list(roles.get("room", []))}
    needs = []
    for role, key, spec in (("wall", "walls", wall_type), ("door", "doors", door_type)):
        if not roles.get(role):
            continue
        if spec is None:
            needs.append("Give --%s-type TYPE_ID:WIDTH_MM for %d layer(s)." % (role, len(roles[role])))
            continue
        mapping[key] = {layer: entry(spec) for layer in roles[role]}
    return mapping, needs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layers", help="JSON: a layer list, a DWG audit report, or a geometry snapshot.")
    parser.add_argument("--map", help="Your own layer map. Default: assets/aia_ncs_layer_map.json.")
    parser.add_argument("--wall-type", help="Revit wall type as TYPE_ID:WIDTH_MM, for the preview mapping.")
    parser.add_argument("--door-type", help="Revit door type as TYPE_ID:WIDTH_MM, for the preview mapping.")
    parser.add_argument("--mapping-out", help="Write the cad_layout_preview mapping here (a new file).")
    args = parser.parse_args(argv)
    try:
        layer_map = load_map(args.map)
        result = sort_layers(layers_from(read_json(args.layers)), layer_map)
        mapping, needs = build_mapping(result, args.wall_type, args.door_type)
        result.update(kind="cad-layer-roles", mapping_needs=needs)
        if args.mapping_out:
            if needs:
                raise ValueError(" ".join(needs))
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
            with os.fdopen(os.open(args.mapping_out, flags, 0o600), "w") as stream:
                json.dump(mapping, stream, indent=2)
            result["mapping_written"] = args.mapping_out
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("Layer map failed: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
