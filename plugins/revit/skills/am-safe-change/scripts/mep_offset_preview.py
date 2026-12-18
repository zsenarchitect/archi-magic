"""Preview MEP elevation and offset standardization from reviewed rows.

Each row gives one run, its current offset and the reviewed target offset
for its system, in feet. The preview shows the delta table only. It carries
no model-write steps. A later apply step must use the normal preview, dry
run and Keep/Discard flow in Revit.
"""

import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


COLUMNS = ["ElementId", "System", "Current offset (ft)", "Target offset (ft)", "Delta (ft)"]
CATEGORIES = {"Ducts", "Flex Ducts", "Pipes", "Flex Pipes", "Conduits", "Cable Trays"}
MAX_BYTES = 256 * 1024


def text(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 96 or value != value.strip()
            or any(not character.isprintable() for character in value)):
        raise ValueError("Use nonblank printable labels up to 96 characters.")
    return value


def number(value):
    if type(value) is int:
        value = Decimal(value)
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("Use finite JSON numbers for offsets in feet.")
    return value


def preview(data):
    if set(data) != {"max_delta_ft", "rows"}:
        raise ValueError("Supply exactly a maximum delta and the reviewed rows.")
    max_delta = number(data["max_delta_ft"])
    if max_delta <= 0:
        raise ValueError("Use a positive maximum delta in feet.")
    rows = data["rows"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError("Supply 1 to 200 reviewed offset rows.")
    seen, before, after, warnings, targets = set(), [], [], [], []
    for row in rows:
        if set(row) != {"id", "uid", "category", "system", "current_offset_ft", "target_offset_ft"}:
            raise ValueError("An offset row has missing or unsupported fields.")
        identifier = row["id"]
        if (not isinstance(identifier, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", identifier)
                or int(identifier) > 2**63 - 1 or identifier in seen):
            raise ValueError("Offset rows need distinct positive Revit element IDs.")
        seen.add(identifier)
        uid = text(row["uid"])
        if len(uid) > 160 or row["category"] not in CATEGORIES:
            raise ValueError("Offset rows need an exact UID and a distribution category.")
        system = text(row["system"])
        current = number(row["current_offset_ft"])
        target = number(row["target_offset_ft"])
        delta = target - current
        base = [identifier, system, str(current)]
        before.append(base + [None, None])
        if delta == 0:
            after.append(base + [str(target), "0"])
            warnings.append({"row": identifier, "blocking": False,
                             "text": "The run is already at the target offset."})
        elif abs(delta) > max_delta:
            after.append(base + [None, None])
            warnings.append({"row": identifier, "blocking": True,
                             "text": "The delta exceeds the reviewed maximum. "
                                     "Review this run by hand before any change."})
        else:
            after.append(base + [str(target), str(delta)])
            targets.append(identifier)
    blocked = any(warning["blocking"] for warning in warnings)
    if not targets and not blocked:
        warnings.append({"blocking": True,
                         "text": "No selected run needs an offset change."})
        blocked = True
    return {"kind": "change-preview", "recipe": "mep-offset-standardization",
            "title": "Standardize MEP offsets", "keyColumn": COLUMNS[0],
            "columns": COLUMNS, "changedColumns": COLUMNS[-2:],
            "before": before, "after": after, "warnings": warnings,
            "notes": ["Review only. Apply through the normal dry run and Keep/Discard flow."],
            "review_only": True, "blocked": blocked, "steps": [],
            "ownership_ids": targets}


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("The offset input repeats a JSON field.")
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON file with reviewed offset rows")
    args = parser.parse_args()
    try:
        with args.input.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("The offset input exceeds 256 KiB.")
        result = preview(json.loads(raw, parse_float=Decimal, object_pairs_hook=unique_object))
        result["basis_sha256"] = sha256(raw).hexdigest()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
        print(f"MEP offset preview stopped. {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 1 if result["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
