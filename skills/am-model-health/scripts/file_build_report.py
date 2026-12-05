# -*- coding: utf-8 -*-
"""Revit build each file was saved in: header scan, cache discovery, compare.

Pure Python. Runs under IronPython 2.7 and CPython 3. It never opens a file in
Revit and never writes. It only reads the first bytes of a file that the caller
names.

Why a header scan: the Revit API (BasicFileInfo) gives the saved-in year
(Format) but has no build text. The build text sits in the BasicFileInfo
stream of the file, as UTF-16LE inside the OLE compound file ("Format: 2024",
then "Build: 20230405_1134_..."). The scan below looks for that text.

Two methods, in this order:
1. "ole": read the OLE directory and follow the sector chains to the
   BasicFileInfo stream. This reads a few sectors of the file. It has no
   position limit. It works when the stream is at the end of a 90 MB file.
2. "scan": a bounded raw scan for the UTF-16LE text "Build:" in the first
   `max_bytes` bytes (default 4 MiB). It runs only when the OLE read fails.
   Limit: the BasicFileInfo stream can sit anywhere in the file. In 2 of 3
   Autodesk sample files of one year it sits at the end (68 MB of 69 MB). The
   scan cannot see it there. The result is then "not_found_in_limit", never a
   guess.
"""

import json
import os
import re
import struct
import sys

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
DEFAULT_SCAN_BYTES = 4 * 1024 * 1024
MAX_SCAN_BYTES = 64 * 1024 * 1024
CHUNK = 1024 * 1024
LOOK_AHEAD = 320   # bytes read after "Build:" (160 UTF-16 characters)
LOOK_BEHIND = 160  # bytes searched before "Build:" for "Format:"
MAX_CACHE_FILES = 20000

BUILD_MARK = u"Build:".encode("utf-16le")
FORMAT_MARK = u"Format:".encode("utf-16le")
BUILD_KEY = re.compile(r"(\d{8})_(\d{4})")
YEAR_ONLY = re.compile(r"^\s*(\d{4})\s*$")
GUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


# --- OLE compound file reader (only what the BasicFileInfo stream needs) ---

MAX_STREAM = 256 * 1024
MAX_FAT_SECTORS = 16384
MAX_DIR_SECTORS = 4096
FREE, END_OF_CHAIN = 0xFFFFFFFF, 0xFFFFFFFE


class OleError(Exception):
    pass


def _read_at(handle, offset, size):
    handle.seek(offset)
    data = handle.read(size)
    if len(data) != size:
        raise OleError("short read")
    return data


def _chain(table, start, limit):
    out = []
    sid = start
    while sid not in (END_OF_CHAIN, FREE):
        if sid >= len(table) or len(out) >= limit:
            raise OleError("bad chain")
        out.append(sid)
        sid = table[sid]
    return out


def read_ole_stream(handle, stream_name="BasicFileInfo"):
    """Return the bytes of one stream of an OLE compound file. Raise OleError."""
    head = _read_at(handle, 0, 512)
    if head[:8] != OLE_MAGIC:
        raise OleError("not ole")
    shift = struct.unpack_from("<H", head, 0x1E)[0]
    mini_shift = struct.unpack_from("<H", head, 0x20)[0]
    if shift not in (9, 12) or mini_shift != 6:
        raise OleError("sector size")
    ssize = 1 << shift
    msize = 1 << mini_shift
    n_fat, dir_start, cutoff, minifat_start, n_minifat, difat_start, n_difat = struct.unpack_from(
        "<I I 4x I I I I I", head, 0x2C)
    if n_fat > MAX_FAT_SECTORS:
        raise OleError("fat too large")
    fat_ids = list(struct.unpack_from("<109I", head, 0x4C))
    sid = difat_start
    for _ in range(min(n_difat, MAX_FAT_SECTORS)):
        if sid in (END_OF_CHAIN, FREE):
            break
        block = struct.unpack("<%dI" % (ssize // 4), _read_at(handle, (sid + 1) * ssize, ssize))
        fat_ids.extend(block[:-1])
        sid = block[-1]
    fat_ids = [f for f in fat_ids if f not in (FREE, END_OF_CHAIN)][:n_fat]
    fat = []
    for fid in fat_ids:
        fat.extend(struct.unpack("<%dI" % (ssize // 4), _read_at(handle, (fid + 1) * ssize, ssize)))

    def sectors(chain):
        return b"".join(_read_at(handle, (s + 1) * ssize, ssize) for s in chain)

    directory = sectors(_chain(fat, dir_start, MAX_DIR_SECTORS))
    wanted = None
    root = None
    for at in range(0, len(directory) - 127, 128):
        entry = directory[at:at + 128]
        length = struct.unpack_from("<H", entry, 0x40)[0]
        kind = struct.unpack_from("B", entry, 0x42)[0]
        if length < 2 or length > 64:
            continue
        name = entry[:length - 2].decode("utf-16le", "replace")
        start = struct.unpack_from("<I", entry, 0x74)[0]
        size = struct.unpack_from("<I", entry, 0x78)[0]
        if kind == 5 and root is None:
            root = (start, size)
        if kind == 2 and name == stream_name and wanted is None:
            wanted = (start, size)
    if wanted is None:
        raise OleError("stream not found")
    start, size = wanted
    if size > MAX_STREAM:
        raise OleError("stream too large")
    if size >= cutoff:
        return sectors(_chain(fat, start, size // ssize + 2))[:size]
    if root is None:
        raise OleError("no root entry")
    minifat = []
    for sector in _chain(fat, minifat_start, max(n_minifat, 1) + 1) if n_minifat else []:
        minifat.extend(struct.unpack("<%dI" % (ssize // 4), _read_at(handle, (sector + 1) * ssize, ssize)))
    container = sectors(_chain(fat, root[0], root[1] // ssize + 2))
    out = b"".join(container[m * msize:(m + 1) * msize]
                   for m in _chain(minifat, start, size // msize + 2))
    return out[:size]


def _line(raw):
    """Decode UTF-16LE bytes and cut at the first line break or control character."""
    if len(raw) % 2:
        raw = raw[:-1]
    text = raw.decode("utf-16le", "replace")
    out = []
    for char in text:
        if ord(char) < 32:
            break
        out.append(char)
    return u"".join(out).strip()


def parse_header_hit(before, after):
    """Return (format, build) from the bytes around one "Build:" hit."""
    build = _line(after) or None
    fmt = None
    at = before.rfind(FORMAT_MARK)
    if at >= 0:
        # Keep the alignment of the UTF-16 text.
        value = _line(before[at + len(FORMAT_MARK):])
        fmt = value or None
    return fmt, build


def scan_header_bytes(data):
    """Scan one byte string. Return a dict with format and build, or None.

    A hit counts when a "Format:" line sits just before it, or when the value
    holds a build code such as 20230405_1134.
    """
    first_plain = None
    start = 0
    while True:
        at = data.find(BUILD_MARK, start)
        if at < 0:
            break
        start = at + 2
        before = data[max(0, at - LOOK_BEHIND):at]
        after = data[at + len(BUILD_MARK):at + len(BUILD_MARK) + LOOK_AHEAD]
        fmt, build = parse_header_hit(before, after)
        if not build:
            continue
        if fmt is not None:
            return {"format": fmt, "build": build}
        if first_plain is None and BUILD_KEY.search(build):
            first_plain = {"format": None, "build": build}
    return first_plain


def read_build_header(path, max_bytes=DEFAULT_SCAN_BYTES):
    """Read the saved-in format and build of one Revit file from its header.

    Returns {"status", "format", "build", "bytes_scanned", "method"}. Status is
    one of ok, not_ole, unreadable, not_found, not_found_in_limit. `method` is
    ole, scan or None.
    """
    result = {"status": "unreadable", "format": None, "build": None, "bytes_scanned": 0,
              "method": None}
    try:
        max_bytes = max(1024, min(int(max_bytes), MAX_SCAN_BYTES))
    except (TypeError, ValueError):
        max_bytes = DEFAULT_SCAN_BYTES
    try:
        with open(path, "rb") as handle:
            _read_header_from(handle, max_bytes, result)
    except (IOError, OSError):
        result["status"] = "unreadable"
    return result


def _read_header_from(handle, max_bytes, result):
    head = handle.read(len(OLE_MAGIC))
    if head != OLE_MAGIC:
        result["status"] = "not_ole"
        return
    result["bytes_scanned"] = len(head)
    try:
        hit = scan_header_bytes(read_ole_stream(handle))
    except (OleError, struct.error, IOError, OSError):
        hit = None
    if hit:
        result.update(status="ok", format=hit["format"], build=hit["build"], method="ole")
        return
    handle.seek(len(head))
    result["method"] = "scan"
    carry = head
    overlap = LOOK_AHEAD + LOOK_BEHIND + len(BUILD_MARK)
    reached_end = False
    while result["bytes_scanned"] < max_bytes:
        chunk = handle.read(min(CHUNK, max_bytes - result["bytes_scanned"]))
        if not chunk:
            reached_end = True
            break
        result["bytes_scanned"] += len(chunk)
        data = carry + chunk
        hit = scan_header_bytes(data)
        if hit:
            result.update(status="ok", format=hit["format"], build=hit["build"])
            return
        carry = data[-overlap:]
    result["status"] = "not_found" if reached_end else "not_found_in_limit"


def build_key(text):
    """Return the date and time part of a build (20230405_1134), or None."""
    match = BUILD_KEY.search(text or "")
    return match.group(1) + "_" + match.group(2) if match else None


def parse_expected(text):
    """Describe the project build the user gives (the BEP build).

    A build code (20230405_1134, with or without a hash or "(x64)") compares by
    its date and time. A four-digit year compares to the saved-in year only.
    Other text compares as a case-insensitive exact string.
    """
    raw = (text or "").strip()
    if not raw:
        return None
    key = build_key(raw)
    if key:
        return {"raw": raw, "kind": "build", "value": key}
    year = YEAR_ONLY.match(raw)
    if year:
        return {"raw": raw, "kind": "year", "value": year.group(1)}
    return {"raw": raw, "kind": "text", "value": raw.lower()}


def compare_build(build, fmt, expected):
    """Return match, mismatch, unknown (cannot read) or not_checked (no BEP build)."""
    if expected is None:
        return "not_checked"
    if expected["kind"] == "year":
        found = YEAR_ONLY.match(fmt or "")
        if not found:
            return "unknown"
        return "match" if found.group(1) == expected["value"] else "mismatch"
    if not build:
        return "unknown"
    if expected["kind"] == "build":
        key = build_key(build)
        if not key:
            return "mismatch"  # a text such as "Development Build" is not the BEP build
        return "match" if key == expected["value"] else "mismatch"
    return "match" if build.strip().lower() == expected["value"] else "mismatch"


def shape_report(rows, expected_text, running=None, issues=None):
    """Shape the result. Each row has name, role, source, format, build, status.

    The row keeps no folder path. `source` says where the file was read:
    path (the file at the link path), cache (a local cache copy) or none.
    """
    expected = parse_expected(expected_text)
    files = []
    builds = set()
    counts = {"match": 0, "mismatch": 0, "unknown": 0, "not_checked": 0}
    for row in rows:
        flag = compare_build(row.get("build"), row.get("format"), expected)
        counts[flag] += 1
        if row.get("build"):
            builds.add(build_key(row["build"]) or row["build"])
        item = dict(row)
        item["flag"] = flag
        files.append(item)
    out = {
        "kind": "revit-file-builds",
        "expected": expected,
        "running": running,
        "files": files,
        "summary": {
            "total": len(files),
            "match": counts["match"],
            "mismatch": counts["mismatch"],
            "unknown": counts["unknown"],
            "distinct_builds": sorted(builds),
            "mixed_builds": len(builds) > 1,
        },
        "issues": sorted(set(issues or [])),
    }
    out["status"] = "incomplete" if counts["unknown"] or out["issues"] else "complete"
    return out


def default_cache_roots(local_appdata, years=None):
    """Return the CollaborationCache folders that exist under %LOCALAPPDATA%.

    The layout is Autodesk\\Revit\\Autodesk Revit <year>\\CollaborationCache.
    `years` is a list of year texts, or None for every year folder found.
    """
    if not local_appdata:
        return []
    base = os.path.join(local_appdata, "Autodesk", "Revit")
    try:
        names = os.listdir(base)
    except (IOError, OSError):
        return []
    roots = []
    for name in sorted(names):
        match = re.match(r"^Autodesk Revit (\d{4})$", name)
        if not match or (years and match.group(1) not in [str(y) for y in years]):
            continue
        root = os.path.join(base, name, "CollaborationCache")
        if os.path.isdir(root):
            roots.append(root)
    return roots


def find_cache_copies(roots, model_name=None, guids=None, max_depth=8,
                      max_files=MAX_CACHE_FILES):
    """Find local cache copies (.rvt) of a cloud model under the given roots.

    A file matches when its name equals `model_name` (with or without .rvt,
    case-insensitive), or when a folder name in its path holds one of `guids`.
    With neither argument every .rvt file matches. Folders named like backups
    (ending in _backup) are skipped. The walk stops after `max_files` files.
    Returns dicts (path, mtime, size, guid_match), newest first, guid matches first.
    """
    wanted = (model_name or "").strip().lower()
    if wanted.endswith(".rvt"):
        wanted = wanted[:-4]
    guid_list = [str(g).strip().lower() for g in (guids or []) if g]
    found = []
    seen = 0
    for root in roots or []:
        root_depth = root.rstrip("/\\").count(os.sep)
        for folder, dirs, files in os.walk(root):
            if folder.rstrip("/\\").count(os.sep) - root_depth >= max_depth:
                dirs[:] = []
            dirs[:] = sorted(d for d in dirs if not d.lower().endswith("_backup"))
            for name in sorted(files):
                seen += 1
                if seen > max_files:
                    return _order(found)
                if not name.lower().endswith(".rvt"):
                    continue
                path = os.path.join(folder, name)
                lowered = path.lower()
                guid_match = any(g in lowered for g in guid_list)
                name_match = bool(wanted) and name[:-4].lower() == wanted
                if (wanted or guid_list) and not (name_match or guid_match):
                    continue
                try:
                    info = os.stat(path)
                except (IOError, OSError):
                    continue
                found.append({"path": path, "mtime": info.st_mtime,
                              "size": info.st_size, "guid_match": guid_match})
    return _order(found)


def _order(found):
    return sorted(found, key=lambda f: (not f["guid_match"], -f["mtime"], f["path"]))


def cli(argv):
    """Read the build of files that you name. Exit 1 when a build differs from --bep-build."""
    args = list(argv)
    expected = None
    paths = []
    while args:
        item = args.pop(0)
        if item == "--bep-build" and args:
            expected = args.pop(0)
        else:
            paths.append(item)
    rows = []
    for path in paths:
        header = read_build_header(path)
        rows.append({"name": os.path.basename(path), "role": "file", "source": "path",
                     "format": header["format"], "build": header["build"],
                     "status": header["status"]})
    report = shape_report(rows, expected)
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return 1 if report["summary"]["mismatch"] else 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
