"""Read an IFC file (STEP text) and report counts and problems. Read-only.

The script uses only the Python standard library. It reads the file text.
It does not read geometry, and it does not change the file.

Usage:
    python ifc_check.py <file.ifc> [--json]

Exit codes: 0 = checked, no errors; 1 = checked, errors found;
2 = cannot read or parse the file.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

KNOWN_SCHEMAS = {
    "IFC2X3",
    "IFC4",
    "IFC4X1",
    "IFC4X2",
    "IFC4X3",
    "IFC4X3_ADD1",
    "IFC4X3_ADD2",
    "IFC5",
}

# Types whose first argument is a GlobalId (they derive from IfcRoot).
ROOTED_TYPES = {
    "IfcProject",
    "IfcSite",
    "IfcBuilding",
    "IfcBuildingStorey",
    "IfcSpace",
    "IfcWall",
    "IfcWallStandardCase",
    "IfcDoor",
    "IfcWindow",
    "IfcSlab",
    "IfcColumn",
    "IfcBeam",
    "IfcRoof",
    "IfcStair",
    "IfcStairFlight",
    "IfcRailing",
    "IfcMember",
    "IfcPlate",
    "IfcFooting",
    "IfcPile",
    "IfcCurtainWall",
    "IfcCovering",
    "IfcFurnishingElement",
    "IfcBuildingElementProxy",
    "IfcDistributionElement",
    "IfcRelAggregates",
    "IfcRelContainedInSpatialStructure",
    "IfcRelDefinesByProperties",
    "IfcRelDefinesByType",
    "IfcTypeProduct",
    "IfcWallType",
    "IfcDoorType",
    "IfcWindowType",
    "IfcSlabType",
    "IfcSpaceType",
}

# Element types that must sit in a storey (through
# IfcRelContainedInSpatialStructure).
CONTAINED_TYPES = {
    "IfcWall",
    "IfcWallStandardCase",
    "IfcDoor",
    "IfcWindow",
    "IfcSlab",
    "IfcColumn",
    "IfcBeam",
    "IfcRoof",
    "IfcStair",
    "IfcRailing",
    "IfcMember",
    "IfcPlate",
    "IfcFooting",
    "IfcSpace",
    "IfcCovering",
    "IfcFurnishingElement",
    "IfcBuildingElementProxy",
}

# STEP files write type names in upper case (IFCPROJECT). The checks
# and the report use the CamelCase form (IfcProject). Map the names
# this skill knows; unknown names fall back to title case after "Ifc".
_CANONICAL_TYPES = (
    "IfcProject",
    "IfcSite",
    "IfcBuilding",
    "IfcBuildingStorey",
    "IfcSpace",
    "IfcWall",
    "IfcWallStandardCase",
    "IfcDoor",
    "IfcWindow",
    "IfcSlab",
    "IfcColumn",
    "IfcBeam",
    "IfcRoof",
    "IfcStair",
    "IfcStairFlight",
    "IfcRailing",
    "IfcMember",
    "IfcPlate",
    "IfcFooting",
    "IfcPile",
    "IfcCurtainWall",
    "IfcCovering",
    "IfcFurnishingElement",
    "IfcBuildingElementProxy",
    "IfcDistributionElement",
    "IfcRelAggregates",
    "IfcRelContainedInSpatialStructure",
    "IfcRelDefinesByProperties",
    "IfcRelDefinesByType",
    "IfcTypeProduct",
    "IfcWallType",
    "IfcDoorType",
    "IfcWindowType",
    "IfcSlabType",
    "IfcSpaceType",
    "IfcPerson",
    "IfcOrganization",
    "IfcPersonAndOrganization",
    "IfcApplication",
    "IfcOwnerHistory",
    "IfcGeometricRepresentationContext",
    "IfcAxis2Placement3D",
    "IfcCartesianPoint",
    "IfcDirection",
    "IfcSIUnit",
    "IfcUnitAssignment",
)
_CANONICAL_BY_UPPER = {name.upper(): name for name in _CANONICAL_TYPES}


def canonical_type(raw):
    """Return the CamelCase form of a STEP type name."""
    if raw.upper() in _CANONICAL_BY_UPPER:
        return _CANONICAL_BY_UPPER[raw.upper()]
    if raw.upper().startswith("IFC"):
        return "Ifc" + raw[3:].title()
    return raw


# A GlobalId has 22 characters from this set.
GLOBAL_ID_RE = re.compile(r"^[0-9A-Za-z_$]{22}$")
REF_RE = re.compile(r"#(\d+)")
SCHEMA_RE = re.compile(r"FILE_SCHEMA\(\(\s*'([^']+)'\s*\)\)")


class IfcError(ValueError):
    """The file is not an IFC file, or its text cannot be parsed."""


class Entity(object):
    """One STEP entity: its id, its type, and its raw arguments."""

    def __init__(self, entity_id, entity_type, args):
        self.id = entity_id
        self.type = entity_type
        self.args = args

    def global_id(self):
        """Return the GlobalId string, or None when the first argument
        is not a quoted string."""
        if self.args and self.args[0].startswith("'"):
            return unquote(self.args[0])
        return None

    def name(self):
        """Return the Name string (third argument), or None."""
        if len(self.args) > 2 and self.args[2].startswith("'"):
            return unquote(self.args[2])
        return None


def unquote(token):
    """Remove the quotes of a STEP string. Two quotes mean one quote."""
    if len(token) >= 2 and token.startswith("'") and token.endswith("'"):
        return token[1:-1].replace("''", "'")
    return token


def split_top_level(text):
    """Split text on top-level commas. Commas inside brackets or
    inside quoted strings do not split."""
    parts = []
    depth = 0
    in_string = False
    start = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if in_string:
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                in_string = False
        elif ch == "'":
            in_string = True
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
        i += 1
    parts.append(text[start:].strip())
    return [p for p in parts if p != ""]


def _strip_comments(text):
    """Remove /* ... */ comments from STEP text."""
    out = []
    i = 0
    while i < len(text):
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                break
            i = end + 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def _read_entity(text, start):
    """Read one '#id=TYPE(args);' entity at position start.
    Return (entity, next position), or (None, start) when the text
    at start is not an entity."""
    match = re.match(r"#(\d+)\s*=\s*([A-Z][A-Z0-9_]*)\s*\(", text[start:])
    if not match:
        return None, start
    entity_id = int(match.group(1))
    entity_type = canonical_type(match.group(2))
    i = start + match.end()
    depth = 1
    in_string = False
    while i < len(text):
        ch = text[i]
        if in_string:
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                in_string = False
        elif ch == "'":
            in_string = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                args = split_top_level(text[start + match.end():i])
                j = i + 1
                while j < len(text) and text[j] in " \t\r\n":
                    j += 1
                if j < len(text) and text[j] == ";":
                    return Entity(entity_id, entity_type, args), j + 1
                return Entity(entity_id, entity_type, args), j
        i += 1
    raise IfcError("Entity #%d has no closing bracket." % entity_id)


def parse_step(text):
    """Parse STEP text. Return (schema, entities dict)."""
    text = _strip_comments(text)
    if "ISO-10303-21" not in text:
        raise IfcError("The file is not a STEP file (no ISO-10303-21 mark).")
    schema_match = SCHEMA_RE.search(text)
    schema = schema_match.group(1) if schema_match else None
    data = text.find("DATA;")
    if data < 0:
        raise IfcError("The file has no DATA section.")
    entities = {}
    i = data + len("DATA;")
    while i < len(text):
        if text.startswith("ENDSEC;", i) or text.startswith("END-ISO", i):
            break
        entity, nxt = _read_entity(text, i)
        if entity is not None:
            entities[entity.id] = entity
            i = nxt
        else:
            i += 1
    if not entities:
        raise IfcError("The DATA section has no entities.")
    return schema, entities


def check_file(path):
    """Check one IFC file. Return the report dict."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig", errors="strict")
    except (OSError, UnicodeDecodeError) as exc:
        raise IfcError("Cannot read the file: %s" % exc)
    schema, entities = parse_step(text)
    return check_model(Path(path).name, schema, entities)


def check_model(file_name, schema, entities):
    """Build the report dict from a parsed schema and entity dict."""
    findings = []

    def add(severity, code, message, ids):
        findings.append(
            {
                "severity": severity,
                "code": code,
                "message": message,
                "ids": sorted(ids),
            }
        )

    if schema is None:
        add("error", "no_schema", "The file has no schema name.", [])
    elif schema not in KNOWN_SCHEMAS:
        add(
            "warning",
            "unknown_schema",
            "The schema is %s, not a known IFC schema." % schema,
            [],
        )

    projects = [e for e in entities.values() if e.type == "IfcProject"]
    if not projects:
        add("error", "no_project", "The file has no IfcProject.", [])
    elif len(projects) > 1:
        add(
            "warning",
            "many_projects",
            "The file has %d IfcProject elements." % len(projects),
            [e.id for e in projects],
        )

    by_global_id = {}
    for entity in entities.values():
        if entity.type not in ROOTED_TYPES:
            continue
        gid = entity.global_id()
        if not entity.args or entity.args[0] == "$":
            add(
                "warning",
                "missing_global_id",
                "#%d %s has no GlobalId." % (entity.id, entity.type),
                [entity.id],
            )
            continue
        if gid is None or not GLOBAL_ID_RE.match(gid):
            add(
                "warning",
                "bad_global_id",
                "#%d %s has a GlobalId with a wrong shape." % (entity.id, entity.type),
                [entity.id],
            )
            continue
        by_global_id.setdefault(gid, []).append(entity.id)
        # Relationship elements (IfcRel*) carry no name by design.
        # Do not flag them.
        if entity.name() in (None, "") and not entity.type.startswith("IfcRel"):
            add(
                "warning",
                "missing_name",
                "#%d %s has no name." % (entity.id, entity.type),
                [entity.id],
            )
    for gid, ids in sorted(by_global_id.items()):
        if len(ids) > 1:
            add(
                "error",
                "duplicate_global_id",
                "GlobalId %s is on %d elements (#%s)."
                % (gid, len(ids), ", #".join(str(i) for i in ids)),
                ids,
            )

    contained = set()
    storeys = [e for e in entities.values() if e.type == "IfcBuildingStorey"]
    for entity in entities.values():
        if entity.type != "IfcRelContainedInSpatialStructure":
            continue
        if len(entity.args) > 4:
            for ref in REF_RE.findall(entity.args[4]):
                contained.add(int(ref))
    if storeys:
        for entity in sorted(entities.values(), key=lambda e: e.id):
            if entity.type in CONTAINED_TYPES and entity.id not in contained:
                add(
                    "warning",
                    "not_in_storey",
                    "#%d %s is in no storey." % (entity.id, entity.type),
                    [entity.id],
                )

    counts = Counter(e.type for e in entities.values())
    project = None
    if projects:
        first = projects[0]
        project = {"id": first.id, "name": first.name()}
    errors = sum(1 for f in findings if f["severity"] == "error")
    warnings = sum(1 for f in findings if f["severity"] == "warning")
    return {
        "file": file_name,
        "schema": schema,
        "entity_count": len(entities),
        "counts": dict(sorted(counts.items())),
        "project": project,
        "storeys": [
            {"id": e.id, "name": e.name()} for e in sorted(storeys, key=lambda e: e.id)
        ],
        "findings": findings,
        "errors": errors,
        "warnings": warnings,
    }


def plain_words(report):
    """Render the report as short plain-word lines."""
    lines = ["File: %s" % report["file"]]
    lines.append("Schema: %s" % (report["schema"] or "unknown"))
    lines.append("Elements: %d" % report["entity_count"])
    if report["project"]:
        lines.append("Project: %s" % (report["project"]["name"] or "unnamed"))
    if report["storeys"]:
        names = [s["name"] or "unnamed" for s in report["storeys"]]
        lines.append("Storeys: %s" % ", ".join(names))
    for label, types in (
        ("Walls", ("IfcWall", "IfcWallStandardCase")),
        ("Doors", ("IfcDoor",)),
        ("Windows", ("IfcWindow",)),
        ("Spaces", ("IfcSpace",)),
        ("Slabs", ("IfcSlab",)),
    ):
        total = sum(report["counts"].get(t, 0) for t in types)
        if total:
            lines.append("%s: %d" % (label, total))
    if not report["findings"]:
        lines.append("Problems: none.")
    else:
        lines.append(
            "Problems: %d errors, %d warnings."
            % (report["errors"], report["warnings"])
        )
        for finding in report["findings"]:
            lines.append("- %s: %s" % (finding["severity"].upper(), finding["message"]))
    return "\n".join(lines)


def main(argv):
    """Entry point. See the module docstring for the exit codes."""
    args = [a for a in argv[1:] if not a.startswith("-")]
    as_json = "--json" in argv[1:]
    if len(args) != 1:
        print("Usage: python ifc_check.py <file.ifc> [--json]", file=sys.stderr)
        return 2
    try:
        report = check_file(args[0])
    except IfcError as exc:
        print("Cannot check the file: %s" % exc, file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print(plain_words(report))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
