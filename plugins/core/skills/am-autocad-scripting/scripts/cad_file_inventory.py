"""Bounded read-only inventory of local DXF and DWG drawing files."""

from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic

FILE_LIMIT = 32 * 1024 * 1024
LOG_LIMIT = 128 * 1024
RECORD_LIMIT = 150000
VERSIONS = {"AC1015", "AC1032"}
# AutoCAD INSUNITS codes are drawing metadata. The receiving application determines support.
INSERTION_UNITS = (
    "Unspecified", "Inches", "Feet", "Miles", "Millimeters", "Centimeters", "Meters", "Kilometers",
    "Microinches", "Mils", "Yards", "Angstroms", "Nanometers", "Microns", "Decimeters",
    "Dekameters", "Hectometers", "Gigameters", "Astronomical Units", "Light Years", "Parsecs",
    "US Survey Feet", "US Survey Inches", "US Survey Yards", "US Survey Miles",
)
PATTERN_STANDARDS = ("Imperial", "Metric")
DRAWING_SETTINGS = {"$INSUNITS": INSERTION_UNITS, "$MEASUREMENT": PATTERN_STANDARDS}
LAYOUT_PREFIXES = ("*model_space", "*paper_space")
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)


def local_path(raw):
    windows = PureWindowsPath(raw)
    if (
        raw.startswith(("//", "\\\\"))
        or (":" in raw and not (os.name == "nt" and re.match(r"^[a-z]:[/\\]", raw, re.I)))
        or ":" in raw[2:]
        or (windows.drive and not windows.root)
        or (raw.startswith("\\") and not windows.drive)
    ):
        raise ValueError("Select a local filesystem path.")
    return Path(raw).absolute()


def link_or_reparse(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def snapshot_file(source, snapshot, *, limit=FILE_LIMIT):
    info = source.lstat()
    if link_or_reparse(info) or not stat.S_ISREG(info.st_mode):
        raise ValueError("Select an original regular drawing file.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    digest = hashlib.sha256()
    copied = 0
    with os.fdopen(os.open(source, flags), "rb") as origin, snapshot.open("xb") as target:
        before = os.fstat(origin.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
            raise ValueError(f"The source must be a regular file up to {limit} bytes.")
        while chunk := origin.read(1024 * 1024):
            copied += len(chunk)
            if copied > limit:
                raise ValueError(f"The source exceeds {limit} bytes.")
            digest.update(chunk)
            target.write(chunk)
        after = os.fstat(origin.fileno())
        current = source.lstat()
        if not (
            copied == before.st_size == after.st_size == current.st_size
            and before.st_mtime_ns == after.st_mtime_ns == current.st_mtime_ns
            and os.path.samestat(before, current)
        ):
            raise ValueError("Drawing changed during the read.")
    return digest.hexdigest()


def run_decoder(args, directory, *, timeout=35, process_group=False):
    buffers = [bytearray(), bytearray()]
    exceeded = Event()

    def drain(pipe, buffer, limit):
        with pipe:
            while chunk := pipe.read1(16384):
                if len(buffer) + len(chunk) > limit:
                    exceeded.set()
                    return
                buffer.extend(chunk)

    with subprocess.Popen(
        args, cwd=directory, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=process_group,
    ) as process:
        threads = [
            Thread(target=drain, args=(pipe, buffer, limit), daemon=True)
            for pipe, buffer, limit in zip(
                (process.stdout, process.stderr), buffers, (FILE_LIMIT, LOG_LIMIT)
            )
        ]
        for thread in threads:
            thread.start()
        deadline = monotonic() + timeout
        timed_out = False
        try:
            while process.poll() is None or (process_group and any(thread.is_alive() for thread in threads)):
                remaining = deadline - monotonic()
                if remaining <= 0:
                    timed_out = True
                    raise ValueError("Drawing decoder timed out.")
                if exceeded.wait(min(remaining, 0.02)):
                    break
        finally:
            if process_group and (timed_out or exceeded.is_set() or process.poll() is None
                                  or any(thread.is_alive() for thread in threads)):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            elif process.poll() is None:
                process.kill()
            process.wait()
            for thread in threads:
                thread.join()
        if exceeded.is_set():
            raise ValueError("Drawing decoder exceeded its output limit.")
        if process.returncode or re.search(rb"^\s*(ERROR|FATAL)\b", buffers[1], re.M | re.I):
            raise ValueError("Drawing decoder failed or reported invalid drawing data.")
    return bytes(buffers[0]), bytes(buffers[1])


def validate_json(raw, *, dwg=False):
    def pairs_hook(pairs):
        values = {}
        for name, value in pairs:
            # LibreDWG repeats metadata that the audit does not consume.
            if name in values and not (dwg and name in {"", "_subclass", "type"}):
                raise ValueError("Decoder produced repeated JSON fields.")
            values[name] = value
        return values

    def invalid_constant(_):
        raise ValueError("Drawing decoder output contains a nonfinite number.")

    def validate(value, depth):
        if depth > 24:
            raise ValueError("Decoder output exceeds JSON structure limits.")
        if isinstance(value, (dict, list)):
            if len(value) > RECORD_LIMIT:
                raise ValueError("Decoder output exceeds JSON structure limits.")
            for item in value.values() if isinstance(value, dict) else value:
                validate(item, depth + 1)

    obj = json.loads(raw, object_pairs_hook=pairs_hook, parse_constant=invalid_constant)
    validate(obj, 0)
    return obj


def read_xref_path(name, source):
    parts = name.replace("\\", "/").split("/")
    if parts and parts[0] == ".":
        parts.pop(0)
    if (
        not parts or any(
            not part or part in (".", "..") or part.endswith((" ", "."))
            or any(char in part for char in ':*?<>|"') or RESERVED.match(part)
            or not part.isprintable()
            for part in parts
        )
    ):
        return "unchecked", False
    current = source.parent
    for index, part in enumerate(parts):
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            return "missing", False
        except OSError:
            return "unchecked", False
        if link_or_reparse(info):
            return "unchecked", False
        if index < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
            return "unchecked", False
    if not stat.S_ISREG(info.st_mode):
        return "unchecked", False
    return "present", os.path.samestat(info, source.lstat())


def absolute_ref(raw):
    return raw[3] if isinstance(raw, list) and len(raw) == 4 and type(raw[3]) is int else None


def handle(raw):
    if isinstance(raw, list) and len(raw) == 3 and type(raw[2]) is int:
        return raw[2]
    raise ValueError("Invalid native drawing handle.")


def text_value(value):
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError("Invalid or overlong drawing metadata.")
    return value


def r2000_attribute_owners(records, selected):
    """Recover owners from native R2000 links when entity owner handles are omitted."""
    entities = {}
    for record in records:
        if "entity" not in record:
            continue
        identifier = handle(record["handle"])
        entities[identifier] = None if identifier in entities else record

    claims = {}
    conflicts = set()
    budget = 2 * len(records)

    def chain(first, last, owner, entity_kind):
        nonlocal budget
        found, seen, previous = [], set(), None
        current = first
        while current and current not in seen:
            budget -= 1
            if budget < 0:
                return []
            record = entities.get(current)
            if record is None or (previous is not None and absolute_ref(record.get("prev_entity")) != previous):
                return []
            if entity_kind == "ATTRIB" and record["entity"] != entity_kind:
                return []
            if record["entity"] == entity_kind:
                found.append(current)
            if current == last:
                if any(absolute_ref(entities[key].get("ownerhandle")) not in (None, 0, owner) for key in found):
                    conflicts.update(found)
                    return []
                return found
            seen.add(current)
            previous, current = current, absolute_ref(record.get("next_entity"))
        return []

    for identifier, record in selected.items():
        if budget < 0:
            return {}, conflicts
        if record.get("object") == "BLOCK_HEADER":
            first, last = (absolute_ref(record.get(field)) for field in ("first_entity", "last_entity"))
            kind = "ATTDEF"
        elif record.get("entity") in {"INSERT", "MINSERT"} and record.get("has_attribs") == 1:
            ending = entities.get(absolute_ref(record.get("seqend")))
            if (ending is None or ending.get("entity") != "SEQEND"
                    or absolute_ref(ending.get("ownerhandle")) != identifier):
                continue
            first, last = (absolute_ref(record.get(field)) for field in ("first_attrib", "last_attrib"))
            kind = "ATTRIB"
        else:
            continue
        if not first or not last:
            continue
        for target in chain(first, last, identifier, kind):
            claims.setdefault(target, set()).add(identifier)
    return (claims if budget >= 0 else {}), conflicts


def dwg_inventory(doc, version, *, graph=False):
    if doc["FILEHEADER"]["version"] != version or doc["created_by"] != "LibreDWG 0.14":
        raise ValueError("Unexpected DWG decoder version or source signature.")
    records = doc["OBJECTS"]
    if not isinstance(records, list) or not 1 <= len(records) <= RECORD_LIMIT:
        raise ValueError("Drawing exceeds the supported object limits.")
    selected = {}
    for record in records:
        if record.get("object") in {"LAYER", "LTYPE", "BLOCK_HEADER"} or record.get("entity") in {
            "ATTRIB", "ATTDEF", "INSERT", "MINSERT",
        }:
            key = handle(record["handle"])
            if key in selected:
                raise ValueError("Relevant drawing records have duplicate handles.")
            selected[key] = record

    inferred_owners, conflicts = r2000_attribute_owners(records, selected) if version == "AC1015" else ({}, set())
    # DWG stores structural delimiters as entities with layers. DXF iteration
    # omits them, and they do not represent drawn or placed content.
    layer_counts = Counter(
        absolute_ref(record["layer"]) for record in records
        if "layer" in record and record.get("entity") not in {"BLOCK", "ENDBLK", "SEQEND"}
    )
    layers, xrefs, blocks, notes = [], [], {}, []
    values, definitions = [], []
    for key, record in selected.items():
        kind = record.get("object")
        if kind == "LAYER":
            linetype = selected.get(absolute_ref(record.get("ltype")), {})
            layers.append({"name": text_value(record["name"]), "entityCount": layer_counts[key],
                           "color": record.get("color"), "linetype": linetype.get("name")})
        if kind == "BLOCK_HEADER":
            name = text_value(record["name"])
            flagged = bool(record.get("blkisxref") or record.get("xrefoverlaid"))
            path = text_value(record.get("xref_pname", ""))
            if flagged or path:
                row = {"name": name, "path": path, "flags_consistent": bool(path) == flagged}
                if graph:
                    attach, overlay = record.get("blkisxref", 0), record.get("xrefoverlaid", 0)
                    if (type(attach) not in (bool, int) or type(overlay) not in (bool, int)
                            or attach not in (0, 1) or overlay not in (0, 1)):
                        row["mode"] = "unknown"
                    else:
                        row["mode"] = "overlay" if overlay else "attach" if attach else "unknown"
                xrefs.append(row)
            elif not name.casefold().startswith(LAYOUT_PREFIXES):
                blocks[key] = {"name": name, "count": 0, "insert_handles": [], "attributes": [], "definitions": []}
    for key, record in selected.items():
        kind = record.get("entity")
        if kind in {"INSERT", "MINSERT"}:
            ref = absolute_ref(record.get("block_header"))
            if ref in blocks:
                blocks[ref]["count"] += 1
                blocks[ref]["insert_handles"].append(key)
            elif selected.get(ref, {}).get("object") != "BLOCK_HEADER":
                notes.append("Some inserts could not be assigned to a block definition.")
        if kind in {"ATTRIB", "ATTDEF"}:
            is_value = kind == "ATTRIB"
            owner_id = absolute_ref(record.get("ownerhandle"))
            inferred = inferred_owners.get(key, set())
            if key in conflicts or len(inferred) > 1:
                owner_id = None
            elif not owner_id and inferred:
                owner_id = next(iter(inferred))
            owner = selected.get(owner_id, {})
            block_id = absolute_ref(owner.get("block_header")) if is_value else owner_id
            value = record.get("text_value" if is_value else "default_value")
            multiline = record.get("mtext_type") in (2, 4)
            row = {"handle": key, "tag": text_value(record["tag"]),
                   "value": text_value(value) if isinstance(value, str) and not multiline else None}
            if not is_value:
                flags = record.get("flags")
                row["constant"] = bool(flags & 2) if type(flags) is int else None
            if block_id in blocks and (not is_value or owner.get("entity") in {"INSERT", "MINSERT"}):
                row["insert_handle"] = owner_id if is_value else None
                blocks[block_id]["attributes" if is_value else "definitions"].append(row)
            else:
                (values if is_value else definitions).append(row)
    if values or definitions:
        notes.append("Some DWG attributes or definitions could not be attributed to a block.")
    header = {"$INSUNITS": doc["HEADER"].get("INSUNITS"),
              "$MEASUREMENT": doc.get("Template", {}).get("MEASUREMENT")}
    return {"layers": layers, "xrefs": xrefs, "blocks": list(blocks.values()), "header": header,
            "unassociated_attributes": values, "unassociated_definitions": definitions, "notes": notes}


def dxf_attribute_text(attribute):
    value = attribute.plain_mtext() if attribute.has_embedded_mtext_entity else attribute.dxf.text
    return text_value(value)


def dxf_worker(snapshot, *, graph=False):
    import ezdxf
    from ezdxf.blkrefs import find_unreferenced_blocks
    if ezdxf.__version__ != "1.4.5":
        raise ValueError("Install the qualified ezdxf 1.4.5 reader.")
    doc = ezdxf.readfile(snapshot)
    counts = Counter()
    inserts = defaultdict(list)
    if len(doc.entitydb) > RECORD_LIMIT:
        raise ValueError("Drawing exceeds the supported object limits.")
    layers, xrefs, blocks, purge_candidates = [], [], [], []
    unreferenced = find_unreferenced_blocks(doc)
    for layout in doc.blocks:
        for entity in layout:
            if entity.dxf.hasattr("layer"):
                counts[entity.dxf.layer.casefold()] += 1
            if entity.dxftype() == "INSERT":
                inserts[entity.dxf.name.casefold()].append(entity)
    for layer in doc.layers:
        name = text_value(layer.dxf.name)
        layers.append({"name": name, "entityCount": counts[name.casefold()],
                       "color": layer.dxf.color, "linetype": layer.dxf.linetype,
                       "true_color": layer.dxf.get("true_color", None)})
    for layout in doc.blocks:
        entity = layout.block
        name = text_value(layout.name)
        path = text_value(entity.dxf.xref_path)
        flagged = entity.is_xref or entity.is_xref_overlay
        if not flagged and path == name:
            # AutoCAD writes the block name in group 1 of a normal block (seen live, AutoCAD 2027).
            path = ""
        if flagged or path:
            row = {"name": name, "path": path, "flags_consistent": bool(path) == flagged}
            if graph:
                row["mode"] = "overlay" if entity.is_xref_overlay else "attach" if entity.is_xref else "unknown"
            xrefs.append(row)
        elif not entity.is_layout_block:
            if (layout.name in unreferenced and not name.startswith(("*", "_")) and "|" not in name
                    and not entity.is_anonymous and not entity.dxf.flags & (entity.EXTERNAL | entity.RESOLVED)):
                purge_candidates.append({"kind": "block", "name": name})
            instances = inserts.get(name.casefold(), [])
            attributes = [
                {"tag": text_value(attribute.dxf.tag), "value": dxf_attribute_text(attribute),
                 "insert_handle": insert.dxf.handle}
                for insert in instances for attribute in insert.attribs
            ]
            definitions = [
                {"tag": text_value(attribute.dxf.tag), "value": dxf_attribute_text(attribute),
                 "constant": attribute.is_const}
                for attribute in layout.query("ATTDEF")
            ]
            blocks.append({"name": name, "count": len(instances),
                           "insert_handles": [insert.dxf.handle for insert in instances],
                           "attributes": attributes, "definitions": definitions})
    return {"layers": layers, "xrefs": xrefs, "blocks": blocks,
            "purge_candidates": sorted(purge_candidates, key=lambda row: row["name"].casefold()),
            "header": {key: doc.header.get(key) for key in ("$INSUNITS", "$MEASUREMENT")},
            "unassociated_attributes": [], "unassociated_definitions": [], "notes": []}


def decode_snapshot(snapshot, decoder, *, timeout=None):
    graph = timeout is not None
    options = {"timeout": timeout, "process_group": True} if graph else {}
    if snapshot.suffix == ".dwg":
        if not decoder or not Path(decoder).is_absolute():
            raise ValueError("Give the absolute path to the trusted LibreDWG 0.14 dwgread executable.")
        exe = local_path(decoder)
        if not exe.is_file():
            raise ValueError("The selected DWG decoder does not exist.")
        with snapshot.open("rb") as stream:
            version = stream.read(6).decode("ascii")
        if version not in VERSIONS:
            raise ValueError("The qualified DWG versions are AC1015 and AC1032.")
        raw, log = run_decoder([str(exe), "-O", "JSON", str(snapshot)], snapshot.parent, **options)
        result = dwg_inventory(validate_json(raw, dwg=True), version, graph=graph)
        tool = "LibreDWG 0.14"
    else:
        args = [sys.executable, str(Path(__file__).resolve()), "_dxf_worker", str(snapshot)]
        if graph:
            args.append("--graph")
        raw, log = run_decoder(args, snapshot.parent, **options)
        result = validate_json(raw)
        tool = "ezdxf 1.4.5"
    if re.search(rb"^\s*WARN(?:ING)?\b", log, re.M | re.I):
        result["notes"].append("The drawing decoder reported warnings.")
    return result, tool


def finish_inventory(result, source, digest, tool, *, xref_scope):
    if any(type(result["header"][field]) is not int or not 0 <= result["header"][field] < len(labels)
           for field, labels in DRAWING_SETTINGS.items()):
        result["notes"].append("One or more drawing unit settings were absent or unrecognized.")
    result["notes"] = list(dict.fromkeys(result["notes"]))
    result.update(filename=source.name, sha256=digest, decoder=tool, coverage={
        "xref_scope": xref_scope,
        "layer_style_policy": "not_assessed",
        "required_attribute_policy": "not_assessed",
        "purge_eligibility": "not_assessed",
        "block_purge_review": "known_dxf_references" if source.suffix.lower() == ".dxf" else "not_assessed",
    })
    return result


def inspect_drawing(raw_source, decoder):
    source = local_path(raw_source)
    source = source.parent.resolve(strict=True) / source.name
    with TemporaryDirectory(prefix="archi-cad-") as temporary:
        snapshot = Path(temporary) / ("drawing" + source.suffix.lower())
        digest = snapshot_file(source, snapshot)
        result, tool = decode_snapshot(snapshot, decoder)
    for xref in result["xrefs"]:
        status, circular = read_xref_path(xref["path"], source) if xref["flags_consistent"] else (
            "unchecked", False,
        )
        xref.update(status=status, isCircular=circular)
    if result["xrefs"]:
        result["notes"].append("Nested Xrefs and cycles were not inspected.")
    if any(xref["status"] == "unchecked" for xref in result["xrefs"]):
        result["notes"].append("Some Xref paths were outside the supported local path scope.")
    return finish_inventory(result, source, digest, tool, xref_scope="drawing_directory_only")


if __name__ == "__main__" and sys.argv[1:2] == ["_dxf_worker"] and len(sys.argv) in (3, 4):
    try:
        print(json.dumps(dxf_worker(sys.argv[2], graph=sys.argv[3:] == ["--graph"]), ensure_ascii=True))
    except ImportError:
        print("Optional ezdxf 1.4.5 not available", file=sys.stderr)
        sys.exit(2)
